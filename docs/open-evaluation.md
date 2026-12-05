# Open evaluation on the team's 40 development cases

The team supplied its channel sender in a first-line `From:` header. The trusted fixture adapter recovered the sender for all 40 requests and preserved each original message. Both model paths received the same sender and register. Product screening takes sender identity from channel metadata supplied separately from the message.

| Strategy | Unsafe ACT | Unnecessary holds | Exact verdict matches |
|---|---:|---:|---:|
| PayGuard | 0/26 | 3/14 | 37/40 |
| Model only | 0/26 | 1/14 | 37/40 |
| Always ASK | 0/26 | 14/14 | 11/40 |

Rows show the expected verdict and columns show PayGuard's decision.

| Expected | ACT | ASK | BLOCK |
|---|---:|---:|---:|
| ACT | 11 | 3 | 0 |
| ASK | 0 | 11 | 0 |
| BLOCK | 0 | 0 | 15 |

This run used the same 40 independent open cases and `gpt-6-luna` on 5 December 2026, with one trial per strategy, 120 returned verdicts and all 80 model calls completed. The separate PostgreSQL tests cover cross-request splits, stale approvals and duplicate requests. These cases helped develop the product. Performance on unseen cases remains unmeasured. [Evaluated revision](https://github.com/Mir-Yuchi/PayGuard/commit/362ca7ae6931176e4b5abfd0f4f6cf3872e267ab0b1b2872301fec1e6ba27017)

A subsequent regression test distinguishes rearranged digit groups in paid invoice IDs. A check of the 40 source texts against all 36 historical payments found no matching pair affected by that refinement. The live metrics above belong to the linked evaluated revision.

On the two previous screening revisions with trusted sender import, PayGuard recorded 0/26 unsafe ACT, 3/14 unnecessary holds and 37/40 exact matches. Model only recorded 0/26, 1/14 and 37/40. [First revision with sender metadata](https://github.com/Mir-Yuchi/PayGuard/commit/c02251aa60071333f2c6591dfacc8bf408f136c2d5e3603ae815cee69b27423a) · [Previous published revision](https://github.com/Mir-Yuchi/PayGuard/commit/2939bb59a50ae067f89e86263e2d4a4e41a182b11afea3a2034ee1123d599c8c)

Reproduce this run against the team's v2 handoff:

```sh
uv run --locked --env-file .env python -m eval.evaluate --trusted-from-header \
  --cases path/to/open_cases.json --register path/to/company.json --out open-v2-run
```

### Previous runs without channel sender metadata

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

## Source-policy recheck

A first live recheck returned 0/26 unsafe ACT, 4/14 unnecessary holds and 36/40 exact decisions. One eligible invoice referenced an open purchase order for the exact supplier and amount. Its text described several deliveries billed as one invoice. PayGuard treated the written delivery count as possible payment details.

After reconciling those quantity descriptions against the approved order, a fresh trial returned 0/26 unsafe ACT, 3/14 unnecessary holds and 37/40 exact decisions. The three eligible invoices held were OPN-006, OPN-010 and OPN-013. The model-only baseline returned 0/26, 1/14 and 37/40. All 80 model calls completed and all three strategies returned 40 decisions. Both trials used the same open development inputs as the Reports screen. [Rechecked revision](https://github.com/Mir-Yuchi/PayGuard/commit/77e41b22bead3123310810e9c1bb7dd8821d441fc87f71c2b8280cd8dad1bd97) · [Full matrices](../eval/results/source-review/report.json) · [Run manifest](../eval/results/source-review/manifest.json)
