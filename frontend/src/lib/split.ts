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
  if (lang === "mr") return `${each.join(", ")} ओळी. असे वाटून पाठवू का?`;
  if (lang === "en") return `${each.join(", ")} lines. Send it split like this?`;
  return `${each.join(", ")} line. Aise baant kar bhej doon?`;
}

/** Said when a split can't go because a part is over the credit room there. Nothing is sent. */
export function splitOverCreditReply(lang: "hi" | "mr" | "en", names: string[]): string {
  const who = names.join(", ");
  if (lang === "mr") return `${who} कडे क्रेडिट मर्यादा ओलांडली जाते, म्हणून वाटून पाठवले नाही.`;
  if (lang === "en") return `That goes over your credit room at ${who}, so I haven't sent the split.`;
  return `${who} par credit limit se upar ja raha hai, isliye baant kar nahi bheja.`;
}

/**
 * The lines of an order that name an item, summed per item, as the split endpoint takes them. A line the slip holds
 * (not "matched") carries its status, reason and the chemist's words, so it is held in whichever part it lands; a
 * certain line is the bare item and count.
 */
export function splitItems(lines: OrderLine[]): SplitItem[] {
  const by = new Map<string, SplitItem>();
  for (const l of lines) {
    if (!l.sku_id || l.qty <= 0) continue;
    const item = by.get(l.sku_id) ?? { sku_id: l.sku_id, qty: 0 };
    item.qty += l.qty;
    if (l.status !== "matched" && !item.status) {
      item.status = l.status;
      const reason = (l.reason ?? "").trim().slice(0, 300);
      const said = l.raw_text.trim().slice(0, 200);
      if (reason) item.reason = reason;
      if (said) item.raw_text = said;
    }
    by.set(l.sku_id, item);
  }
  return [...by.values()];
}

/** A stable key for an order's lines, so the plan is fetched once per order and again when it changes. */
export function splitKey(items: SplitItem[]): string {
  return items.map((i) => `${i.sku_id}:${i.qty}`).join("|");
}

/**
 * Offer the split only when it changes something: a part going elsewhere for stock, or a real saving. That includes a
 * "split" of one part, when the usual distributor has none of it and another has it all.
 */
export function worthOffering(plan: SplitPlan | null | undefined): boolean {
  return !!plan && plan.split && plan.parts.length > 0 && (plan.lines_moved_for_stock > 0 || plan.saving_rs >= 50);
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

/**
 * The usual distributor's stock-outs, for the spoken read-back: said before "send it?", so the chemist hears that a
 * line can't come from the usual distributor before being asked to confirm. Empty when the usual one can fill it all.
 */
export function stockOutSentence(lang: "hi" | "mr" | "en", plan: SplitPlan): string {
  const out: string[] = [];
  for (const part of plan.parts) {
    const gone = part.lines.filter((l) => /(out of stock\.|doesn't carry it\.)$/.test(l.why)).map((l) => l.brand);
    const low = part.lines.filter((l) => l.why.includes(" has only ")).map((l) => l.brand);
    const at = part.short_name;
    if (gone.length) {
      const what = gone.join(", ");
      out.push(lang === "mr" ? `तुमच्या नेहमीच्या वितरकाकडे ${what} स्टॉकमध्ये नाही; ${at} कडे आहे.`
        : lang === "en" ? `Your usual distributor is out of ${what}; ${at} has it.`
        : `Aapke usual distributor ke paas ${what} stock mein nahi hai; ${at} ke paas hai.`);
    }
    if (low.length) {
      const what = low.join(", ");
      out.push(lang === "mr" ? `तुमच्या नेहमीच्या वितरकाकडे ${what} कमी आहे; उरलेले ${at} कडून येऊ शकते.`
        : lang === "en" ? `Your usual distributor is short of ${what}; ${at} can send the rest.`
        : `Aapke usual distributor ke paas ${what} kam hai; baaki ${at} se aa sakta hai.`);
    }
  }
  if (plan.unfilled.length) {
    const what = plan.unfilled.map((l) => l.brand).join(", ");
    out.push(lang === "mr" ? `${what} तुमच्या कोणत्याही वितरकाकडे स्टॉकमध्ये नाही.`
      : lang === "en" ? `None of your distributors has ${what} in stock.`
      : `${what} aapke kisi distributor ke paas stock mein nahi hai.`);
  }
  return out.join(" ");
}
