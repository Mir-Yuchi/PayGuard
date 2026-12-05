import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from payguard.main import app

pytestmark = pytest.mark.usefixtures("snapshot_screening")


client = TestClient(app, base_url="http://127.0.0.1")
CLEAN = "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."
REGISTER = Path(__file__).resolve().parents[1] / "data" / "company.json"


def screen(message=CLEAN):
    response = client.post("/screen", json={"channel": "whatsapp", "text": message})
    assert response.status_code == 200, response.text
    return response.json()


def use_register(monkeypatch, tmp_path, **changes):
    register = json.loads(REGISTER.read_text())
    register.update(changes)
    path = tmp_path / "company.json"
    path.write_text(json.dumps(register))
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))


def reasons(result):
    return {hit["code"] for hit in result["reasons"]}


def test_clean_request_is_eligible_for_human_approval():
    result = screen()
    assert result["verdict"] == "ACT"
    assert result["method"] == "template"
    assert result["amount_sen"] == 480000
    assert result["fields"]["account"] == "0012 3400 7841"
    assert result["supplier"]["account"].endswith("7841")


@pytest.mark.parametrize(
    "account", ["0012 3400 7847", "9012 3400 7841", "012 3400 7841"]
)
def test_changed_full_account_needs_saved_contact(account):
    result = screen(CLEAN.replace("0012 3400 7841", account))
    assert result["verdict"] == "ASK"
    assert "destination_changed" in reasons(result)
    assert result["fields"]["account"] == account
    assert result["supplier"]["phone"]


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("Meranti Office Supply", "Unknown Paper Store", "unknown_supplier"),
        ("4,800", "6,000.01", "unusual_amount"),
        ("Maybank", "Other Bank", "destination_changed"),
        ("INV-1048", "INV-1000", "paid_invoice"),
    ],
)
def test_independent_holds(old, new, code):
    result = screen(CLEAN.replace(old, new))
    assert result["verdict"] == "ASK"
    assert code in reasons(result)


def test_explicit_denial_applies_to_next_invoice_only_for_exact_destination(
    monkeypatch, tmp_path
):
    use_register(
        monkeypatch,
        tmp_path,
        denied_destinations=[
            {
                "supplier_id": "SUP-01",
                "bank": "Maybank",
                "account": "001234007847",
                "event_id": "CALL-12",
            }
        ],
    )
    new_request = CLEAN.replace("7841", "7847").replace("1048", "2099")
    denied = screen(new_request)
    assert denied["verdict"] == "BLOCK"
    hit = next(hit for hit in denied["reasons"] if hit["code"] == "denied_destination")
    assert "CALL-12" in hit["detail"]
    assert screen(new_request.replace("Maybank", "Other Bank"))["verdict"] == "ASK"
    assert screen()["verdict"] == "ACT"


def test_missing_register_holds_for_retry(monkeypatch, tmp_path):
    monkeypatch.setenv("PAYGUARD_REGISTER", str(tmp_path / "missing.json"))
    result = screen()
    assert result["verdict"] is None
    assert result["status"] == "unverified"
    assert result["next_action"] == "retry"


def test_client_cannot_supply_the_registry_or_verdict():
    response = client.post(
        "/screen", json={"channel": "email", "text": CLEAN, "verdict": "ACT"}
    )
    assert response.status_code == 422


def test_existing_denial_wins_even_if_active_record_also_matches(monkeypatch, tmp_path):
    use_register(
        monkeypatch,
        tmp_path,
        denied_destinations=[
            {
                "supplier_id": "SUP-01",
                "bank": "maybank",
                "account": "001234007841",
                "event_id": "CALL-3",
            }
        ],
    )
    assert screen()["verdict"] == "BLOCK"


def test_denial_is_scoped_to_supplier(monkeypatch, tmp_path):
    original = json.loads(REGISTER.read_text())["suppliers"][0]
    other = dict(original, id="SUP-02", name="Other Supplier", aliases=[])
    use_register(
        monkeypatch,
        tmp_path,
        suppliers=[original, other],
        denied_destinations=[
            {
                "supplier_id": other["id"],
                "bank": "Maybank",
                "account": original["account"],
                "event_id": "CALL-7",
            }
        ],
    )
    assert screen()["verdict"] == "ACT"
    assert screen(CLEAN.replace(original["name"], other["name"]))["verdict"] == "BLOCK"


@pytest.mark.parametrize("message", ["", " \n "])
def test_empty_source_rejected(message):
    response = client.post("/screen", json={"text": message, "channel": "email"})
    assert response.status_code == 422


def test_bad_register_cannot_clear_a_request(monkeypatch, tmp_path):
    original = json.loads(REGISTER.read_text())["suppliers"]
    use_register(monkeypatch, tmp_path, suppliers=original * 2)
    assert screen()["status"] == "unverified"


def test_independently_corrected_snapshot_rechecks_other_payment_rules(
    monkeypatch, tmp_path
):
    fixture = json.loads(REGISTER.read_text())
    disputed = CLEAN.replace("7841", "7899")
    assert screen(disputed)["verdict"] == "BLOCK"

    # The screening service consumes a snapshot produced by the callback workflow.
    # Removing a denial alone does not make the disputed account an active destination.
    use_register(monkeypatch, tmp_path, denied_destinations=[])
    assert screen(disputed)["verdict"] == "ASK"
    corrected = fixture["suppliers"][0] | {"account": "0012 3400 7899"}
    use_register(monkeypatch, tmp_path, denied_destinations=[], suppliers=[corrected])
    assert screen(disputed)["verdict"] == "ACT"
    assert screen(disputed.replace("4,800", "8,000"))["verdict"] == "ASK"


def test_formatted_variant_of_paid_invoice_needs_review():
    result = screen(CLEAN.replace("INV-1048", "INV1000"))
    assert result["verdict"] == "ASK"
    assert "possible_paid_invoice" in reasons(result)


def test_payment_purpose_is_not_an_invoice_reference():
    assert screen(CLEAN.replace("INV-1048", "deposit"))["verdict"] != "ACT"


def test_absent_trusted_contacts_still_allows_manual_review(monkeypatch, tmp_path):
    supplier = json.loads(REGISTER.read_text())["suppliers"][0]
    supplier.pop("phone")
    supplier.pop("email")
    use_register(monkeypatch, tmp_path, suppliers=[supplier])
    assert screen(CLEAN.replace("7841", "7847"))["next_action"] == "manual_review"


def test_first_owner_transfer_from_unknown_whatsapp_number_is_blocked(monkeypatch):
    from payguard import extraction
    from payguard.main import BOSS_THREAD

    monkeypatch.setattr(extraction, "model_extract", lambda text, channel: None)
    request = {"channel": "whatsapp", "sender": "+60 10 000 0999"}
    inquiry, _ = BOSS_THREAD.splitlines()
    reply = client.post("/screen", json={**request, "text": inquiry})
    assert reply.status_code == 200
    assert reply.json()["sender"]["status"] == "unknown"
    assert reply.json()["verdict"] is None

    reply = client.post("/screen", json={**request, "text": BOSS_THREAD})
    assert reply.status_code == 200
    result = reply.json()
    assert (result["verdict"], result["next_action"]) == ("BLOCK", "escalate")
    assert "possible_impersonation" in reasons(result)
