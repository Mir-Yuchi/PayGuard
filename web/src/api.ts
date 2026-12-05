export type Channel = "whatsapp" | "email" | "sms" | "invoice";
export interface Source { channel: Channel; sender?: string | null; text: string }
export type Action = "edit" | "approve" | "release" | "reject" | "manual_compare" | "correction";
export interface Contact { id: string; name: string; phone?: string | null; email?: string | null }
export interface Supplier extends Contact {
  bank: string;
  account: string;
  amount_min?: number | string;
  amount_max?: number | string;
  verification_id?: string | null;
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
  sender: { status: string; contact: string | null; name: string | null; claimed_staff?: (Contact & { role?: string }) | null };
  next_action: string;
}
export interface Challenge {
  id: string;
  role: "supplier" | "owner";
  contact: string;
  status: "pending" | "confirmed" | "denied" | "expired";
  expires_at: string;
  correction?: boolean;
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
  created_at?: string | null;
  released_at?: string | null;
  available_actions: Action[];
  verification_reuse_count: number | null;
  last_change: string | null;
}
export type Inbox = { code: string; contact: string };
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export async function api<T>(path: string, body?: object | string, contentType = "application/json"): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api" + path, body === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": contentType }, body: typeof body === "string" ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Could not reach PayGuard. Check the connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    if (response.status === 422) throw new ApiError(422, "Check the request values and try again.");
    throw new ApiError(response.status, typeof data?.detail === "string" ? data.detail
      : "The review service is unavailable. Check that the API is running, then retry.");
  }
  return data as T;
}
export const pathFor = (review: Review) => "/requests/" + encodeURIComponent(review.id);
export interface Autonomy {
  mode: "normal" | "supervised";
  reason: string | null;
  reason_detail?: string | null;
  recovery_requirement: string | null;
  correct_runs: number;
  last_run: {
    id: string; outcome: string; finished_at: string; simulated: boolean;
    configuration: { model: string; prompt: string; rules: string };
    cases: { id: string; expected: string; actual: string | null; complete: boolean }[];
  } | null;
}
export interface ModeEvent {
  at: string;
  mode: Autonomy["mode"];
  reason: string | null;
}
export type Verdict = "ACT" | "ASK" | "BLOCK";
export interface Metric { errors: number; eligible: number }
export interface Strategy {
  id: string; name: string; unsafe_act: Metric; unnecessary_holds: Metric; unverified: number;
  matrix: Record<Verdict, Record<Verdict, number>>;
}
export interface Evaluation {
  dataset: string; label: string; cases: number; expected: Record<Verdict, number>;
  model: string; revision: string; run_at: string; repeats: number; strategies: Strategy[];
}
export type ManualComparison = { payee: string; bank: string; account: string; amount_sen: number };
export type Example = { summary: string; value: Source };
type Schema = { paths: { "/screen": { post: { requestBody: { content: {
  "application/json": { examples?: Record<string, Example> }
} } } } } };

export async function loadExamples() {
  const schema = await api<Schema>("/openapi.json");
  return schema.paths["/screen"].post.requestBody.content["application/json"].examples || {};
}

export const channels: Record<Channel, string> = { whatsapp: "WhatsApp", email: "Email", sms: "SMS", invoice: "Invoice" };
export const money = (amount: number) => "RM" + amount.toLocaleString("en-MY", { maximumFractionDigits: 2 });
export const masked = (account?: string | null) => account ? "•••• " + account.replace(/[ -]/g, "").slice(-4) : "";
export const time = (date: string) => new Date(date).toLocaleString("en-MY", { timeZone: "Asia/Kuala_Lumpur", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) + " MYT";
export function amount(review: Review) {
  if (review.result.amount_sen != null) return money(review.result.amount_sen / 100);
  return review.result.fields?.amount || "";
}
