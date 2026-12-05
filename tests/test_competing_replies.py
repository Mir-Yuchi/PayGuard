import os

import psycopg
import pytest
from test_workflow import (
    CHANGED,
    SAVED,
    TEST_DATABASE,
    action,
    create,
    ok,
    reply_body,
    source,
)
from test_workflow import api as workflow_api

from payguard import extraction

api = workflow_api


def competing(api):
    first = create(api, invoice="INV-2010", account=CHANGED)
    second = create(api, invoice="INV-2011", account=CHANGED)
    denial = reply_body(api, second, "deny")
    ok(action(api, first, "mock-reply", **reply_body(api, first, "confirm")))
    return first, second, denial


@pytest.mark.parametrize("approve_first", [False, True])
def test_negative_reply_survives_reused_destination(api, approve_first):
    first, second, denial = competing(api)
    for _ in range(2):
        refreshed = ok(api.get("/requests/" + second["id"]))
        assert refreshed["challenge"] is None
        assert refreshed["verification_reuse_count"] == 1
    assert (
        action(
            api, second, "mock-reply", **(denial | {"answer": "confirm"})
        ).status_code
        == 409
    )
    if approve_first:
        ok(action(api, second, "approve"))
    denied = ok(action(api, second, "mock-reply", **denial))
    assert denied["result"]["verdict"] == "BLOCK"
    assert denied["approval_revision"] is None
    assert action(api, second, "release").status_code == 409
    assert action(api, second, "mock-reply", **denial).status_code == 409
    assert ok(api.get("/requests/" + first["id"]))["result"]["verdict"] == "BLOCK"
    assert (
        create(api, invoice="INV-2012", account=CHANGED)["result"]["verdict"] == "BLOCK"
    )


def test_disputed_message_about_saved_account_only_blocks_its_own_request(
    api, monkeypatch
):
    data = source()
    template = extraction.extract(data["text"], data["channel"])[1]
    monkeypatch.setattr(extraction, "model_extract", lambda *_: template)
    data["text"] += " Our bank details have changed."
    review = ok(api.post("/requests", json=data))
    assert review["result"]["verdict"] == "ASK"
    denied = ok(action(api, review, "mock-reply", **reply_body(api, review, "deny")))
    assert denied["result"]["verdict"] == "BLOCK"
    assert create(api, invoice="INV-2020", account=SAVED)["result"]["verdict"] == "ACT"


def test_preexisting_challenge_uses_its_issued_destination_basis(api):
    first = create(api, invoice="INV-2031", account=CHANGED)
    second = create(api, invoice="INV-2032", account=CHANGED)
    denial = reply_body(api, second, "deny")
    with psycopg.connect(TEST_DATABASE) as conn:
        conn.execute(
            "UPDATE pgd_reviews SET content=content #- '{challenge,subject}' WHERE id=%s",
            (second["id"],),
        )
    ok(action(api, first, "mock-reply", **reply_body(api, first, "confirm")))
    assert (
        ok(action(api, second, "mock-reply", **denial))["result"]["verdict"] == "BLOCK"
    )


@pytest.mark.parametrize("closed", ["reject", "release"])
def test_closed_request_cannot_accept_late_supplier_denial(api, closed):
    _, second, denial = competing(api)
    if closed == "release":
        ok(action(api, second, "approve"))
    ok(action(api, second, closed))
    assert action(api, second, "mock-reply", **denial).status_code == 409
    assert (
        create(api, invoice="INV-2021", account=CHANGED)["result"]["verdict"] == "ACT"
    )


def test_confirmation_from_another_directory_revision_does_not_reopen_prior_denial(api):
    pending = create(api, invoice="INV-2051", account=CHANGED)
    original_deny = reply_body(api, pending, "deny")
    for number, account in [(2052, "0012 3400 7877"), (2053, CHANGED)]:
        replacement = create(api, invoice=f"INV-{number}", account=account)
        ok(
            action(
                api,
                replacement,
                "mock-reply",
                **reply_body(api, replacement, "confirm"),
            )
        )
    assert action(api, pending, "mock-reply", **original_deny).status_code == 409
    assert (
        create(api, invoice="INV-2054", account=CHANGED)["result"]["verdict"] == "ACT"
    )


def test_changed_contact_invalidates_pending_supplier_denial(api):

    _, second, denial = competing(api)
    with psycopg.connect(TEST_DATABASE) as conn:
        conn.execute(
            """UPDATE pgd_workspaces SET registry=jsonb_set(registry, '{suppliers,0,phone}', to_jsonb(%s::text))
               WHERE name=%s""",
            ("+60 12 000 1999", os.environ["PAYGUARD_WORKSPACE"]),
        )
    assert action(api, second, "mock-reply", **denial).status_code == 409
    assert (
        create(api, invoice="INV-2055", account=CHANGED)["result"]["verdict"] == "ACT"
    )
