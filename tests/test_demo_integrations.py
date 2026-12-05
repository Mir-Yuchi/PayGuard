import pytest
from fastapi.testclient import TestClient

from payguard.main import create_app

PATHS = ("/intake/whatsapp", "/intake/email", "/suppliers/import")


@pytest.mark.parametrize("demo", ["", "0", "1"])
def test_demo_integrations_are_listed_only_when_enabled(monkeypatch, demo):
    monkeypatch.setenv("PAYGUARD_DEMO", demo)
    with TestClient(create_app(), base_url="http://localhost") as client:
        paths = client.get("/openapi.json").json()["paths"]
        for path in PATHS:
            if demo == "1":
                assert "post" in paths[path]
            else:
                assert path not in paths
                assert client.post(path).status_code == 404


def test_demo_integrations_require_a_local_peer(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    with TestClient(
        create_app(), base_url="http://localhost", client=("192.0.2.12", 50123)
    ) as client:
        for path in PATHS:
            assert client.post(path, json={}).status_code == 403
