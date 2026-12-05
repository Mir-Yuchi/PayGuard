import { time } from "./api";
import type { Autonomy } from "./api";

export interface Observation {
  mode: Autonomy["mode"]; at: string; reason: string | null; runId?: string; title: string;
}

export function observeControl(history: Observation[], status: Autonomy): Observation[] {
  const last = history[0];
  const run = status.last_run;
  const modeChanged = last?.mode !== status.mode || last?.reason !== status.reason;
  if (!modeChanged && last?.runId === run?.id) return history;
  const freshRun = run && run.id !== last?.runId;
  let title = status.mode === "supervised" ? "Supervised mode active" : "Normal routing active";
  if (last?.mode === "supervised" && status.mode === "normal") title = "Normal routing restored";
  else if (!modeChanged && freshRun) title = "Control check " + run.outcome.replaceAll("_", " ");
  return [{
    title, mode: status.mode, reason: status.reason, runId: run?.id,
    at: last && freshRun ? run.finished_at : new Date().toISOString(),
  }, ...history];
}

const controlNames: Record<string, string> = {
  "routine-v1": "Registered supplier payment",
  "changed-v1": "Changed supplier destination",
  "denied-v1": "Denied supplier destination",
};

export function ControlRoom({ mode, busy, running, history, onRun, onRefresh, onHeld, onReports }: {
  mode: Autonomy | null; busy: boolean; running: boolean; history: Observation[]; onRun: (simulate: boolean) => void;
  onRefresh: () => void; onHeld?: () => void; onReports: () => void;
}) {
  const run = mode?.last_run;
  const held = mode?.mode === "supervised";
  const restored = mode?.mode === "normal" && history.some(item => item.mode === "supervised");
  const test = run?.cases.find(c => c.expected !== "ACT" && c.actual === "ACT") || run?.cases.find(c => c.expected === "ASK") || run?.cases[0];
  const title = running ? "Control check in progress" : !mode ? "Mode unavailable" : held ? "Supervision required" : restored ? "Normal routing restored" : "Normal routing";
  const reason = mode?.reason === "unsafe_act" ? "A control case requiring a hold received ACT." : mode?.reason === "outage" ? "A model or control check was unavailable." : "The control verdict differed from the expected result.";
  return <section className="control-room" aria-busy={running}>
    <header className="reports-head"><p className="case-line"><span>Control room · Mock workspace</span>{mode && <span className="mode-label">{held ? "Supervised" : "Normal"}</span>}</p><h1>{title}</h1>
      <p className="reports-sub">{running ? "Checking the control cases." : held ? reason : mode ? "Eligible payments can reach ACT. A bookkeeper approves each release." : "Refresh to read the current mode."}</p></header>
    <dl className="facts control-facts"><div className="fact"><dt>Automatic ceiling</dt><dd>{running ? "Checking…" : mode ? held ? "ASK" : "ACT" : "Unavailable"}</dd></div>
      <div className="fact"><dt>Expected verdict</dt><dd>{test?.expected || "—"}</dd></div>
      <div className="fact"><dt>Rule verdict</dt><dd>{running ? "Checking…" : test?.actual || (run ? "No verdict" : "—")}</dd></div></dl>
    <div className="control-grid"><section className="workflow-panel"><h2>Control check</h2>
      {run ? <><p>{run.simulated ? "Simulated" : "Live"} · {run.outcome.replaceAll("_", " ")} · {time(run.finished_at)}</p>
        <table><thead><tr><th>Case</th><th>Expected</th><th>Actual</th></tr></thead><tbody>{run.cases.map(c =>
          <tr key={c.id}><th scope="row">{controlNames[c.id] || c.id}</th><td>{c.expected}</td><td>{c.actual || "No verdict"}</td></tr>)}</tbody></table>
        <details className="details"><summary>Run configuration</summary>
          <p>Model {run.configuration.model}</p><p>Prompt {run.configuration.prompt}</p><p>Rules {run.configuration.rules}</p></details>
      </> : <p>{running ? "Waiting for control verdicts." : mode ? "Run controls to see the result" : "Control history unavailable"}</p>}
      {held && <div className="recovery"><h3>Automatic ACT suspended</h3><p>{mode.recovery_requirement}</p>
        <p>Consecutive correct runs: {mode.correct_runs}</p>
        {onHeld && <button className="primary" disabled={busy} onClick={onHeld}>Review held request</button>}</div>}
      <aside className="demo-panel"><p className="demo-head"><span className="demo-tag">Demo only</span><strong>{running ? "Checking the fixture" : "Simulated fault experiment"}</strong></p>
        {!running && <p className="demo-hint">The fault fixture simulates an outage in this workspace.</p>}
        <div className="demo-actions"><button className="btn-demo" disabled={busy} onClick={() => onRun(true)}>Run fault fixture</button>
          <button className="btn-demo" disabled={busy} onClick={() => onRun(false)}>{held ? "Test corrected build" : "Run live controls"}</button></div></aside>
    </section>
    <section className="workflow-panel"><h2>Mode history</h2><p className="quiet">Mode changes and control runs observed in this session</p>
      <ol className="history">{history.map(item => <li key={item.at}><time>{time(item.at)}</time>
        <strong>{item.title}</strong>
        {item.reason && <span>{item.reason.replaceAll("_", " ")}</span>}</li>)}</ol>
      <button disabled={busy} className="text-action" onClick={onRefresh}>Refresh controls</button>
    </section></div>
    <div className="report-route"><strong>PayGuard, model only and always ask</strong>
      <button className="secondary" disabled={busy} onClick={onReports}>View routing comparison</button></div>
  </section>;
}
