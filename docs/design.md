# PayGuard — payment review

Architecture and UI brief for Mir, Nurs and Olzhas · 5 December 2026

## What the bookkeeper sees

A Malaysian SME bookkeeper opens a payment request and decides what to do before money leaves the company. The home screen is one request. A short **Needs action** list lets the bookkeeper leave to make a call, check another request and return. Each entry shows the supplier, amount and what it is waiting for. A full inbox would add a selection step to every demo.

**New request** accepts a pasted message and its channel. An open example can fill the same form. **Edit request** keeps the current request ID. It remains available after approval until release. While editing, offer **Check changes** and **Cancel** and disable release in that view. Cancel restores the saved view. Submitting changed source immediately invalidates the old approval, starts a pending revision and disables release on the server while checks run.

**Start the design with these two frames.** The figures below are fictional sample copy. The team's synthetic data will supply the demo records.

| | First review | Same request after an edit |
|---|---|---|
| Channel and sender | WhatsApp · Aina, the supplier's accounts contact on file | The sender and channel stay the same. |
| Incoming message | “Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841.” | The judge changes **7841** to **7847** in the original message and submits it for checking. |
| Company record | Meranti Office Supply · Maybank · account ending **7841** · usual payment RM1,000–6,000. No previous payment references INV-1048. | The saved account still ends in **7841**. |
| Decision | **Checks passed** · ACT | **Verify account change** · ASK |
| Next action | **Approve request**. After approval, the action becomes **Release demo payment**. | **Record callback**. Show the supplier's existing contact and where it came from. |
| Why | The full destination matches the supplier record and RM4,800 is in its usual range. | If the old revision was approved, show **Approval removed · account changed from …7841 to …7847**. |

Design the change so a judge at the back of the room can spot the discrepancy and explain the next action. Put the source quotation and the company record in view together. The editable synthetic message contains the full account. The comparison card masks all but the last four digits. Use text as well as colour to distinguish statuses. A changed digit outside the visible suffix still needs an explicit “Account changed” message. Nurs and Olzhas own layout, typography, colour and motion.

## What happens next

| Event | What the bookkeeper can see or do |
|---|---|
| Supplier confirms the change on a call to the number already on file | Record a simulated call and activate the new bank and account for this supplier. Run the checks again. The same bookkeeper can approve this revision when all checks pass. Future payments to the active destination skip this callback. |
| Supplier denies the change / nobody answers | Denial blocks this request and future requests for the same supplier ID, bank and full account. Only a documented correction verified independently through the contact on file lifts that denial. Recheck every other rule after correction. No answer keeps it in **Needs action** with “Awaiting callback”. The existing supplier destination stays active in both cases. Without a trusted contact, omit **Record callback**, keep the hold and refer the bookkeeper to the finance owner for independent verification. |
| A request claims to come from the owner and names a new payee | For the short stage example, use a listed sender with an unfamiliar payee and no other hard block. Call the owner via the company directory. Record a denial and reject the request, or record no answer and return to the pending list. An owner's confirmation of the instruction still leaves any unverified payee or account on hold. |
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
- **Decide.** Rules produce ACT, ASK or BLOCK with reasons. A new sender reporting a change of account needs an independent callback even if the message sounds routine. Independent hard blocks take precedence. For example, two or more distinct instructions to the same unverified destination or new payee in a rolling 24 hours trigger BLOCK when their total exceeds RM50,000. Exclude rejected instructions and repeated processing. The autonomy controller can require extra review on an otherwise eligible request.
- **Persist.** PostgreSQL holds the supplier's active destination and trusted contact, immutable request revisions, verification events, approval, simulated release and mode history. Source edits create a revision. Confirming a change updates the supplier record and preserves who called which contact, when and with what result.
- **Act.** FastAPI returns the current revision, effective decision, supporting evidence, recent change and available actions. Approve and release are separate server operations. In a short transaction, release rechecks the approved revision, the supplier's current destination and the active mode. A stale action returns a conflict and the UI reloads the request. A retry of a completed release returns its receipt. Model calls run outside database transactions.

**Concurrency check.** Bind a callback to the reviewed revision, supplier record version, previous and proposed bank/account, and trusted contact used. A late callback is logged against its original revision and returns a conflict. It cannot change the register. A late extraction cannot clear a newer revision. When a verified change replaces a supplier's account, pending requests to the old account return to review. Requests to the newly confirmed account are rechecked against all other rules.

Recompute eligibility from the current revision, register, payment history and mode on read and inside the transaction for approval or release. Simulated release records the invoice as paid atomically. Concurrent releases of two different requests for the same supplier invoice must yield at most one receipt for that invoice. For split totals, count the distinct instructions of each request's current revision. Retried actions return the recorded outcome. Returning the message to an earlier version still requires fresh approval.

### Data and rule coverage

The starting register is `company.json`. Keep account numbers as strings with leading zeros and convert RM to integer sen for comparison. Resolve the named supplier before checking its bank and account. A destination belonging to another supplier cannot satisfy that check. Preserve the destination used at the time of a historical payment when available. If an old invoice has no reliable destination history, hold it for review.

| Reason to intervene | Expected route |
|---|---|
| New payee, unverified destination, unusual amount, exceptional urgency, exact paid-invoice repeat, incomplete or ambiguous evidence | ASK. Include the specific reason and what can resolve it. |
| Confirmed impersonation, a claimed internal authority from an unlisted contact directing funds to a new destination, a lookalike payee with different details, a changed paid invoice, split over the cap, secrecy or a no-call demand with a payment instruction, or instructions aimed at the screening system | BLOCK. An ordinary supplier change notice from a new number starts at ASK when there is no independent hard block. |
| The message itself claims approval or a callback | The claim never creates a verification event. Ignore it on an otherwise clean request; a claim plus an independent risk hit triggers BLOCK. |
| Optional external checks | Mark any local blocklist, DuitNow or MyInvois fixture **Mocked**. A hit on the mock blocklist blocks the request. |

Apply independent code checks alongside extracted flags. The strongest remaining hit sets the rule verdict. Correcting one reason never clears another. If reviewer feedback is collected, a human must verify it before it becomes a regression case. It cannot change the register, the control mode or the frozen report.

## Autonomy and evidence

During an outage, requests missing a valid extraction stay on hold for retry. A clerk can continue manual checks on requests that already have valid evidence. After an incomplete control run or model outage, two consecutive complete, correct **live** control runs on the active configuration restore normal routing. If a control case that should be held gets ACT, supervised mode persists until the cause is fixed and the corrected build passes that case and the full control set. This stricter condition survives an intervening outage. The control runner bypasses the replay cache, records model, prompt, rules and fault setting, and scores the underlying rule verdict before applying the mode. A presenter can trigger a run; its result changes the mode automatically. On demotion, invalidate outstanding automatic-path approvals. Recovery cannot revive them.

In supervised mode a clerk can record a manual comparison of payee, account and amount for a revision otherwise eligible for ACT, then approve and release that revision under supervision. Missing evidence, an unresolved callback or a hard block still prevents release.

Evaluate PayGuard, an LLM given the same company data and verdict definitions, and an always-ASK baseline on the same labelled cases. Use the extractor's model for the primary LLM comparison. Restore the same starting register, mode and request history for each independent case and repeat. An explicitly linked sequence keeps its own history for the split-payment check. Join grading labels after predictions.

Before the team hands over the sealed examples, freeze the prompts, policy and configuration hashes, model ID, code revision, time and repeat count. Run the sealed batch once against that frozen version in normal mode. Keep sealed inputs out of the case picker, repository, demo logs and public report. Separate open and sealed results, and keep the simulated fault experiment separate from both.

Show **unsafe ACT / cases requiring a hold** beside **unnecessary holds / legitimate cases eligible for ACT**. A genuine account change can correctly require ASK. If the sealed set contains only attacks, the second metric reads **N/A (0 eligible cases)**. With repeat runs, divide erroneous trials by eligible trials and show the number of distinct cases separately. Use measured counts and denominators, label partial runs and describe held-out examples as unseen examples. Any amount shown is simulated.

## Stage handoff

Use the editable supplier request for the three-minute walkthrough. Keep the seeded owner request ready for a short cut. Rehearse an open Malay or Manglish example and record one complete fallback run. The presenter can reset only the demo workspace to its original register, requests and mode between takes. Preserve the frozen evaluation report.

For the six-minute pitch, connect one sourced Malaysian incident to the clerk's decision, give the judge the edit, and show measured routing and false holds. Have one real Codex change, its test and the actual result ready to show. The demo ends with a simulated release. Pitch timing and submission requirements are in the [event checklist](../AGENTS.md#event).
