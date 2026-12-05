"""Read the aggregate results of the team's last published development run."""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from payguard.screening import Verdict

router = APIRouter()
SNAPSHOT_DIR = Path(__file__).resolve().parents[1] / "eval/results/open-team-v2"
STRATEGIES = {
    "payguard": "PayGuard",
    "llm_only": "Model only",
    "always_ask": "Always ask",
}


class Metric(BaseModel):
    errors: int
    eligible: int


class Strategy(BaseModel):
    id: str
    name: str
    unsafe_act: Metric
    unnecessary_holds: Metric
    unverified: int
    matrix: dict[Verdict, dict[Verdict, int]]


class Evaluation(BaseModel):
    dataset: str
    label: str
    cases: int
    expected: dict[Verdict, int]
    model: str = Field(
        description="Requested model alias recorded by the evaluation runner."
    )
    revision: str
    run_at: str
    repeats: int
    strategies: list[Strategy]


@router.get("/evaluation/latest")
def latest_evaluation() -> Evaluation:
    try:
        report = json.loads((SNAPSHOT_DIR / "report.json").read_bytes())
        manifest = json.loads((SNAPSHOT_DIR / "manifest.json").read_bytes())
    except FileNotFoundError:
        raise HTTPException(
            404, "The frozen development evaluation is unavailable."
        ) from None

    strategies = []
    for strategy_id, name in STRATEGIES.items():
        result = report["strategies"][strategy_id]
        strategies.append(
            Strategy(
                id=strategy_id,
                name=name,
                unsafe_act=result["unsafe_act"],
                unnecessary_holds=result["unnecessary_holds"],
                unverified=result["exact_matches"]["unverified"],
                matrix=result["confusion_matrix"],
            )
        )
    repeats = report["repeats"]
    reference = report["strategies"]["always_ask"]
    expected = {
        verdict: (sum(row.values()) + reference["no_verdict_by_expected"][verdict])
        // repeats
        for verdict, row in reference["confusion_matrix"].items()
    }
    return Evaluation(
        dataset="open-team-v2",
        label="development cases",
        cases=report["distinct_cases"],
        expected=expected,
        model=manifest["model"],
        revision=manifest["git_revision"],
        run_at=manifest["started_utc"],
        repeats=repeats,
        strategies=strategies,
    )
