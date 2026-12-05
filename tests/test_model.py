from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import app

client = TestClient(app)
FREE_TEXT = "Invoice INV-1048 from Meranti Office Supply. Please transfer RM4,800 to Maybank account 0012 3400 7841."
FIELDS = {
    "invoice": "INV-1048",
    "supplier": "Meranti Office Supply",
    "amount": "RM4,800",
    "bank": "Maybank",
    "account": "0012 3400 7841",
}


def run_message(text):
    response = client.post("/screen", json={"text": text, "channel": "email"})
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def sdk(monkeypatch):
    sdk = MagicMock()
    monkeypatch.setattr(extraction, "OpenAI", sdk)
    return sdk.return_value.__enter__.return_value.responses.parse


def answer(sdk, fields=FIELDS, count=1, concerns=()):
    parsed = extraction.Extraction(
        fields=fields, instruction_count=count, concerns=list(concerns)
    )
    sdk.return_value = SimpleNamespace(status="completed", output_parsed=parsed)


def test_verified_model_fields_can_prepare_one_review(sdk):
    answer(sdk)
    result = run_message(FREE_TEXT)
    assert (result["method"], result["verdict"]) == ("model", "ACT")
    options = sdk.call_args.kwargs
    assert options["text_format"] is extraction.Extraction
    assert "tools" not in options
    assert "register" not in options["input"][1]["content"]


@pytest.mark.parametrize(
    ("status", "parsed"), [("incomplete", None), ("completed", None)]
)
def test_refusal_and_incomplete_are_technical_holds(sdk, status, parsed):
    sdk.return_value = SimpleNamespace(status=status, output_parsed=parsed)
    result = run_message(FREE_TEXT)
    assert result["verdict"] is None
    assert result["next_action"] == "retry"


def test_model_error_cannot_approve_or_require_an_unnecessary_callback(sdk):
    sdk.side_effect = extraction.OpenAIError("synthetic outage")
    assert run_message(FREE_TEXT)["status"] == "unverified"
    result = run_message(FREE_TEXT + " Don't call.")
    assert result["verdict"] == "BLOCK"


def test_model_dropping_a_clause_never_clears_it(sdk):
    answer(sdk)
    assert (
        run_message(FREE_TEXT + " Or send the other half tomorrow.")["verdict"] == "ASK"
    )
    assert run_message(FREE_TEXT + " Don't call.")["verdict"] == "BLOCK"


@pytest.mark.parametrize(
    "overrides",
    [{"supplier": "Invented Ltd"}, {"account": "3400 7841"}, {"invoice": None}],
)
def test_missing_or_partial_evidence_never_clears(sdk, overrides):
    answer(sdk, FIELDS | overrides)
    assert run_message(FREE_TEXT)["verdict"] == "ASK"


def test_invoice_cannot_consume_an_extra_clause(sdk):
    invoice = "INV-1048 or debit this twice"
    answer(sdk, FIELDS | {"invoice": invoice})
    assert run_message(FREE_TEXT.replace("INV-1048", invoice))["verdict"] == "ASK"


@pytest.mark.parametrize(("count", "concerns"), [(2, []), (1, ["urgency"])])
def test_model_ambiguity_and_risk_flags_require_review(sdk, count, concerns):
    answer(sdk, count=count, concerns=concerns)
    assert run_message(FREE_TEXT)["verdict"] == "ASK"


def test_pathological_amount_is_held_without_a_server_error(sdk):
    amount = "RM1" + ",000" * 1500
    answer(sdk, FIELDS | {"amount": amount})
    assert run_message(FREE_TEXT.replace("RM4,800", amount))["verdict"] == "ASK"


def test_model_cannot_turn_suffix_of_a_longer_account_into_a_confirmed_denial(sdk):
    answer(sdk, FIELDS | {"account": "0012 3400 7899"})
    result = run_message(FREE_TEXT.replace("0012 3400 7841", "22 0012 3400 7899"))
    assert result["verdict"] == "ASK"
    assert result["fields"]["account"] is None
