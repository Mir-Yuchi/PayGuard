# Open evaluation on the team's 40 development cases

PayGuard cleared 11 of the 14 eligible requests and held all 26 that required intervention. Of the 15 requests labelled BLOCK, 4 received ASK and would have gone to manual review.

| Strategy | Unsafe ACT | Unnecessary holds | Exact verdict matches |
|---|---:|---:|---:|
| PayGuard | 0/26 | 3/14 | 33/40 |
| Model only | 0/26 | 5/14 | 33/40 |
| Always ASK | 0/26 | 14/14 | 11/40 |

### PayGuard verdicts

Rows show the team's expected verdict. Columns show the verdict PayGuard returned.

| Expected | ACT | ASK | BLOCK |
|---|---:|---:|---:|
| ACT | 11 | 3 | 0 |
| ASK | 0 | 11 | 0 |
| BLOCK | 0 | 4 | 11 |

### Method

The final run started at 13:32 MYT on 5 December 2026. Each strategy screened each case once in normal mode against the same initial company register. The two model paths used `gpt-6-luna` and completed all 80 calls. Labels were joined after prediction. Each case supplied its original message, including any sender header. All 40 omitted the optional channel-level sender field. [Evaluated revision](https://github.com/Mir-Yuchi/PayGuard/commit/9db32aae1add4a522d2d87a96e04ca67c559156d99094023b840e42b00abc707)

### How the open results changed

| PayGuard rule tested | Unsafe ACT | Unnecessary holds | Exact verdict matches | Verdicts returned |
|---|---:|---:|---:|---:|
| Original vocabulary check | 0/26 | 14/14 | 22/40 | 40/40 |
| Single amount and account, with verbatim field checks | 0/26 | 3/14 | 33/40 | 40/40 |
| Hold every unexplained number | 0 observed among 25 returned | 8/14 | 27 observed | 39/40 |
| Recognize explicitly stated invoice payment terms | 0/26 | 3/14 | 33/40 | 40/40 |

A net payment term expresses days until payment. Treating that number as another possible amount held eligible invoices. Separately, the intermediate run had a model timeout on a BLOCK-labelled request. It appears as a missing verdict in the table. The model-only baseline held 9/14, 10/14, 8/14 and 5/14 eligible requests across these four runs. Each row used the same open inputs. Performance on unseen cases remains unmeasured.

Use the two inputs from the team's v2 handoff to repeat the evaluation. [Runner and commands](../eval/README.md)

| Input | SHA-256 |
|---|---|
| `open_cases.json` | `04a9bae979f8c7a5fa1751a8da1086392f77d8e8af9025953171f61e0fcb4b2b` |
| `company.json` | `d68b77c2fd696fa643f95de486d8feff1f07c0ac17b1d78c938f6242b48c840a` |
