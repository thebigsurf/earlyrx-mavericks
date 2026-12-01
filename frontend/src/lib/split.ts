import type { OrderLine, SplitItem, SplitPlan } from "../types";

/**
 * Spoken ways to ask for the split: "baant do", "split karo", "alag alag bhejo", "वाटून पाठवा". Whole words only, so
 * "baat" ("ek baat aur...") or "alag se bill" never count, and any "nahi", "mat" or "don't" in the line means no.
 */
const SPLIT = /(?<![\p{L}\p{M}])(baant|bant|split|alag[\s-]?alag|बाँट|बांट|अलग[\s-]?अलग|वाटून|वाटा|स्प्लिट)(?![\p{L}\p{M}])/iu;
/** "nahi", "mat", "no", "don't", "नहीं", "मत", "नको": the chemist is saying not to. */
export const NEGATED = /(?<![\p{L}\p{M}])(nahi|nahin|nahee|mat|no|not|don'?t|do\s+not|नहीं|नही|मत|नको|नका)(?![\p{L}\p{M}])/iu;

export function wantsSplit(said: string): boolean {
  const s = said.trim();
  return SPLIT.test(s) && !NEGATED.test(s);
}

/** Lines EarlyRx couldn't match to the catalogue, so a split still carries them to the usual distributor. */
export function unmatchedLines(lines: OrderLine[]): { raw_text: string; qty: number }[] {
  return lines.filter((l) => !l.sku_id && l.raw_text.trim()).map((l) => ({ raw_text: l.raw_text.trim().slice(0, 200), qty: Math.max(1, l.qty) }));
}

/** What EarlyRx asks before sending a split by voice: where each part goes, then "send it split?". */
export function splitConfirmQuestion(lang: "hi" | "mr" | "en", parts: { short_name: string; lines: number }[]): string {
  const each = parts.map((p) => `${p.short_name} ${p.lines}`);
  if (lang === "mr") return `${each.join(", ")} ओळी. असं वाटून पाठवू?`;
  if (lang === "en") return `${each.join(", ")} lines. Send it split like this?`;
  return `${each.join(", ")} line. Aise baant kar bhej doon?`;
}

/** Said when a split can't go because a part is over the credit room there. Nothing is sent. */
export function splitOverCreditReply(lang: "hi" | "mr" | "en", names: string[]): string {
  const who = names.join(", ");
  if (lang === "mr") return `${who} कडे क्रेडिट मर्यादा ओलांडते, म्हणून वाटून पाठवलं नाही.`;
  if (lang === "en") return `That goes over your credit room at ${who}, so I haven't sent the split.`;
  return `${who} par credit limit se upar ja raha hai, isliye baant kar nahi bheja.`;
}

/** The matched lines of an order, summed per item, as the split endpoint takes them. */
export function splitItems(lines: OrderLine[]): SplitItem[] {
  const by = new Map<string, number>();
  for (const l of lines) {
    if (l.sku_id && l.qty > 0) by.set(l.sku_id, (by.get(l.sku_id) ?? 0) + l.qty);
  }
  return [...by].map(([sku_id, qty]) => ({ sku_id, qty }));
}

/** A stable key for an order's lines, so the plan is fetched once per order and again when it changes. */
export function splitKey(items: SplitItem[]): string {
  return items.map((i) => `${i.sku_id}:${i.qty}`).join("|");
}

/** Offer the split only when it changes something: a part going elsewhere for stock, or a real saving. */
export function worthOffering(plan: SplitPlan | null | undefined): boolean {
  return !!plan && plan.split && plan.parts.length > 1 && (plan.lines_moved_for_stock > 0 || plan.saving_rs >= 50);
}

export function rupees(n: number): string {
  return `₹${Math.round(n).toLocaleString("en-IN")}`;
}

/** What EarlyRx says once a split is sent, in the chemist's language. */
export function splitSentReply(lang: "hi" | "mr" | "en", names: string[]): string {
  const list = names.join(lang === "en" ? " and " : lang === "mr" ? " आणि " : " aur ");
  if (lang === "mr") return `पाठवले, ${list} मध्ये वाटून.`;
  if (lang === "en") return `Sent, split between ${list}.`;
  return `Bhej diya, ${list} mein baant kar.`;
}
