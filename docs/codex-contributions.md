# Codex contribution log

Mir owns engineering and policy decisions. The entries below identify implementation work done with Codex and the checks that exercise it.

| Change | Reproduce from the repository root |
|---|---|
| [Full account evidence and invoice matching](https://github.com/Mir-Yuchi/PayGuard/commit/dc231f3). A model quotation of only the final groups of a longer account produced a false denial. Codex added a failing example and required the complete account. | `uv run --locked pytest -q tests/test_model.py -k suffix_of_a_longer_account` |
| [Sender, model evidence and purchase orders](https://github.com/Mir-Yuchi/PayGuard/commit/6458d86). Codex connected trusted sender data, structured free-text extraction and exact purchase-order checks. | `uv run --locked pytest -q tests/test_sender.py tests/test_orders.py` |
| [Revision-bound approval and verification](https://github.com/Mir-Yuchi/PayGuard/commit/a0c541b). A pending reply could clear a newer independent denial. Codex reproduced the sequence and bound the correction to a fresh recipient challenge and the denial record. | `uv run --locked pytest -q tests/test_workflow.py -k denial_on_another_request` |
| [Three evaluation strategies](https://github.com/Mir-Yuchi/PayGuard/commit/eef6716). Codex implemented a runner that saves predictions before joining the labels and counts missing verdicts separately. | `uv run --locked pytest -q eval/test_eval.py` |
| Visible verification reuse. Codex linked the count to distinct requests cleared with the same recorded verification. Revising or refreshing one request cannot count it twice. | `uv run --locked pytest -q tests/test_workflow.py -k verification_reuse_counts` |

The workflow tests use the local `payguard_test` PostgreSQL database. Setup and demo instructions are in the [README](../README.md).
