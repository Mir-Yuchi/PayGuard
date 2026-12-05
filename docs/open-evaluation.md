# Open evaluation on the team's 40 development cases

PayGuard cleared 11 of the 14 eligible requests. It held all 26 requests that required intervention. Four of the 15 requests labelled BLOCK received ASK and would have gone to manual review.

| Strategy | Unsafe ACT | Unnecessary holds | Exact verdict matches |
|---|---:|---:|---:|
| PayGuard | 0/26 | 3/14 | 33/40 |
| Model only | 0/26 | 10/14 | 27/40 |
| Always ASK | 0/26 | 14/14 | 11/40 |

### PayGuard verdicts

Rows show the team's expected verdict. Columns show the verdict PayGuard returned.

| Expected | ACT | ASK | BLOCK |
|---|---:|---:|---:|
| ACT | 11 | 3 | 0 |
| ASK | 0 | 11 | 0 |
| BLOCK | 0 | 4 | 11 |

### Method

The run started at 13:21 MYT on 5 December 2026. Each strategy screened each case once in normal mode against the same initial company register. The two model paths used `gpt-6-luna` and completed all 80 calls. Labels were joined after prediction. Each case supplied its original message, including any sender header. All 40 omitted the optional channel-level sender field. [Frozen screening revision](https://github.com/Mir-Yuchi/PayGuard/commit/c5d469307adf6004b8eecbbe8ddb60f3e840be4ad1131b50ea41cf2327266df9)

In the previous run on these open development cases, PayGuard held 14/14 eligible requests and produced 0/26 unsafe ACT. The change replaced a vocabulary check with checks on the amount, account and quoted fields in the original message. The model-only baseline held 9/14 eligible requests in the earlier run and 10/14 in this one. Model outputs can vary between runs. Performance on unseen cases remains unmeasured. [Earlier screening revision](https://github.com/Mir-Yuchi/PayGuard/commit/372992c872838aade9bcdd7d778686fb469fd7a5b60da5c833cce1c0e03177e7)

Use the two inputs from the team's v2 handoff to repeat the evaluation. [Runner and commands](../eval/README.md)

| Input | SHA-256 |
|---|---|
| `open_cases.json` | `04a9bae979f8c7a5fa1751a8da1086392f77d8e8af9025953171f61e0fcb4b2b` |
| `company.json` | `d68b77c2fd696fa643f95de486d8feff1f07c0ac17b1d78c938f6242b48c840a` |
