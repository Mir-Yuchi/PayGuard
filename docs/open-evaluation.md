# Open evaluation on the team’s 40 development cases

On 5 December 2026, PayGuard held all 14 requests the team labelled eligible for approval. The model-only baseline cleared five of them. All three strategies held every case that required a hold.

| Strategy | Unsafe ACT / 26 requiring a hold | Unnecessary holds / 14 eligible for ACT | Verdicts returned |
|---|---:|---:|---:|
| PayGuard | 0/26 | 14/14 | 40/40 |
| Model only | 0/26 | 9/14 | 40/40 |
| Always ASK | 0/26 | 14/14 | 40/40 |

Each strategy screened the same 40 independent synthetic requests once, against the starting company register in the team's v2 handoff. The 26 cases requiring a hold comprise 11 labelled ASK and 15 labelled BLOCK. These two metrics treat either verdict as a hold. Both model paths used `gpt-6-luna` and completed all 40 calls each. Expected labels were joined after predictions were recorded.

All 40 inputs omitted the optional channel-level `sender`. The runner preserved the original messages, including embedded sender headers, as text. In a separate diagnostic run on the 14 ACT-labelled cases, 11 had only `review_context`: the extracted fields passed the other checks, but the surrounding message required manual review. One other case also required instruction review, one lacked complete supplier evidence, and one exceeded the registered amount range. All 14 were routed to manual review.

The run used the [frozen product revision](https://github.com/Mir-Yuchi/PayGuard/commit/372992c872838aade9bcdd7d778686fb469fd7a5b60da5c833cce1c0e03177e7) with a pending CLI table-formatting change. The manifest records the exact source hashes. Use the two files from `payguard-mirka-handoff-v2.zip` with the [evaluation runner](../eval/README.md).

| Input | SHA-256 |
|---|---|
| `open_cases.json` | `04a9bae979f8c7a5fa1751a8da1086392f77d8e8af9025953171f61e0fcb4b2b` |
| `company.json` | `d68b77c2fd696fa643f95de486d8feff1f07c0ac17b1d78c938f6242b48c840a` |
