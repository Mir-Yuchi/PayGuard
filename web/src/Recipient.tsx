import { amount, time } from "./api";
import type { Inbox, Review } from "./api";
import { AccountDigits } from "./PaymentFacts";

export function Recipient({ review, inbox, busy, onReply, onReturn }: {
  review: Review; inbox: Inbox; busy: boolean; onReply: (answer: "confirm" | "deny") => void; onReturn: () => void;
}) {
  const challenge = review.challenge;
  if (!challenge) return null;
  const { fields, supplier } = review.result;
  const role = challenge.role === "supplier" ? "Supplier" : "Owner";
  return <article className="recipient">
    <header className="recipient-header">
      <h1>Email from PayGuard to <span className="recipient-address">{inbox.contact}</span></h1>
      <button className="link" disabled={busy} onClick={onReturn}>Back to bookkeeper</button>
    </header>
    <div className="mail">
      <p className="recipient-role">{role} reply simulation</p>
      <h2>Verify this {challenge.role === "supplier" ? "account change" : "payee"}</h2>
      <dl className="mail-meta"><dt>Reply due</dt><dd>{time(challenge.expires_at)}</dd></dl>
      <p>Confirm or deny the exact payment details below.</p>
      <dl className="scope">
        <dt>Payee</dt><dd>{fields?.supplier || "Unverified"}</dd>
        <dt>Bank</dt><dd>{fields?.bank || "Unverified"}</dd>
        <dt>Full account</dt><dd className="recipient-value money"><AccountDigits account={fields?.account} compare={supplier?.account}/></dd>
        <dt>Amount</dt><dd className="recipient-value money">{amount(review)}</dd>
      </dl>
      <div className="decisions"><button className="primary" disabled={busy} onClick={() => onReply("confirm")}>Confirm details</button>
        <button className="secondary" disabled={busy} onClick={() => onReply("deny")}>Deny details</button></div>
    </div>
  </article>;
}
