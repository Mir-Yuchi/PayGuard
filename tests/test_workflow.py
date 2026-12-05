import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import app, create_app

TEST_DATABASE = "dbname=payguard_test"
REGISTER = Path(__file__).resolve().parents[1] / "data" / "company.json"
SUPPLIER = "Meranti Office Supply"
SAVED = "0012 3400 7841"
CHANGED = "0012 3400 7847"
UNKNOWN_SENDER = "+60 10 000 0999"


@pytest.fixture
def api(request, monkeypatch, tmp_path):
    try:
        with psycopg.connect(TEST_DATABASE, connect_timeout=2):
            pass
    except psycopg.OperationalError:
        pytest.skip("Local PostgreSQL database payguard_test is unavailable")
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", TEST_DATABASE)
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    register = json.loads(REGISTER.read_text())
    if getattr(request, "param", None) == "phone_only":
        register["suppliers"][0].pop("email")
    path = tmp_path / "company.json"
    path.write_text(json.dumps(register))
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    with TestClient(
        create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as client:
        yield client


def source(
    invoice="INV-1048",
    *,
    supplier=SUPPLIER,
    account=SAVED,
    amount="4,800",
    sender=UNKNOWN_SENDER,
):
    return {
        "channel": "whatsapp",
        "sender": sender,
        "text": f"Please pay {supplier} RM{amount} for {invoice} to Maybank account {account}.",
    }


def ok(response):
    assert 200 <= response.status_code < 300, response.text
    return response.json()


def create(api, **kwargs):
    return ok(api.post("/requests", json=source(**kwargs)))


def action(api, review, name, **body):
    return api.post(
        f"/requests/{review['id']}/{name}",
        json={"revision": review["revision"], **body},
    )


def reply_body(api, review, answer):
    challenge = review["challenge"]
    recipient = ok(api.get(f"/demo/inbox/{challenge['id']}"))
    assert recipient["contact"] == challenge["contact"]
    assert "code" not in challenge
    return {
        "challenge_id": challenge["id"],
        "code": recipient["code"],
        "answer": answer,
    }


def test_change_invalidates_approval_and_verified_destination_is_reused(api):
    initial = create(api)
    assert initial["result"]["verdict"] == "ACT"
    approved = ok(action(api, initial, "approve"))
    assert approved["approval_revision"] == approved["revision"]
    changed = ok(action(api, approved, "edit", **source(account=CHANGED)))
    assert changed["id"] == initial["id"]
    assert changed["revision"] > initial["revision"]
    assert changed["result"]["verdict"] == "ASK"
    assert changed["approval_revision"] is None
    assert changed["challenge"]["role"] == "supplier"
    assert action(api, approved, "release").status_code == 409
    assert action(api, approved, "approve").status_code == 409
    assert action(api, changed, "release").status_code == 409

    reply = reply_body(api, changed, "confirm")
    confirmed = ok(action(api, changed, "mock-reply", **reply))
    assert confirmed["result"]["verdict"] == "ACT"
    assert confirmed["approval_revision"] is None
    assert "approve" in confirmed["available_actions"]
    assert action(api, changed, "mock-reply", **reply).status_code == 409
    later = create(api, invoice="INV-1049", account=CHANGED)
    assert later["result"]["verdict"] == "ACT"
    assert later["approval_revision"] is None
    assert create(api, invoice="INV-1050")["result"]["verdict"] == "ASK"


def test_two_approved_requests_cannot_release_the_same_invoice_twice(api):
    first = create(api)
    second = create(api)
    approvals = [ok(action(api, review, "approve")) for review in (first, second)]
    both_ready = Barrier(2, timeout=5)

    def release(review):
        with TestClient(app, base_url="http://127.0.0.1") as client:
            both_ready.wait()
            return action(client, review, "release")

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(release, approvals))
    assert sorted(response.status_code for response in responses) == [200, 409]
    released = next(
        response.json() for response in responses if response.status_code == 200
    )
    assert released["state"] == "released"
    assert released["receipt_id"]
    retry = ok(action(api, released, "release"))
    assert retry["receipt_id"] == released["receipt_id"]
    pending = ok(api.get("/requests", params={"pending": True}))
    assert released["id"] not in {review["id"] for review in pending}

    # A separate interpreter excludes process memory as the source of the receipt.
    script = (
        "import sys; from fastapi.testclient import TestClient; from payguard.main import app; "
        "r = TestClient(app, base_url='http://127.0.0.1').get('/requests/' + sys.argv[1]); r.raise_for_status(); "
        "print(r.json()['receipt_id'])"
    )
    restarted = subprocess.run(
        [sys.executable, "-c", script, released["id"]],
        capture_output=True,
        text=True,
        check=True,
    )
    assert restarted.stdout.strip() == released["receipt_id"]


def test_released_purchase_order_cannot_fund_a_different_invoice(api, monkeypatch):
    order_ref = "PO-2026-0113"
    approvals = []
    for invoice in ("INV-1180", "INV-1181"):
        fields = extraction.Fields(
            supplier=SUPPLIER,
            bank="Maybank",
            account=SAVED,
            amount="RM48,000",
            invoice=invoice,
            order_ref=order_ref,
        )
        parsed = extraction.Extraction(fields=fields, instruction_count=1, concerns=[])
        monkeypatch.setattr(extraction, "model_extract", lambda *_, reply=parsed: reply)
        request = source(invoice=invoice, amount="48,000")
        request["text"] += f" PO {order_ref}."
        review = ok(api.post("/requests", json=request))
        assert review["result"]["verdict"] == "ACT"
        approvals.append(ok(action(api, review, "approve")))

    first, second = approvals
    assert ok(action(api, first, "release"))["state"] == "released"
    assert action(api, second, "release").status_code == 409
    result = ok(api.get("/requests/" + second["id"]))["result"]
    assert result["verdict"] == "ASK"
    assert "unusual_amount" in {reason["code"] for reason in result["reasons"]}


def test_wrong_code_cannot_change_destination_and_denial_persists(api):
    review = create(api, account=CHANGED)
    reply = reply_body(api, review, "deny")
    code = reply["code"]
    wrong = ("1" if code[0] == "0" else "0") + code[1:]
    assert (
        action(api, review, "mock-reply", **(reply | {"code": wrong})).status_code
        == 403
    )
    pending = ok(api.get(f"/requests/{review['id']}"))
    assert pending["result"]["verdict"] == "ASK"
    assert pending["challenge"]["status"] == "pending"
    denied = ok(action(api, review, "mock-reply", **reply))
    assert denied["result"]["verdict"] == "BLOCK"
    assert (
        create(api, invoice="INV-1049", account=CHANGED)["result"]["verdict"] == "BLOCK"
    )
    assert create(api, invoice="INV-1050")["result"]["verdict"] == "ACT"


def test_reply_to_superseded_revision_cannot_update_the_register(api):
    original = create(api, account=CHANGED)
    reply = reply_body(api, original, "confirm")
    current = ok(action(api, original, "edit", **source()))
    assert current["result"]["verdict"] == "ACT"
    assert action(api, original, "mock-reply", **reply).status_code == 409
    assert action(api, current, "mock-reply", **reply).status_code == 409
    assert (
        create(api, invoice="INV-1049", account=CHANGED)["result"]["verdict"] == "ASK"
    )


def test_confirming_a_correction_requires_a_new_challenge_on_the_denied_destination(
    api,
):
    destination = "0012 3400 7899"
    blocked = create(api, account=destination)
    assert blocked["result"]["verdict"] == "BLOCK"
    corrected = ok(action(api, blocked, "correction"))
    assert corrected["result"]["verdict"] == "BLOCK"
    assert corrected["challenge"]["role"] == "supplier"
    assert action(api, corrected, "approve").status_code == 409
    retry = ok(action(api, corrected, "correction"))
    assert retry["challenge"]["id"] == corrected["challenge"]["id"]
    reply = reply_body(api, corrected, "confirm")
    confirmed = ok(action(api, corrected, "mock-reply", **reply))
    assert confirmed["result"]["verdict"] == "ACT"
    assert confirmed["approval_revision"] is None
    assert action(api, confirmed, "correction").status_code == 409
    usual = create(api, invoice="INV-1050", account=destination)
    assert usual["result"]["verdict"] == "ACT"
    large = create(api, invoice="INV-1051", account=destination, amount="7,000")
    assert large["result"]["verdict"] == "ASK"


def test_denial_on_another_request_supersedes_open_verification_for_same_destination(
    api,
):
    pending = create(api, account=CHANGED)
    old_reply = reply_body(api, pending, "confirm")
    second = create(api, invoice="INV-1049", account=CHANGED)
    denial = reply_body(api, second, "deny")
    assert (
        ok(action(api, second, "mock-reply", **denial))["result"]["verdict"] == "BLOCK"
    )
    assert action(api, pending, "mock-reply", **old_reply).status_code == 409
    still_blocked = ok(api.get(f"/requests/{pending['id']}"))
    assert still_blocked["result"]["verdict"] == "BLOCK"
    correction = ok(action(api, still_blocked, "correction"))
    assert correction["challenge"]["id"] != old_reply["challenge_id"]


def test_new_destination_invalidates_concurrent_challenge_and_approval(api):
    prior = ok(action(api, create(api), "approve"))
    first = create(api, invoice="INV-1049", account=CHANGED)
    outdated = reply_body(api, first, "confirm")
    latest_account = "0012 3400 7852"
    latest = create(api, invoice="INV-1050", account=latest_account)
    valid = reply_body(api, latest, "confirm")
    assert ok(action(api, latest, "mock-reply", **valid))["result"]["verdict"] == "ACT"
    assert action(api, first, "mock-reply", **outdated).status_code == 409
    assert action(api, prior, "release").status_code == 409
    assert (
        create(api, invoice="INV-1051", account=latest_account)["result"]["verdict"]
        == "ACT"
    )


@pytest.mark.parametrize("api", ["phone_only"], indirect=True)
@pytest.mark.parametrize(
    "sender",
    [
        "+60100000202",
        "tel:+60100000202",
        "+60 10 000 0202 (WhatsApp)",
        "60100000202@s.whatsapp.net",
        "unparsed telephone metadata",
    ],
)
def test_sender_cannot_verify_itself_through_its_only_registered_contact(api, sender):
    review = create(api, account=CHANGED, sender=sender)
    assert review["result"]["verdict"] == "ASK"
    assert review["challenge"] is None
    assert "approve" not in review["available_actions"]


def test_owner_verification_is_scoped_to_new_payee_destination_and_amount(api):
    payee = {"supplier": "Pandan Demo Trading", "account": "1100 2200 3300"}
    review = create(api, **payee)
    assert review["result"]["verdict"] == "ASK"
    assert review["challenge"]["role"] == "owner"
    reply = reply_body(api, review, "confirm")
    confirmed = ok(action(api, review, "mock-reply", **reply))
    assert confirmed["result"]["verdict"] == "ACT"
    assert confirmed["approval_revision"] is None
    later = create(api, invoice="INV-1050", amount="4,000", **payee)
    assert later["result"]["verdict"] == "ASK"
    assert later["approval_revision"] is None
    larger = create(api, invoice="INV-1051", amount="4,800.01", **payee)
    assert larger["result"]["verdict"] == "ASK"
    assert larger["challenge"]["role"] == "owner"
    assert action(api, larger, "approve").status_code == 409
    increase = reply_body(api, larger, "confirm")
    increased = ok(action(api, larger, "mock-reply", **increase))
    assert increased["result"]["verdict"] == "ACT"
    assert increased["approval_revision"] is None
    within_new_ceiling = create(api, invoice="INV-1054", amount="4,800.01", **payee)
    assert within_new_ceiling["result"]["verdict"] == "ASK"
    above_new_ceiling = create(api, invoice="INV-1055", amount="4,800.02", **payee)
    assert above_new_ceiling["result"]["verdict"] == "ASK"
    changed = create(api, invoice="INV-1052", **(payee | {"account": "1100 2200 3301"}))
    assert changed["result"]["verdict"] == "ASK"
    assert (
        create(api, invoice="INV-1053", **(payee | {"supplier": "Other Trading"}))[
            "result"
        ]["verdict"]
        == "ASK"
    )


def test_rejection_closes_the_request_and_removes_it_from_pending(api):
    review = create(api, account="0012 3400 7899")
    assert review["result"]["verdict"] == "BLOCK"
    assert action(api, review, "approve").status_code == 409
    assert action(api, review, "release").status_code == 409
    rejected = ok(action(api, review, "reject"))
    assert rejected["state"] == "rejected"
    assert rejected["available_actions"] == []
    assert action(api, rejected, "edit", **source()).status_code == 409
    pending = ok(api.get("/requests", params={"pending": True}))
    assert review["id"] not in {item["id"] for item in pending}


def test_stateless_screen_uses_latest_verified_company_record(api):
    pending = ok(api.post("/requests", json=source(account=CHANGED)))
    challenge = pending["challenge"]
    inbox = ok(api.get(f"/demo/inbox/{challenge['id']}"))
    accepted = action(
        api,
        pending,
        "mock-reply",
        challenge_id=challenge["id"],
        code=inbox["code"],
        answer="confirm",
    )
    assert accepted.status_code == 200
    assert (
        ok(api.post("/screen", json=source("INV-2118", account=CHANGED)))["verdict"]
        == "ACT"
    )
    assert (
        ok(api.post("/screen", json=source("INV-2119", account=SAVED)))["verdict"]
        == "ASK"
    )


def test_verification_reuse_counts_distinct_screened_requests(api):
    first = create(api, account=CHANGED)
    confirmed = ok(
        action(api, first, "mock-reply", **reply_body(api, first, "confirm"))
    )
    assert confirmed["verification_reuse_count"] == 0
    original_edit = ok(
        action(api, confirmed, "edit", **source(invoice="INV-2199", account=CHANGED))
    )
    assert original_edit["verification_reuse_count"] == 0

    eligible = create(api, invoice="INV-2200", account=CHANGED)
    assert eligible["verification_reuse_count"] == 1
    assert ok(api.get(f"/requests/{eligible['id']}"))["verification_reuse_count"] == 1
    revised = ok(
        action(api, eligible, "edit", **source(invoice="INV-2201", account=CHANGED))
    )
    assert revised["verification_reuse_count"] == 1
    expensive = create(api, invoice="INV-2202", account=CHANGED, amount="9,000")
    assert expensive["result"]["verdict"] == "ASK"
    assert expensive["verification_reuse_count"] == 1
    assert (
        create(api, invoice="INV-2203", account=CHANGED)["verification_reuse_count"]
        == 2
    )
    replacement = create(api, invoice="INV-2204", account=SAVED)
    reconfirmed = ok(
        action(
            api, replacement, "mock-reply", **reply_body(api, replacement, "confirm")
        )
    )
    assert reconfirmed["verification_reuse_count"] == 0


def test_blank_extracted_payee_cannot_create_or_confirm_owner_challenge(
    api, monkeypatch
):
    from payguard import workflow

    review = create(api, supplier="Other Demo Company", account=CHANGED)
    assert review["challenge"]["role"] == "owner"
    reply = reply_body(api, review, "confirm")
    original = workflow.screen

    def blank_payee(*args, **kwargs):
        result = original(*args, **kwargs)
        result.fields.supplier = " \t "
        return result

    monkeypatch.setattr(workflow, "screen", blank_payee)
    assert action(api, review, "mock-reply", **reply).status_code == 409
    another = create(api, supplier="Other Demo Company", account=CHANGED)
    assert another["challenge"] is None
    assert api.get("/requests").status_code == 200


def test_saved_second_meranti_invoice_reuses_first_confirmed_reply_once(api):
    first = create(api, invoice="INV-1048", account=CHANGED)
    second = create(api, invoice="INV-1049", amount="3,200", account=CHANGED)
    obsolete_reply = reply_body(api, second, "confirm")
    assert first["result"]["verdict"] == second["result"]["verdict"] == "ASK"
    ok(action(api, first, "mock-reply", **reply_body(api, first, "confirm")))
    for _ in range(2):
        refreshed = ok(api.get("/requests/" + second["id"]))
        assert refreshed["result"]["verdict"] == "ACT"
        assert refreshed["verification_reuse_count"] == 1
        assert refreshed["challenge"] is None
    assert action(api, second, "mock-reply", **obsolete_reply).status_code == 409
    assert ok(api.get("/requests/" + first["id"]))["verification_reuse_count"] == 1


def test_queue_and_receipt_expose_the_persisted_timestamps(api):
    from datetime import datetime

    created = create(api)
    assert created["released_at"] is None
    approved = ok(action(api, created, "approve"))
    released = ok(action(api, approved, "release"))
    retried = ok(action(api, released, "release"))
    queued = next(
        row
        for row in ok(api.get("/requests?pending=false"))
        if row["id"] == created["id"]
    )
    with psycopg.connect(TEST_DATABASE) as conn:
        first, paid = conn.execute(
            """SELECT r.created_at, e.created_at FROM pgd_reviews r JOIN pgd_events e
               ON e.review_id=r.id AND e.event='released' WHERE r.id=%s""",
            (created["id"],),
        ).fetchone()
    for row in (released, retried, queued, ok(api.get("/requests/" + created["id"]))):
        assert datetime.fromisoformat(row["created_at"]) == first
        assert datetime.fromisoformat(row["released_at"]) == paid
    assert created["created_at"] == approved["created_at"] == released["created_at"]
