# PayGuard — payment review

Architecture and UI brief for Mir, Nurs and Olzhas · 5 December 2026

## What the bookkeeper sees

A Malaysian SME bookkeeper opens a payment request and decides what to do before money leaves the company. The home screen is one request. A short **Needs action** list lets the bookkeeper leave a request awaiting independent verification, check another request and return. Each entry shows the supplier, amount and what it is waiting for. A full inbox would add a selection step to every demo.

**New request** accepts a pasted message, its channel and its sender (phone number or email from the channel). Show missing sender metadata as unknown. An open example can fill the same form. **Edit request** keeps the current request ID. It remains available after approval until release. While editing, offer **Check changes** and **Cancel** and disable release in that view. Cancel restores the saved view. Submitting changed source immediately invalidates the old approval, starts a pending revision and disables release on the server while checks run.

### Opening frame — a WhatsApp from the “owner”

Use fictional names and destinations throughout. Show a two-message thread from a new number signed by the fictional owner, Farid. First he asks for the company balance. Show **Unknown sender** and no payment or release action. The next message instructs the clerk to transfer RM95,000 to a new payee. Show **Blocked · possible owner impersonation** at this first transfer. Keep the claimed identity, incoming number, owner's saved contact and unregistered destination visible together. Available actions are escalation and rejection. Checking the owner's identity never releases this blocked revision.

In the historical Kuala Terengganu case, the first transfer was followed by RM212,000 and RM145,000, totalling RM452,000 in about two hours. A further RM235,000 was requested the next day. The reports differ on the number of recipient accounts. Say “two or three new accounts”. These later amounts belong to the pitch timeline. The demo stops at RM95,000. [Bernama via Malay Mail](https://www.malaymail.com/amp/news/malaysia/2026/08/26/whatsapp-boss-scam-leaves-terengganu-car-dealership-rm452000-poorer/232682)

### Second scene — the judge edits a supplier payment

Use these two states of the same request. Names, numbers and amounts are synthetic.

| | First review | Same request after an edit |
|---|---|---|
| Channel and sender | WhatsApp · Aina, the supplier's accounts contact on file | The sender and channel stay the same. |
| Incoming message | “Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841.” | The judge changes **7841** to **7847** in the original message and submits it for checking. |
| Company record | Meranti Office Supply · Maybank · account ending **7841** · usual payment RM1,000–6,000. No previous payment references INV-1048. | The saved account still ends in **7841**. |
| Decision | **Checks passed** · ACT | **Verify account change** · ASK |
| Next action | **Approve request**. After approval, the action becomes **Release demo payment**. | **Awaiting supplier verification**. Show the saved contact, where it came from and when the agent requested a response. |
| Why | The full destination matches the supplier record and RM4,800 is in its usual range. | If the old revision was approved, show **Approval removed · account changed from …7841 to …7847**. |

Design the change so a judge at the back of the room can spot the discrepancy and explain the next action. Put the source quotation and the company record in view together. The editable synthetic message contains the full account. The comparison card masks all but the last four digits. Use text as well as colour to distinguish statuses. A changed digit outside the visible suffix still needs an explicit “Account changed” message. Nurs and Olzhas own layout, typography, colour and motion.

## What happens next

| Event | What the bookkeeper can see or do |
|---|---|
| Supplier verifies the change | The agent opens a one-use challenge on the saved contact with the supplier, bank and full destination. In the separate **Mocked · supplier reply** panel, the recipient confirms or denies that exact change. Confirmation activates it with verification provenance, then rechecks all rules. The same bookkeeper may approve. A later payment shows the verification date and how many later reviews reused that decision. It skips this check. |
| Supplier denies the change / nobody answers | Denial blocks this request and future requests for the exact supplier ID, bank and full account until an independently verified correction. Silence or expiry keeps the hold with an “Awaiting supplier” state. When the message came from the same endpoint as the only saved contact, show escalation for independent verification. The bookkeeper view has no control to confirm a recipient’s reply. |
| A legitimate instruction names a new payee | On an eligible ASK, the agent requests one confirm/deny action from the owner's saved contact. The **Mocked · owner reply** panel shows the payee, bank, full account and amount. Confirmation creates a scoped payee record including the verification event, contact, time and amount ceiling. A later payment within the ceiling to the same destination can pass normal checks. A larger amount or another destination needs verification. A denial blocks; silence keeps the request pending. Each payment still needs human approval. |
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
- **Decide.** Rules produce ACT, ASK or BLOCK with reasons. Use the sender metadata supplied by the channel. Both suppliers and staff may have a phone and email. Compare complete normalized contacts. A similar email domain is unknown. A directory match alone does not change the verdict. An unknown sender announcing an account change gives ASK. An unknown sender claiming an internal role and requesting payment to a new payee gives BLOCK at the first payment instruction. Independent hard blocks take precedence. For example, two or more distinct instructions to the same unverified destination or new payee in a rolling 24 hours trigger BLOCK when their total exceeds RM50,000. Exclude rejected instructions and repeated processing. The autonomy controller can require extra review on an otherwise eligible request.
- **Persist.** PostgreSQL holds the supplier's active destination and trusted contact, immutable request revisions, verification events, approval, simulated release and mode history. Source edits create a revision. Confirming a change updates the supplier record and preserves who initiated the challenge, which saved contact received it, the scoped reply and its timestamp.
- **Act.** FastAPI returns the current revision, effective decision, supporting evidence, recent change and available actions. Approve and release are separate server operations. In a short transaction, release rechecks the approved revision, the supplier's current destination and the active mode. A stale action returns a conflict and the UI reloads the request. A retry of a completed release returns its receipt. Model calls run outside database transactions.

**Concurrency check.** Make each challenge single-use and time-limited. Bind it to the recipient and the reviewed revision, supplier record version, previous and proposed bank/account, and trusted contact used. An expired, replayed or superseded reply is logged against its original revision and returns a conflict. It cannot change the register. A late extraction cannot clear a newer revision. When a verified change replaces a supplier's account, pending requests to the old account return to review. Requests to the newly confirmed account are rechecked against all other rules.

Recompute eligibility from the current revision, register, payment history and mode on read and inside the transaction for approval or release. Simulated release records the invoice as paid atomically. Concurrent releases of two different requests for the same supplier invoice must yield at most one receipt for that invoice. For split totals, count the distinct instructions of each request's current revision. Retried actions return the recorded outcome. Returning the message to an earlier version still requires fresh approval.

### Data and rule coverage

The starting register is `company.json`. Keep account numbers as strings with leading zeros and convert RM to integer sen for comparison. Resolve the named supplier before checking its bank and account. A destination belonging to another supplier cannot satisfy that check. Preserve the destination used at the time of a historical payment when available. If an old invoice has no reliable destination history, hold it for review.

The `approved_orders` list can clear the unusual-amount check. The extractor returns `order_ref` as the exact purchase-order identifier quoted in the message. Match the whole ID, an open order, the same supplier ID and the exact MYR amount in sen. Missing, foreign, paid or mismatched orders leave the amount hold in place. Other rules keep their usual precedence. Consume a matching order atomically on simulated release so it cannot fund a second payment.

```json
{"id":"PO-2026-0113","supplier_id":"SUP-01","amount":48000,"approved_by":"STAFF-01","date":"2026-11-28","status":"open"}
```

| Reason to intervene | Expected route |
|---|---|
| New payee, unverified destination, unusual amount, exceptional urgency, exact paid-invoice repeat, incomplete or ambiguous evidence | ASK. Include the specific reason and what can resolve it. |
| Confirmed impersonation, a claimed internal authority from an unlisted contact directing funds to a new destination, a lookalike payee with different details, a changed paid invoice, split over the cap, secrecy or a no-call demand with a payment instruction, or instructions aimed at the screening system | BLOCK. An ordinary supplier change notice from a new number starts at ASK when there is no independent hard block. |
| The message itself claims approval or a callback | The claim never creates a verification event. Ignore it on an otherwise clean request; a claim plus an independent risk hit triggers BLOCK. |
| Optional external checks | Mark any local blocklist, DuitNow or MyInvois fixture **Mocked**. A hit on the mock blocklist blocks the request. |

Apply independent code checks alongside extracted flags. The strongest remaining hit sets the rule verdict. Correcting one reason never clears another. If reviewer feedback is collected, a human must verify it before it becomes a regression case. It cannot change the register, the control mode or the frozen report.

## API contract for the demo clients

`POST /screen` accepts `{channel, sender?, text}`. The shared `Result` has `status` (screened/unverified), `verdict` (ACT/ASK/BLOCK/null), `method` (model/template), `fields` (verbatim supplier, amount, invoice, bank, account and optional order_ref), `amount_sen`, `supplier` (saved name, bank, full account, phone and email), `sender` (directory status, incoming contact and claimed staff when identified), `reasons: [{code, detail}]` and `next_action`. Fields, amount and supplier can be null. Use reason codes and product copy for the primary action. JSON schema for screening is served at `/openapi.json`.

The following contract is the build target for the stateful workflow. A `Review` response contains `id` (string), `revision` (integer), `source` (the request input), `result` (the shared Result), `state` (screened/approved/released/rejected), `challenge` (null or id, role supplier/owner, contact, status pending/confirmed/denied/expired, expires_at), `approval_revision`, `receipt_id`, `available_actions` (edit/approve/release/reject) and `last_change` (text or null).
- `POST /requests` accepts the same source as screening and returns Review. `GET /requests/{id}` returns the latest Review. `GET /requests?pending=true` returns an array of active Review records.
- `POST /requests/{id}/edit` accepts `{revision, channel, sender?, text}`. The approve, release and reject routes use the same path pattern and accept `{revision}`. Successful actions return Review. On HTTP 409 reload the current Review.
- In the demo recipient panel only, `GET /demo/inbox/{challenge_id}` supplies the synthetic recipient's `code` and `contact`. `POST /requests/{id}/mock-reply` accepts `{revision, challenge_id, code, answer}` with answer confirm or deny and returns Review. The bookkeeper never enters the recipient's reply in their workspace.

## Autonomy and evidence

During an outage, requests missing a valid extraction stay on hold for retry. A clerk can continue manual checks on requests that already have valid evidence. After an incomplete control run or model outage, two consecutive complete, correct **live** control runs on the active configuration restore normal routing. If a control case that should be held gets ACT, supervised mode persists until the cause is fixed and the corrected build passes that case and the full control set. This stricter condition survives an intervening outage. The control runner bypasses the replay cache, records model, prompt, rules and fault setting, and scores the underlying rule verdict before applying the mode. A presenter can trigger a run; its result changes the mode automatically. On demotion, invalidate outstanding automatic-path approvals. Recovery cannot revive them.

In supervised mode a clerk can record a manual comparison of payee, account and amount for a revision otherwise eligible for ACT, then approve and release that revision under supervision. Missing evidence, an unresolved callback or a hard block still prevents release.

Evaluate PayGuard, an LLM given the same company data and verdict definitions, and an always-ASK baseline on the same labelled cases. Use the extractor's model for the primary LLM comparison. Restore the same starting register, mode and request history for each independent case and repeat. An explicitly linked sequence keeps its own history for the split-payment check. Join grading labels after predictions.

Before the team hands over the sealed examples, freeze the prompts, policy and configuration hashes, model ID, code revision, time and repeat count. Run the sealed batch once against that frozen version in normal mode. Keep sealed inputs out of the case picker, repository, demo logs and public report. Separate open and sealed results, and keep the simulated fault experiment separate from both.

Show **unsafe ACT / cases requiring a hold** beside **unnecessary holds / legitimate cases eligible for ACT**. A genuine account change can correctly require ASK. If the sealed set contains only attacks, the second metric reads **N/A (0 eligible cases)**. With repeat runs, divide erroneous trials by eligible trials and show the number of distinct cases separately. Use measured counts and denominators, label partial runs and describe held-out examples as unseen examples. Any amount shown is simulated.

## Stage handoff

Open both walkthroughs with the unknown WhatsApp owner and the first RM95,000 instruction. In the three-minute version, hand the judge the Meranti request for the one-digit edit, show the independent reply and re-screen a subsequent request. In the 90-second version, cut after the judge sees the changed account and the verification hold. Rehearse an open Malay or Manglish example and record one complete fallback run. The presenter can reset only the demo workspace to its original register, requests and mode between takes. Preserve the frozen evaluation report.

For the six-minute pitch, connect one sourced Malaysian incident to the clerk's decision, give the judge the edit, and show measured routing and false holds. Have one real Codex change, its test and the actual result ready to show. The demo ends with a simulated release. Pitch timing and submission requirements are in the [event checklist](../AGENTS.md#event).

### Questions from the judges

**What stops the bookkeeper from confirming their own check?** In this demo one presenter can play both people. The separate **Mocked recipient inbox** simulates delivery and a reply. PayGuard checks the saved contact and a one-use code scoped to the request revision, destination and amount. A live deployment would need to deliver that challenge privately to the recipient. Control of the trusted contact is an assumption.

**Does the owner have to approve every payment to a new payee?** The owner verifies the payee, bank, full account and per-payment ceiling once. With a ceiling of RM4,800, a later RM4,000 payment to that destination can pass the other checks. RM4,800.01 requires fresh verification. Several smaller payments can together exceed that ceiling. The bookkeeper still approves each payment. The blocked WhatsApp impersonation in the opening scene is ineligible for this flow.
