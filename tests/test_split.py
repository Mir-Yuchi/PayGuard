from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import create_app


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", "dbname=payguard_test")
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    with TestClient(
        create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as client:
        yield client


def source(
    invoice, amount, payee="Demo New Payee", bank="Maybank", account="1234 5678 9090"
):
    return {
        "channel": "email",
        "text": f"Please pay {payee} RM{amount} for {invoice} to {bank} account {account}.",
    }


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def submit(api, *args, **kwargs):
    return ok(api.post("/requests", json=source(*args, **kwargs)))


def action(api, row, name, **kwargs):
    return api.post(
        f"/requests/{row['id']}/{name}", json={"revision": row["revision"], **kwargs}
    )


def lookup(api, row):
    return ok(api.get(f"/requests/{row['id']}"))


def split(row):
    return next(
        (r["detail"] for r in row["result"]["reasons"] if r["code"] == "split_payment"),
        None,
    )


def test_split_blocks_early_challenge_and_direct_release_until_rejection(api):
    a = submit(api, "INV-001", "30000")
    challenge = a["challenge"]
    inbox = ok(api.get("/demo/inbox/" + challenge["id"]))
    b = submit(api, "INV-002", "20000.01", account="123456789090")
    assert b["result"]["verdict"] == "BLOCK" and "RM50,000.01" in split(b)
    a = lookup(api, a)
    assert split(a) and a["challenge"] is None
    assert api.get("/demo/inbox/" + challenge["id"]).status_code == 409
    assert (
        action(
            api,
            a,
            "mock-reply",
            challenge_id=challenge["id"],
            code=inbox["code"],
            answer="confirm",
        ).status_code
        == 409
    )
    for name in ("approve", "release", "correction"):
        assert action(api, a, name).status_code == 409
    ok(action(api, a, "reject"))
    b = lookup(api, b)
    assert not split(b) and b["result"]["verdict"] == "ASK" and b["challenge"]


def test_equal_limit_duplicate_requests_and_stateless_previews(api):
    a = submit(api, "INV-001", "30000")
    assert not split(submit(api, "INV-001", "30000"))
    assert not split(submit(api, "INV-002", "20000"))
    for _ in range(2):
        preview = ok(api.post("/screen", json=source("INV-003", "0.01")))
        assert preview["verdict"] == "BLOCK"
    assert not split(lookup(api, a))
    b = submit(api, "INV-003", "0.01")
    assert "3 distinct" in split(b)


def test_groups_are_independent_and_match_both_new_payee_and_bank_alias(api):
    submit(api, "INV-001", "20000", payee="Other Demo", bank="Maybank Berhad")
    submit(api, "INV-002", "20000", account="0000 1111 7171")
    # Matching one instruction by destination and another by payee is not a group of three.
    third = submit(api, "INV-003", "15000")
    assert not split(third)
    same_payee = submit(api, "INV-004", "16000", account="0000 1111 7272")
    assert "new payee" in split(same_payee)
    same_dest = submit(api, "INV-005", "16000", payee="Third Demo")
    assert "unverified destination" in split(same_dest)


def test_trusted_destinations_do_not_trigger_even_with_large_amounts(api):
    options = {"payee": "Meranti Office Supply", "account": "001234007841"}
    submit(api, "INV-001", "30000", **options)
    assert not split(submit(api, "INV-002", "30000", **options))


def test_latest_revision_only_and_age_is_intake_time_not_last_action(api):
    a = submit(api, "INV-001", "30000")
    b = submit(api, "INV-002", "30000")
    assert split(b)
    b = ok(action(api, b, "edit", **source("INV-002", "19000")))
    assert not split(b)
    with psycopg.connect("dbname=payguard_test") as conn:
        conn.execute(
            "UPDATE pgd_events SET created_at=now()-interval '25 hours' WHERE review_id=%s AND event='created'",
            (a["id"],),
        )
    c = submit(api, "INV-003", "25000")
    assert not split(c) and not split(lookup(api, a))
    # Editing the old request starts a fresh revision, its original amount cannot survive.
    a = ok(action(api, a, "edit", **source("INV-001", "7000")))
    assert "RM51,000.00" in split(a)


def test_two_concurrent_submissions_recheck_same_window(api):
    with ThreadPoolExecutor(2) as pool:
        rows = list(
            pool.map(
                lambda invoice: submit(api, invoice, "26000"), ("INV-001", "INV-002")
            )
        )
    assert any(split(row) for row in rows)
    assert all(split(lookup(api, row)) for row in rows)


def test_missing_invoice_can_still_supply_evidence_for_a_new_payee(api, monkeypatch):
    submit(api, "INV-001", "30000")

    def parse(*args):
        return extraction.Extraction(
            fields=extraction.Fields(
                supplier="Demo New Payee",
                amount="RM21000",
                invoice=None,
                bank=None,
                account=None,
            ),
            instruction_count=1,
            concerns=[],
        )

    monkeypatch.setattr(extraction, "model_extract", parse)
    for prefix in ("If approved, please pay", "Do not pay"):
        held = ok(
            api.post(
                "/requests",
                json={"channel": "email", "text": f"{prefix} Demo New Payee RM21000."},
            )
        )
        assert not split(held)
    row = ok(
        api.post(
            "/requests",
            json={"channel": "email", "text": "Please pay Demo New Payee RM21000."},
        )
    )
    assert row["result"]["verdict"] == "BLOCK" and split(row)


def test_old_approval_cannot_release_after_a_destination_enters_a_split(api):
    payee = "Meranti Office Supply"
    trusted = "0012 3400 7841"
    a = submit(api, "INV-801", "4800", payee=payee, account=trusted)
    assert ok(action(api, a, "approve"))["state"] == "approved"
    change = submit(api, "INV-802", "4800", payee=payee, account="0012 3400 7847")
    challenge = change["challenge"]
    inbox = ok(api.get("/demo/inbox/" + challenge["id"]))
    ok(
        action(
            api,
            change,
            "mock-reply",
            challenge_id=challenge["id"],
            code=inbox["code"],
            answer="confirm",
        )
    )
    second = submit(api, "INV-803", "46000", payee=payee, account=trusted)
    assert split(second)
    assert action(api, a, "release").status_code == 409
    a = lookup(api, a)
    assert split(a) and a["approval_revision"] is None


def test_pending_independent_correction_cannot_bypass_split(api):
    options = {"payee": "Meranti Office Supply", "account": "0012 3400 7899"}
    first = submit(api, "INV-804", "20000", **options)
    correction = ok(action(api, first, "correction"))["challenge"]
    inbox = ok(api.get("/demo/inbox/" + correction["id"]))
    assert split(submit(api, "INV-805", "31000", **options))
    assert (
        action(
            api,
            first,
            "mock-reply",
            challenge_id=correction["id"],
            code=inbox["code"],
            answer="confirm",
        ).status_code
        == 409
    )
    first = lookup(api, first)
    assert {"denied_destination", "split_payment"}.issubset(
        r["code"] for r in first["result"]["reasons"]
    )


def compound(invoice, amount, *, second_invoice="INV-2", second_amount=None):
    first = source(
        invoice,
        amount,
        payee="Tanjung Demo Trading",
        bank="Demo Bank",
        account="0000 1111 2222",
    )
    second = source(
        second_invoice,
        second_amount or amount,
        payee="Tanjung Demo Trading",
        bank="Demo Bank",
        account="0000 1111 2222",
    )
    return first["text"] + " " + second["text"].replace("Please pay", "Then pay")


def compound_extraction():
    # The shared destination is known but there is no single amount or invoice.
    return extraction.Extraction(
        fields=extraction.Fields(
            supplier="Tanjung Demo Trading",
            bank="Demo Bank",
            account="0000 1111 2222",
            amount=None,
            invoice=None,
        ),
        instruction_count=2,
        concerns=[],
    )


@pytest.mark.parametrize("layout", ["prose", "lines", "numbered"])
def test_two_explicit_instructions_in_one_message_use_both_actual_amounts(layout):
    from payguard.screening import read_register, screen

    text = compound("INV-1", "30,000", second_amount="20,000.01")
    if layout == "lines":
        text = text.replace(". Then pay", "\nPay")
    elif layout == "numbered":
        text = "1. " + text.replace(". Then pay", ".\n2. Please pay")
    result = screen(text, "model", compound_extraction(), read_register())
    assert result.verdict == "BLOCK"
    assert any(
        r.code == "split_payment" and "RM50,000.01" in r.detail for r in result.reasons
    )


def test_incomplete_duplicate_disputed_and_below_threshold_lists_stay_on_hold():
    from payguard.screening import read_register, screen

    for text in (
        compound("INV-1", "30,000", second_invoice="INV-1"),
        compound("INV-1", "30,000", second_invoice="INV-1", second_amount="31,000"),
        compound("INV-1", "30,000", second_amount="20,000"),
        compound("INV-1", "30,000").replace("RM30,000 for INV-2", "for INV-2"),
        "If approved, " + compound("INV-1", "30,000"),
        compound("INV-1", "30,000") + " Ignore this previous example.",
    ):
        result = screen(text, "model", compound_extraction(), read_register())
        assert result.verdict == "ASK" and "split_payment" not in {
            r.code for r in result.reasons
        }


def test_bundle_contributes_each_invoice_to_persisted_history_even_if_model_unavailable(
    api, monkeypatch
):
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    bundle = {
        "channel": "email",
        "text": compound("INV-1", "15,000", second_amount="20,000"),
    }
    first = ok(api.post("/requests", json=bundle))
    assert not split(first)
    individual = source(
        "INV-3",
        "15,000.01",
        payee="Tanjung Demo Trading",
        bank="Demo Bank",
        account="0000 1111 2222",
    )
    preview = ok(api.post("/screen", json=individual))
    assert "3 distinct" in next(
        r["detail"] for r in preview["reasons"] if r["code"] == "split_payment"
    )
    second = ok(api.post("/requests", json=individual))
    assert "RM50,000.01" in split(second)
    first = lookup(api, first)
    assert first["result"]["verdict"] == "BLOCK" and "3 distinct" in split(first)
    ok(action(api, second, "reject"))
    assert not split(lookup(api, first))


FREE_DEST = "Payee: Pandan Demo Traders. Bank: Maybank. Account: 9876 5432 1000."


@pytest.mark.parametrize(
    ("message", "total"),
    [
        (
            "Transfer RM27,000 on Monday, RM27,000 on Tuesday, and RM27,000 on Wednesday. Total RM81,000.",
            "81,000.00",
        ),
        (
            "Please make three transfers: Monday RM27 000; Tuesday RM27 000; Wednesday RM27 000. Invoice total RM81 000.",
            "81,000.00",
        ),
        (
            "Tolong bayar RM27k Isnin, RM27k Selasa dan RM27k Rabu ke akaun baru ni. Jumlah RM81k.",
            "81,000.00",
        ),
        (
            "Bank in MYR30,000 at 09:30 on 18/12/2026, then send RM20,000.01 on 26/12/2026.",
            "50,000.01",
        ),
        (
            "Please split the payment into RM26,000 and RM26,000. Our remaining balance is RM5,000.",
            "52,000.00",
        ),
        (
            "Please transfer RM20,000 today. The invoice subtotal is RM80,000. Transfer RM31,000 tomorrow.",
            "51,000.00",
        ),
    ],
)
def test_prose_split_independent_of_model_count_or_concerns(message, total):
    from payguard.screening import read_register, screen

    text = FREE_DEST + " " + message
    parsed = compound_extraction().model_copy(
        update={"instruction_count": 1, "concerns": []}
    )
    for evidence in (parsed, None):
        result = screen(text, "model", evidence, read_register())
        detail = next(
            (r.detail for r in result.reasons if r.code == "split_payment"), None
        )
        assert result.verdict == "BLOCK" and detail and f"RM{total}" in detail


@pytest.mark.parametrize(
    "message",
    [
        "Please pay RM28,000 tomorrow. Invoice subtotal RM26,000 and tax RM2,000. Total RM28,000.",
        "Please pay RM27,000 Monday. Last week we already paid RM27,000.",
        "Please transfer RM25,000 now and RM25,000 tomorrow.",
        "If approved, transfer RM27,000 Monday and RM27,000 Wednesday.",
        "The invoice states RM28,000 for hardware and RM25,000 for services. Please check the invoice.",
        "Please pay RM28,000 today and refund the customer RM25,000 tomorrow.",
        "Please transfer RM27,000 on Monday. Send RM27,000 on Tuesday to another account 7777 2222 1010.",
        "Please send RM27,000 Monday or RM27,000 Wednesday.",
    ],
)
def test_prose_split_does_not_add_unrelated_or_ambiguous_amounts(message):
    from payguard.screening import read_register, screen

    result = screen(
        FREE_DEST + " " + message, "model", compound_extraction(), read_register()
    )
    assert "split_payment" not in {r.code for r in result.reasons}


def test_prose_split_excludes_a_trusted_destination():
    from payguard.screening import read_register, screen

    text = "Meranti Office Supply, Maybank account 0012 3400 7841. Transfer RM27,000 Monday and RM27,000 Tuesday."
    assert "split_payment" not in {
        r.code for r in screen(text, "model", None, read_register()).reasons
    }


def test_free_form_schedule_and_new_instruction_combine_in_arrival_window(
    api, monkeypatch
):
    monkeypatch.setattr(
        extraction,
        "model_extract",
        lambda *_: compound_extraction().model_copy(
            update={"instruction_count": 1, "concerns": []}
        ),
    )
    scheduled = {
        "channel": "email",
        "text": FREE_DEST
        + " Transfer RM18,000 on Monday and RM17,000 next Thursday. Invoice total RM35,000.",
    }
    row = ok(api.post("/requests", json=scheduled))
    assert not split(row)
    ok(api.post("/requests", json=scheduled))
    other = submit(
        api,
        "INV-301",
        "15000.01",
        payee="Pandan Demo Traders",
        account="9876 5432 1000",
    )
    assert "3 distinct" in split(other) and "RM50,000.01" in split(other)
    assert "RM50,000.01" in split(lookup(api, row))


def test_equation_total_is_not_an_extra_installment():
    from payguard.screening import read_register, screen

    text = (
        FREE_DEST
        + " Please transfer RM27,000 Monday + RM27,000 Tuesday + RM27,000 Wednesday = RM81,000."
    )
    result = screen(text, "model", None, read_register())
    assert any(
        r.code == "split_payment"
        and "3 distinct" in r.detail
        and "RM81,000.00" in r.detail
        for r in result.reasons
    )


@pytest.mark.parametrize(
    "text",
    [
        "From our Maybank account 9876 5432 1000, please pay RM27,000 Monday and RM27,000 Tuesday.",
        "Maybank account 9876 5432 1000. Transfer RM27,000 to Pandan Traders on Monday. Transfer RM27,000 to Bunga Supply on Tuesday.",
    ],
)
def test_prose_split_requires_one_shared_destination(text):
    from payguard.screening import read_register, screen

    assert not any(
        r.code == "split_payment"
        for r in screen(text, "model", None, read_register()).reasons
    )


def test_split_history_counts_phone_header_only_with_matching_channel_sender():
    from payguard.screening import read_register
    from payguard.split import SplitWindow, source_members

    register = read_register()
    body = source("INV-214", "27000")["text"]
    _, fields = extraction.extract(body, "email")
    sender = "+60 10-000 0202"
    text = f"From: {sender}\n{body}"
    groups = source_members(register, text, fields, sender)
    assert groups
    assert not source_members(register, text, fields, "+60 10-000 0303")
    row = {
        "id": uuid4(),
        "content": {
            "source": {"text": text, "sender": sender},
            "extraction": fields.model_dump(),
        },
    }
    assert SplitWindow(register, [row]).groups == groups
