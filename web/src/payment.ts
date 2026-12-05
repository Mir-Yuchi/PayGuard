import { amount, channels, masked, money } from "./api";
import type { Review } from "./api";

export type Tone = "blocked" | "checking" | "ready" | "neutral";
export type Finding = { label: string; said: string; have: string; tone: Tone };

export function tone(review: Review): Tone {
  switch (review.result.verdict) {
    case "BLOCK": return "blocked";
    case "ASK": return "checking";
    case "ACT": return "ready";
    default: return "neutral";
  }
}

export function canCompare(review: Review) {
  return review.state === "screened" && review.result.verdict === "ASK" && !review.available_actions.includes("approve")
    && (review.available_actions.includes("manual_compare") || review.result.next_action === "manual_compare");
}

export function reusedSupplierReply({ result, challenge }: Review) {
  const supplier = result.supplier;
  return result.verdict === "ACT" && supplier?.verification_source === "supplier"
    && !!supplier.verification_id && supplier.verification_id !== challenge?.id;
}

export function awaitsVerification(review: Review) {
  return review.state === "screened" && review.challenge?.status === "pending"
    && ((review.result.verdict === "ASK" && !review.available_actions.includes("manual_compare"))
      || (review.result.verdict === "BLOCK" && review.challenge.correction === true));
}

export function destinationDenial(review: Review) {
  return review.result.reasons.find(r => r.code === "denied_destination" || r.code === "owner_denied_destination");
}

export function verificationRetryLocked({ challenge }: Review) {
  return challenge?.status === "expired" && Date.parse(challenge.expires_at) > Date.now();
}

export function canRequestCorrection(review: Review) {
  return review.state === "screened" && review.result.verdict === "BLOCK" && !!destinationDenial(review)
    && !awaitsVerification(review) && !verificationRetryLocked(review)
    && !review.result.reasons.some(r => r.code === "split_payment");
}

export function canRenewVerification(review: Review) {
  return review.state === "screened" && review.result.verdict === "ASK" && review.challenge?.status === "expired"
    && !verificationRetryLocked(review) && review.available_actions.includes("edit") && !review.available_actions.includes("manual_compare");
}

export function status(review: Review) {
  if (review.state === "released") return "Payment released";
  if (review.state === "rejected") return "Request rejected";
  if (review.state === "approved") return "Approved for release";
  return { blocked: "Blocked", checking: "Needs checking", ready: "Ready to pay", neutral: "Could not check, retry" }[tone(review)];
}

export function queueNote(review: Review) {
  const { challenge, state, revision, last_change, result } = review;
  if (state === "approved") return "Awaiting release, revision " + revision;
  if (state === "released") return "Released, revision " + revision;
  if (result.sender.claimed_staff && result.reasons.some(r => r.code === "possible_impersonation")) {
    return "Signed as " + (result.sender.claimed_staff.role === "owner" ? "the owner" : result.sender.claimed_staff.name);
  }
  if (reusedSupplierReply(review)) return "Supplier verification reused";
  if (challenge?.status === "denied") return "Destination denied";
  if (challenge?.status === "expired") return "Verification expired";
  if (challenge?.status === "confirmed") return (challenge.role === "supplier" ? "Supplier" : "Owner") + " verified";
  if (challenge && awaitsVerification(review)) return (last_change?.startsWith("Approval removed") ? "Approval removed · " : "") + "Awaiting " + challenge.role;
  if (destinationDenial(review)) return "Destination on hold";
  if (last_change?.startsWith("Approval removed")) return "Approval removed";
  return review.created_at ? new Date(review.created_at).toLocaleTimeString("en-MY", {
    timeZone: "Asia/Kuala_Lumpur", hour: "2-digit", minute: "2-digit",
  }) : "";
}

export function payee(review: Review) {
  return review.result.fields?.supplier || review.result.supplier?.name || channels[review.source.channel] + " request";
}

export function destination(bank?: string | null, account?: string | null, mask = false) {
  return [bank, account && (mask ? masked(account) : account)].filter(Boolean).join(" ");
}

export function explanation(review: Review) {
  const { result, challenge } = review;
  if (review.state === "released") return "The simulated payment is recorded for this revision.";
  if (review.state === "rejected") return "This request is closed.";
  if (review.state === "approved") return "This revision is approved for simulated release.";
  const claim = result.sender.claimed_staff;
  if (claim && result.reasons.some(r => r.code === "possible_impersonation")) {
    return "Someone may be pretending to be " + claim.name + (claim.role === "owner" ? ", the owner." : ".");
  }
  if (challenge?.status === "denied") return "The " + challenge.role + " denied the payment details.";
  if (challenge?.correction && awaitsVerification(review)) return "The destination remains blocked while the " + challenge.role + " reviews the correction.";
  if (result.verdict === "BLOCK" || result.verdict === null) return result.reasons[0]?.detail || "Review the screening evidence.";
  if (challenge?.status === "expired" && result.verdict === "ASK") return "The verification expired. This payment is on hold.";
  if (result.reasons.some(r => r.code === "supervised_mode")) {
    return review.available_actions.includes("approve") ? "Manual comparison complete. Approve this revision to continue."
      : "This payment needs a manual comparison while autopilot is paused.";
  }
  if (result.reasons.some(r => r.code === "destination_changed")) return "The bank account is different from the one on file.";
  if (challenge?.status === "confirmed" && result.verdict === "ACT") return "The " + challenge.role + " confirmed the destination from their saved contact.";
  if (challenge && awaitsVerification(review)) return "The " + challenge.role + " needs to verify this destination.";
  return result.reasons[0]?.detail || "Review the source and company record.";
}

export function comparison(review: Review): Finding[] {
  const { result, source } = review;
  const { fields, sender, supplier, reasons } = result;
  const has = (...codes: string[]) => reasons.some(reason => codes.includes(reason.code));
  const claim = sender.claimed_staff;
  const contact = sender.contact || source.sender;
  const currentTone = tone(review);
  const issue = currentTone === "blocked" ? "blocked" : "checking";
  const changed = has("destination_changed", "unverified_account_change");
  const denied = !!destinationDenial(review) || has("denied_instruction");
  const known = sender.status !== "unknown" && !!sender.name;
  const proposed = destination(fields?.bank, fields?.account, true);
  const saved = destination(supplier?.bank, supplier?.account, true);
  const moneyLabel = amount(review);
  const senderFinding: Finding = {
    label: known ? "Sender matches" : "Sender",
    said: [claim && "Signed " + claim.name, contact].filter(Boolean).join(", from ") || "No sender provided",
    have: claim ? [(claim.role === "owner" ? "Owner on file is " + claim.name : claim.name + " on file"), claim.phone || claim.email].filter(Boolean).join(", ")
      : known ? sender.name + " in the company directory" : "No matching contact in the directory",
    tone: known ? "ready" : has("possible_impersonation") ? "blocked" : "neutral",
  };
  const payeeFinding: Finding = {
    label: changed ? "Bank account changed" : denied ? "Destination denied" : supplier ? "Registered destination" : "Payee",
    said: [fields?.supplier, proposed].filter(Boolean).join(", ") || "Destination unavailable",
    have: supplier ? [changed && "Account changed", supplier.name, saved].filter(Boolean).join(", ")
      : has("unknown_supplier") ? "No matching payee in the company register" : "No verified supplier record",
    tone: denied ? "blocked" : changed || has("unknown_supplier") ? issue : supplier && proposed && fields?.account && fields.bank ? "ready" : "neutral",
  };
  const paperIssue = reasons.find(r => ["paid_invoice", "possible_paid_invoice", "altered_paid_invoice", "unusual_amount", "owner_limit", "incomplete_evidence"].includes(r.code));
  const checked = has("checks_passed", "verified_destination");
  const range = supplier?.amount_min != null && supplier?.amount_max != null
    ? money(Number(supplier.amount_min)) + " to " + money(Number(supplier.amount_max)) : "";
  const inRange = !!range && result.amount_sen != null && result.amount_sen >= Number(supplier?.amount_min) * 100
    && result.amount_sen <= Number(supplier?.amount_max) * 100;
  const paperFinding: Finding = {
    label: !paperIssue && inRange ? "Amount within the usual range" : "Paperwork",
    said: [fields?.invoice, fields?.order_ref, moneyLabel].filter(Boolean).join(", ") || "No payment reference",
    have: !fields?.invoice && has("incomplete_evidence") ? "No invoice supplied with the instruction"
      : paperIssue?.detail || (inRange ? "Usual range " + range : checked && result.reasons[0]?.detail) || "See the screening evidence",
    tone: paperIssue ? issue : checked || inRange ? "ready" : "neutral",
  };
  return [senderFinding, payeeFinding, paperFinding];
}
