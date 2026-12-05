import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from payguard import evaluation


def test_latest_matches_frozen_results():
    app = FastAPI()
    app.include_router(evaluation.router)
    response = TestClient(app, base_url="http://localhost").get("/evaluation/latest")
    assert response.status_code == 200
    result = response.json()

    folder = Path(__file__).resolve().parents[1] / "eval/results/open-team-v2"
    report = json.loads((folder / "report.json").read_text())
    manifest = json.loads((folder / "manifest.json").read_text())
    assert result["dataset"] == "open-team-v2"
    assert result["label"] == "development cases"
    assert result["cases"] == report["distinct_cases"] == 40
    assert result["expected"] == {"ACT": 14, "ASK": 11, "BLOCK": 15}
    assert result["model"] == manifest["model"]
    assert result["revision"] == manifest["git_revision"]
    assert result["run_at"] == manifest["started_utc"]
    assert result["repeats"] == manifest["repeats"] == 1
    assert [strategy["id"] for strategy in result["strategies"]] == list(
        report["strategies"]
    )
    for strategy in result["strategies"]:
        source = report["strategies"][strategy["id"]]
        assert source["status"] == "complete"
        assert strategy["matrix"] == source["confusion_matrix"]
        assert strategy["unverified"] == source["exact_matches"]["unverified"]
        for metric in ("unsafe_act", "unnecessary_holds"):
            assert strategy[metric] == {
                key: source[metric][key] for key in ("errors", "eligible")
            }


@pytest.mark.parametrize("missing", ["report.json", "manifest.json"])
def test_missing_frozen_file_returns_404(tmp_path, monkeypatch, missing):
    for file in evaluation.SNAPSHOT_DIR.iterdir():
        if file.name != missing:
            (tmp_path / file.name).write_bytes(file.read_bytes())
    monkeypatch.setattr(evaluation, "SNAPSHOT_DIR", tmp_path)
    app = FastAPI()
    app.include_router(evaluation.router)
    response = TestClient(app, base_url="http://localhost").get("/evaluation/latest")
    assert response.status_code == 404
    assert "evaluation" in response.json()["detail"].lower()
