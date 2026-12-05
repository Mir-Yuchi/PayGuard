import type { ReactNode } from "react";
import { amount } from "./api";
import type { Review } from "./api";

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div className="fact"><dt>{label}</dt><dd>{children}</dd></div>;
}

function Ending({ account, compare, changed }: { account?: string | null; compare?: string | null; changed?: boolean }) {
  if (!account) return <>Unavailable</>;
  const suffix = (value: string) => value.replace(/[ -]/g, "").slice(-4);
  const other = compare ? suffix(compare) : "";
  return <span className="ending">•••• {Array.from(suffix(account), (digit, i) =>
    <span key={i} className={other && digit !== other[i] ? (changed ? "digit is-changed" : "digit") : undefined}>{digit}</span>)}</span>;
}

export function AccountFacts({ review, account = review.result.fields?.account }: { review: Review; account?: string | null }) {
  const saved = review.result.supplier?.account;
  return <dl className="facts" aria-label="Account comparison">
    <Fact label="Requested amount">{amount(review) || "Unavailable"}</Fact>
    <Fact label="Account in message"><Ending account={account} compare={saved} changed/></Fact>
    <Fact label="Company record"><Ending account={saved} compare={account}/></Fact>
  </dl>;
}
