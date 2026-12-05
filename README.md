# PayGuard

PayGuard helps a Malaysian SME bookkeeper decide whether a payment request is ready for human approval or needs verification. The demo screens synthetic requests, verifies changes with a simulated independent recipient and records human approval and simulated release in PostgreSQL.

## Try it

Start local PostgreSQL, create a dedicated demo database once with `createdb payguard_demo`, then run these in two terminals from the repository root. The API creates its tables on first use.

```sh
uv run --locked --env-file .env uvicorn payguard.main:app --host 127.0.0.1 --port 8765
# Second terminal
npm ci --prefix web
npm run dev --prefix web -- --port 5173 --strictPort
```

Open the [bookkeeper workspace](http://127.0.0.1:5173). To inspect the wire contract, open the [local API playground](http://127.0.0.1:8765/docs), expand `POST /screen`, and select **Try it out**. Start with the WhatsApp example from an unknown number claiming to be the owner. The first RM95,000 payment instruction is blocked. Then select the registered supplier and edit its account. Alternatively:

```sh
curl -s http://127.0.0.1:8765/screen -H 'Content-Type: application/json' \
  -d '{"channel":"whatsapp","text":"Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."}'
```

| Change to the example | Expected result |
|---|---|
| Keep the original account ending 7841 | ACT. The bookkeeper may review it for approval. |
| Change its last digit to 7 | ASK. The response shows the proposed account, company record and saved callback contact. |
| Use account 0012 3400 7899 on a fresh invoice | BLOCK. The supplier independently denied this destination in the sample register. The response cites the corresponding call. |

The documented sentence can be edited offline. Its extraction method is `template`. Other wording uses the OpenAI Responses API with structured output and reports `model`. The launch command loads local SDK configuration into the server process. If using an already configured environment, omit `--env-file .env`. The model ID is configurable with `PAYGUARD_MODEL`. A technical failure returns `unverified`, a null verdict and `retry`, unless an independent hard block already applies.

Python compares the full bank details and checks reported fields against the source. For free text, Python reconciles the extracted fields with the complete source instruction. A discrepancy, extra destination or unresolved condition keeps the payment on hold. The directory contains synthetic supplier and staff contacts, active accounts, purchase orders, past payments and independently denied destinations. An open purchase order can explain a large payment only when its complete ID, supplier and amount match. Independent risks keep their usual precedence. The optional `PAYGUARD_REGISTER` path seeds a new workspace from another synthetic snapshot. `PAYGUARD_DATABASE_URL` selects the database, and `PAYGUARD_WORKSPACE` selects the demo workspace. Choose a fresh workspace to rehearse from the original data. Replies in the separate Mocked panel represent the supplier or owner. PostgreSQL stores the verification history, scoped payee trust, revision approval and one simulated release receipt. See the [workflow contract](docs/design.md#api-contract-for-the-demo-clients).

For the PostgreSQL integration tests create `payguard_test` once with `createdb payguard_test`. Run `uv run --locked pytest -q tests eval/test_eval.py`, `uv run --locked ruff check payguard tests eval` and `npm run build --prefix web`. Each integration test uses its own workspace. See the [40-case open evaluation](docs/open-evaluation.md) for measured results and the [evaluation guide](eval/README.md) to run the three strategies.

## Try the autonomy controller

In a fresh demo workspace, approve the example ending in 7841 and leave it awaiting release. Use the [API playground](http://127.0.0.1:8765/docs) to send `{"simulate_outage":true}` to `POST /autonomy/control-run`. Read `GET /autonomy` for the mode, reason and recovery requirement. The same payment now shows ASK with `supervised_mode`. Its old approval cannot release it.

Send `{}` to the control-run endpoint twice. Each run uses the live model on a routine payment, a changed account and a denied account. After two complete runs with the expected ACT, ASK and BLOCK, ordinary routing resumes. The bookkeeper must approve the payment again.

## What the model changes

In **Open examples**, choose **Manglish WhatsApp**. The last sentence, “Biar urusan ni antara kita berdua saja”, asks the bookkeeper to keep the transaction between the two of them. In a live run on the starting register that message produced BLOCK. Removing only the last sentence produced ACT. The amount, supplier, bank and account were identical in both messages. A check that only matches amount and account gives the same answer to both. The regression test supplies the two structured model responses to exercise the policy deterministically.

```sh
uv run --locked pytest -q tests/test_model.py -k manglish_confidentiality
```

## Codex build evidence

The [Codex contribution log](docs/codex-contributions.md) links implementation changes to their regression tests and reproduction commands.
