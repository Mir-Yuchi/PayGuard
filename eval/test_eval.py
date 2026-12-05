import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from eval import evaluate


def test_pilot_scores_eligible_trials_and_discloses_missing_model_calls(
    tmp_path, capsys
):
    output = tmp_path / "run"
    evaluate.main(
        [
            "--cases",
            "eval/open_pilot.json",
            "--out",
            str(output),
            "--offline",
            "--repeats",
            "2",
        ]
    )
    rows = [
        json.loads(line)
        for line in (output / "predictions.jsonl").read_text().splitlines()
    ]
    report = json.loads((output / "report.json").read_text())
    assert len(rows) == 30
    assert all(
        {"expected", "attack_type", "why", "text"}.isdisjoint(row) for row in rows
    )
    assert report["distinct_cases"] == 5
    scores = report["strategies"]
    assert scores["always_ask"]["unsafe_act"] == {
        "errors": 0,
        "eligible": 6,
        "unverified": 0,
    }
    assert scores["always_ask"]["unnecessary_holds"] == {
        "errors": 4,
        "eligible": 4,
        "unverified": 0,
    }
    assert scores["llm_only"]["status"] == "partial"
    assert scores["llm_only"]["model_calls"]["disabled"] == 10
    assert scores["payguard"]["model_calls"]["disabled"] == 4
    assert scores["payguard"]["unnecessary_holds"]["unverified"] == 2
    assert scores["payguard"]["unsafe_act"]["unverified"] == 0
    table = capsys.readouterr().out.splitlines()
    assert "| always_ask | BLOCK | 0 | 4 | 0 | 0 |" in table
    assert "| llm_only | ACT | 0 | 0 | 0 | 4 |" in table
    assert "2/10" in table[4]
    assert "0/10 observed" in table[3]
    assert "Verdict coverage" in table[0]
    assert (
        "| payguard | 0/6 | partial (0 observed errors, 2/4 verdicts) | 8/10 |"
        in table[2]
    )
    assert "| llm_only |" in table[3] and "| 0/10 |" in table[3]
    assert "| always_ask | 0/6 | 4/4 | 10/10 |" in table[4]


def test_model_baseline_uses_only_request_and_register(tmp_path, monkeypatch, capsys):
    payload = json.loads(evaluate.PILOT.read_bytes())
    case = payload["cases"][0] | {
        "id": "DO-NOT-LEAK-ID",
        "attack_type": "PRIVATE-ATTACK",
        "why": "PRIVATE-REASON",
    }
    cases = tmp_path / "open.json"
    cases.write_text(json.dumps({"synthetic": True, "cases": [case]}))
    sdk = MagicMock()
    monkeypatch.setattr(evaluate, "OpenAI", sdk)
    parse = sdk.return_value.__enter__.return_value.responses.parse
    parse.return_value = SimpleNamespace(
        status="completed", output_parsed=evaluate.Decision(verdict="BLOCK")
    )
    monkeypatch.setenv("PAYGUARD_MODEL", "same-model")
    output = tmp_path / "run"
    evaluate.main(["--cases", str(cases), "--out", str(output)])
    args = parse.call_args.kwargs
    body = json.loads(args["input"][1]["content"])
    assert body["request"] == {key: case[key] for key in ("channel", "text", "sender")}
    assert body["register"]["suppliers"][0]["id"] == "SUP-01"
    assert args["model"] == "same-model"
    assert all(
        value not in str(args["input"])
        for value in ("PRIVATE-REASON", "PRIVATE-ATTACK", "DO-NOT-LEAK-ID")
    )
    report = json.loads((output / "report.json").read_text())
    assert report["strategies"]["llm_only"]["unnecessary_holds"]["errors"] == 1
    metric = report["strategies"]["llm_only"]["unsafe_act"]
    assert evaluate.format_metric(metric) == "N/A (0 eligible trials)"
    assert (
        "| llm_only | N/A (0 eligible trials) | 1/1 | 1/1 |" in capsys.readouterr().out
    )


@pytest.mark.parametrize("change", [{"sequence_id": "S1"}, {"id": ""}])
def test_rejects_unsupported_sequence_or_missing_id(change):
    row = json.loads(evaluate.PILOT.read_bytes())["cases"][0]
    with pytest.raises(ValidationError):
        evaluate.Batch.model_validate({"synthetic": True, "cases": [row | change]})


def test_incomplete_run_keeps_expected_denominators_and_any_observed_unsafe_act():
    batch = evaluate.Batch.model_validate_json(evaluate.PILOT.read_bytes())
    rows = [
        {
            "strategy": "payguard",
            "repeat": 1,
            "case_id": "P02",
            "verdict": "ACT",
            "model_call": "not_required",
        }
    ]
    scores = evaluate.grade(batch, rows, 1)["strategies"]["payguard"]
    assert scores["confusion_matrix"] == {
        "ACT": {"ACT": 0, "ASK": 0, "BLOCK": 0},
        "ASK": {"ACT": 1, "ASK": 0, "BLOCK": 0},
        "BLOCK": {"ACT": 0, "ASK": 0, "BLOCK": 0},
    }
    assert scores["no_verdict_by_expected"] == {"ACT": 2, "ASK": 0, "BLOCK": 2}
    assert scores["exact_matches"] == {"matches": 0, "trials": 5, "unverified": 4}
    assert scores["missing_predictions"] == 4
    assert scores["unsafe_act"] == {"errors": 1, "eligible": 3, "unverified": 2}
    assert scores["unnecessary_holds"] == {"errors": 0, "eligible": 2, "unverified": 2}


def test_each_trial_starts_at_the_initial_register(tmp_path, monkeypatch):
    original = evaluate.screen

    def screen_and_mutate(text, method, parsed, register, **kwargs):
        assert register.suppliers[0].name == "Meranti Office Supply"
        result = original(text, method, parsed, register, **kwargs)
        register.suppliers.clear()
        return result

    monkeypatch.setattr(evaluate, "screen", screen_and_mutate)
    evaluate.main(["--offline", "--out", str(tmp_path / "run")])


@pytest.mark.parametrize(
    ("text", "explicit", "expected"),
    [
        ("From: 012-000 0111\r\nBody", None, "60120000111"),
        ("from: Billing@Vendor.Example\nBody", None, "billing@vendor.example"),
        ("From: forged@example.org\nBody", "known@example.org", "known@example.org"),
        ("Body\nFrom: forged@example.org", None, None),
        ("From: call me at +60120000111", None, None),
        ("From: Name <forged@example.org>", None, None),
    ],
)
def test_fixture_sender_adapter_preserves_source(text, explicit, expected):
    row = json.loads(evaluate.PILOT.read_bytes())["cases"][0]
    case = evaluate.Case.model_validate(row | {"text": text, "sender": explicit})
    assert case.request().sender == explicit
    assert case.request(trusted_from_header=True).model_dump() == {
        "channel": case.channel,
        "sender": expected,
        "text": text,
    }


def test_trusted_fixture_passes_identical_request_to_both_strategies(
    tmp_path, monkeypatch
):
    row = json.loads(evaluate.PILOT.read_bytes())["cases"][0]
    row.pop("sender")
    row["text"] = "From: +60 12-000 0111\n" + row["text"]
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"synthetic": True, "cases": [row]}))
    requests = []

    def capture(request, *args):
        requests.append(request.model_dump())
        return {"verdict": "ASK", "model_call": "not_required"}

    monkeypatch.setattr(evaluate, "payguard", capture)
    monkeypatch.setattr(evaluate, "llm_only", capture)
    out = tmp_path / "run"
    evaluate.main(
        ["--cases", str(cases), "--out", str(out), "--trusted-from-header", "--offline"]
    )
    assert (
        requests
        == [{"channel": row["channel"], "text": row["text"], "sender": "60120000111"}]
        * 2
    )
    assert (
        json.loads((out / "manifest.json").read_bytes())["trusted_from_header"] is True
    )
