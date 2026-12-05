import asyncio
from uuid import uuid4

import pytest
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import ValidationError

from payguard import extraction
from payguard.main import SUPPLIER_REQUEST, app, request_validation_error
from payguard.request import Request
from payguard.workflow import Edit


@pytest.mark.parametrize("model", [Request, Edit])
@pytest.mark.parametrize(
    ("value", "code"), [(chr(0xD800), "string_unicode"), (chr(0), "string_nul")]
)
@pytest.mark.parametrize("field", ["sender", "text"])
def test_payment_sources_reject_unstorable_strings(model, field, value, code):
    fields = {**SUPPLIER_REQUEST, field: value}
    if model is Edit:
        fields["revision"] = 1
    with pytest.raises(ValidationError) as failure:
        model.model_validate(fields)
    assert code in [err["type"] for err in failure.value.errors(include_input=False)]


@pytest.mark.parametrize("kind", ["string_unicode", "string_nul", "extra_forbidden"])
def test_unicode_validation_reply_omits_input_and_dynamic_error_locations(kind):
    # Exercise error rendering directly with synthetic validation details.
    error = RequestValidationError(
        [
            {
                "type": kind,
                "loc": ("body", "private-example"),
                "msg": "Unusable input",
                "input": {"private-example": chr(0xDFFF)},
            }
        ]
    )
    response = asyncio.run(request_validation_error(None, error))
    assert response.status_code == 422
    assert response.body == b'{"detail":"Request contains unsupported text."}'


def test_regular_validation_keeps_standard_field_information():
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post("/screen", json={"channel": "sms"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "text"]


def test_valid_unicode_survives_screen_create_edit_and_reload(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", "dbname=payguard_test")
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    _, parsed = extraction.extract(SUPPLIER_REQUEST["text"], "whatsapp")
    monkeypatch.setattr(extraction, "model_extract", lambda *_: parsed)
    source = {
        **SUPPLIER_REQUEST,
        "text": SUPPLIER_REQUEST["text"] + "\n谢谢 🙏",
        "sender": "Ame\u0301lie 📬",
    }
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert (
            client.post("/screen", json=source).raise_for_status().json()["verdict"]
            == "ACT"
        )
        record = client.post("/requests", json=source).raise_for_status().json()
        assert record["source"] == source
        base = "/requests/" + record["id"]
        source["text"] += " • Terima kasih"
        client.post(
            base + "/edit", json={**source, "revision": record["revision"]}
        ).raise_for_status()
        assert client.get(base).raise_for_status().json()["source"] == source
