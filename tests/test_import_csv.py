from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from payguard.database import transaction
from payguard.import_csv import router
from payguard.workflow import router as workflow_router

HEADER = "name,bank,account,phone,email\r\n"
NEW = '"Tanjung, Tools",Maybank,0000 1234 5678,+60123334455,ap@tools.example\r\n'
MERANTI = "Meranti Office Supply Sdn Bhd,MBB,001234007841,+60100000202,accounts@meranti.example\r\n"
CHANGE = "Meranti Office Supply,Maybank,0012 3400 7847,+60111111111,changed@meranti.example\r\n"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", "dbname=payguard_test")
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    app = FastAPI()
    app.include_router(router)
    app.include_router(workflow_router)
    with TestClient(
        app, base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as client:
        yield client


def post(client, rows, url="/suppliers/import"):
    return client.post(
        url,
        content=(HEADER + rows).encode(),
        headers={"Content-Type": "text/csv; charset=utf-8"},
    )


def test_preview_apply_repeat_and_protected_directory_changes(client):
    with transaction() as store:
        original = store.register.resolve_supplier("Meranti Office Supply").model_dump()
    preview = post(client, NEW + CHANGE, "/suppliers/import?dry_run=true")
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert [row["status"] for row in result["rows"]] == ["new", "changed"]
    assert result["rows"][0]["changes"]["account"] == {
        "current": None,
        "incoming": "0000 1234 5678",
    }
    assert result["rows"][1]["changes"]["account"] == {
        "current": original["account"],
        "incoming": "0012 3400 7847",
    }
    assert result["added_count"] == 0
    with transaction() as store:
        assert store.register.resolve_supplier("Tanjung, Tools") is None
    applied = post(client, NEW + CHANGE).json()
    assert applied["added_count"] == 1
    with transaction() as store:
        assert (
            store.register.resolve_supplier("Meranti Office Supply").model_dump()
            == original
        )
        added = store.register.resolve_supplier("Tanjung, Tools")
        assert added.account == "0000 1234 5678"
        assert added.amount_max == 0
    repeated = post(client, NEW + MERANTI).json()
    assert repeated["added_count"] == 0
    assert [row["status"] for row in repeated["rows"]] == ["unchanged", "unchanged"]


def test_conflicting_new_rows_denials_and_duplicates_are_not_added(client):
    rows = (
        "Vendor A,Maybank,000011112222,,\n"
        "Vendor B,MBB,0000 1111 2222,,\n"
        "Unknown,MBB,0012 3400 7899,,\n"
        "Another vendor,Maybank,000099998888,,accounts@meranti.example\n"
        "Meranti Office Supplies,Other Bank,000012342233,,\n"
    )
    result = post(client, rows).json()
    assert result["added_count"] == 0
    assert all(row["status"] == "conflict" for row in result["rows"])
    assert post(client, NEW + NEW).json()["added_count"] == 0


def test_invalid_csv_is_atomic_and_bounded(client):
    for bad_row in (
        "Bad row,Maybank,no-account,,\n",
        '"unclosed',
        "nul\x00name,Maybank,11223344,,\n",
    ):
        assert post(client, NEW + bad_row).status_code == 422
    with transaction() as store:
        assert store.register.resolve_supplier("Tanjung, Tools") is None
    assert (
        client.post(
            "/suppliers/import",
            content=b"name,bank\na,b\n",
            headers={"Content-Type": "text/csv"},
        ).status_code
        == 422
    )
    assert post(client, "x" * 300_000).status_code == 413


def test_csv_cannot_clear_a_pending_verification_or_grant_a_payment_limit(client):
    payment = {
        "channel": "whatsapp",
        "sender": "+60125554433",
        "text": "Please pay Sail Trading RM4800 for INV-8100 to Maybank account 0012 7800 9876.",
    }
    pending = client.post("/requests", json=payment).raise_for_status().json()
    assert pending["result"]["verdict"] == "ASK"
    assert pending["challenge"]["role"] == "owner"
    held_supplier = (
        "Sail Trading,Maybank,0012 7800 9876,+60123334111,sail@example.org\n"
    )
    other_supplier = (
        "Kedah Papers,Maybank,000045678901,+60123334222,kedah@example.org\n"
    )
    result = post(client, held_supplier + other_supplier).raise_for_status().json()
    assert [row["status"] for row in result["rows"]] == ["conflict", "new"]
    current = client.get("/requests/" + pending["id"]).raise_for_status().json()
    assert current["challenge"]["id"] == pending["challenge"]["id"]
    other = payment | {
        "text": "Please pay Kedah Papers RM4800 for INV-8101 to Maybank account 000045678901."
    }
    checked = client.post("/requests", json=other).raise_for_status().json()
    assert checked["result"]["verdict"] == "ASK"
    assert "unusual_amount" in {
        reason["code"] for reason in checked["result"]["reasons"]
    }
