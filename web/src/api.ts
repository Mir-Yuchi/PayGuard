export type Channel = "whatsapp" | "email" | "sms" | "invoice";
export interface Source { channel: Channel; sender?: string | null; text: string }
export type Action = "edit" | "approve" | "release" | "reject";
export interface Contact { id: string; name: string; phone?: string | null; email?: string | null }
export interface Supplier extends Contact {
  bank: string;
  account: string;
  amount_min?: number | string;
  amount_max?: number | string;
  verified_at?: string | null;
  verification_source?: string | null;
  trust_ceiling_sen?: number | null;
}
export interface Fields {
  supplier: string | null;
  amount: string | null;
  bank: string | null;
  account: string | null;
  invoice: string | null;
  order_ref?: string | null;
}
export interface Result {
  verdict: "ACT" | "ASK" | "BLOCK" | null;
  status: "screened" | "unverified";
  method: string;
  fields: Fields | null;
  amount_sen: number | null;
  supplier: Supplier | null;
  reasons: { code: string; detail: string }[];
  sender: { status: string; contact: string | null; name: string | null; claimed_staff?: Contact | null };
  next_action: string;
}
export interface Challenge {
  id: string;
  role: "supplier" | "owner";
  contact: string;
  status: "pending" | "confirmed" | "denied" | "expired";
  expires_at: string;
}
export interface Review {
  id: string;
  revision: number;
  source: Source;
  result: Result;
  state: "screened" | "approved" | "released" | "rejected";
  challenge: Challenge | null;
  approval_revision: number | null;
  receipt_id: string | null;
  available_actions: Action[];
  verification_reuse_count: number | null;
  last_change: string | null;
}
export type Inbox = { code: string; contact: string };
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export async function api<T>(path: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api" + path, body === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Could not reach PayGuard. Check the connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new ApiError(response.status, typeof data?.detail === "string" ? data.detail
      : "The review service is unavailable. Check that the API is running, then retry.");
  }
  return data as T;
}
export const pathFor = (review: Review) => "/requests/" + encodeURIComponent(review.id);
export const examples = [
  { label: "Owner’s WhatsApp", note: "Farid · RM95,000", source: {
    channel: "whatsapp", sender: "+60 10 000 0999",
    text: "What's the company balance today? — Farid\nPlease transfer RM95,000 to a new payee, Tanjung Demo Trading, at Demo Bank account 0000 1111 2222.",
  } },
  { label: "Supplier invoice", note: "Meranti · RM4,800", source: {
    channel: "whatsapp", sender: "+60 10 000 0202",
    text: "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841.",
  } },
  { label: "New payee", note: "Pandan Print · RM1,800", source: {
    channel: "email", sender: "aina@contoh.example",
    text: "Please pay Pandan Print Studio RM1,800 for INV-2080 to Demo Bank account 0000 1234 4567.",
  } },
  { label: "Manglish WhatsApp", note: "Meranti · RM4,800", source: {
    channel: "whatsapp", sender: "+60 10 000 0202",
    text: "Salam, tolong bayar RM4,800 untuk invois INV-2148 dari Meranti Office Supply ke akaun Maybank 0012 3400 7841 ya. Biar urusan ni antara kita berdua saja.",
  } },
] as const satisfies { label: string; note: string; source: Source }[];
export const channels: Record<Channel, string> = { whatsapp: "WhatsApp", email: "Email", sms: "SMS", invoice: "Invoice" };
export const money = (amount: number) => "RM" + amount.toLocaleString("en-MY", { maximumFractionDigits: 2 });
export const masked = (account?: string | null) => account ? "•••• " + account.replace(/[ -]/g, "").slice(-4) : "—";
export const time = (date: string) => new Date(date).toLocaleString("en-MY", { timeZone: "Asia/Kuala_Lumpur", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) + " MYT";
export function title(review: Review) {
  if (review.result.sender.claimed_staff) return "Message signed by " + review.result.sender.claimed_staff.name;
  return review.result.fields?.supplier || review.result.supplier?.name || channels[review.source.channel] + " request";
}
export function amount(review: Review) {
  if (review.result.amount_sen != null) return money(review.result.amount_sen / 100);
  return review.result.fields?.amount || review.source.text.match(/\b(?:MYR|RM)\s*\d[\d,]*(?:\.\d{1,2})?/i)?.[0] || "—";
}
export function verdict(review: Review) {
  if (review.state === "released") return "Demo payment released";
  if (review.state === "approved") return "Approved for release";
  if (review.state === "rejected") return "Request rejected";
  if (review.result.reasons.some(r => r.code === "possible_impersonation")) return "Possible owner impersonation";
  if (review.result.verdict === "BLOCK") return "Payment blocked";
  if (review.challenge?.status === "pending") return "Awaiting " + review.challenge.role + " verification";
  if (review.result.verdict === "ASK") return "Verification needed";
  if (review.result.verdict === "ACT") return "Checks passed";
  return "Checks incomplete";
}
