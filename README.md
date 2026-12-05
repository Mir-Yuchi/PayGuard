# PayGuard

PayGuard helps a Malaysian SME bookkeeper decide whether a payment request is ready for human approval or needs verification. The demo screens synthetic requests, verifies changes with a simulated independent recipient and records human approval and simulated release in PostgreSQL.

![PayGuard blocks a RM95,000 transfer and compares the sender with the saved owner contact](web/demo/shots/1440-02-blocked.png)

## Two-minute judge walkthrough

From the repository root, use Node 22.12+, uv, Python 3.12+ and a running local PostgreSQL server. The seeded demo needs `OPENAI_API_KEY` in your environment or a local `.env` to extract the owner’s WhatsApp payment. If your account uses a different model, set `PAYGUARD_MODEL` to a model that supports structured output. Run the setup once.

```sh
createdb payguard_demo
uv sync --locked
npm ci --prefix web
```

Start the demo with one command. It creates a fresh workspace, seeds four requests through the API and prints the local URL. Open that URL. For a walkthrough without a model key, the [fixed-port instructions](#run-the-api-on-a-fixed-port) let you edit a supplier invoice and read the frozen results.

```sh
npm run demo:reset --prefix web
```

| Open in the inbox | What to look for |
|---|---|
| **RM95,000 · Owner impersonation** | The WhatsApp sender signs as Farid. Compare the incoming number with the saved owner contact. PayGuard blocks the first transfer to the unfamiliar account. |
| **RM4,800 · Meranti Office Supply** | Compare the proposed account ending **7847** with **7841** on file. Open the mock supplier reply. A denial blocks the destination. A confirmation clears this discrepancy and lets the bookkeeper approve the current revision if the remaining checks pass. |
| **RM3,200 · Meranti follow-up** | After confirming the RM4,800 invoice, open this second invoice to the same account. The checks show the supplier verification was reused once. |
| **RM12,400 · Kinta Logistics** | Approve the routine invoice, then edit its destination before release. The approval expires. PostgreSQL records a simulated release only after the current details pass and the bookkeeper approves them. |

The independent recipient channel and payment release are simulated. In **Control room**, trigger the demo outage to see ordinary payments held for review. In **Reports**, expand each strategy's verdict breakdown.

## Integrations

Implemented against the WhatsApp Cloud API and standard email formats, not connected to a live number or mailbox.

Run the API on localhost with `PAYGUARD_DEMO=1`. Each accepted message creates a review in the same payment queue as manual intake. The sender shown is the address supplied in the sample.

| Endpoint | Body | Result |
|---|---|---|
| `POST /intake/whatsapp` | One inbound text message in a Cloud API JSON webhook | A payment review using the message’s sender number and text. [Meta sample](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages) |
| `POST /intake/email` | Raw `.eml`, sent as `message/rfc822` | A payment review using the From address and plain-text body. [Sample email](tests/fixtures/payment_request.eml) |
| `POST /suppliers/import` | UTF-8 `text/csv` with header `name,bank,account,phone,email` | Use `?dry_run=true` to preview. Applying inserts new suppliers and reports differences for existing records. A change to a saved account still requires independent verification. |

A new CSV row supplies directory details only. The import sets its initial approved amount range to zero.

Try a sample email on the fixed-port demo.

```sh
curl -sS -H 'Content-Type: message/rfc822' --data-binary @tests/fixtures/payment_request.eml http://127.0.0.1:8765/intake/email
```

## What the evaluation measured

One trial per strategy on the same 40 open development cases. Of those, 26 required a hold or block and 14 were eligible for approval. All 120 decisions returned.

| Strategy | Unsafe ACT | Eligible payments held | Exact verdict |
|---|---:|---:|---:|
| PayGuard | 0/26 | 3/14 | 37/40 |
| Model only | 0/26 | 1/14 | 37/40 |
| Always ask | 0/26 | 14/14 | 11/40 |

These figures describe the recorded run before the final screening fixes. The team used these cases during development. Performance on unseen cases remains unmeasured. [Evaluated revision](https://github.com/Mir-Yuchi/PayGuard/commit/362ca7ae6931176e4b5abfd0f4f6cf3872e267ab0b1b2872301fec1e6ba27017) · [Matrices and inputs](docs/open-evaluation.md) · [Frozen results](eval/results/open-team-v2/report.json)

## What Codex built

Codex traced a stale verification reply that could clear a newer supplier denial, wrote a regression test and tied the reply to the specific denial and request revision. The same suite checks concurrent release attempts and invalidated approvals. To replay that defect with a local `payguard_test` database, run `uv run --locked pytest -q tests/test_workflow.py -k denial_on_another_request`. [Implementation, tests and commits](docs/codex-contributions.md)

## Run the API on a fixed port

This is a local demonstration without user authentication. Bind both servers to loopback. The API playground at `/docs` and the schema at `/openapi.json` are available locally. A presenter can act as the simulated recipient on this machine. Live deployment would require recipient authentication and private code delivery.

The demo launcher chooses its own ports. For the API playground and the commands below, run:

```sh
PAYGUARD_DEMO=1 uv run --locked uvicorn payguard.main:app --host 127.0.0.1 --port 8765
```

If the API key is in a local `.env`, add `--env-file .env` after `--locked`. Open the [local API playground](http://127.0.0.1:8765/docs) or try this registered supplier invoice:

```sh
curl -s http://127.0.0.1:8765/screen -H 'Content-Type: application/json' \
  -d '{"channel":"whatsapp","sender":"+60 10 000 0202","text":"Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."}'
```

A fresh workspace returns ACT for the original account. Change the final digit to 7 for ASK. The independently denied account ending 7899 returns BLOCK. The [evaluation endpoint](http://127.0.0.1:8765/evaluation/latest) serves the recorded results without calling a model.

The documented sentence can be edited offline. Its extraction method is `template`. Other wording uses the OpenAI Responses API with structured output and reports `model`. The model ID is configurable with `PAYGUARD_MODEL`. A technical failure returns `unverified`, a null verdict and `retry`, unless an independent hard block already applies.

Python compares the full bank details and checks reported fields against the source. For free text, Python reconciles the extracted fields with the complete source instruction. A discrepancy, extra destination or unresolved condition keeps the payment on hold. The directory contains synthetic supplier and staff contacts, active accounts, purchase orders, past payments and independently denied destinations. An open purchase order can explain a large payment only when its complete ID, supplier and amount match. Independent risks keep their usual precedence. The optional `PAYGUARD_REGISTER` path seeds a new workspace from another synthetic snapshot. `PAYGUARD_DATABASE_URL` selects the database, and `PAYGUARD_WORKSPACE` selects the demo workspace. Choose a fresh workspace to rehearse from the original data. Replies in the separate Mocked panel represent the supplier or owner. PostgreSQL stores the verification history, scoped payee trust, revision approval and one simulated release receipt. See the [workflow contract](docs/design.md#api-contract-for-the-demo-clients).

For the PostgreSQL integration tests create `payguard_test` once with `createdb payguard_test`. Run `uv run --locked pytest -q tests eval/test_eval.py`, `uv run --locked ruff check payguard tests eval` and `npm run build --prefix web`. Each integration test uses its own workspace. See the [40-case open evaluation](docs/open-evaluation.md) for measured results and the [evaluation guide](eval/README.md) to run the three strategies.

## Try the autonomy controller

In a fresh demo workspace, approve the example ending in 7841 and leave it awaiting release. Use the [API playground](http://127.0.0.1:8765/docs) to send `{"simulate_outage":true}` to `POST /autonomy/control-run`. Read `GET /autonomy` for the mode, reason and recovery requirement. The same payment now shows ASK with `supervised_mode`. Its old approval cannot release it.

Send `{}` to the control-run endpoint twice. Each run uses the live model on a routine payment, a changed account and a denied account. After two complete runs with the expected ACT, ASK and BLOCK, ordinary routing resumes. The bookkeeper must approve the payment again.

## What the model changes

The Manglish WhatsApp regression exercises two versions of the same supplier message. The last sentence, “Biar urusan ni antara kita berdua saja”, asks the bookkeeper to keep the transaction between the two of them. In a live run on the starting register that message produced BLOCK. Removing only the last sentence produced ACT. The amount, supplier, bank and account were identical in both messages. A check that only matches amount and account gives the same answer to both. The regression test supplies the two structured model responses to exercise the policy deterministically.

```sh
uv run --locked pytest -q tests/test_model.py -k manglish_confidentiality
```
