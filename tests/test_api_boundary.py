from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from payguard.main import create_app


@pytest.mark.parametrize("setting", [None, "0", "true"])
def test_demo_actions_require_explicit_opt_in(monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("PAYGUARD_DEMO", raising=False)
    else:
        monkeypatch.setenv("PAYGUARD_DEMO", setting)
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        paths = client.get("/openapi.json").json()["paths"]
        assert "/demo/inbox/{challenge_id}" not in paths
        assert "/requests/{request_id}/mock-reply" not in paths
        assert client.get(f"/demo/inbox/{uuid4()}").status_code == 404
        assert (
            client.post(f"/requests/{uuid4()}/mock-reply", json={}).status_code == 404
        )
        assert (
            client.post(
                "/autonomy/control-run", json={"simulate_outage": True}
            ).status_code
            == 403
        )


def test_demo_mode_allows_only_loopback_hostnames(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    with TestClient(create_app(), base_url="http://localhost:8765") as client:
        paths = client.get("/openapi.json").json()["paths"]
        assert "/demo/inbox/{challenge_id}" in paths
        assert "/requests/{request_id}/mock-reply" in paths
        assert (
            client.get("/openapi.json", headers={"Host": "127.0.0.1"}).status_code
            == 200
        )
        assert (
            client.get("/openapi.json", headers={"Host": "other.example"}).status_code
            == 400
        )
