# Payment screening implementation plan

**Goal** — Make the first supplier review reproducible via HTTP with synthetic data.

**Design** — [Payment review](../../design.md). The first slice ends at screening. PostgreSQL-backed revisions, callback, approval and release belong to the next slice.

1. Write failing HTTP tests in `tests/test_screen.py` for the clean Meranti request, a changed account, an independently denied destination repeated in a fresh request, unknown or ambiguous details, and an unavailable extractor or register. Use the approved example with RM4,800 and the account ending in 7841.
2. Implement `POST /screen` in `payguard/main.py`. Return the verdict, rule evidence, extraction method and relevant saved supplier details. Put model extraction and its validated schema in `payguard/extraction.py`, register lookup and policy in `payguard/screening.py`. Distinguish technical holds from policy verdicts. Keep an editable full-message synthetic example usable offline. Identify its extraction method explicitly.
3. Run `uv run pytest`. Start the app and send both account variants over HTTP. Record which paths were exercised, including whether a live model was available. Review the diff and run the three-judge review on the working milestone.
