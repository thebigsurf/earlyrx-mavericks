/**
 * After the order is sent: the chemist's phone call to the distributor, by voice (backend: app/followup.py).
 *
 * "Mera order kahan hai", "kitna bill hua" get an answer from the order's real state. "Ek aur add karo, Dolo 650 do
 * patta" is read back and changes the order only after "haan" or a tap. Pure helpers here; the screen is
 * components/chemist/FollowUp.tsx.
 */
import { yesNo } from "./speech";
import type { Lang } from "../types";

export type FollowUpIntent = "addon" | "status" | "unclear";
export type ChangeOp = "add" | "remove" | "set";
export type OrderStage = "received" | "checking" | "billed";

export interface FollowUpChange {
  op: ChangeOp;
  sku_id: string | null;
  name: string;
  qty: number;
  qty_before: number | null;
  unit: string | null;
  status: string;
  raw_text: string;
  note: string;
}

export interface FollowUpOrder {
  message_id: string;
  stage: OrderStage;
  stage_label: string;
  sent_at: string;
  lines: number;
  lines_unclear: number;
  total_rs: number | null;
  total_is_estimate: boolean;
  delivers: string;
  distributor: string;
  addons_waiting: number;
}

export interface FollowUpResult {
  intent: FollowUpIntent;
  reply: string;
  changes: FollowUpChange[];
  after_billing: boolean;
  needs_confirm: boolean;
  order: FollowUpOrder | null;
  problems: string[];
}

export interface ApplyResult {
  message_id: string;
  order_message_id: string;
  after_billing: boolean;
  reply: string;
}

/** What the inbox carries on an order the chemist changed after sending (`parsed.followup`). */
export interface FollowUpNote {
  after_billing?: boolean;
  order_sent_at?: string | null;
  said?: string | null;
  changes?: (string | { at?: string | null; said?: string | null; changes?: string[] })[];
}

/** Lines in the inbox carry the change marker the add-on made. */
export interface ChangedLine {
  change?: "added" | "count changed" | "removed" | null;
  qty_before?: number | null;
  qty?: number;
}

/** Sample things to say, for judges without a mic. Same pipeline as speaking. */
export const FOLLOWUP_SAMPLES: { label: string; text: string }[] = [
  { label: "Mera order kahan hai?", text: "mera order kahan hai" },
  { label: "Ek aur: Dolo 650 do patta", text: "ek aur add karo, Dolo 650 do patta" },
  { label: "Usme Pan D bhi daal do", text: "usme Pan D bhi daal do" },
  { label: "Augmentin 2 ki jagah 3", text: "Augmentin 2 ki jagah 3 kar do" },
  { label: "Azithral nikaal do", text: "Azithral nikaal do" },
  { label: "Kitna bill hua?", text: "kitna bill hua" },
];

/** While a change waits: "haan" applies it, "nahi" drops it, anything else is a new request. */
export function answerTo(text: string): "yes" | "no" | "other" {
  const t = text.trim();
  if (!t) return "other";
  const yn = yesNo(t);
  if (yn) return yn;
  // "haan jod do", "haan, daal do": a yes followed only by an add verb
  if (/^(haan|haa|han|ha|haanji|yes|ok|हाँ|हां|हो)[\s,]+(jod|jodo|jod do|daal do|dal do|kar do|add karo|bhej do|जोड़ दो|डाल दो)\s*$/iu.test(t)) {
    return "yes";
  }
  return "other";
}

const UNIT_EN: Record<string, [string, string]> = {
  strip: ["strip", "strips"],
  box: ["box", "boxes"],
  bottle: ["bottle", "bottles"],
  sachet: ["sachet", "sachets"],
  tube: ["tube", "tubes"],
  vial: ["vial", "vials"],
};

export function countText(qty: number, unit: string | null | undefined): string {
  const u = UNIT_EN[unit ?? ""];
  if (!u) return String(qty);
  return `${qty} ${qty === 1 ? u[0] : u[1]}`;
}

/** One change in plain words for the screen: "Add Dolo 650, 2 strips", "Augmentin 625 Duo: 2 to 3", "Remove Azithral 500". */
export function changeText(c: FollowUpChange): string {
  if (c.op === "remove") return `Remove ${c.name}`;
  if (c.op === "set") return `${c.name}: ${c.qty_before ?? "?"} to ${countText(c.qty, c.unit)}`;
  return `Add ${c.name}, ${countText(c.qty, c.unit)}`;
}

/** Rupees with Indian grouping: 125000 -> "₹1,25,000". */
export function rupees(n: number): string {
  const whole = Math.round(n);
  const s = String(Math.abs(whole));
  const last3 = s.slice(-3);
  const rest = s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `${whole < 0 ? "-" : ""}₹${rest ? `${rest},${last3}` : last3}`;
}

/** The three real stages, in order, for the progress strip. Nothing beyond "billed" is ever shown. */
export const STAGES: { id: OrderStage; label: string; hi: string }[] = [
  { id: "received", label: "Received", hi: "मिल गया" },
  { id: "checking", label: "Being checked", hi: "जाँच" },
  { id: "billed", label: "Approved and billed", hi: "बिल बना" },
];

export function stageIndex(stage: OrderStage): number {
  return STAGES.findIndex((s) => s.id === stage);
}

/** The words the clerk sees for a changed line. */
export function lineChangeText(line: ChangedLine | null | undefined): string | null {
  if (!line?.change) return null;
  if (line.change === "added") return "Added by the chemist after sending";
  if (line.change === "count changed") return `Count changed by the chemist: was ${line.qty_before ?? "?"}, now ${line.qty ?? "?"}`;
  if (line.change === "removed") return "Removed by the chemist";
  return null;
}

/** Flatten `parsed.followup.changes` (before billing: one entry per add-on; after billing: plain strings). */
export function noteChanges(note: FollowUpNote | null | undefined): string[] {
  if (!note?.changes) return [];
  return note.changes.flatMap((c) => (typeof c === "string" ? [c] : (c.changes ?? [])));
}

export const listenLang = (lang: string | null | undefined): Lang => (lang === "mr" || lang === "en" ? lang : "hi");

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/followup${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("We could not reach the server.");
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as { error?: { message?: string }; message?: string } | null) ?? null;
    throw new Error(err?.error?.message ?? err?.message ?? "That was not accepted. Please try again.");
  }
  return data as T;
}

export const followupApi = {
  understand: (chemistId: string, text: string, messageId?: string | null) =>
    post<FollowUpResult>("/understand", { chemist_id: chemistId, text, message_id: messageId ?? null }),
  apply: (chemistId: string, changes: FollowUpChange[], said: string, messageId?: string | null) =>
    post<ApplyResult>("/apply", { chemist_id: chemistId, changes, said, message_id: messageId ?? null }),
};
