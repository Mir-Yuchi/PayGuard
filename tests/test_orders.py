import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import app
from payguard.orders import ApprovedOrder, approved_order_matches

REGISTER = Path(__file__).resolve().parents[1] / "data" / "company.json"
PAID = {
    "supplier_id": "SUP-01",
    "invoice_no": "INV-1000",
    "amount": "4800.10",
    "bank": "Maybank",
    "account": "001234007841",
}
SOURCE = "Please pay Meranti Office Supply RM4800.10 for INV-1000 to MAYBANK account 0012 3400 7841."
ORDER_REF = "PO-2026-0113"
ORDER = {
    "id": ORDER_REF,
    "supplier_id": "SUP-01",
    "amount": "48000.19",
    "status": "open",
}


pytestmark = pytest.mark.usefixtures("snapshot_screening")


@pytest.mark.parametrize(
    ("old", "new", "overrides", "verdict", "code"),
    [
        ("INV-1000", "INV-1000", {}, "ASK", "paid_invoice"),
        (
            "INV-1000",
            "INV-1-23",
            {"invoice_no": "INV-12-3", "amount": "1000"},
            "ASK",
            "possible_paid_invoice",
        ),
        ("MAYBANK", "Maybank Berhad", {}, "ASK", "paid_invoice"),
        ("MAYBANK", "MAYBANK", {"bank": "Maybank Berhad"}, "ASK", "paid_invoice"),
        ("4800.10", "4800.11", {}, "BLOCK", "altered_paid_invoice"),
        ("MAYBANK", "Other Bank", {}, "BLOCK", "altered_paid_invoice"),
        ("0012", "9012", {}, "BLOCK", "altered_paid_invoice"),
        ("4800.10", "4801", {"invoice_no": "INV1000"}, "BLOCK", "altered_paid_invoice"),
        ("0012", "9012", {"invoice_no": "INV1000"}, "BLOCK", "altered_paid_invoice"),
        ("INV-1000", "INV-01000", {}, "ASK", "possible_paid_invoice"),
        ("INV-1000", "INV-1OOO", {}, "ASK", "possible_paid_invoice"),
        (
            "4800.10",
            "4801",
            {"invoice_no": "INV-01000"},
            "ASK",
            "possible_paid_invoice",
        ),
        ("INV-1000", "INV-1001", {}, "ACT", "checks_passed"),
        ("0012", "9012", {"bank": None, "account": None}, "ASK", "paid_invoice"),
        ("0012", "9012", {"account": "****7841"}, "ASK", "paid_invoice"),
        ("4800.10", "4800.11", {"account": None}, "BLOCK", "altered_paid_invoice"),
    ],
)
def test_paid_invoice_screening(
    monkeypatch, tmp_path, old, new, overrides, verdict, code
):
    register = json.loads(REGISTER.read_text())
    register["payments"] = [PAID | overrides]
    path = tmp_path / "company.json"
    path.write_text(json.dumps(register))
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))
    response = TestClient(app, base_url="http://127.0.0.1").post(
        "/screen", json={"channel": "email", "text": SOURCE.replace(old, new)}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == verdict
    assert code in [hit["code"] for hit in result["reasons"]]


@pytest.mark.parametrize(
    ("account", "order_changes", "verdict", "code"),
    [
        ("0012 3400 7841", {}, "ACT", "checks_passed"),
        ("0012 3400 7841", {"supplier_id": "SUP-02"}, "ASK", "unusual_amount"),
        ("0012 3400 7841", {"status": "paid"}, "ASK", "unusual_amount"),
        ("0012 3400 7841", {"amount": "48000.18"}, "ASK", "unusual_amount"),
        ("0012 3400 7847", {}, "ASK", "destination_changed"),
    ],
)
def test_order_only_resolves_amount_hold(
    monkeypatch, tmp_path, account, order_changes, verdict, code
):
    register = json.loads(REGISTER.read_text())
    register["suppliers"].append(
        {
            "id": "SUP-02",
            "name": "Pandan Print Studio",
            "bank": "Demo Bank",
            "account": "0000 1234 4567",
            "amount_min": 100,
            "amount_max": 5000,
        }
    )
    register["approved_orders"] = [ORDER | order_changes]
    path = tmp_path / "company.json"
    path.write_text(json.dumps(register))
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))
    fields = extraction.Fields(
        invoice="INV-1180",
        supplier="Meranti Office Supply",
        bank="Maybank",
        account=account,
        amount="RM48,000.19",
        order_ref=ORDER_REF,
    )
    parsed = extraction.Extraction(fields=fields, instruction_count=1, concerns=[])
    monkeypatch.setattr(extraction, "model_extract", lambda *_: parsed)
    source = f"Invoice INV-1180 from Meranti Office Supply, PO {ORDER_REF}. Please transfer RM48,000.19 to Maybank account {account}."
    response = TestClient(app, base_url="http://127.0.0.1").post(
        "/screen", json={"channel": "email", "text": source}
    )
    assert response.status_code == 200
    result = response.json()
    assert (result["method"], result["verdict"]) == ("model", verdict)
    assert result["fields"]["order_ref"] == ORDER_REF
    assert code in [hit["code"] for hit in result["reasons"]]


@pytest.mark.parametrize(
    ("source_id", "quote", "supplier", "amount_sen", "records", "expected"),
    [
        (ORDER_REF, ORDER_REF, "SUP-01", 4800019, [ORDER], True),
        (ORDER_REF, None, "SUP-01", 4800019, [ORDER], False),
        ("PO-2026-01130", ORDER_REF, "SUP-01", 4800019, [ORDER], False),
        ("PO-2026-0113/1", ORDER_REF, "SUP-01", 4800019, [ORDER], False),
        ("PO-2026-0113.1", ORDER_REF, "SUP-01", 4800019, [ORDER], False),
        ("PO-2026-0113–R2", ORDER_REF, "SUP-01", 4800019, [ORDER], False),
        ("ALT-PO-2026-0113", ORDER_REF, "SUP-01", 4800019, [ORDER], False),
        ("po-2026-0113", "po-2026-0113", "SUP-01", 4800019, [ORDER], False),
        (ORDER_REF, ORDER_REF, "SUP-02", 4800019, [ORDER], False),
        (ORDER_REF, ORDER_REF, "SUP-01", 4800020, [ORDER], False),
        (ORDER_REF, ORDER_REF, "SUP-01", 4800019, [ORDER | {"status": "paid"}], False),
        (ORDER_REF, ORDER_REF, "SUP-01", 4800019, [ORDER, ORDER], False),
    ],
)
def test_only_a_whole_open_order_for_this_supplier_and_amount_clears_the_hold(
    source_id, quote, supplier, amount_sen, records, expected
):
    source = f"Please pay RM48,000.19 under {source_id}."
    orders = [ApprovedOrder.model_validate(row) for row in records]
    assert (
        approved_order_matches(source, quote, supplier, amount_sen, orders) is expected
    )


@pytest.mark.parametrize(
    ("order_changes", "quoted", "hold"),
    [
        ({"amount": "4800.10"}, ORDER_REF, False),
        ({}, ORDER_REF, True),
        ({"amount": "4800.10", "supplier_id": "SUP-02"}, ORDER_REF, True),
        ({"amount": "4800.10", "status": "paid"}, ORDER_REF, True),
        ({"id": "PO-7777"}, ORDER_REF, True),
        ({"id": "PO-7777"}, None, True),
    ],
)
def test_cited_order_is_checked_even_for_routine_amounts(order_changes, quoted, hold):
    from payguard.screening import read_register, screen

    register = read_register()
    register.approved_orders = [ApprovedOrder.model_validate(ORDER | order_changes)]
    fields = extraction.extract(SOURCE.replace("INV-1000", "INV-1001"), "email")[
        1
    ].fields
    fields.order_ref = quoted
    parsed = extraction.Extraction(fields=fields, instruction_count=1, concerns=[])
    msg = SOURCE.replace("INV-1000", "INV-1001") + f" Purchase order: {ORDER_REF}."
    result = screen(msg, "model", parsed, register)
    assert result.verdict == ("ASK" if hold else "ACT")
    assert any(reason.code == "order_mismatch" for reason in result.reasons) == hold
