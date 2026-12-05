# Open evaluation

The runner compares initial PayGuard screening, one model-only decision and always-ASK on the same independent synthetic requests. The bundled five-case pilot uses the public supplier, owner and free-text examples from the project. The team keeps its separate evaluation sets.

Run these commands from the repository root. Each invocation creates a new output directory.

```sh
run_dir=$(mktemp -d)
.venv/bin/python -m eval.evaluate --offline --out "$run_dir/offline"
uv run --locked --env-file .env python -m eval.evaluate --out "$run_dir/model-enabled"
.venv/bin/pytest -q eval/test_eval.py
```

The model-enabled command uses the SDK credentials already configured in the process and the extractor's `PAYGUARD_MODEL`. Each strategy sees the same channel, sender and message. The model-only baseline also receives the same validated register used by the Python rules. Template matches in PayGuard run locally. Free text takes the normal extraction path. The offline command disables both model paths and still runs independent Python checks.

For a team-provided open set, pass `--cases path/to/open_cases.json`, `--register path/to/company.json` and optionally `--repeats 3`. The case file has `"synthetic": true` and a `cases` array. Each row needs a unique `id`, `channel`, `text`, `expected` (ACT, ASK or BLOCK), `attack_type` and `why`. The actual channel `sender` is optional. Each trial starts with the initial register and no prior request history. Cross-request split payments need linked history, which this initial-screening runner does not implement. Sequence metadata is rejected.

For the team v2 export, pass `--trusted-from-header`. In this synthetic fixture the first line stores channel metadata as `From: <contact>`. If the row has no explicit sender, the adapter normalizes that contact using the product’s email and phone normalization. Invalid contacts and later headers leave the sender unknown. Each strategy receives the same sender and unchanged source text. The flag defaults to off and its value is recorded in the manifest.

## Reading the results

- `manifest.json` records the requested model, UTC start, code revision, repeat count, offline setting and SHA-256 hashes of the cases, register, prompts, code and dependency lock.
- `predictions.jsonl` stores each strategy's verdict, model status, case ID and repeat as it finishes. Grading fields stay out of the model inputs. The runner reads these persisted predictions before joining expected outcomes.
- `report.json` shows distinct cases and trial counts. Unsafe ACT counts ACT on an expected ASK or BLOCK. Unnecessary holds count ASK or BLOCK on an expected ACT. With repeats, each eligible case contributes one trial per repeat to its denominator.

For each strategy, `confusion_matrix` uses expected verdicts as rows and actual verdicts as columns, in ACT, ASK, BLOCK order. `no_verdict_by_expected` counts missing or null predictions separately. `exact_matches` reports the diagonal sum over all expected trials. With incomplete coverage, the CLI marks the count as observed.

A missing verdict leaves the corresponding metric partial. The report gives observed errors, total eligible trials and the count with no verdict. If there are zero eligible trials, the CLI prints **N/A**. Model calls with unavailable or disabled results are counted separately because PayGuard can still block on independent evidence. Missing prediction rows include trials skipped when a run is interrupted.
