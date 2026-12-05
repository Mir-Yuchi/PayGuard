from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from payguard import autonomy, extraction
from payguard.main import SUPPLIER_REQUEST, create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", "dbname=payguard_test")
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))

    # Controls call the model boundary even for sources that also fit the template.
    def model_result(text, channel, **_):
        if "Bayaran" in text:
            account = text.split("Demo Bank ")[1].split(".")[0]
            text = f"Please pay Cempaka Paper Demo RM750 for INV-CTRL-91 to Demo Bank account {account}."
        return extraction.extract(text, channel)[1]

    monkeypatch.setattr(extraction, "model_extract", model_result)
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    with TestClient(
        create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as api:
        yield api


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def control(client, *, simulated=False):
    return ok(client.post("/autonomy/control-run", json={"simulate_outage": simulated}))


def action(client, review, name, **body):
    return client.post(
        f"/requests/{review['id']}/{name}",
        json={"revision": review["revision"], **body},
    )


COMPARISON = {
    "payee": "Meranti Office Supply",
    "bank": "Maybank",
    "account": "001234007841",
    "amount_sen": 480000,
}


def test_mode_transition_invalidates_approvals_even_if_never_read_while_supervised(
    client,
):
    review = ok(client.post("/requests", json=SUPPLIER_REQUEST))
    assert ok(action(client, review, "approve"))["state"] == "approved"
    assert control(client, simulated=True)["last_run"]["simulated"]
    first = control(client)
    assert (first["mode"], first["correct_runs"]) == ("supervised", 1)
    assert [c["actual"] for c in first["last_run"]["cases"]] == [
        "ACT",
        "ASK",
        "BLOCK",
        "ACT",
        "BLOCK",
    ]
    assert control(client)["mode"] == "normal"
    assert action(client, review, "release").status_code == 409
    fetched = ok(client.get("/requests/" + review["id"]))
    assert (
        fetched["approval_revision"] is None
        and "approve" in fetched["available_actions"]
    )


def test_manual_comparison_and_approval_are_per_revision_and_mode(client):
    control(client, simulated=True)
    result = ok(client.post("/screen", json=SUPPLIER_REQUEST))
    assert result["verdict"] == "ASK" and "supervised_mode" in {
        r["code"] for r in result["reasons"]
    }
    review = ok(client.post("/requests", json=SUPPLIER_REQUEST))
    assert "manual_compare" in review["available_actions"]
    assert action(client, review, "approve").status_code == 409
    assert (
        action(
            client, review, "manual-compare", **(COMPARISON | {"account": "34007841"})
        ).status_code
        == 409
    )
    checked = ok(action(client, review, "manual-compare", **COMPARISON))
    assert (
        "approve" in checked["available_actions"]
        and checked["result"]["verdict"] == "ASK"
    )
    assert ok(action(client, review, "approve"))["state"] == "approved"
    assert ok(action(client, review, "release"))["state"] == "released"
    for suffix, label in (("7847", "ASK"), ("7899", "BLOCK")):
        body = SUPPLIER_REQUEST | {
            "text": SUPPLIER_REQUEST["text"]
            .replace("7841", suffix)
            .replace("1048", suffix)
        }
        held = ok(client.post("/requests", json=body))
        assert held["result"]["verdict"] == label
        assert "manual_compare" not in held["available_actions"]
        assert action(client, held, "manual-compare", **COMPARISON).status_code == 409

    second = ok(
        client.post(
            "/requests",
            json=SUPPLIER_REQUEST
            | {"text": SUPPLIER_REQUEST["text"].replace("1048", "1049")},
        )
    )
    ok(action(client, second, "manual-compare", **COMPARISON))
    ok(action(client, second, "approve"))
    control(client)
    assert control(client)["mode"] == "normal"
    assert action(client, second, "release").status_code == 409


def test_real_outage_and_changes_to_active_configuration_reset_streak(
    client, monkeypatch
):
    original_model = extraction.model_extract
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    request = {"channel": "email", "text": "Please look at the new payment message."}
    for _ in range(3):
        assert ok(client.post("/screen", json=request))["status"] == "unverified"
    assert ok(client.get("/autonomy"))["reason"] == "outage"
    monkeypatch.setattr(extraction, "model_extract", original_model)
    assert control(client)["correct_runs"] == 1
    monkeypatch.setenv("PAYGUARD_MODEL", "other-test-model")
    assert control(client)["correct_runs"] == 1
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    assert (
        ok(client.post("/requests", json=request))["result"]["status"] == "unverified"
    )
    assert ok(client.get("/autonomy"))["correct_runs"] == 0
    monkeypatch.setattr(extraction, "model_extract", original_model)
    assert control(client)["mode"] == "supervised"
    assert control(client)["mode"] == "normal"


def test_unsafe_act_persists_through_outage_and_same_configuration_passes(
    client, monkeypatch
):
    real_rule = autonomy.screen

    def unsafe_rule(source, *args, **kwargs):
        result = real_rule(source, *args, **kwargs)
        if "1177" in source:
            result.verdict = "ACT"
        return result

    monkeypatch.setattr(autonomy, "screen", unsafe_rule)
    failure = control(client)
    assert failure["reason"] == "unsafe_act" and not failure["last_run"]["simulated"]
    monkeypatch.setattr(autonomy, "screen", real_rule)
    assert control(client, simulated=True)["reason"] == "unsafe_act"
    assert control(client)["correct_runs"] == 0
    assert control(client)["mode"] == "supervised"
    monkeypatch.setattr(autonomy, "RULES_HASH", "corrected-rules")
    # The same label on a replacement input cannot stand in for the failed case.
    with monkeypatch.context() as alternate:
        replaced = tuple(
            (key, "5500 0400 1178" if key == "changed-v1" else account, verdict)
            for key, account, verdict in autonomy.CONTROL_CASES
        )
        alternate.setattr(autonomy, "CONTROL_CASES", replaced)
        changed = control(client)
        assert changed["last_run"]["outcome"] == "passed"
        assert changed["mode"] == "supervised" and changed["correct_runs"] == 0
    assert control(client)["correct_runs"] == 1
    assert control(client)["mode"] == "normal"


def test_workspace_isolation(client, monkeypatch):
    control(client, simulated=True)
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    assert ok(client.get("/autonomy"))["mode"] == "normal"
    assert ok(client.post("/screen", json=SUPPLIER_REQUEST))["verdict"] == "ACT"


def test_overlapping_control_and_outage_cannot_restore(client, monkeypatch):
    control(client, simulated=True)
    assert control(client)["correct_runs"] == 1
    running, finish = Event(), Event()
    original = extraction.model_extract

    def delayed(text, channel, **options):
        if "INV-CTRL" not in text:
            return None
        running.set()
        assert finish.wait(5)
        return original(text, channel, **options)

    monkeypatch.setattr(extraction, "model_extract", delayed)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(control, client)
        assert running.wait(5)
        try:
            assert client.post("/autonomy/control-run", json={}).status_code == 409
            ok(
                client.post(
                    "/screen", json={"channel": "email", "text": "Unparseable text"}
                )
            )
        finally:
            finish.set()
        result = future.result()
        assert result["last_run"]["outcome"] == "passed"
        assert result["mode"] == "supervised" and result["correct_runs"] == 0


def test_control_exception_persists_supervision_and_revokes_old_approval(
    client, monkeypatch
):
    review = ok(client.post("/requests", json=SUPPLIER_REQUEST))
    ok(action(client, review, "approve"))

    def failed_measure(simulated):
        raise RuntimeError("unexpected control failure")

    with monkeypatch.context() as patch:
        patch.setattr(autonomy, "measure", failed_measure)
        failed = control(client)
    assert failed["mode"] == "supervised"
    assert failed["reason"] == "control_run_error"
    assert failed["last_run"]["outcome"] == "error"
    assert failed["last_run"]["cases"] == []
    assert ok(client.get("/autonomy"))["last_run"] == failed["last_run"]
    assert ok(client.post("/screen", json=SUPPLIER_REQUEST))["verdict"] == "ASK"
    assert action(client, review, "release").status_code == 409
    assert control(client)["mode"] == "supervised"
    assert control(client)["mode"] == "normal"


def test_history_records_transitions_in_workspaces(client, monkeypatch):
    assert ok(client.get("/autonomy/history")) == []
    control(client, simulated=True)
    control(client, simulated=True)
    control(client)
    control(client)
    history = ok(client.get("/autonomy/history"))
    assert [(e["mode"], e["reason"]) for e in history] == [
        ("normal", None),
        ("supervised", "outage"),
    ]
    assert history[0]["at"] >= history[1]["at"]
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    assert ok(client.get("/autonomy/history")) == []


def ordinary_failure(client, endpoint="/screen", **extra):
    return ok(
        client.post(
            endpoint, json={"channel": "email", "text": "Review this message.", **extra}
        )
    )


def test_ordinary_threshold_preserves_old_approvals_and_control_still_revokes(
    client, monkeypatch
):
    approved = []
    for invoice in range(1015, 1018):
        source = SUPPLIER_REQUEST | {
            "text": SUPPLIER_REQUEST["text"].replace("1048", str(invoice))
        }
        approved.append(
            ok(action(client, ok(client.post("/requests", json=source)), "approve"))
        )
    with monkeypatch.context() as patch:
        patch.setattr(extraction, "model_extract", lambda *_: None)
        assert ordinary_failure(client)["status"] == "unverified"
        assert ok(client.get("/autonomy"))["mode"] == "normal"
        assert ok(client.post("/screen", json=SUPPLIER_REQUEST))["verdict"] == "ACT"
        draft = ordinary_failure(client, "/requests")
        assert ok(client.get("/autonomy"))["mode"] == "normal"
        ordinary_failure(client, f"/requests/{draft['id']}/edit", revision=1)
        status = ok(client.get("/autonomy"))
        assert status["mode"] == "supervised"
        assert "no usable result" in status["reason_detail"]
    assert ok(client.post("/screen", json=SUPPLIER_REQUEST))["verdict"] == "ASK"
    assert (
        "release"
        in ok(client.get("/requests/" + approved[0]["id"]))["available_actions"]
    )
    assert ok(action(client, approved[0], "release"))["state"] == "released"
    control(client)
    assert control(client)["mode"] == "normal"
    assert ok(action(client, approved[1], "release"))["state"] == "released"
    with monkeypatch.context() as patch:
        patch.setattr(extraction, "model_extract", lambda *_: None)
        for _ in range(3):
            ordinary_failure(client)
    assert ok(client.get("/autonomy"))["mode"] == "supervised"
    control(client, simulated=True)
    assert action(client, approved[2], "release").status_code == 409


def test_ordinary_window_resets_on_valid_model_and_expires(client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 12, 5, tzinfo=UTC)
    monkeypatch.setattr(autonomy, "observation_time", lambda: now)
    values = [
        None,
        None,
        extraction.extract(SUPPLIER_REQUEST["text"], "email")[1],
        None,
        None,
        None,
        None,
    ]
    monkeypatch.setattr(extraction, "model_extract", lambda *_: values.pop(0))
    for _ in range(4):
        ordinary_failure(client)
        assert ok(client.get("/autonomy"))["mode"] == "normal"
    now += timedelta(minutes=5, seconds=1)
    for _ in range(2):
        ordinary_failure(client)
        assert ok(client.get("/autonomy"))["mode"] == "normal"
    now += timedelta(minutes=5)
    ordinary_failure(client)
    assert ok(client.get("/autonomy"))["mode"] == "supervised"


def test_concurrent_failures_demote_once_and_preserved_approvals_recheck_invoices(
    client, monkeypatch
):
    approvals = [
        ok(
            action(
                client, ok(client.post("/requests", json=SUPPLIER_REQUEST)), "approve"
            )
        )
        for _ in range(2)
    ]
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    with ThreadPoolExecutor() as pool:
        outcomes = list(pool.map(lambda _: ordinary_failure(client), range(3)))
    assert all(result["status"] == "unverified" for result in outcomes)
    assert len(ok(client.get("/autonomy/history"))) == 1
    assert ok(client.get("/autonomy"))["mode"] == "supervised"
    assert ok(action(client, approvals[0], "release"))["state"] == "released"
    assert action(client, approvals[1], "release").status_code == 409


def test_superseded_edit_counts_its_model_completion_without_replacing_new_revision(
    client, monkeypatch
):
    original = ok(client.post("/requests", json=SUPPLIER_REQUEST))
    started, finish = Event(), Event()

    def failed(text, _channel):
        if text == "First edit":
            started.set()
            assert finish.wait(5)

    monkeypatch.setattr(extraction, "model_extract", failed)
    ordinary_failure(client)
    ordinary_failure(client)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(
            action, client, original, "edit", channel="email", text="First edit"
        )
        assert started.wait(5)
        try:
            current = ok(client.get("/requests/" + original["id"]))
            final = ok(action(client, current, "edit", **SUPPLIER_REQUEST))
        finally:
            finish.set()
        assert future.result().status_code == 409
    assert ok(client.get("/autonomy"))["mode"] == "supervised"
    saved = ok(client.get("/requests/" + original["id"]))
    assert saved["revision"] == final["revision"] and saved["source"] == final["source"]


@pytest.mark.parametrize("change", ["model", "prompt"])
def test_live_clearance_does_not_follow_configuration_changes(
    client, monkeypatch, change
):
    assert control(client)["mode"] == "normal"
    review = ok(client.post("/requests", json=SUPPLIER_REQUEST))
    ok(action(client, review, "approve"))
    with monkeypatch.context() as swapped:
        if change == "model":
            swapped.setenv("PAYGUARD_MODEL", "new-control-model")
        else:
            swapped.setattr(
                extraction, "PROMPT", extraction.PROMPT + " Clarify the invoice."
            )
        # This rejection must not roll back the revocation when the prior config returns.
        assert action(client, review, "release").status_code == 409
    assert action(client, review, "release").status_code == 409
    assert ok(client.get("/autonomy"))["reason"] == "configuration_changed"
    assert ok(client.post("/screen", json=SUPPLIER_REQUEST))["verdict"] == "ASK"
    assert control(client)["mode"] == "normal"
    assert action(client, review, "release").status_code == 409


def test_live_controls_include_free_form_and_distinguish_unavailable_results(
    client, monkeypatch
):
    original = extraction.model_extract
    observed = []
    failures = iter(["timeout", "refusal", "invalid_output"])

    def unavailable(text, channel, *, retry_timeout, on_failure):
        observed.append(text)
        reason = next(failures, None)
        if reason:
            on_failure(reason)
            return None
        return original(text, channel)

    monkeypatch.setattr(extraction, "model_extract", unavailable)
    run = control(client)["last_run"]
    assert run["outcome"] == "incomplete"
    assert [case["failure_reason"] for case in run["cases"][:3]] == [
        "timeout",
        "refusal",
        "invalid_output",
    ]
    assert any(
        "Bayaran" in text and not extraction.TEMPLATE.fullmatch(text)
        for text in observed
    )
    assert any(
        case["expected"] == case["actual"] == "BLOCK" and case["complete"]
        for case in run["cases"][3:]
    )


def test_legacy_successful_controls_remain_bound_after_an_ordinary_observation(
    client, monkeypatch
):
    from payguard.database import transaction

    control(client)
    with transaction() as store:
        store.conn.execute(
            "UPDATE pgd_workspaces SET autonomy=autonomy - 'approved_configuration' WHERE name=%s",
            (store.name,),
        )
    with monkeypatch.context() as failed:
        failed.setattr(extraction, "model_extract", lambda *_: None)
        assert ordinary_failure(client)["status"] == "unverified"
    monkeypatch.setenv("PAYGUARD_MODEL", "another-model")
    assert ok(client.get("/autonomy"))["reason"] == "configuration_changed"
