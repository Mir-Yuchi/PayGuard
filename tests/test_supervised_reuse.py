import pytest
from test_autonomy import COMPARISON, control
from test_workflow import CHANGED, action, create, ok, reply_body
from test_workflow import api as workflow_api

from payguard.database import transaction

api = workflow_api


@pytest.mark.parametrize("already_waiting", [False, True])
def test_supplier_verification_reuse_preserves_supervised_release_gate(
    api, already_waiting
):
    first = create(api, account=CHANGED)
    second_args = {"invoice": "INV-1049", "amount": "3,200", "account": CHANGED}
    second = create(api, **second_args) if already_waiting else None
    assert control(api, simulated=True)["mode"] == "supervised"
    ok(action(api, first, "mock-reply", **reply_body(api, first, "confirm")))
    if second is None:
        second = create(api, **second_args)
    for _ in range(2):
        review = ok(api.get("/requests/" + second["id"]))
        assert review["result"]["verdict"] == "ASK"
        assert "supervised_mode" in {r["code"] for r in review["result"]["reasons"]}
        assert review["challenge"] is None
        assert review["verification_reuse_count"] == 1
        assert "manual_compare" in review["available_actions"]
        assert action(api, review, "approve").status_code == 409
        assert action(api, review, "release").status_code == 409
    with transaction() as store:
        events = store.conn.execute(
            """SELECT count(*) AS uses FROM pgd_events WHERE review_id=%s
               AND details ? 'reused_verification_id'""",
            (second["id"],),
        ).fetchone()
    assert events["uses"] == 1
    checked = ok(
        action(
            api,
            second,
            "manual-compare",
            **(
                COMPARISON
                | {
                    "account": CHANGED,
                    "amount_sen": 320000,
                }
            ),
        )
    )
    assert action(api, checked, "release").status_code == 409
    approved = ok(action(api, checked, "approve"))
    released = ok(action(api, approved, "release"))
    assert released["verification_reuse_count"] == 1
    assert released["state"] == "released"
