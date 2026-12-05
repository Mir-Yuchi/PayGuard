import { time } from "./api";
import type { Autonomy, ModeEvent } from "./api";

const controlNames: Record<string, string> = {
  "routine-v1": "Registered supplier payment",
  "changed-v1": "Changed supplier destination",
  "denied-v1": "Denied supplier destination",
  "routine-ms-v1": "Registered supplier payment in Malay",
  "denied-ms-v1": "Denied supplier destination in Malay",
};

export function ControlRoom({ mode, busy, running, history, onRun, onRefresh, onHeld, onReports }: {
  mode: Autonomy | null; busy: boolean; running: boolean; history: ModeEvent[] | null; onRun: (simulate: boolean) => void;
  onRefresh: () => void; onHeld?: () => void; onReports: () => void;
}) {
  const run = mode?.last_run;
  const held = mode?.mode === "supervised";
  const test = run?.cases.find(c => c.expected !== "ACT" && c.actual === "ACT") || run?.cases.find(c => c.expected === "ASK") || run?.cases[0];
  const title = running ? "Control check in progress" : !mode ? "Mode unavailable" : held ? "Autopilot paused" : "Autopilot on";
  const reason = mode?.reason === "unsafe_act" ? "A control case requiring a hold received ACT."
    : mode?.reason === "outage" ? mode.reason_detail || "A model or control check was unavailable."
    : mode?.reason === "configuration_changed" ? "The model or its checks changed. Run the control check again."
    : mode?.reason === "control_run_error" ? "The control check could not finish."
    : "The control verdict differed from the expected result.";
  return <section className="control-room" aria-busy={running}>
    <header className="reports-head"><p className="case-line"><span>Control room · Mock workspace</span>{mode && <span className="mode-label">{held ? "Supervised" : "Normal"}</span>}</p><h1>{title}</h1>
    </header>
    {mode && <section className="control-capability">
      <p>Can mark ready to pay</p>
      <strong className="money" data-held={held}>{held ? "No" : "Yes"}</strong>
      <p className="control-meaning">{held ? reason : "Eligible payments can reach ACT. A bookkeeper approves each release."}</p>
    </section>}
    {!mode && <p className="reports-sub">Refresh to read the current mode.</p>}
    <div className="control-grid"><section className="workflow-panel"><h2>Control check</h2>
      {run ? <>{test && <p>Expected verdict {test.expected} · Rule verdict {test.actual || "No verdict"}</p>}<p>{run.simulated ? "Simulated" : "Live"} · {run.outcome.replaceAll("_", " ")} · {time(run.finished_at)}</p>
        <table><thead><tr><th>Case</th><th>Expected</th><th>Actual</th></tr></thead><tbody>{run.cases.map(c =>
          <tr key={c.id}><th scope="row">{controlNames[c.id] || c.id}</th><td>{c.expected}</td><td>{c.actual || "No verdict"}</td></tr>)}</tbody></table>
        <details className="details"><summary>Run configuration</summary>
          <p>Model {run.configuration.model}</p><p>Prompt {run.configuration.prompt}</p><p>Rules {run.configuration.rules}</p></details>
      </> : <p>{running ? "Waiting for control verdicts." : mode ? "Run controls to see the result" : "Control history unavailable"}</p>}
      {held && <div className="recovery"><h3>Automatic ACT suspended</h3><p>{mode.recovery_requirement}</p>
        <p>Consecutive correct runs: {mode.correct_runs}</p>
        {onHeld && <button className="secondary" disabled={busy} onClick={onHeld}>Review held request</button>}</div>}
      <aside className="demo-panel"><p className="demo-head"><span className="demo-tag">Demo only</span><strong>{running ? "Checking the fixture" : "Simulated fault experiment"}</strong></p>
        {!running && <p className="demo-hint">The fault fixture simulates an outage in this workspace.</p>}
        <div className="demo-actions"><button className="primary" disabled={busy} onClick={() => onRun(false)}>Run control check</button>
          <button className="btn-demo" disabled={busy} onClick={() => onRun(true)}>Simulate a model outage</button></div></aside>
    </section>
    <section className="workflow-panel"><h2>Mode history</h2>
      {history?.length ? <ol className="history">{history.map(item => <li key={item.at}><time>{time(item.at)}</time>
        <strong>{item.mode === "normal" ? "Normal routing restored" : "Supervised mode active"}</strong>
        {item.reason && <span>{item.reason.replaceAll("_", " ")}</span>}</li>)}</ol> :
        <p className="quiet">{history ? "No mode changes recorded" : "Mode history unavailable"}</p>}
      <button disabled={busy} className="text-action" onClick={onRefresh}>Refresh controls</button>
    </section></div>
    <div className="report-route">
      <button className="secondary" disabled={busy} onClick={onReports}>View routing comparison</button></div>
  </section>;
}
