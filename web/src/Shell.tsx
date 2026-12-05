import { channels } from "./api";
import type { Autonomy, Review } from "./api";
import { BrandMark, Icon } from "./Icons";
import { Money } from "./ReviewView";
import { awaitsVerification, payee, queueNote, status, tone } from "./payment";

export type Tab = "Inbox" | "Approved" | "Suppliers" | "Reports" | "Control room";
const tabs = ["Inbox", "Approved", "Suppliers", "Reports", "Control room"] as const;
const icons = { Inbox: "inbox", Approved: "approved", Suppliers: "suppliers", Reports: "reports", "Control room": "control" } as const;

export function Navigation({ selected, count, mode, disabled, onTab }: {
  selected: Tab; count: number; mode: Autonomy | null; disabled: boolean; onTab: (tab: Tab) => void;
}) {
  function links(phone: boolean) {
    return tabs.map(tab => <button key={tab} className={(phone ? "tab" : "rail-link") + (selected === tab ? " is-active" : "")}
      aria-current={selected === tab ? "page" : undefined} disabled={disabled} onClick={() => onTab(tab)}>
      <span className={phone ? "tab-icon" : "nav-icon"}><Icon name={icons[tab]}/>
        {phone && tab === "Inbox" && <span className="tab-badge">{count}</span>}</span>{tab}
      {!phone && tab === "Inbox" && <span className="rail-count">{count}</span>}
    </button>);
  }
  return <><nav className="rail" aria-label="Main">
    <button className="brand" disabled={disabled} onClick={() => onTab("Inbox")}><BrandMark/><span className="brand-name">PayGuard</span></button>
    <div className="rail-nav">{links(false)}</div>
    <div className="rail-foot"><div className="company"><span className="company-avatar"><Icon name="person"/></span>
      <span className="company-name">Bookkeeper workspace</span></div>
      <p className="autopilot" data-mode={mode?.mode}><span className="autopilot-dot"/>
        {mode?.mode === "normal" ? "Autopilot on" : mode?.mode === "supervised" ? "Autopilot paused" : "Mode unavailable"}</p>
    </div>
  </nav><nav className="tabbar" aria-label="Main">{links(true)}</nav></>;
}

export function RequestList({ reviews, current, tab, busy, queueError, onNew, onSelect, onReload }: {
  reviews: Review[]; current?: string; tab: Tab; busy: boolean; queueError: boolean; onNew: () => void;
  onSelect: (r: Review) => void; onReload: () => void;
}) {
  const approved = tab === "Approved";
  const rows = reviews.filter(r => r.state === "approved" || (approved ? r.state === "released" : r.state === "screened"));
  return <section className="inbox" aria-labelledby="inbox-title">
    <header className="inbox-head"><div className="inbox-heading"><h1 id="inbox-title">{approved ? "Approved" : "Inbox"}</h1>
      <button className="new-request" disabled={busy} onClick={onNew} aria-label="New request" title="New request"><Icon name="plus"/></button></div>
      <p className="inbox-sub">{rows.length} payment {rows.length === 1 ? "request" : "requests"}</p></header>
    <ul className="requests">{rows.map(r => {
      const claim = r.result.sender.claimed_staff;
      const active = r.id === current;
      const note = queueNote(r);
      const waiting = awaitsVerification(r);
      return <li key={r.id}><button className={"request" + (active ? " is-selected" : "")} disabled={busy}
        aria-current={active ? "true" : undefined} onClick={() => onSelect(r)}>
        <span className="request-source" aria-label={channels[r.source.channel]}><Icon name={r.source.channel === "whatsapp" ? "chat" : r.source.channel === "sms" ? "sms" : "mail"}/></span>
        <span className="request-main"><span className="request-who">{claim && r.result.sender.status === "unknown" ? "Unknown sender" : payee(r)}</span>
          <Money compact review={r}/><span className="request-status"><span className={waiting ? "dot wait-dot" : "dot state-" + tone(r)} aria-hidden="true">{!waiting && <span className="dot-ring"/>}</span>
          <span><b>{status(r)}</b>{note && " · " + note}</span></span>
        </span></button></li>;
    })}</ul>
    {!rows.length && !busy && !queueError && <p className="inbox-empty">{approved ? "No approved requests" : "No pending requests"}</p>}
    {queueError && <button className="text-action" disabled={busy} onClick={onReload}>Reload queue</button>}
  </section>;
}
