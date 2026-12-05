import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/dm-sans/wght.css";
import "./style.css";
import { api, ApiError, amount, examples, pathFor, title, verdict } from "./api";
import type { Action, Inbox, Review, Source } from "./api";
import { Editor } from "./Editor";
import { Recipient } from "./Recipient";
import { ReviewView } from "./ReviewView";

const blank: Source = { channel: "whatsapp", text: "" };
const listPath = "/requests?pending=true";
const readSelected = () => new URLSearchParams(location.search).get("request");
type Form = { source: Source; editing: boolean; key: number };
function App() {
  const [pending, setPending] = useState<Review[]>([]);
  const [current, setCurrent] = useState<Review | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [queueError, setQueueError] = useState(false);
  const [queueOpen, setQueueOpen] = useState(false);

  function show(review: Review) {
    setCurrent(review); setForm(null); setInbox(null); setQueueOpen(false);
    const url = new URL(location.href); url.searchParams.set("request", review.id);
    history.replaceState(null, "", url);
  }
  async function refreshList() {
    try { setPending(await api<Review[]>(listPath)); setQueueError(false); }
    catch { setQueueError(true); }
  }
  async function start() {
    setBusy(true); setError("");
    try {
      const reviews = await api<Review[]>(listPath);
      setPending(reviews); setQueueError(false);
      const selected = readSelected();
      if (selected) {
        try { show(await api<Review>("/requests/" + encodeURIComponent(selected))); return; }
        catch (exc) { if (!(exc instanceof ApiError) || exc.status !== 404) throw exc; }
      }
      if (reviews.length) { show(reviews.find(r => r.source.text === examples[0].source.text) || reviews[0]); return; }
      const opening = await api<Review>("/requests", examples[0].source);
      show(opening); await refreshList();
    } catch (exc) { setError((exc as Error).message); }
    finally { setBusy(false); }
  }
  useEffect(() => { void start(); }, []);
  async function run(task: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await task(); }
    catch (exc) {
      if (exc instanceof ApiError && exc.status === 409 && current) {
        try { show(await api<Review>(pathFor(current))); await refreshList(); }
        catch { setInbox(null); setForm(null); setCurrent(null); }
        setError("This request changed or the action expired. Review its current state before continuing.");
      } else setError((exc as Error).message);
    } finally { setBusy(false); }
  }
  function edit(source: Source, editing = false) {
    setError(""); setInbox(null); setQueueOpen(false); setForm({ source, editing, key: Date.now() });
  }
  function openReview(review: Review) {
    void run(async () => { show(await api<Review>(pathFor(review))); await refreshList(); });
  }
  function submit(source: Source) {
    void run(async () => {
      const review = form?.editing && current
        ? await api<Review>(pathFor(current) + "/edit", { ...source, revision: current.revision })
        : await api<Review>("/requests", source);
      show(review); await refreshList();
    });
  }
  function action(kind: Action) {
    if (!current) return;
    void run(async () => {
      show(await api<Review>(pathFor(current) + "/" + kind, { revision: current.revision }));
      await refreshList();
    });
  }
  function openInbox() {
    if (!current?.challenge) return;
    const id = current.challenge.id;
    void run(async () => setInbox(await api<Inbox>("/demo/inbox/" + encodeURIComponent(id))));
  }
  function reply(answer: "confirm" | "deny") {
    if (!current?.challenge || !inbox) return;
    const payload = { revision: current.revision, challenge_id: current.challenge.id, code: inbox.code, answer };
    void run(async () => { show(await api<Review>(pathFor(current) + "/mock-reply", payload)); await refreshList(); });
  }
  return <><header className="topbar"><div className="topbar-inner"><div className="brand"><i aria-hidden="true"/>PayGuard</div>
    <span className="mode">{inbox ? "Recipient inbox" : "Bookkeeper workspace"}</span>
    <span className="company">Contoh Demo Sdn Bhd</span><button className="queue-toggle" aria-controls="queue" aria-expanded={queueOpen} onClick={() => setQueueOpen(!queueOpen)}>Queue</button></div></header>
    <div className="layout"><aside id="queue" className={"rail" + (queueOpen ? " is-open" : "")}><div className="rail-top"><h2>Work queue</h2>
      <button className="new" disabled={busy || !!inbox} onClick={() => edit(blank)}><span>+</span> New request</button></div>
      <div className="rail-label">Needs action <span>{pending.length}</span></div>
      <nav className="queue" aria-label="Pending requests">
        {pending.map(item => <button key={item.id} disabled={busy || !!inbox} onClick={() => openReview(item)} aria-current={current?.id === item.id && !form ? "page" : undefined}>
          <span className={"dot tone-" + (item.result.verdict || "unknown")}/><span><b>{title(item)}</b><small>{amount(item)} · {verdict(item)}</small></span></button>)}
        {!pending.length && <p className="quiet">{busy ? "Loading requests…" : queueError ? "Queue unavailable" : "No pending requests"}</p>}
        {queueError && <button className="link" disabled={busy} onClick={() => void refreshList()}>Reload queue</button>}
      </nav>
      <div className="rail-label examples-label">Open examples</div>
      <div className="examples">{examples.map(example => <button key={example.label} disabled={busy || !!inbox} onClick={() => edit(example.source)}>
        <b>{example.label}</b><small>{example.note}</small></button>)}</div>
      <p className="demo-note"><span aria-hidden="true"/>Demo workspace<br/>Synthetic data · simulated payments</p>
    </aside>
    <main aria-busy={busy}>{error && <p className="error" role="alert">{error}</p>}
      {form ? <Editor key={form.key} initial={form.source} revision={form.editing ? current?.revision : undefined} busy={busy} onSave={submit} onCancel={current ? () => { setForm(null); setError(""); } : undefined}/>
      : inbox && current ? <Recipient review={current} inbox={inbox} busy={busy} onReply={reply} onReturn={() => { setInbox(null); setError(""); }}/>
      : current ? <ReviewView key={current.id + current.revision + current.state} review={current} busy={busy} onEdit={() => edit(current.source, true)} onAction={action} onRefresh={() => openReview(current)} onInbox={openInbox} onCopy={() => edit(current.source)}/>
      : <section className="empty"><h1>{busy ? "Opening payment review…" : "Open payment review"}</h1>
        {!busy && <button className="primary" onClick={() => void start()}>Retry connection</button>}</section>}
      {busy && current && <div className="progress" role="status">Updating review…</div>}
    </main></div></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
