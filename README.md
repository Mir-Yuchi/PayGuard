# PayGuard

PayGuard helps a Malaysian SME bookkeeper decide whether a payment request is ready for human approval or needs verification. This first checkpoint screens synthetic requests over HTTP.

## Try it

From the repository root, run:

```sh
uv run --locked uvicorn payguard.main:app
```

Open [the local API playground](http://127.0.0.1:8000/docs), expand `POST /screen`, and select **Try it out**. Start with the WhatsApp example from an unknown number claiming to be the owner. The first RM95,000 payment instruction is blocked. Then select the registered supplier and edit its account. Alternatively:

```sh
curl -s http://127.0.0.1:8000/screen -H 'Content-Type: application/json' \
  -d '{"channel":"whatsapp","text":"Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."}'
```

| Change to the example | Expected result |
|---|---|
| Keep the original account ending 7841 | ACT. The bookkeeper may review it for approval. |
| Change its last digit to 7 | ASK. The response shows the proposed account, company record and saved callback contact. |
| Use account 0012 3400 7899 on a fresh invoice | BLOCK. The supplier independently denied this destination in the sample register. The response cites the corresponding call. |

The documented sentence can be edited offline. Its extraction method is `template`. Other wording uses the OpenAI Responses API with structured output and reports `model`. Configure the SDK via the process environment for live extraction. The model ID is configurable with `PAYGUARD_MODEL`. A technical failure returns `unverified`, a null verdict and `retry`, unless an independent hard block already applies.

Python compares the full bank details and checks reported fields against the source. For free text, Python reconciles the extracted fields with the complete source instruction. A discrepancy, extra destination or unresolved condition keeps the payment on hold. The directory contains synthetic supplier and staff contacts, active accounts, purchase orders, past payments and independently denied destinations. An open purchase order can explain a large payment only when its complete ID, supplier and amount match. Independent risks keep their usual precedence. The optional `PAYGUARD_REGISTER` path selects another synthetic snapshot. Writing callback records, approvals and simulated releases belongs to the PostgreSQL workflow described in the [design](docs/design.md).

Run `uv run --locked pytest -q` and `uv run --locked ruff check payguard tests` from the repository root.

## Codex build evidence

During development, Codex wrote a regression test for a structured extraction that accidentally absorbed an extra instruction into the invoice reference. The endpoint returned ACT. Validating the entire invoice token changed that result to ASK. Run the regression directly with:

```sh
uv run --locked pytest -q tests/test_model.py -k invoice_cannot_consume
```
