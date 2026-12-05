import { amount, time } from "./api";
import type { Inbox, Review } from "./api";
export function Recipient({ review, inbox, busy, onReply, onReturn }: {
  review: Review; inbox: Inbox; busy: boolean; onReply: (answer: "confirm" | "deny") => void; onReturn: () => void;
}) {
  const ch = review.challenge;
  if (!ch) return null;
  const fields = review.result.fields;
  return <article className="recipient"><div className="case-line"><span>Mocked recipient inbox</span>
    <button className="link" disabled={busy} onClick={onReturn}>Back to bookkeeper</button></div>
    <div className="mail"><span className="recipient-role">Synthetic {ch.role} reply</span>
      <h1>Verify this {ch.role === "supplier" ? "account change" : "payee"}</h1>
      <div className="mail-meta"><span>Delivered to</span><strong>{inbox.contact}</strong>
        <span>Reply due</span><strong>{time(ch.expires_at)}</strong></div>
      <p>Confirm or deny the exact payment details below.</p>
      <dl className="scope"><dt>Payee</dt><dd>{fields?.supplier || "Unverified"}</dd>
        <dt>Bank</dt><dd>{fields?.bank || "Unverified"}</dd><dt>Full account</dt><dd>{fields?.account || "Unverified"}</dd><dt>Amount</dt><dd>{amount(review)}</dd></dl>
      <div className="decisions"><button className="primary" disabled={busy} onClick={() => onReply("confirm")}>Confirm details</button>
        <button className="danger" disabled={busy} onClick={() => onReply("deny")}>Deny details</button></div>
    </div></article>;
}
