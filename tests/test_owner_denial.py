from test_workflow import action, create, ok, reply_body, source

from payguard.database import transaction

pytest_plugins = ("test_workflow",)
PAYEE = {"supplier": "Tanjung Demo Trading", "account": "1100 2200 3300"}


def test_new_payee_denial_blocks_fresh_requests_and_edits_without_registering_payee(
    api,
):
    first = create(api, **PAYEE)
    stale = create(api, invoice="INV-8001", **PAYEE)
    stale_reply = reply_body(api, stale, "confirm")
    reply = reply_body(api, first, "deny")
    assert ok(action(api, first, "mock-reply", **reply))["result"]["verdict"] == "BLOCK"
    assert action(api, stale, "mock-reply", **stale_reply).status_code == 409
    same = source(
        "INV-8002", supplier="TANJUNG  DEMO TRADING", account="1100.2200.3300"
    )
    screened = ok(api.post("/screen", json=same))
    assert screened["verdict"] == "BLOCK"
    assert reply["challenge_id"] in next(
        r["detail"]
        for r in screened["reasons"]
        if r["code"] == "owner_denied_destination"
    )
    assert ok(action(api, first, "edit", **same))["result"]["verdict"] == "BLOCK"
    assert ok(api.post("/requests", json=same))["challenge"] is None
    with transaction() as store:
        assert store.register.resolve_supplier(PAYEE["supplier"]) is None
    for different in (
        source(
            "INV-8003", supplier="Tanjung Demo Trading North", account=PAYEE["account"]
        ),
        source("INV-8003", **(PAYEE | {"account": "1100 2200 3301"})),
        source("INV-8003", **PAYEE)
        | {"text": source("INV-8003", **PAYEE)["text"].replace("Maybank", "CIMB")},
    ):
        assert ok(api.post("/screen", json=different))["verdict"] == "ASK"


def test_only_fresh_owner_correction_clears_matching_payee_denial(api):
    first = create(api, **PAYEE)
    old = reply_body(api, first, "deny")
    blocked = ok(action(api, first, "mock-reply", **old))
    again = create(api, invoice="INV-8030", **PAYEE)
    independent = ok(action(api, again, "correction"))
    reply = reply_body(api, independent, "confirm")
    assert reply["challenge_id"] != old["challenge_id"]
    assert independent["challenge"]["role"] == "owner"
    assert ok(action(api, blocked, "correction"))["result"]["verdict"] == "BLOCK"
    confirmed = ok(action(api, independent, "mock-reply", **reply))
    assert confirmed["result"]["verdict"] == "ACT"
    with transaction() as store:
        assert (
            store.register.resolve_supplier(PAYEE["supplier"]).verification_id
            == reply["challenge_id"]
        )
        assert not store.register.denied_payees
    assert action(api, independent, "mock-reply", **reply).status_code == 409


def test_legacy_denial_survives_source_edit_and_is_backfilled_once(api, monkeypatch):
    from payguard.database import Store

    first = create(api, **PAYEE)
    reply = reply_body(api, first, "deny")
    denied = ok(action(api, first, "mock-reply", **reply))
    ok(action(api, denied, "edit", **source("INV-8890")))
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_workspaces SET registry=registry-'denied_payees' WHERE name=%s",
            (store.name,),
        )
    fresh = source("INV-8910", **PAYEE)
    assert ok(api.post("/screen", json=fresh))["verdict"] == "BLOCK"
    with transaction() as store:
        assert [row.event_id for row in store.register.denied_payees] == [
            reply["challenge_id"]
        ]

    def forbid_scan(store):
        raise AssertionError("already migrated")

    monkeypatch.setattr(Store, "restore_owner_denials", forbid_scan)
    assert ok(api.post("/screen", json=fresh))["verdict"] == "BLOCK"


def test_backfill_respects_later_independent_confirmation(api):
    first = create(api, **PAYEE)
    ok(action(api, first, "mock-reply", **reply_body(api, first, "deny")))
    with transaction() as store:
        # Historical builds kept only the audit event for an unregistered payee.
        store.register.denied_payees.clear()
        store.save_registry()
    later = create(api, invoice="INV-8920", **PAYEE)
    ok(action(api, later, "mock-reply", **reply_body(api, later, "confirm")))
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_workspaces SET registry=registry-'denied_payees' WHERE name=%s",
            (store.name,),
        )
    with transaction() as store:
        assert not store.register.denied_payees


def test_backfill_preserves_denial_over_reply_to_older_challenge(api):
    stale = create(api, invoice="INV-8930", **PAYEE)
    earlier = reply_body(api, stale, "confirm")
    newer = create(api, invoice="INV-8931", **PAYEE)
    denied = reply_body(api, newer, "deny")
    ok(action(api, newer, "mock-reply", **denied))
    with transaction() as store:
        store.register.denied_payees.clear()
        store.save_registry()
    ok(action(api, stale, "mock-reply", **earlier))
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_workspaces SET registry=registry-'denied_payees' WHERE name=%s",
            (store.name,),
        )
    screened = ok(api.post("/screen", json=source("INV-8932", **PAYEE)))
    assert screened["verdict"] == "BLOCK"
    assert any(r["code"] == "owner_denied_destination" for r in screened["reasons"])
