import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/geist/wght.css";
import "./style.css";
import { api, ApiError, loadExamples, pathFor } from "./api";
import type { Action, Autonomy, Example, Inbox, ManualComparison, ModeEvent, Review, Source } from "./api";
import { Editor, CompareForm } from "./Editor";
import { Recipient } from "./Recipient";
import { CheckingView, ReviewView } from "./ReviewView";
import { Reports } from "./Reports";
import { ControlRoom } from "./ControlRoom";
import { Connections } from "./Connections";
import { IconLibrary, Icon } from "./Icons";
import { Navigation, RequestList, type Tab } from "./Shell";
import { awaitsVerification, canCompare, destination, tone, verificationRetryLocked } from "./payment";

const blank: Source = { channel: "whatsapp", text: "" };
const listPath = "/requests?pending=false";
type Form = { source: Source; editing: boolean; key: number };

function App() {
  const [reviews, setReviews] = useState<Review[]>([]);
  const [current, setCurrent] = useState<Review | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [comparing, setComparing] = useState(false);
  const [checking, setChecking] = useState<Source | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [queueError, setQueueError] = useState(false);
  const [tab, setTab] = useState<Tab>("Inbox");
  const [phoneList, setPhoneList] = useState(false);
  const [mode, setMode] = useState<Autonomy | null>(null);
  const [modeHistory, setModeHistory] = useState<ModeEvent[] | null>(null);
  const [runningControl, setRunningControl] = useState(false);
  const [examples, setExamples] = useState<Record<string, Example>>({});
  const [sequence, setSequence] = useState(0);
  const [play, setPlay] = useState(false);
  const [confirmedAccount, setConfirmedAccount] = useState<{ id: string; revision: number; previous: string } | null>(null);
  const expiredCheck = useRef("");
  const detailPanel = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    window.scrollTo(0, 0);
    detailPanel.current?.scrollTo(0, 0);
  }, [tab, phoneList, current?.id, current?.revision, current?.state, form, inbox, comparing]);

  function replay() {
    setPlay(true); setSequence(n => n + 1);
  }
  useEffect(() => {
    if (!play) return;
    const timer = window.setTimeout(() => setPlay(false), 1650);
    return () => clearTimeout(timer);
  }, [play, sequence]);

  function show(review: Review, animate = false) {
    setCurrent(review); setForm(null); setInbox(null); setComparing(false); setPhoneList(false);
    if (animate) replay(); else setPlay(false);
    const url = new URL(location.href); url.searchParams.set("request", review.id);
    history.replaceState(null, "", url);
  }
  async function refreshMode() {
    try { setMode(await api<Autonomy>("/autonomy")); } catch { setMode(null); }
  }
  async function refreshModeHistory() {
    try { setModeHistory(await api<ModeEvent[]>("/autonomy/history")); } catch { setModeHistory(null); }
  }
  async function refreshList(withHistory = tab === "Control room") {
    await Promise.all([refreshMode(), withHistory && refreshModeHistory(), (async () => {
      try { setReviews(await api<Review[]>(listPath)); setQueueError(false); } catch { setQueueError(true); }
    })()]);
  }
  async function start() {
    setBusy(true); setError("");
    try {
      const [items, drafts] = await Promise.all([api<Review[]>(listPath), loadExamples().catch(() => ({} as Record<string, Example>)), refreshMode()]);
      setReviews(items); setExamples(drafts); setQueueError(false);
      const selected = new URLSearchParams(location.search).get("request");
      if (selected) {
        try { show(await api<Review>("/requests/" + encodeURIComponent(selected))); return; }
        catch (exc) { if (!(exc instanceof ApiError) || ![404, 422].includes(exc.status)) throw exc; }
      }
      const pending = items.filter(r => r.state === "approved" || r.state === "screened");
      const opening = pending.find(r => r.result.reasons.some(reason => reason.code === "possible_impersonation")) || pending[0];
      if (opening || items.length) show(opening || items[0]);
      else if (drafts.owner) {
        setChecking(drafts.owner.value);
        show(await api<Review>("/requests", drafts.owner.value), true);
        await refreshList();
      } else edit(blank);
    } catch (exc) { setError((exc as Error).message); }
    finally { setChecking(null); setBusy(false); }
  }
  useEffect(() => { void start(); }, []);
  async function run(task: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await task(); }
    catch (exc) {
      if (exc instanceof ApiError && [409, 429].includes(exc.status) && current) {
        try { show(await api<Review>(pathFor(current))); await refreshList(); }
        catch { setInbox(null); setForm(null); setComparing(false); setCurrent(null); }
        setError(exc.message.replace(/[.]$/, "") + ". Review the current request before continuing.");
      } else setError((exc as Error).message);
    } finally { setChecking(null); setBusy(false); }
  }
  function edit(source: Source, editing = false) {
    setError(""); setPlay(false); setInbox(null); setComparing(false); setPhoneList(false);
    setForm({ source, editing, key: Date.now() });
  }
  function openReview(review: Review) {
    void run(async () => {
      const next = await api<Review>(pathFor(review));
      const changed = current?.id === next.id && (next.result.verdict !== current.result.verdict || next.revision !== current.revision);
      if (tab !== "Approved") setTab("Inbox");
      show(next, changed); await refreshList();
    });
  }
  function submit(source: Source, editing = form?.editing) {
    void run(async () => {
      setChecking(source);
      const review = editing && current ? await api<Review>(pathFor(current) + "/edit", { ...source, revision: current.revision })
        : await api<Review>("/requests", source);
      setTab("Inbox"); show(review, true); await refreshList();
    });
  }
  function action(kind: Action) {
    if (!current) return;
    if (kind === "manual_compare") { setPlay(false); setComparing(true); return; }
    void run(async () => {
      show(await api<Review>(pathFor(current) + "/" + kind, { revision: current.revision }));
      await refreshList();
    });
  }
  function control(simulate: boolean) {
    void run(async () => {
      setRunningControl(true);
      try { setMode(await api<Autonomy>("/autonomy/control-run", { simulate_outage: simulate })); }
      finally { setRunningControl(false); }
      if (current) show(await api<Review>(pathFor(current)), true);
      await refreshList();
    });
  }
  function compare(values: ManualComparison) {
    if (!current) return;
    void run(async () => {
      try {
        show(await api<Review>(pathFor(current) + "/manual-compare", { revision: current.revision, ...values }));
      } catch (exc) {
        if (!(exc instanceof ApiError) || exc.status !== 409) throw exc;
        const latest = await api<Review>(pathFor(current));
        if (latest.revision !== current.revision || !canCompare(latest)) show(latest);
        setError(exc.message);
      }
      await refreshList();
    });
  }
  function openInbox() {
    if (!current?.challenge) return;
    const id = current.challenge.id;
    void run(async () => { setPlay(false); setInbox(await api<Inbox>("/demo/inbox/" + encodeURIComponent(id))); });
  }
  function reply(answer: "confirm" | "deny") {
    if (!current?.challenge || !inbox) return;
    const payload = { revision: current.revision, challenge_id: current.challenge.id, code: inbox.code, answer };
    void run(async () => {
      const next = await api<Review>(pathFor(current) + "/mock-reply", payload);
      const previous = current.result.supplier?.account;
      if (current.challenge?.role === "supplier" && next.challenge?.status === "confirmed" &&
          previous && previous !== next.result.supplier?.account) {
        setConfirmedAccount({ id: next.id, revision: next.revision, previous });
      }
      show(next, true);
      await refreshList();
    });
  }
  function selectTab(next: Tab) {
    if (next === "Approved" || next === "Inbox") {
      const eligible = reviews.filter(r => r.state === "approved" || r.state === (next === "Approved" ? "released" : "screened"));
      const selected = eligible.find(r => r.id === current?.id) || eligible[0];
      if (selected) show(selected);
      else setCurrent(null);
    }
    setTab(next); setPlay(false); setForm(null); setComparing(false); setError("");
    setPhoneList(next === "Inbox" || next === "Approved");
    void refreshList(next === "Control room");
  }

  useEffect(() => {
    const ch = current?.challenge;
    if (!current || !ch || busy || form || comparing || (tab !== "Inbox" && tab !== "Approved") || expiredCheck.current === ch.id) return;
    if (!awaitsVerification(current) && !verificationRetryLocked(current)) return;
    const timer = window.setTimeout(() => { expiredCheck.current = ch.id; openReview(current); }, Math.max(0, Date.parse(ch.expires_at) - Date.now() + 200));
    return () => clearTimeout(timer);
  }, [current, busy, form, comparing, tab]);

  const held = reviews.find(canCompare);
  const overview = (tab !== "Inbox" && tab !== "Approved") && !form && !inbox;
  const detail = current && !form && !inbox && !comparing && !checking && !overview;
  const locked = busy || !!inbox;
  const openCount = reviews.filter(r => r.state === "approved" || r.state === "screened").length;
  const suppliers = new Map(reviews.slice().reverse().flatMap(r => r.result.supplier ? [[r.result.supplier.id, r.result.supplier] as const] : []));
  return <><IconLibrary/><div className={"app" + (play && detail ? " play" : "")} data-view={phoneList ? "list" : "detail"} data-recipient={inbox ? "true" : undefined} data-section={tab.toLowerCase()} data-autopilot={mode?.mode === "supervised" ? "paused" : undefined}>
    {!inbox && <><Navigation selected={tab} count={openCount} mode={mode} disabled={locked} onTab={selectTab}/>
    <RequestList reviews={reviews} tab={tab} current={detail ? current.id : undefined} busy={locked} queueError={queueError}
      onNew={() => edit(blank)} onSelect={openReview} onReload={() => void refreshList()}/></>}
    <main ref={detailPanel} className="detail" data-state={detail ? tone(current) : "neutral"} aria-label={inbox ? "Recipient email" : overview ? tab : "Selected request"} key={sequence}>
      {mode?.mode === "supervised" && detail && <aside className="mode-banner" role="status"><span className="mode-banner-icon"><Icon name="hold"/></span>
        <p><b>Autopilot paused.</b> {mode.recovery_requirement || "Eligible payments require a manual comparison."}</p></aside>}
      {error && <p className="error" role="alert">{error}</p>}
      {checking && <CheckingView source={checking} previous={form?.editing || (!form && current) ? current : null}/>}
      {form && <div hidden={!!checking} className="form-wrap">
        <Editor key={form.key} initial={form.source} previous={form.editing && current ? current : undefined} busy={busy} onSave={submit}
          onCancel={() => { setForm(null); setError(""); if (!current) setPhoneList(true); }}/>
        {!form.editing && Object.keys(examples).length > 0 && <section className="examples"><h2>Open examples</h2>
          {Object.entries(examples).map(([id, example]) => <button disabled={busy} key={id} onClick={() => edit(example.value)}>{example.summary}</button>)}</section>}
      </div>}
      {inbox && current && <Recipient review={current} inbox={inbox} busy={busy} onReply={reply} onReturn={() => { setInbox(null); setError(""); }}/>}
      {comparing && current && <CompareForm review={current} busy={busy} onSave={compare} onCancel={() => setComparing(false)}/>}
      {detail && <ReviewView key={current.id + current.revision + current.state} review={current} mode={mode?.mode} busy={busy} onEdit={() => edit(current.source, true)}
        onAction={action} onInbox={openInbox} onRefresh={() => openReview(current)} onRetry={() => submit(current.source, true)}
        previousAccount={confirmedAccount?.id === current.id && confirmedAccount.revision === current.revision ? confirmedAccount.previous : undefined}
        onCopy={() => edit(current.source)} onReplay={replay} backLabel={tab === "Approved" ? "Approved" : "Inbox"} onBack={() => selectTab(tab)}/>}
      {overview && tab === "Reports" && <Reports onBack={() => selectTab("Control room")}/>}
      {overview && tab === "Connections" && <Connections onIntake={() => void refreshList(false)}/>}
      {overview && tab === "Control room" && <ControlRoom mode={mode} history={modeHistory} busy={busy} running={runningControl} onRun={control} onRefresh={() => void refreshList()}
        onHeld={held ? () => openReview(held) : undefined} onReports={() => selectTab("Reports")}/>}
      {overview && tab === "Suppliers" && <section className="overview"><h1>{tab}</h1>
          <p className="inbox-sub">Company records attached to reviewed requests</p>
          {!suppliers.size && <p>No supplier records in these requests.</p>}
          {[...suppliers.values()].map(s => <section className="workflow-panel" key={s.id}><h3>{s.name}</h3>
            <p>{destination(s.bank, s.account, true)}</p><p>{[s.phone, s.email].filter(Boolean).join(" · ")}</p></section>)}
      </section>}
      {!current && !checking && !form && !overview && tab === "Approved" && <p className="inbox-empty">No approved request selected.</p>}
      {!current && !checking && !form && !overview && tab !== "Approved" && <section className="empty"><h1>{busy ? "Opening payment review…" : "Open payment review"}</h1>
        {!busy && <button className="primary" onClick={() => void start()}>Retry connection</button>}</section>}
    </main>
  </div></>;
}
createRoot(document.getElementById("root")!).render(<App/>);
