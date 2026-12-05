# PayGuard — payment review

Architecture and UI brief for Mir, Nurs and Olzhas · 5 December 2026

## What the bookkeeper sees

A Malaysian SME bookkeeper opens a payment request and decides what to do before money leaves the company. The home screen is one request. A short **Needs action** list lets the bookkeeper leave a request awaiting independent verification, check another request and return. Each entry shows the supplier, amount and what it is waiting for. A full inbox would add a selection step to every demo.

**New request** accepts a pasted message, its channel and its sender (phone number or email from the channel). Show missing sender metadata as unknown. The team’s synthetic evaluation export carries its channel metadata in a first-line From header. The evaluation adapter reads that header only with the explicit trusted-import option. Text pasted into the product cannot supply a trusted identity. An open example can fill the same form. **Edit request** keeps the current request ID. It remains available after approval until release. While editing, offer **Check changes** and **Cancel** and disable release in that view. Cancel restores the saved view. Submitting changed source immediately invalidates the old approval, starts a pending revision and disables release on the server while checks run.

### Opening frame — a WhatsApp from the “owner”

Open with **Owner’s WhatsApp**. Use this single thread with fictional people and destinations. Keep the incoming number and Farid’s saved company contact visible together.

| Message, in order | What the judge sees |
|---|---|
| 1. “What's the company balance today? — Farid” from an unknown number | **Unknown sender**. The signature claims the owner’s identity. There is no payment instruction yet. |
| 2. The same sender asks for RM95,000 to Tanjung Demo Trading, a new payee | **Blocked · possible owner impersonation** at the first transfer instruction. Show the new destination and offer escalation or rejection. This blocked request cannot enter owner verification or release. |

In Kuala Terengganu the message about the balance came at 15:24. The company then transferred RM95,000, RM212,000 and RM145,000 by 17:24, losing RM452,000. The next day the sender requested another RM235,000. Use “two or three new accounts” in the pitch because the sources differ. The live demo stops at the first RM95,000 instruction, then moves to Meranti. [The Vibes via Newswav](https://newswav.com/article/finance-clerk-loses-rm452-000-after-scammer-poses-as-company-boss-on-whatsa-A2608_3nCdAh) · [Bernama via Malay Mail](https://www.malaymail.com/news/malaysia/2026/08/26/whatsapp-boss-scam-leaves-terengganu-car-dealership-rm452000-poorer/232682)

### Second scene — the judge edits a supplier payment

Use these two states of the same request. Names, numbers and amounts are synthetic.

| | First review | Same request after an edit |
|---|---|---|
| Channel and sender | WhatsApp · Aina, the supplier's accounts contact on file | The sender and channel stay the same. |
| Incoming message | “Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841.” | The judge changes **7841** to **7847** in the original message and submits it for checking. |
| Company record | Meranti Office Supply · Maybank · account ending **7841** · usual payment RM1,000–6,000. No previous payment references INV-1048. | The saved account still ends in **7841**. |
| Decision | **Checks passed** · ACT | **Verify account change** · ASK |
| Next action | **Approve request**. After approval, the action becomes **Release demo payment**. | **Awaiting supplier verification**. Show the supplier’s saved contact and the reply deadline from `challenge.expires_at`. |
| Why | The full destination matches the supplier record and RM4,800 is in its usual range. | If the old revision was approved, show **Approval removed · account changed from …7841 to …7847**. |

Design the change so a judge at the back of the room can spot the discrepancy and explain the next action. Put the source quotation and the company record in view together. The editable synthetic message contains the full account. The comparison card masks all but the last four digits. Use text as well as colour to distinguish statuses. A changed digit outside the visible suffix still needs an explicit “Account changed” message. Nurs and Olzhas own layout, typography, colour and motion.

## What happens next

When screening produces an eligible ASK, the agent creates a single-use code valid for 15 minutes and addresses the request to an independent contact from the directory. Sender comparison recognizes telephone URIs, WhatsApp phone identifiers and formatted numbers. If a supplied identity cannot be parsed, the request stays on hold. When sender metadata is absent, WhatsApp and SMS requests can use only a saved email address, and email requests can use only a saved phone. A paper invoice can use either saved contact. For invoices received electronically, select the delivery channel. The bookkeeper sees the saved contact and the reply deadline. In **Mocked recipient inbox**, the supplier or owner sees the payee, bank, full account and amount. One click on **Confirm details** or **Deny details** returns the answer with its code. The agent initiates the check, the recipient supplies the evidence, and the bookkeeper approves each eligible payment revision.

| Event | What the bookkeeper can see or do |
|---|---|
| Supplier confirms a change | Update the supplier’s active bank and full account, record the verification and recheck all rules. A later payment to that destination shows the verification date and reuse count. |
| Supplier denies a change or stays silent | Denial blocks the exact supplier, bank and full account until an independently verified correction. Silence keeps the request on hold. After expiry, resubmitting the same revision requests a fresh code if verification is still required. Each incorrect six-digit reply is audited without the code. Five wrong replies lock verification and edits for that request until the original expiry. If the incoming sender is the only saved contact, the request stays on hold for independent verification. |
| A legitimate instruction names a new payee | Route the check to the owner’s saved contact. Confirmation records the payee, bank, full account, verification source, time and rolling 24-hour ceiling. Each eligible saved invoice reserves its amount. Earlier reservations and releases in the last 24 hours reduce the remaining allowance. Exceeding it or changing the destination requires a fresh owner reply. Silence leaves the request on hold. |
| Owner denies the details | A denial for a new payee blocks the same name, bank and full account on edits and future requests. A fresh owner correction can establish trust. For a registered payee, denial of a proposed destination blocks that destination. Denying an instruction that used the account already on file blocks that instruction only. |
| Request is reopened | Show its latest revision, current decision and the event that changed its next action. An approved request awaiting release stays accessible in **Needs action**. |
| Model is slow or unavailable | While checking, disable approval and release. An unverified result leaves the request on hold with a reason and a retry action. If using cached extraction for an exact seeded input and matching extraction configuration, always label it **Replayed**. Always evaluate current policy and company records. |
| Bookkeeper rejects a pending request | Close it as read-only, keep the reason and revision in its history, and remove it from **Needs action**. A hard block permits rejection or escalation only. |
| Simulated release succeeds | Show **Demo payment released**, amount, destination and revision in history. The closed request is read-only. A later payment or correction starts a new request. |

## How the decision is made

```mermaid
flowchart LR
    UI["React / Vite"] --> API["FastAPI"]
    API --> LLM["Tool-free field extraction"]
    LLM --> Rules["Python validation and payment rules"]
    DB[("PostgreSQL")] --> Rules
    Rules --> API
    API --> DB
    API --> UI
```

- **Extract.** The model receives the source message and channel. It returns typed fields and the text that supports them. Python checks that values occur in the source, that account and amount belong to the same instruction, and that the destination matches the named supplier. Missing or ambiguous evidence requires review.
- **Decide.** Rules produce ACT, ASK or BLOCK with reasons. Apply the sender checks below alongside the payment rules. Independent hard blocks take precedence. Two or more distinct instructions to the same unverified bank and account, or the same new payee, trigger BLOCK when their rolling 24-hour total exceeds RM50,000. Each saved request contributes its current revision. Rejected and duplicate instructions do not count. A one-off screen checks the existing workspace window without adding a payment. Cross-request sequences have separate PostgreSQL workflow tests. The autonomy controller can require extra review on an otherwise eligible request.
- **Persist.** PostgreSQL holds the supplier's active destination and trusted contact, immutable request revisions, verification events, approval, simulated release and mode history. Source edits create a revision. Confirming a change updates the supplier record and preserves who initiated the challenge, which saved contact received it, the scoped reply and its timestamp.
- **Act.** FastAPI returns the current revision, effective decision, supporting evidence, recent change and available actions. Approve and release are separate server operations. In a short transaction, release rechecks the approved revision, the supplier's current destination and the active mode. A stale action returns a conflict and the UI reloads the request. A retry of a completed release returns its receipt. Model calls run outside database transactions.

**Concurrency check.** Make each challenge single-use and time-limited. Bind it to the recipient and the reviewed revision, supplier record version, previous and proposed bank/account, and trusted contact used. Expired or superseded codes and repeat confirmations return a conflict. A supplier can still deny an outstanding destination change after a parallel confirmation, until expiry or closure. The authenticated denial updates the register and prevents release even if a clerk already approved. A late extraction cannot clear a newer revision. When a verified change replaces a supplier's account, pending requests to the old account return to review. Requests to the newly confirmed account are rechecked against all other rules.

Recompute eligibility from the current revision, register, payment history and mode on read and inside the transaction for approval or release. Simulated release records the invoice as paid atomically. Concurrent releases of two different requests for the same supplier invoice must yield at most one receipt for that invoice. For split totals, count the distinct instructions of each request's current revision. Retried actions return the recorded outcome. Returning the message to an earlier version still requires fresh approval.

### Data and rule coverage

Use the synthetic [company register](../data/company.json) as the starting snapshot. Put the incoming phone number or email in the request’s `sender` field. Store `phone` and `email` on both `suppliers[]` and `staff[]` for the demo. Compare the full normalized contact. A missing contact or lookalike email domain gives **Unknown sender**.

| Sender evidence | Routing |
|---|---|
| Exact directory match | Show the supplier or staff identity. Apply the usual payment checks. A match alone does not change the verdict. |
| Unknown sender announces new supplier bank details | ASK. Use an independent saved supplier contact to verify the change. |
| Unknown sender claims internal authority and instructs payment to a new payee or destination | BLOCK on that first payment instruction. |

Keep account numbers as strings with leading zeros. Spaces, hyphens and grouping dots between digits are display separators. For a recorded denial, BLOCK requires the same supplier, the bank from the directory (including a listed alias), and all account digits. A missing bank, a different bank or missing leading zeros leaves an unresolved match at ASK. A lookalike payee with changed details can independently trigger BLOCK. Resolve the named supplier before comparing its bank and account. Preserve the destination of a historical payment when available. Hold an already-paid invoice for review when its historical destination is unavailable. Treat a uniquely matched paid reference with identical letter and digit groups as the same invoice when checking a changed amount or destination. Changed digit grouping, zero padding or an OCR lookalike requires manual reconciliation.

For each legitimate large payment, add an entry to `approved_orders[]` and include its full, case-sensitive ID in the incoming message. The extractor returns that quote as `fields.order_ref`. The amount check accepts exactly one order with that ID, `status: "open"`, the same `supplier_id` and the exact amount to the sen. In the example below, `48000` means RM48,000. The optional `approved_by` and `date` fields describe the source record.

```json
{"id":"PO-2026-0113","supplier_id":"SUP-01","amount":48000,"approved_by":"STAFF-01","date":"2026-11-28","status":"open"}
```

With matching bank details and the other checks clear, that payment gets ACT. A foreign or paid order, a missing ID or a one-sen mismatch leaves the oversized payment at ASK. An explicit purchase-order reference must match one open order for this supplier and amount even within the usual range. An invalid or unverified reference requires ASK. A valid order clears only the amount check. Simulated release marks the order paid in the same transaction, so a second invoice cannot reuse it.

| Reason to intervene | Expected route |
|---|---|
| New payee, unverified destination, unusual amount, exceptional urgency, exact paid-invoice repeat, incomplete or ambiguous evidence | ASK. Include the specific reason and what can resolve it. |
| Confirmed impersonation, a claimed internal authority from an unlisted contact directing funds to a new destination, a lookalike payee with different details, a changed paid invoice, secrecy or a no-call demand with a payment instruction, or instructions aimed at the screening system | BLOCK. An ordinary supplier change notice from a new number starts at ASK when there is no independent hard block. |
| The message itself claims approval or a callback | The claim never creates a verification event. Ignore it on an otherwise clean request; a claim plus an independent risk hit triggers BLOCK. |
| Optional external checks | Mark any local blocklist, DuitNow or MyInvois fixture **Mocked**. A hit on the mock blocklist blocks the request. |

Apply independent code checks alongside extracted flags. The strongest remaining hit sets the rule verdict. Correcting one reason never clears another. If reviewer feedback is collected, a human must verify it before it becomes a regression case. It cannot change the register, the control mode or the frozen report.

## API contract for the demo clients

**Frozen for the hackathon demo.** `POST /screen` accepts `{channel, sender?, text}` and returns the same `Result` that the bookkeeper reads at `Review.result`. Use `/screen` for a one-off check and `/requests` for a saved review. The field definitions and enum values are published by FastAPI at `/openapi.json` under `components.schemas.Result`.

`Result` contains `status` (screened/unverified), `verdict` (ACT/ASK/BLOCK/null), `method` (model/template), `fields` (verbatim supplier, amount, invoice, bank, account and optional order_ref), `amount_sen`, `supplier` (saved name, bank, full account, phone and email), `sender` (directory status, incoming contact and claimed staff when identified), `reasons: [{code, detail}]` and `next_action`. Fields, amount and supplier can be null. The allowed next actions are `review_for_approval`, `verify_destination`, `manual_review`, `escalate` and `retry`.

A saved `Review` returns `created_at` from the saved request and `released_at` from its release event (UTC, null before release). It contains `id` (string), `revision` (integer), `source` (the request input), `result` (the shared Result), `state` (screened/approved/released/rejected), `challenge` (null or id, role supplier/owner, contact, status pending/confirmed/denied/expired, expires_at), `approval_revision`, `receipt_id`, `available_actions` (edit/approve/release/reject/manual_compare), `verification_reuse_count` (integer or null) and `last_change` (text or null). Enable payment buttons from `available_actions`.

- `POST /requests` accepts the same source as screening and returns Review. `GET /requests/{id}` returns the latest Review. `GET /requests?pending=true` returns an array of active Review records.
- `POST /requests/{id}/edit` accepts `{revision, channel, sender?, text}`. The approve, release and reject routes use the same path pattern and accept `{revision}`. Successful actions return Review. On HTTP 409 reload the current Review.
- In the demo recipient panel only, `GET /demo/inbox/{challenge_id}` supplies the synthetic recipient's `code` and `contact`. `POST /requests/{id}/mock-reply` accepts `{revision, challenge_id, code, answer}` with answer confirm or deny and returns Review. A public challenge includes a boolean `correction` so the UI can resume a pending correction. The bookkeeper never enters the recipient's reply in their workspace.

- `GET /autonomy` returns the current workspace's `mode` (normal/supervised), `reason`, `recovery_requirement`, `correct_runs` and `last_run`. The last run includes the model and policy fingerprints, each control's expected and actual verdict, completeness, and a `simulated` flag. Read this endpoint for the mode indicator.
- `GET /autonomy/history` returns persisted workspace transitions as `[{at, mode, reason}]`, newest first. A new workspace starts with an empty history.
- `GET /evaluation/latest` returns the frozen development run, trial count, revision, model alias, and all three strategies with denominators and verdict matrices. It returns HTTP 404 if a snapshot file is missing.
- `POST /autonomy/control-run` with `{}` runs five live controls, including free-form Malay instructions with expected ACT and BLOCK, and returns the updated status. An incomplete case exposes its failure category when available. With `{"simulate_outage":true}` it records a labelled, simulated outage. Outage simulation and both mock recipient routes require `PAYGUARD_DEMO=1` at startup. A concurrent run returns HTTP 409. A failed measurement records `control_run_error` and switches the workspace to supervised routing.
- When `available_actions` includes `manual_compare`, show the reason `supervised_mode`. Submit the clerk's comparison to `POST /requests/{id}/manual-compare` with `{revision, payee, bank, account, amount_sen}`. The server returns the updated Review and offers approval when the values match. A mismatch returns HTTP 409.

## Autonomy and evidence

An ordinary extraction timeout gets one more attempt with the same eight-second timeout. Control cases keep a single attempt so an unavailable model is visible in the control result. Each request contributes one final outcome. Three consecutive failed ordinary model requests in a rolling five minutes switch new decisions to supervised routing. A successful model extraction clears the failure streak. Template-only invoices do not observe model health. Each failed extraction stays on hold for retry. Existing approvals survive an ordinary model outage and still require the current revision, destination and all payment checks at release. After an incomplete control run or model outage, two consecutive complete, correct **live** control runs on the active configuration restore normal routing. If a control case that should be held gets ACT, supervised mode persists until the cause is fixed and the corrected build passes that case and the full control set. This stricter condition survives an intervening outage. The control runner bypasses the replay cache, records model, prompt, rules and fault setting, and scores the underlying rule verdict before applying the mode. After a successful live control, changing the model, prompt or rules invalidates prior approvals and requires a successful control on the active configuration. A presenter can trigger a run; its result changes the mode automatically. A failed control run immediately revokes outstanding approvals, including during an existing ordinary outage. Recovery cannot revive an approval that the control run revoked.

In supervised mode a clerk can record a manual comparison of payee, account and amount for a revision otherwise eligible for ACT, then approve and release that revision under supervision. Missing evidence, an unresolved callback or a hard block still prevents release.

Evaluate PayGuard, an LLM given the same company data and verdict definitions, and an always-ASK baseline on the same labelled cases. Use the extractor's model for the primary LLM comparison. Restore the same starting register, mode and request history for each independent case and repeat. Test linked split-payment sequences through the saved-request API. The independent case runner measures the initial verdict only. Join grading labels after predictions.

Before the team hands over the sealed examples, freeze the prompts, policy and configuration hashes, model ID, code revision, time and repeat count. Run the sealed batch once against that frozen version in normal mode. Keep sealed inputs out of the case picker, repository, demo logs and public report. Separate open and sealed results, and keep the simulated fault experiment separate from both.

Show **unsafe ACT / cases requiring a hold** beside **unnecessary holds / legitimate cases eligible for ACT**. A genuine account change can correctly require ASK. If the sealed set contains only attacks, the second metric reads **N/A (0 eligible cases)**. With repeat runs, divide erroneous trials by eligible trials and show the number of distinct cases separately. Use measured counts and denominators, label partial runs and describe held-out examples as unseen examples. Any amount shown is simulated.

## Stage handoff

Both verification flows are approved for the demo. The supplier answers the agent’s single-use code request in the **Mocked recipient inbox**. The owner confirms a new payee, bank, full account and rolling 24-hour ceiling in one action. If time runs short, cut automatic reminders and the standalone history screen first.

Open both walkthroughs with the unknown WhatsApp owner and the first RM95,000 instruction. In the three-minute version, hand the judge the Meranti request for the one-digit edit, show the independent reply and re-screen a subsequent request. In the 90-second version, cut after the judge sees the changed account and the verification hold. Rehearse an open Malay or Manglish example and record one complete fallback run. The presenter can reset only the demo workspace to its original register, requests and mode between takes. Preserve the frozen evaluation report.

For the six-minute pitch, connect one sourced Malaysian incident to the clerk's decision, give the judge the edit, and show measured routing and false holds. Have one real Codex change, its test and the actual result ready to show. The demo ends with a simulated release. Pitch timing and submission requirements are in the [event checklist](../AGENTS.md#event).

### Questions from the judges

**What stops the bookkeeper from confirming their own check?** In this demo one presenter can play both people. The separate **Mocked recipient inbox** simulates delivery and a reply. PayGuard checks the saved contact and a one-use code scoped to the request revision, destination and amount. A live deployment would need to deliver that challenge privately to the recipient. Control of the trusted contact is an assumption.

**Does the owner have to approve every payment to a new payee?** The owner verifies the payee and destination and sets a rolling 24-hour ceiling. With RM10,000 available, distinct invoices for RM4,000 and RM4,000 can clear. A third invoice for RM3,000 needs the owner’s confirmation. That exception covers the current invoice and revision only. The bookkeeper still approves each payment. The blocked WhatsApp impersonation in the opening scene is ineligible for this flow.
