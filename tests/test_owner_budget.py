from concurrent.futures import ThreadPoolExecutor

from test_workflow import action, create, ok, reply_body, source

from payguard.database import transaction

pytest_plugins = ("test_workflow",)

PAYEE = {"supplier": "Tanjung Demo Trading", "account": "1100 2200 3300"}


def trust(api):
    first = create(api, invoice="TDT-1000", amount="10000", **PAYEE)
    confirmed = ok(
        action(api, first, "mock-reply", **reply_body(api, first, "confirm"))
    )
    assert confirmed["result"]["verdict"] == "ACT"
    # A rejected first payment frees its reservation while retaining the verified payee.
    ok(action(api, confirmed, "reject"))


def test_rolling_owner_limit_and_revision_scoped_exception(api):
    trust(api)
    first = create(api, invoice="TDT-1001", amount="4000", **PAYEE)
    second = create(api, invoice="TDT-1002", amount="4000", **PAYEE)
    third = create(api, invoice="TDT-1003", amount="3000", **PAYEE)
    assert [r["result"]["verdict"] for r in (first, second, third)] == [
        "ACT",
        "ACT",
        "ASK",
    ]
    assert "owner_limit" in {r["code"] for r in third["result"]["reasons"]}
    assert third["challenge"]["role"] == "owner"
    assert action(api, third, "approve").status_code == 409
    override = ok(action(api, third, "mock-reply", **reply_body(api, third, "confirm")))
    assert override["result"]["verdict"] == "ACT"
    for item in (first, second):
        ok(action(api, item, "approve"))
    assert (
        create(api, invoice="TDT-1004", amount="1000", **PAYEE)["result"]["verdict"]
        == "ASK"
    )
    edited = ok(
        action(api, override, "edit", **source("TDT-1005", amount="3000", **PAYEE))
    )
    assert edited["result"]["verdict"] == "ASK"


def test_releases_count_by_release_time_and_preview_never_reserves(api):
    trust(api)
    item = create(api, invoice="TDT-1010", amount="6000", **PAYEE)
    ok(action(api, item, "approve"))
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_events SET created_at=now()-interval '2 days' WHERE review_id=%s",
            (item["id"],),
        )
    ok(action(api, item, "release"))
    trial = source("TDT-1011", amount="4000", **PAYEE)
    assert ok(api.post("/screen", json=trial))["verdict"] == "ACT"
    assert (
        ok(api.post("/screen", json=source("TDT-1012", amount="4000.01", **PAYEE)))[
            "verdict"
        ]
        == "ASK"
    )
    assert ok(api.post("/requests", json=trial))["result"]["verdict"] == "ACT"


def test_concurrent_requests_cannot_both_reserve_remaining_budget(api):
    trust(api)
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(
            pool.map(
                lambda n: create(api, invoice=n, amount="6000", **PAYEE),
                ["TDT-1111", "TDT-1112"],
            )
        )
    assert sorted(r["result"]["verdict"] for r in rows) == ["ACT", "ASK"]


def test_duplicate_invoice_rejection_and_edit_update_capacity(api):
    trust(api)
    first = create(api, invoice="TDT-1201", amount="4000", **PAYEE)
    create(api, invoice="TDT-1201", amount="4000", **PAYEE)
    second = create(api, invoice="TDT-1202", amount="6000", **PAYEE)
    assert second["result"]["verdict"] == "ACT"
    excess = create(api, invoice="TDT-1203", amount="1", **PAYEE)
    assert excess["result"]["verdict"] == "ASK"
    ok(action(api, first, "reject"))
    assert ok(api.get("/requests/" + excess["id"]))["result"]["verdict"] == "ASK"
    revised = ok(
        action(api, second, "edit", **source("TDT-1202", amount="5999", **PAYEE))
    )
    assert revised["result"]["verdict"] == "ACT"
    assert ok(api.get("/requests/" + excess["id"]))["result"]["verdict"] == "ACT"


def test_expired_approval_must_fit_again_at_release(api):
    trust(api)
    older = create(api, invoice="TDT-1210", amount="6000", **PAYEE)
    ok(action(api, older, "approve"))
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_events SET created_at=now()-interval '25 hours' WHERE review_id=%s",
            (older["id"],),
        )
    newer = create(api, invoice="TDT-1211", amount="7000", **PAYEE)
    assert newer["result"]["verdict"] == "ACT"
    assert action(api, older, "release").status_code == 409


def test_unrelated_hold_and_wrong_account_do_not_use_capacity(api):
    trust(api)
    held = create(
        api,
        invoice="TDT-1221",
        amount="5000",
        **(PAYEE | {"account": "1100 2200 3310"}),
    )
    assert held["result"]["verdict"] == "ASK"
    exact = create(api, invoice="TDT-1222", amount="10000", **PAYEE)
    assert exact["result"]["verdict"] == "ACT"


def test_saved_reviews_from_before_reservation_events_still_use_capacity(api):
    trust(api)
    old = create(api, invoice="TDT-1230", amount="6000", **PAYEE)
    with transaction() as store:
        store.conn.execute(
            "DELETE FROM pgd_events WHERE review_id=%s AND event='owner_budget_reserved'",
            (old["id"],),
        )
    current = create(api, invoice="TDT-1231", amount="4000.01", **PAYEE)
    assert current["result"]["verdict"] == "ASK"


def test_released_old_destination_still_spends_payee_allowance(api):
    trust(api)
    old = create(api, invoice="TDT-1240", amount="6000", **PAYEE)
    ok(action(api, old, "approve"))
    ok(action(api, old, "release"))
    # Simulate a directory update with the original owner-approved daily ceiling.
    new_account = "1100 2200 4400"
    with transaction() as store:
        store.register.resolve_supplier(PAYEE["supplier"]).account = new_account
        store.save_registry()
    new = create(
        api, invoice="TDT-1241", amount="5000", **(PAYEE | {"account": new_account})
    )
    assert new["result"]["verdict"] == "ASK"
    assert "owner_limit" in {reason["code"] for reason in new["result"]["reasons"]}


def test_legacy_approvals_cannot_exceed_new_rolling_cap(api):
    trust(api)
    with transaction() as store:
        supplier = store.register.resolve_supplier(PAYEE["supplier"])
        supplier.trust_ceiling_sen = 2000000
        store.save_registry()
    first = create(api, invoice="TDT-1250", amount="6000", **PAYEE)
    second = create(api, invoice="TDT-1251", amount="6000", **PAYEE)
    for row in (first, second):
        ok(action(api, row, "approve"))
    with transaction() as store:
        store.conn.execute(
            "DELETE FROM pgd_events WHERE review_id IN (%s,%s) AND event='owner_budget_reserved'",
            (first["id"], second["id"]),
        )
        store.register.resolve_supplier(PAYEE["supplier"]).trust_ceiling_sen = 1000000
        store.save_registry()
    assert action(api, second, "release").status_code == 409
    ok(action(api, first, "release"))


def test_confirmed_replacement_account_allows_only_this_revision_over_budget(api):
    trust(api)
    old = create(api, invoice="TDT-1260", amount="9000", **PAYEE)
    ok(action(api, old, "approve"))
    ok(action(api, old, "release"))
    new_payee = PAYEE | {"account": "1100 2200 5500"}
    new = create(api, invoice="TDT-1261", amount="4000", **new_payee)
    confirmed = ok(action(api, new, "mock-reply", **reply_body(api, new, "confirm")))
    assert confirmed["result"]["verdict"] == "ACT"
    ok(action(api, confirmed, "approve"))
    assert (
        create(api, invoice="TDT-1262", amount="1", **new_payee)["result"]["verdict"]
        == "ASK"
    )
    assert confirmed["result"]["supplier"]["trust_ceiling_sen"] == 1000000
