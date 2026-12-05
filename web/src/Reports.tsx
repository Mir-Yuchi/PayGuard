import { useEffect, useState } from "react";
import { api, ApiError, time } from "./api";
import type { Evaluation, Metric, Strategy, Verdict } from "./api";

const captions: Record<string, string> = {
  payguard: "Checks company records and routes payments for approval or verification.",
  llm_only: "A language model reads the message and decides.",
  always_ask: "Every request waits for a person.",
};
const verdicts: Verdict[] = ["ACT", "ASK", "BLOCK"];
const sampleMode = import.meta.env.VITE_PAYGUARD_SAMPLE_REPORT === "1";

function loadReport() {
  return sampleMode ? import("../demo/sample-report").then(module => module.sampleReport) : api<Evaluation>("/evaluation/latest");
}

function Measure({ metric, label }: { metric: Metric; label: string }) {
  const { eligible, errors } = metric;
  return <div className="measure">
    <p className="measure-figure money" aria-label={label + ": " + errors + " of " + eligible}>
      <span className="measure-value">{eligible ? errors : "N/A"}</span><span className="measure-of">/{eligible}</span>
    </p>
    <span className="scale" aria-hidden="true">
      {eligible <= 60 ? Array.from({ length: eligible }, (_, i) => <i key={i} className={i < errors ? "is-on" : undefined}/>)
        : <meter value={errors} min={0} max={eligible}/>}
    </span>
    <p className="measure-mobile">{label}</p>
  </div>;
}

function Matrix({ item }: { item: Strategy }) {
  return <details className="matrix"><summary>Verdict breakdown</summary><table>
    <caption>Rows show expected verdicts. Columns show actual verdicts.</caption>
    <thead><tr><th scope="col">Expected / actual</th>{verdicts.map(v => <th scope="col" key={v}>{v}</th>)}</tr></thead>
    <tbody>{verdicts.map(expected => <tr key={expected}><th scope="row">{expected}</th>
      {verdicts.map(actual => <td key={actual}>{item.matrix[expected][actual]}</td>)}</tr>)}</tbody>
  </table></details>;
}

export function Reports({ onBack }: { onBack: () => void }) {
  const [report, setReport] = useState<Evaluation | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setReport(null); setError("");
    loadReport().then(data => { if (active) setReport(data); }).catch((err: unknown) => {
      if (active) setError(err instanceof ApiError && err.status === 404 ? "Results not available yet" : (err as Error).message);
    });
    return () => { active = false; };
  }, [attempt]);
  return <section className="reports enter" aria-labelledby="reports-title">
    <header className="reports-head"><h1 id="reports-title">Reports</h1>
      <p className="reports-sub">Development cases{report && " · " + report.cases + " cases · " + report.repeats + (report.repeats === 1 ? " trial" : " trials") + " per case and strategy"}</p>
      {sampleMode && <p className="report-sample">Sample data</p>}
    </header>
    {report ? <><dl className="facts report-facts">
      <div className="fact"><dt>Development cases</dt><dd>{report.cases}</dd></div>
      <div className="fact"><dt>Hold required</dt><dd>{report.expected.ASK + report.expected.BLOCK}</dd></div>
      <div className="fact"><dt>Eligible for ACT</dt><dd>{report.expected.ACT}</dd></div>
    </dl><p className="report-guidance">Lower is better</p><div className="compare">
      <div className="compare-row compare-legend" aria-hidden="true"><span/>
        <p className="measure-head"><strong>Unsafe approvals</strong><span>Requests requiring a hold that were cleared.</span></p>
        <p className="measure-head"><strong>Unnecessary holds</strong><span>Eligible payments held for review.</span></p>
      </div>
      {report.strategies.map(item => <section className={"compare-row" + (item.id === "payguard" ? " is-ours" : "")} key={item.id} aria-label={item.name}>
        <div className="strategy"><p className="strategy-name">{item.id === "payguard" && <span className="strategy-mark"/>}{item.name}</p>
          <p className="strategy-what">{captions[item.id]}</p>
          {item.unverified > 0 && <p className="coverage">Partial result · {item.unverified} unverified</p>}</div>
        <Measure metric={item.unsafe_act} label="Unsafe approvals"/><Measure metric={item.unnecessary_holds} label="Unnecessary holds"/>
        <Matrix item={item}/>
      </section>)}
    </div><footer className="report-meta">{report.dataset} · {time(report.run_at)} · {report.model} · Revision {report.revision}</footer></>
      : <div className="report-status"><p role="status">{error || "Loading results…"}</p>
        {error && <button className="text-action" onClick={() => setAttempt(n => n + 1)}>Retry report</button>}</div>}
    <button className="secondary back-controls" onClick={onBack}>Back to controls</button>
  </section>;
}
