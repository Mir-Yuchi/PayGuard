import { useState, type CSSProperties } from "react";
import { amount, channels, money, time } from "./api";
import type { Action, Review, Source } from "./api";
import { Icon } from "./Icons";
import { canCompare, comparison, destination, explanation, status, tone } from "./payment";
import type { Finding, Tone } from "./payment";
import { AccountFacts, IdentityFacts } from "./PaymentFacts";
import { SourceThread } from "./SourceThread";

const mark = { blocked: "cross", checking: "hold", ready: "check", neutral: "hold" } as const;

function Shield({ state, supervised }: { state: Tone; supervised: boolean }) {
  const outline = "M26 4.5 43.5 10.6v13.2c0 11-7.4 19.4-17.5 23.7C15.9 43.2 8.5 34.8 8.5 23.8V10.6z";
  return <svg className="shield" viewBox="0 0 52 52" aria-hidden="true">
    <path className="shield-fill" d={outline}/>{state === "blocked" && <path className="shield-line" pathLength="1" d={outline}/>}
    <g className="shield-lock">{state === "blocked" ? <>
      <path className="shield-shackle" d="M21.4 25v-3.6a4.6 4.6 0 0 1 9.2 0V25"/>
      <rect className="shield-body" x="18.2" y="24.4" width="15.6" height="11.6" rx="3"/>
    </> : state === "checking" ? <g className="glyph glyph-wait">{supervised ? <path d="M22.5 22v10.5M29.5 22v10.5"/> : <><circle cx="26" cy="27" r="7.4"/><path d="M26 23v4.4l2.8 1.8"/></>}</g> : <use href={"#i-" + mark[state]} x="13" y="13" width="26" height="26" color="var(--v-glyph)"/>}</g>
  </svg>;
}

export function Money({ review, compact = false }: { review: Review; compact?: boolean }) {
  const value = amount(review);
  const myr = /^(?:RM|MYR)\s*/i;
  const number = value.replace(myr, "");
  return <span className={(compact ? "request-amount" : "amount") + " money"} data-length={number.length > 7 ? "long" : undefined}>
    {myr.test(value) && <span className="cur">RM</span>}
    <span className={"amount-figure" + (!value ? " unavailable" : "")}>{!value ? "Amount unavailable" : number}</span>
    {!compact && review.result.verdict && <span className={"amount-lock is-" + tone(review)} aria-hidden="true">
      <Icon name={review.result.verdict === "BLOCK" ? "lock" : mark[tone(review)]}/></span>}
  </span>;
}

function Checks({ rows, state }: { rows: Finding[]; state: Tone }) {
  const heading = { blocked: "Why it is blocked", checking: "What PayGuard checked", ready: "What PayGuard checked", neutral: "Available evidence" }[state];
  return <section className="evidence" aria-labelledby="evidence-title">
    <h3 id="evidence-title" className="section-title">{heading}</h3>
    <ul className="checks">{(state === "blocked" ? rows : [rows[0], rows[2], rows[1]]).map((row, i) => <li className="check" key={row.label} aria-label={row.label}
      data-finding={row.tone} style={{ "--i": i } as CSSProperties}>
      <span className="check-mark" aria-hidden="true"><span className="check-pending"/><span className="check-fail"><Icon name={mark[row.tone]}/></span></span>
      <div className="check-body">{state !== "blocked" && <p className="check-name">{row.label}</p>}
      <dl className="check-pair"><dt>They said</dt><dd className="said">{row.said}</dd>
        <dt>We have</dt><dd className="have">{row.have}</dd></dl></div>
    </li>)}</ul>
  </section>;
}

function Provenance({ review }: { review: Review }) {
  const supplier = review.result.supplier;
  if (!supplier?.verified_at) return null;
  return <div className="provenance">
    <p className="provenance-line"><strong>Account verified by {supplier.verification_source || "saved contact"}</strong> on {time(supplier.verified_at)}.</p>
    {review.verification_reuse_count != null && <p className="provenance-line">Subsequent requests cleared with this verification: <strong>{review.verification_reuse_count}</strong>.</p>}
    {supplier.trust_ceiling_sen != null && <p>Verified up to {money(supplier.trust_ceiling_sen / 100)} per payment.</p>}
  </div>;
}

export function CheckingView({ source, previous }: { source: Source; previous?: Review | null }) {
  return <section className="checking-view" aria-live="polite" aria-busy="true">
    <h2><span className="pending-spin"/> {previous ? previous.state === "approved" ? "Rechecking approved request" : "Rechecking source" : "Checking against your records"}</h2>
    <p className="sender-meta">{[channels[source.channel], source.sender].filter(Boolean).join(", ")}</p>
    <p className="bubble">{source.text}</p>
  </section>;
}

export function ReviewView({ review, busy, onEdit, onAction, onInbox, onRefresh, onRetry, onCopy, onReplay, onBack, backLabel, onControl }: {
  review: Review; busy: boolean; onEdit: () => void; onAction: (a: Action) => void;
  onInbox: () => void; onRefresh: () => void; onRetry: () => void; onCopy: () => void; onReplay: () => void; onBack: () => void; backLabel: string; onControl: (simulate: boolean) => void;
}) {
  const { source, result, challenge, available_actions: actions } = review;
  const [escalation, setEscalation] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const closed = review.state === "released" || review.state === "rejected";
  const claim = result.sender.claimed_staff;
  const rows = comparison(review);
  const pending = challenge?.status === "pending" && !closed;
  const escalate = result.next_action === "escalate" && !closed;
  const state = tone(review);
  const changed = result.reasons.some(r => r.code === "destination_changed" || r.code === "denied_destination");
  const denied = result.reasons.find(r => r.code === "denied_destination");
  const impersonation = result.reasons.some(r => r.code === "possible_impersonation");
  const supervised = result.reasons.some(r => r.code === "supervised_mode");
  const name = result.fields?.supplier || result.supplier?.name;
  return <>
    <header className="detail-head">
      <button className="back" onClick={onBack}><Icon name="back"/>{backLabel}</button>
      <div className="sender"><span className="sender-avatar"><Icon name="person"/></span><div>
        <p className="sender-number">{result.sender.contact || source.sender || "Sender not provided"}</p>
        <p className="sender-meta">{channels[source.channel]}{result.sender.status === "unknown" ? ", not in your contacts" : result.sender.name && ", " + result.sender.name}</p>
      </div></div>
      <button className="replay" aria-label="Replay the verdict" disabled={busy} onClick={onReplay}><Icon name="replay"/>Replay</button>
    </header>
    <div className="detail-grid">
      <div className="decision">
        <div className="ask"><Money review={review}/><p className="payee">{name && "to "}<strong>{name || "Payee unavailable"}</strong>
          <span className="payee-account">{result.fields?.invoice && state !== "blocked" ? "Invoice " + result.fields.invoice : destination(result.fields?.bank, result.fields?.account) || "Destination unavailable"}</span></p></div>
        <section className="verdict" data-state={state} aria-live="polite" aria-labelledby="verdict-title">
          <div className="verdict-fill" aria-hidden="true"/>
          <div className="verdict-pending" aria-hidden="true"><span className="pending-spin"/>Checking against your records</div>
          <div className="verdict-body">
            <div className="verdict-head"><Shield state={state} supervised={supervised}/><h2 id="verdict-title" className="verdict-title">{status(review)}</h2></div>
            <p className="verdict-reason">{explanation(review)}</p>
            {changed && <div className="account-comparison"><h3>{denied ? "Denied destination" : "Verify account change"}</h3><AccountFacts review={review}/></div>}
            {pending && <p className="verdict-status"><span className="wait-spin" aria-hidden="true"/><span>Waiting for the {challenge.role} at <b>{challenge.contact}</b>. Reply due {time(challenge.expires_at)}.</span></p>}
            {result.supplier?.verified_at && <Provenance review={review}/>}
            {state === "blocked" && !closed && <p className="verdict-order">Do not pay.</p>}
            <div className="verdict-actions">
              {rejecting ? <>
                <button className="btn btn-solid" disabled={busy} onClick={() => onAction("reject")}>Confirm rejection</button>
                <button className="btn btn-quiet" disabled={busy} onClick={() => setRejecting(false)}>Cancel</button>
              </> : <>
                {escalate && <button className="btn btn-solid" disabled={busy} aria-expanded={escalation} onClick={() => setEscalation(!escalation)}>Escalate to the owner</button>}
                {result.verdict === null && actions.includes("edit") && <button className="btn btn-solid" disabled={busy} onClick={onRetry}>Retry check</button>}
                {canCompare(review) && <button className="btn btn-solid" disabled={busy} onClick={() => onAction("manual_compare")}>Compare manually</button>}
                {actions.includes("approve") && <button className="btn btn-solid" disabled={busy} onClick={() => onAction("approve")}>Approve request</button>}
                {actions.includes("release") && <button className="btn btn-solid" disabled={busy} onClick={() => onAction("release")}>Release demo payment</button>}
                {state === "ready" && actions.includes("edit") && <button className="btn btn-quiet" onClick={onEdit} disabled={busy}>Edit request</button>}
                {state !== "ready" && actions.includes("reject") && <button className="btn btn-quiet" disabled={busy} onClick={() => setRejecting(true)}>Reject request</button>}
                {closed && <button className="btn btn-solid" onClick={onCopy}>Use as new request</button>}
              </>}
            </div>
            {pending && <p className="verdict-note">Only the saved recipient can confirm these details.</p>}
            {actions.includes("approve") && <p className="verdict-note">Approval and simulated release are separate steps.</p>}
            {escalate && <p className="verdict-note">Reaching {claim?.name || "the owner"} does not release this request.</p>}
          </div>
        </section>
        {supervised && ["screened", "approved"].includes(review.state) && !canCompare(review) && <section className="workflow-panel">
          <h3>{review.state === "approved" ? "Approved under supervision" : "Manual comparison recorded"}</h3>
          <p>{name} · {destination(result.fields?.bank, result.fields?.account, true)} · {amount(review)}</p>
          <p>Revision {review.revision}</p></section>}
        {impersonation && <IdentityFacts review={review}/>}
        {denied && <section className="workflow-panel"><h3>Denied destination record</h3><p>{result.supplier?.name} · {destination(result.fields?.bank, result.fields?.account, true)}</p><p>{denied.detail}</p></section>}
        {escalation && <section className="workflow-panel"><h3>{claim?.name || "Independent escalation contact"}</h3>
          <p>{[claim?.phone, claim?.email].filter(Boolean).join(" · ") || "Use the independent contact in your company directory."}</p></section>}
        {review.receipt_id && <section className="workflow-panel"><h3>Receipt</h3><p>{review.receipt_id}</p>
          <p>{amount(review)} · {destination(result.fields?.bank, result.fields?.account, true)} · Revision {review.revision}</p></section>}
        {review.last_change && !closed && <p className="change">{review.last_change}</p>}
        {pending && <section className="workflow-panel"><h3>Destination check</h3><p>Awaiting {challenge.role} verification</p><p>{challenge.contact} · Reply due {time(challenge.expires_at)}</p></section>}
        {pending && <aside className="demo-panel"><p className="demo-head"><span className="demo-tag">Demo only</span>
          <strong className="demo-title">Mocked {challenge.role} reply</strong></p>
          <p className="demo-hint">Review the payment as the {challenge.role} at {challenge.contact}.</p>
          <div className="demo-actions"><button className="btn-demo" disabled={busy} onClick={onInbox}>Open mock {challenge.role} reply</button></div></aside>}
        {!closed && (supervised || result.supplier?.verified_at) && <aside className="demo-panel">
          <p className="demo-head"><span className="demo-tag">Demo only</span><strong className="demo-title">Control check</strong></p>
          <p className="demo-hint">Run the live controls or simulate a model outage in this workspace.</p>
          <div className="demo-actions"><button disabled={busy} className="btn-demo" onClick={() => onControl(false)}>Run live controls</button>
            <button disabled={busy} className="btn-demo" onClick={() => onControl(true)}>Simulate outage</button></div></aside>}
        {challenge && challenge.status !== "pending" && <p className="change">{challenge.role === "owner" ? "Owner" : "Supplier"} verification {challenge.status} · {challenge.contact}</p>}
      </div>
      <div className="context"><Checks rows={rows} state={state}/>
        <SourceThread rows={rows} review={review} busy={busy} onEdit={state !== "ready" && actions.includes("edit") ? onEdit : undefined}/>
        <details className="details"><summary>Screening evidence</summary>
          <ul>{result.reasons.map((r, i) => <li key={i}>{r.detail}</li>)}</ul>
          <p>{result.method === "template" ? "Template extraction" : result.method === "model" ? "Model extraction" : result.method} · Revision {review.revision}</p>
          <p>Request {review.id}</p>
          {state === "ready" && actions.includes("reject") && <button className="text-action" disabled={busy} onClick={() => { setRejecting(true); document.getElementById("verdict-title")?.scrollIntoView({ block: "center" }); }}>Reject request</button>}
          <button className="text-action" disabled={busy} onClick={onRefresh}>Refresh</button>
        </details>
      </div>
    </div><p className="demo-note">Synthetic demo data</p>
  </>;
}
