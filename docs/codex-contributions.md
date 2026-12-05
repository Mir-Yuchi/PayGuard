# Codex contribution log

Mir owns engineering and policy decisions. The entries below identify implementation work done with Codex and the checks that exercise it.

| Change | Reproduce from the repository root |
|---|---|
| [Full account evidence and invoice matching](https://github.com/Mir-Yuchi/PayGuard/commit/6487fa802ac329ef859f71a29836bb035ab6ccdd2d0c05d3b54c553480f756e7). A model quotation of only the final groups of a longer account produced a false denial. Codex added a failing example and required the complete account. | `uv run --locked pytest -q tests/test_model.py -k suffix_of_a_longer_account` |
| [Sender, model evidence and purchase orders](https://github.com/Mir-Yuchi/PayGuard/commit/f680f4549ba72d9e3b77bcfd813f32fed00639978e7398890154b4dff0625d77). Codex connected trusted sender data, structured free-text extraction and exact purchase-order checks. | `uv run --locked pytest -q tests/test_sender.py tests/test_orders.py` |
| [Revision-bound approval and verification](https://github.com/Mir-Yuchi/PayGuard/commit/3a367039174971589e97c50c49993ec278511836a93f5bb400872c27fd3650a1). A pending reply could clear a newer independent denial. Codex reproduced the sequence and bound the correction to a fresh recipient challenge and the denial record. | `uv run --locked pytest -q tests/test_workflow.py -k denial_on_another_request` |
| [Three evaluation strategies](https://github.com/Mir-Yuchi/PayGuard/commit/379a1387bd3766f2bac561b21e087501c689bb9eb8fa0d014c0317fb8c3ef7db). Codex implemented a runner that saves predictions before joining the labels and counts missing verdicts separately. | `uv run --locked pytest -q eval/test_eval.py` |
| [Visible verification reuse](https://github.com/Mir-Yuchi/PayGuard/commit/464b0113fdb6b6a2b2f91d3552cbc8abf6f968325f73782e21179140fe630939). Codex linked the count to distinct requests cleared with the same recorded verification. Revising or refreshing one request cannot count it twice. | `uv run --locked pytest -q tests/test_workflow.py -k verification_reuse_counts` |

The workflow tests use the local `payguard_test` PostgreSQL database. Setup and demo instructions are in the [README](../README.md).
