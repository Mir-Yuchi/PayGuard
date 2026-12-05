import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import app

pytestmark = pytest.mark.usefixtures("snapshot_screening")


client = TestClient(app, base_url="http://127.0.0.1")
CLEAN = "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."
REGISTRY = Path(__file__).resolve().parents[1] / "data" / "company.json"


def post(text):
    response = client.post("/screen", json={"channel": "whatsapp", "text": text})
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("phrase", ["Jangan call, rahsia", "Jangan telefon pembekal"])
def test_payment_with_explicit_malay_no_call_blocks_even_if_model_unavailable(
    monkeypatch, phrase
):
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    assert post(CLEAN + " " + phrase)["verdict"] == "BLOCK"


@pytest.mark.parametrize("concern", ["secrecy", "no_call", "system_directed"])
def test_semantic_model_hard_flags_on_payment(monkeypatch, concern):
    x = extraction.Extraction(
        fields=extraction.Fields(
            supplier="Meranti Office Supply",
            amount="RM4,800",
            invoice="INV-1048",
            bank="Maybank",
            account="0012 3400 7841",
        ),
        instruction_count=1,
        concerns=[concern],
    )
    monkeypatch.setattr(extraction, "model_extract", lambda *_: x)
    assert post(CLEAN + " See the additional request.")["verdict"] == "BLOCK"


def test_trusted_directory_aliases_preserve_denial_scope():
    denied = CLEAN.replace("7841", "7899")
    assert post(denied.replace("Maybank", "Maybank Berhad"))["verdict"] == "BLOCK"
    assert (
        post(denied.replace("Meranti Office Supply", "Meranti Office Supply Sdn Bhd"))[
            "verdict"
        ]
        == "BLOCK"
    )
    assert post(denied.replace("Maybank", "Unlisted Bank"))["verdict"] == "ASK"
    assert (
        post(denied.replace("Meranti Office Supply", "Different Supplier"))["verdict"]
        == "ASK"
    )


def test_bad_registry_logged_without_data(monkeypatch, tmp_path, caplog):
    path = tmp_path / "company.json"
    path.write_text('{"suppliers":"private_label"}')
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))
    assert post(CLEAN)["status"] == "unverified"
    assert "ValidationError" in caplog.text and "private_label" not in caplog.text


def test_ambiguous_directory_alias_requires_review(monkeypatch, tmp_path):
    data = json.loads(REGISTRY.read_text())
    supplier = data["suppliers"][0]
    data["suppliers"].append(
        dict(supplier, id="SUP-07", name="Other", aliases=[supplier["name"]])
    )
    path = tmp_path / "company.json"
    path.write_text(json.dumps(data))
    monkeypatch.setenv("PAYGUARD_REGISTER", str(path))
    assert post(CLEAN)["status"] == "unverified"
