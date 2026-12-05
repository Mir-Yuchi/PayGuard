import { useState } from "react";
import { amount, channels, masked, money, time, title, verdict } from "./api";
import type { Action, Review } from "./api";

const nextStep: Record<string, string> = {
  review_for_approval: "A bookkeeper must approve this revision before simulated release.",
  verify_destination: "Verify the proposed destination through the saved contact.",
  manual_review: "Review the evidence before proceeding.",
  escalate: "Refer this request to the owner through an independent contact.",
  retry: "Review the source and retry screening when the service is available.",
};
function Status({ review }: { review: Review }) {
  const { state, result } = review;
  const text = state === "released" ? "Released" : state === "approved" ? "Approved"
    : state === "rejected" ? "Closed" : result.verdict === "BLOCK" ? "Blocked"
    : result.verdict === "ASK" ? "On hold" : result.verdict === "ACT" ? "Eligible" : "Unverified";
  return <span className="status"><i aria-hidden="true"/>{text}{state === "screened" && result.verdict && <> · {result.verdict}</>}</span>;
}
function Comparison({ review }: { review: Review }) {
  const { fields, supplier, reasons } = review.result;
  const changed = reasons.some(r => r.code === "destination_changed");
  const range = supplier?.amount_min != null && supplier?.amount_max != null
    ? money(Number(supplier.amount_min)) + " – " + money(Number(supplier.amount_max)) : "—";
  const claimed = review.result.sender.claimed_staff;
  return <section className="evidence section">
    <div className="section-heading"><h2>Company record</h2><span className="quiet">Directory comparison</span></div>
    {claimed && <div className="owner-contact"><b>{claimed.name} on file</b>
      <span>{[claimed.phone, claimed.email].filter(Boolean).join("  /  ") || "No saved contact"}</span></div>}
    <table><thead><tr><th scope="col">Detail</th><th scope="col">In request</th><th scope="col">On file</th></tr></thead><tbody>
      <tr><th scope="row">Payee</th><td>{fields?.supplier || "Unverified"}</td><td>{supplier?.name || "No match"}</td></tr>
      <tr><th scope="row">Bank</th><td>{fields?.bank || "—"}</td><td>{supplier?.bank || "—"}</td></tr>
      <tr className={changed ? "changed" : ""}><th scope="row">Account</th>
        <td>{masked(fields?.account)}{changed && <small>Changed</small>}</td><td>{masked(supplier?.account)}</td></tr>
      <tr><th scope="row">Amount</th><td>{amount(review)}</td><td>{range}</td></tr>
    </tbody></table>
    {fields?.invoice && <div className="footnote">Invoice <b>{fields.invoice}</b>{fields.order_ref && <> · Purchase order <b>{fields.order_ref}</b></>}</div>}
    {supplier?.verified_at && <p className="footnote">Destination verified by {supplier.verification_source || "saved contact"} on <b>{time(supplier.verified_at)}</b>.
      {supplier.trust_ceiling_sen != null && <> Verified up to <b>{money(supplier.trust_ceiling_sen / 100)}</b>.</>}</p>}
    {review.verification_reuse_count != null && <p className="footnote">Subsequent requests cleared using this verification: <b>{review.verification_reuse_count}</b>.</p>}
  </section>;
}
export function ReviewView({ review, busy, onEdit, onAction, onInbox, onRefresh, onCopy }: {
  review: Review; busy: boolean; onEdit: () => void; onAction: (a: Action) => void;
  onInbox: () => void; onRefresh: () => void; onCopy: () => void;
}) {
  const { result, source, challenge, available_actions: actions } = review;
  const [escalation, setEscalation] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const closed = review.state === "released" || review.state === "rejected";
  const tone = closed ? "closed" : result.verdict || "unknown";
  const claim = result.sender.claimed_staff;
  const next = closed ? review.state === "released" ? "The simulated release is recorded for this revision." : "This revision is closed."
    : review.state === "approved" ? "The approved revision is ready for simulated release."
    : challenge?.status === "pending" ? "Waiting for an independent reply from the saved contact." : nextStep[result.next_action];
  return <article className={'dossier tone-' + tone}>
    <div className="case-line"><span>Request review <em>/</em> <strong>Revision {review.revision}</strong></span>
      <button className="link" disabled={busy} onClick={onRefresh}>Refresh</button></div>
    <header className="decision">
      <div className="decision-top"><Status review={review}/><span className="amount-label">Amount in message</span></div>
      <div className="decision-title"><h1>{verdict(review)}</h1><strong className="amount">{amount(review)}</strong></div>
      <p>{next}</p>
      {review.receipt_id && <p>Receipt <b>{review.receipt_id}</b></p>}
      <div className="decisions">
        {actions.includes("approve") && <button className="primary" disabled={busy} onClick={() => onAction("approve")}>Approve request</button>}
        {actions.includes("release") && <button className="primary" disabled={busy} onClick={() => onAction("release")}>Release demo payment</button>}
        {result.next_action === "escalate" && !closed && <button className="primary" aria-expanded={escalation} onClick={() => setEscalation(!escalation)}>Escalation contact</button>}
        {actions.includes("reject") && !rejecting && <button className="secondary" disabled={busy} onClick={() => setRejecting(true)}>Reject request</button>}
        {rejecting && !closed && <><button className="danger" disabled={busy} onClick={() => onAction("reject")}>Confirm rejection</button>
          <button className="secondary" disabled={busy} onClick={() => setRejecting(false)}>Cancel</button></>}
        {closed && <button className="secondary" onClick={onCopy}>Use as new request</button>}
      </div>
      {escalation && <div className="escalation"><b>{claim ? claim.name + " · company directory" : "Independent verification"}</b>
        <p>{[claim?.phone, claim?.email].filter(Boolean).join("  /  ") || "Refer to your company’s independent escalation contact."}</p></div>}
    </header>
    {review.last_change && <div className="change"><b>Latest change</b> {review.last_change}</div>}
    <section className="source section">
      <div className="section-heading"><h2>Incoming message</h2>{actions.includes("edit") && <button disabled={busy} className="link" onClick={onEdit}>Edit request</button>}</div>
      <div className="source-meta"><span className="channel">{channels[source.channel]}</span><b>{source.sender || "Sender not provided"}</b>
        <span className={result.sender.status === "unknown" ? "unlisted" : "quiet"}>{result.sender.status === "unknown" ? "Unknown sender" : result.sender.name}</span></div>
      <div className="messages">{source.text.split(/\n+/).filter(Boolean).map((line, i) => <blockquote key={i}>{line}</blockquote>)}</div>
    </section>
    {challenge && <section className="challenge section">
      <div className="section-heading"><h2>{challenge.role === "owner" ? "Owner" : "Supplier"} verification</h2>
        <span className="status">{challenge.status}</span></div>
      <p>{challenge.contact} <span className="quiet">· saved {challenge.role} contact</span></p>
      {challenge.status === "pending" && <><p className="quiet">Reply due {time(challenge.expires_at)}</p>
        <button className="secondary" onClick={onInbox} disabled={busy}>Open demo recipient inbox</button></>}
    </section>}
    <Comparison review={review}/>
    <section className="section checks"><div className="section-heading"><h2>Decision evidence</h2><span className="quiet">{result.method === "template" ? "Template extraction" : "Model extraction"}</span></div>
      {result.reasons.map((reason, i) => <div className="finding" key={i}><i aria-hidden="true"/><span>{reason.detail}</span></div>)}
    </section>
    <div className="case-footer"><span>{title(review)}</span><span>Request {review.id}</span></div>
  </article>;
}
