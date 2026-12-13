import type { ReorderLine, ReorderSendLine } from "../types";

/** Most a chemist can set one line to on the slip. */
export const MAX_QTY = 999;

export function clampQty(n: number): number {
  if (!Number.isFinite(n)) return 0;
  return Math.min(MAX_QTY, Math.max(0, Math.round(n)));
}

/** A count typed into a quantity box, read whole: "-5" is nothing, "1.5" rounds, letters and "1e3" are nothing. */
export function typedQty(text: string): number {
  const t = text.trim();
  return /^\d+(\.\d+)?$/.test(t) ? clampQty(Number(t)) : 0;
}

/**
 * How many of `qty` units were ordered because EarlyRx pointed at an alert. The chemist's own usual amount is filled
 * first: cutting a line cuts the extra first, and anything above the suggestion is the chemist's own demand.
 * These units are left out of the outbreak signal, so EarlyRx never mistakes its own nudge for new illness.
 */
export function promptedFor(line: Pick<ReorderLine, "base_qty" | "boost_qty">, qty: number): number {
  return Math.max(0, Math.min(line.boost_qty, clampQty(qty) - line.base_qty));
}

/** The lines to send, in slip order, without any the chemist set to zero. */
export function toSendLines(lines: ReorderLine[], qtys: Record<string, number>): ReorderSendLine[] {
  return lines
    .map((ln) => {
      const qty = clampQty(qtys[ln.sku_id] ?? ln.qty);
      return { sku_id: ln.sku_id, qty, boost_qty: promptedFor(ln, qty) };
    })
    .filter((ln) => ln.qty > 0);
}

/** When the line's last delivery runs out, in a few words, English and Hindi. */
export function dueLabel(line: Pick<ReorderLine, "days_left" | "base_qty">): { en: string; hi: string } {
  if (line.base_qty === 0) return { en: "Rising nearby", hi: "आसपास बढ़ रहा है" };
  const d = line.days_left;
  if (d < 0) return { en: d === -1 ? "Ran out yesterday" : `Ran out ${-d} days ago`, hi: "ख़त्म हो गया" };
  if (d === 0) return { en: "Runs out today", hi: "आज ख़त्म होगा" };
  if (d === 1) return { en: "Runs out tomorrow", hi: "कल ख़त्म होगा" };
  return { en: `Runs out in ${d} days`, hi: `${d} दिन में ख़त्म` };
}
