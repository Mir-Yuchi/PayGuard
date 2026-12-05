import { useState } from "react";
import { channels } from "./api";
import type { Channel, Source } from "./api";

export function Editor({ initial, revision, busy, onSave, onCancel }: {
  initial: Source; revision?: number; busy: boolean; onSave: (source: Source) => void; onCancel?: () => void;
}) {
  const [draft, setDraft] = useState<Source>(initial);
  return <article className="editor"><div className="case-line">Bookkeeper workspace</div>
    <h1>{revision ? "Edit request" : "New request"}</h1>
    {revision && <p>Checking changes creates a new revision and removes any previous approval.</p>}
    <form onSubmit={event => { event.preventDefault(); onSave({ ...draft, sender: draft.sender?.trim() || null }); }}>
      <fieldset disabled={busy}><div className="form-row">
        <label>Channel<select value={draft.channel} onChange={event => setDraft({ ...draft, channel: event.target.value as Channel })}>
          {Object.entries(channels).map(([channel, label]) => <option key={channel} value={channel}>{label}</option>)}
        </select></label>
        <label>Sender <span className="quiet">(optional)</span><input value={draft.sender || ""} maxLength={320} placeholder="Phone number or email" onChange={event => setDraft({ ...draft, sender: event.target.value })}/></label></div>
        <label>Original message<textarea value={draft.text} autoFocus maxLength={8000} required rows={7} onChange={event => setDraft({ ...draft, text: event.target.value })}/></label>
        <div className="decisions"><button className="primary" disabled={!draft.text.trim()}>{busy ? "Checking…" : revision ? "Check changes" : "Check request"}</button>
          {onCancel && <button type="button" className="secondary" onClick={onCancel}>Cancel</button>}</div>
      </fieldset>
    </form></article>;
}
