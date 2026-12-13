import { NEGATED } from "./split";
import type { Clarification, Lang, OrderLine, SaltLine, SwapItem, SwapLine } from "../types";

/**
 * Spoken ways to take the same-salt swap: "badal do", "jo hai wo bhejo", "same salt", "dusri company", "बदल दो",
 * "बदला". Plain yes/no stays the answer to "Bhej doon?".
 */
const SWAP = /(^|\s)(badal|badlo|jo\s+hai|same\s+salt|salt\s+wala|dusri\s+company|doosri\s+company|swap|बदल|बदला|जो\s+है|दुसरी\s+कंपनी)/iu;

export function wantsSwap(said: string): boolean {
  const s = said.trim();
  return SWAP.test(s) && !NEGATED.test(s); // "badalna nahi" keeps the brand
}

/** The matched lines of an order with their place on the slip, as the swap endpoint takes them. */
export function swapItems(lines: OrderLine[]): SwapItem[] {
  return lines.flatMap((l, ref) => (l.sku_id && l.qty > 0 ? [{ ref, sku_id: l.sku_id, qty: l.qty }] : []));
}

export function swapKey(items: SwapItem[]): string {
  return items.map((i) => `${i.ref}:${i.sku_id}:${i.qty}`).join("|");
}

/** What the clerk reads on the line: the brand chosen and why, beside what the chemist actually said. */
export function swapAnswer(s: SwapLine): string {
  return `Same salt: ${s.to_brand}. ${s.why.split(". ")[0].replace(/\.$/, "")}.`;
}

/**
 * Take a swap on the slip: the line becomes the in-stock brand, and the swap travels with the order as the chemist's
 * answer on that line, so the clerk sees both what was said and what was chosen. Returns null when the slip no longer
 * holds the line the swap was worked out for.
 */
export function applySwap(lines: OrderLine[], s: SwapLine): { lines: OrderLine[]; clarification: Clarification } | null {
  const line = lines[s.ref];
  if (!line || line.sku_id !== s.sku_id) return null;
  const answer = swapAnswer(s);
  const next = lines.map((l, i) =>
    i === s.ref
      ? {
          ...l,
          sku_id: s.to_sku_id,
          brand: s.to_brand,
          group: s.to_group,
          qty: s.to_qty || l.qty,
          // A count nobody said is still unsaid after a swap: the line stays held, as the server keeps it.
          status: /Quantity was not stated/.test(l.reason ?? "") ? l.status : ("matched" as const),
          chemist_answer: answer,
        }
      : l,
  );
  return { lines: next, clarification: { raw_text: line.raw_text, sku_id: s.to_sku_id, answer } };
}

/** Salts on the order that have a Jan Aushadhi generic, cheapest saving first. */
export function janAushadhiRows(salts: SaltLine[]): SaltLine[] {
  return salts.filter((s) => s.jan_aushadhi?.per_pack_rs != null).sort((a, b) => saving(b) - saving(a) || a.brand.localeCompare(b.brand));
}

function saving(s: SaltLine): number {
  const ja = s.jan_aushadhi?.per_pack_rs;
  return s.brand_mrp_rs != null && ja != null ? s.brand_mrp_rs - ja : 0;
}

/** "about a ninth of the price" style ratio, only when the brand's real MRP is known and the gap is real. */
export function fractionOf(brand: number | null, generic: number | null | undefined): string | null {
  if (brand == null || generic == null || generic <= 0 || brand <= generic * 1.2) return null;
  const n = Math.round(brand / generic);
  if (n >= 2) return `about 1/${n} of the brand's MRP`;
  return `${Math.round((1 - generic / brand) * 100)}% less than the brand's MRP`;
}

export function paise(n: number): string {
  return n >= 100 ? `₹${Math.round(n).toLocaleString("en-IN")}` : `₹${n.toFixed(2)}`;
}

/** What EarlyRx says after taking the swaps, then asks to send. */
export function swapReply(lang: Lang, swaps: SwapLine[]): string {
  const pairs = swaps.map((s) => (lang === "en" ? `${s.to_brand} for ${s.brand}` : `${s.brand} ki jagah ${s.to_brand}`));
  if (lang === "mr") return `बदलले: ${swaps.map((s) => `${s.brand} ऐवजी ${s.to_brand}`).join(", ")}.`;
  if (lang === "en") return `Swapped: ${pairs.join(", ")}.`;
  return `Badal diya: ${pairs.join(", ")}.`;
}
