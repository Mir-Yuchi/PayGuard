import { useState } from "react";
import { AccountFacts } from "./PaymentFacts";
import { amount, channels, masked } from "./api";
import type { Channel, Source, Review, ManualComparison } from "./api";

export function Editor({ initial, previous, busy, onSave, onCancel }: {
  initial: Source; previous?: Review; busy: boolean; onSave: (source: Source) => void; onCancel?: () => void;
}) {
  const [draft, setDraft] = useState<Source>(initial);
  const revision = previous?.revision;
  const original = previous?.result.fields?.account;
  const start = original ? initial.text.indexOf(original) : -1;
  const prefix = initial.text.slice(0, start);
  const suffix = start >= 0 && original ? initial.text.slice(start + original.length) : "";
  const replacement = start >= 0 && draft.text.startsWith(prefix) && draft.text.endsWith(suffix)
    ? draft.text.slice(prefix.length, draft.text.length - suffix.length) : "";
  const editedAccount = /^[0-9][0-9 -]{2,62}[0-9]$/.test(replacement) ? replacement : null;
  return <article className="editor"><div className="case-line">{previous ? (previous.state === "approved" ? "Approved revision " : "Revision ") + revision : "Bookkeeper workspace"}</div>
    <h1>{revision ? "Edit request" : "New request"}</h1>
    {previous && <p>{previous.state === "approved" ? "Checking a changed source removes approval for this revision." : "Check the edited source to create a new revision."}</p>}
    {previous && editedAccount && original && editedAccount.replace(/[ -]/g, "") !== original.replace(/[ -]/g, "") &&
      <section className="draft-preview"><h3>Changed account in draft</h3><AccountFacts review={previous} account={editedAccount}/></section>}
    <form onSubmit={event => { event.preventDefault(); onSave({ ...draft, sender: draft.sender?.trim() || null }); }}>
      <fieldset disabled={busy}><div className="form-row">
        <label>Channel<select value={draft.channel} onChange={event => setDraft({ ...draft, channel: event.target.value as Channel })}>
          {Object.entries(channels).map(([channel, label]) => <option key={channel} value={channel}>{label}</option>)}
        </select></label>
        <label>Sender <span className="quiet">(optional)</span><input value={draft.sender || ""} maxLength={320} placeholder="Phone number or email" onChange={event => setDraft({ ...draft, sender: event.target.value })}/></label></div>
        <div><label htmlFor="request-source">Original message</label><textarea id="request-source" value={draft.text} autoFocus maxLength={8000} required rows={7} onChange={event => setDraft({ ...draft, text: event.target.value })}/></div>
        <div className="decisions"><button className="primary" disabled={!draft.text.trim()}>{busy ? "Checking…" : revision ? "Check changes" : "Check request"}</button>
          {onCancel && <button type="button" className="secondary" onClick={onCancel}>Cancel</button>}</div>
      </fieldset>
    </form></article>;
}

export function CompareForm({ review, busy, onSave, onCancel }: {
  review: Review;
  busy: boolean; onSave: (comparison: ManualComparison) => void; onCancel: () => void;
}) {
  const fields = review.result.fields;
  return <article className="editor manual-review"><h1>Manual review required</h1>
    <dl className="facts"><div className="fact"><dt>Requested amount</dt><dd>{amount(review)}</dd></div>
      <div className="fact"><dt>Payee</dt><dd>{fields?.supplier || "Unavailable"}</dd></div>
      <div className="fact"><dt>Destination</dt><dd>{masked(fields?.account) || "Unavailable"}</dd></div></dl>
    <div className="control-grid"><section className="workflow-panel"><h2>Source instruction</h2>
      <p>{review.source.text}</p><p>{channels[review.source.channel]} · {review.source.sender || "Unknown sender"}</p>
      <h3>Company record</h3><p>{review.result.supplier?.name}</p><p>{review.result.supplier?.bank} {review.result.supplier?.account}</p>
    </section><section className="workflow-panel"><h2>Manual comparison</h2>
    <p>Enter the payee, bank, full account and amount you checked against the company record.</p>
    <form onSubmit={event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      const sen = Math.round(Number(values.get("amount")) * 100);
      onSave({ payee: String(values.get("payee")), bank: String(values.get("bank")), account: String(values.get("account")), amount_sen: sen });
    }}><fieldset disabled={busy}>
      <label>Payee<input name="payee" maxLength={200} required/></label><label>Bank<input name="bank" maxLength={200} required/></label>
      <label>Full account<input name="account" maxLength={64} required/></label><label>Amount in RM<input name="amount" type="number" inputMode="decimal" min="0.01" max="90071992547409" step="0.01" required/></label>
      <div className="decisions"><button className="primary">Record comparison</button><button type="button" className="secondary" onClick={onCancel}>Cancel</button></div>
    </fieldset></form></section></div></article>;
}
