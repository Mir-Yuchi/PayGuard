import { useState } from "react";
import { api, ApiError, masked } from "./api";
import type { Review } from "./api";
import { Icon } from "./Icons";
import { destination } from "./payment";
import emailSample from "../demo/connections/supplier-invoice.eml?raw";
import supplierSample from "../demo/connections/suppliers.csv?raw";

type ImportRow = {
  name: string;
  status: "new" | "changed" | "unchanged" | "conflict";
  changes: Record<string, { current: string | null; incoming: string | null }>;
  reason: string | null;
};

type ImportResult = { added_count: number; rows: ImportRow[] };
type SampleResult = { request: Review } | { imported: ImportResult };

type Connection = {
  id: "whatsapp" | "email" | "accounting";
  title: string;
  icon: "chat" | "mail" | "suppliers";
  action: string;
  send: () => Promise<SampleResult>;
};

type SampleRun =
  | { state: "sending" }
  | { state: "done"; result: SampleResult }
  | { state: "error"; message: string };

const whatsappSample = {
  object: "whatsapp_business_account",
  entry: [{
    id: "payguard-demo",
    changes: [{
      field: "messages",
      value: {
        messaging_product: "whatsapp",
        metadata: { display_phone_number: "60100000100", phone_number_id: "payguard-demo-number" },
        messages: [{
          from: "60100000202",
          id: "wamid.payguard-demo-supplier",
          timestamp: "1796457600",
          type: "text",
          text: {
            body: "Please pay Meranti Office Supply RM1,250 for INV-7042 to Maybank account 0012 3400 7841.",
          },
        }],
      },
    }],
  }],
};

const connections: Connection[] = [
  {
    id: "whatsapp", title: "WhatsApp", icon: "chat", action: "Send sample webhook",
    send: async () => ({ request: await api<Review>("/intake/whatsapp", whatsappSample) }),
  },
  {
    id: "email", title: "Email", icon: "mail", action: "Send sample .eml",
    send: async () => ({ request: await api<Review>("/intake/email", emailSample, "message/rfc822") }),
  },
  {
    id: "accounting", title: "Accounting import", icon: "suppliers", action: "Import sample CSV",
    send: async () => ({ imported: await api<ImportResult>("/suppliers/import", supplierSample, "text/csv") }),
  },
];

const importLabels: Record<ImportRow["status"], string> = {
  new: "Added", changed: "Existing record kept", unchanged: "Already in the register", conflict: "Conflict",
};

function importValue(field: string, value: string | null) {
  return value ? field === "account" ? masked(value) : value : "Empty";
}

function SampleFeedback({ run }: { run?: SampleRun }) {
  if (run?.state === "error") return <p role="alert">{run.message}</p>;
  if (run?.state !== "done") return null;
  const result = run.result;
  if ("request" in result) {
    return <a className="text-action" href={"?request=" + encodeURIComponent(result.request.id)}>Open request</a>;
  }
  const count = result.imported.added_count;
  return <>
    <p>{count === 1 ? "1 supplier added" : count + " suppliers added"}</p>
    <a className="text-action" href="#added-suppliers">{count ? "View added suppliers" : "View import results"}</a>
  </>;
}

function AddedSuppliers({ result }: { result: ImportResult }) {
  return <section className="workflow-panel imported-suppliers" id="added-suppliers" aria-labelledby="added-suppliers-title" tabIndex={-1}>
    <h2 id="added-suppliers-title">{result.added_count ? "Added suppliers" : "Import results"}</h2>
    <ul>{result.rows.map((row, index) => <li key={index}>
      <strong>{row.name}</strong><p>{importLabels[row.status]}</p>
      {row.status === "new" && row.changes.account && <p>{destination(row.changes.bank?.incoming, row.changes.account.incoming, true)}</p>}
      {row.reason && <p>{row.reason}</p>}
      {row.status === "changed" && <dl className="connection-changes">
        {Object.entries(row.changes).map(([field, { current, incoming }]) => (
          <div key={field}><dt>{field}</dt><dd>{importValue(field, current)} → {importValue(field, incoming)}</dd></div>
        ))}
      </dl>}
    </li>)}</ul>
  </section>;
}

export function Connections({ onIntake }: { onIntake: () => void }) {
  const [runs, setRuns] = useState<Partial<Record<Connection["id"], SampleRun>>>({});
  async function send(connection: Connection) {
    setRuns(previous => ({ ...previous, [connection.id]: { state: "sending" } }));
    try {
      const result = await connection.send();
      setRuns(previous => ({ ...previous, [connection.id]: { state: "done", result } }));
      if ("request" in result) onIntake();
    } catch (error) {
      const message = error instanceof ApiError && error.status === 404
        ? "Start the local demo workspace to send a sample."
        : error instanceof Error ? error.message : "The sample could not be sent.";
      setRuns(previous => ({ ...previous, [connection.id]: { state: "error", message } }));
    }
  }

  const accounting = runs.accounting;
  return <section className="connections" aria-labelledby="connections-title">
    <h1 id="connections-title">Connections</h1>
    <div className="connection-grid">{connections.map(connection => {
      const run = runs[connection.id];
      return <section className="workflow-panel connection-card" key={connection.id} aria-labelledby={connection.id + "-connection"} aria-busy={run?.state === "sending"}>
        <h2 id={connection.id + "-connection"}><Icon name={connection.icon}/>{connection.title}</h2>
        <p className="connection-status">Ready, not connected to a live account</p>
        <button className="secondary connection-action" disabled={run?.state === "sending"} onClick={() => void send(connection)}>
          {run?.state === "sending" ? "Sending…" : connection.action}
        </button>
        <div className="connection-result" aria-live="polite"><SampleFeedback run={run}/></div>
      </section>;
    })}</div>
    {accounting?.state === "done" && "imported" in accounting.result && <AddedSuppliers result={accounting.result.imported}/>}
  </section>;
}
