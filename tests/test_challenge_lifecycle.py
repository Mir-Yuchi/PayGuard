from datetime import UTC, datetime, timedelta

import pytest
from test_workflow import CHANGED, action, create, ok, reply_body, source
from test_workflow import api as workflow_api

from payguard.database import transaction
from payguard.workflow import load

api = workflow_api


def expire(review):
    with transaction() as store:
        record = load(store, review["id"])
        record.challenge.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        store.save(record, "test_clock_advanced")


def test_equivalent_phone_uses_separate_registered_email(api):
    review = create(api, sender="tel:+60100000202", account=CHANGED)
    assert review["challenge"]["contact"] == "accounts@meranti.example"


@pytest.mark.parametrize("channel", ["whatsapp", "sms"])
def test_phone_intake_without_sender_uses_registered_email(api, channel):
    payment = source(account=CHANGED, sender=None) | {"channel": channel}
    review = ok(api.post("/requests", json=payment))
    assert review["challenge"]["contact"] == "accounts@meranti.example"


@pytest.mark.parametrize("channel", ["email", "invoice"])
def test_email_or_paper_intake_without_sender_can_use_directory_phone(api, channel):
    payment = source(account=CHANGED, sender=None) | {"channel": channel}
    review = ok(api.post("/requests", json=payment))
    assert review["challenge"]["contact"] == "+60 10 000 0202"


@pytest.mark.parametrize("api", ["phone_only"], indirect=True)
def test_phone_intake_without_sender_and_alternate_stays_on_hold(api):
    review = create(api, account=CHANGED, sender=None)
    assert review["challenge"] is None
    assert review["result"]["verdict"] == "ASK"


def test_reply_rejects_non_ascii_code(api):
    review = create(api, account=CHANGED)
    reply = reply_body(api, review, "confirm")
    assert (
        action(api, review, "mock-reply", **(reply | {"code": "é"})).status_code == 422
    )
    assert ok(action(api, review, "mock-reply", **reply))["result"]["verdict"] == "ACT"


@pytest.mark.parametrize("correction", [False, True])
def test_code_attempt_limit_and_explicit_reissue(api, correction):
    account = "0012 3400 7899" if correction else CHANGED
    review = create(api, account=account)
    if correction:
        review = ok(action(api, review, "correction"))
    assert review["challenge"]["correction"] is correction
    reply = reply_body(api, review, "confirm")
    wrong = str((int(reply["code"]) + 1) % 1000000).zfill(6)
    for expected in (403, 403, 403, 403, 429):
        assert (
            action(api, review, "mock-reply", **(reply | {"code": wrong})).status_code
            == expected
        )
    assert action(api, review, "mock-reply", **reply).status_code == 429
    assert api.get("/demo/inbox/" + reply["challenge_id"]).status_code == 409
    with transaction() as store:
        events = store.conn.execute(
            "SELECT details FROM pgd_events WHERE review_id=%s AND event='verification_code_rejected'",
            (review["id"],),
        ).fetchall()
    assert len(events) == 5
    assert all("code" not in e["details"]["challenge"] for e in events)
    route, body = (
        ("correction", {}) if correction else ("edit", source(account=account))
    )
    assert action(api, review, route, **body).status_code == 429
    edited = source(account=account)
    edited["text"] += " "
    assert action(api, review, "edit", **edited).status_code == 429
    expire(review)
    assert ok(api.get("/requests/" + review["id"]))["challenge"]["status"] == "expired"
    renewed = ok(action(api, review, route, **body))
    assert renewed["revision"] == review["revision"]
    assert renewed["challenge"]["id"] != reply["challenge_id"]
    assert (
        ok(action(api, renewed, route, **body))["challenge"]["id"]
        == renewed["challenge"]["id"]
    )
    assert action(api, review, "mock-reply", **reply).status_code == 409
    confirmed = ok(
        action(api, renewed, "mock-reply", **reply_body(api, renewed, "confirm"))
    )
    assert confirmed["result"]["verdict"] == "ACT"
