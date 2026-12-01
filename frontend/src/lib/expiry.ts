import type { ExpiryLot, ReturnLotIn } from "../types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-10" as printed on a strip: "Oct 2026". */
export function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return m >= 1 && m <= 12 ? `${MONTHS[m - 1]} ${y}` : ym;
}

/** "2026-11-30" as "30 Nov", without time zones getting in the way. */
export function dayMonth(iso: string): string {
  const [, m, d] = iso.split("-").map(Number);
  return m >= 1 && m <= 12 && d ? `${d} ${MONTHS[m - 1]}` : iso;
}

export type ExpiryTone = "alert" | "watch" | "muted";

/** When the batch expires, in the words a chemist reads off the strip, and how loud to say it. */
export function expiryLabel(lot: Pick<ExpiryLot, "expiry" | "days_left">): { en: string; hi: string; tone: ExpiryTone } {
  const month = monthLabel(lot.expiry);
  if (lot.days_left < 0) return { en: `Expired ${month}`, hi: "एक्सपायर हो चुकी", tone: "alert" };
  if (lot.days_left <= 31)
    return { en: `Expires in ${lot.days_left} ${lot.days_left === 1 ? "day" : "days"}`, hi: `${lot.days_left} दिन में`, tone: "alert" };
  return { en: `Expires ${month}`, hi: `${month} में`, tone: "watch" };
}

export const lotKey = (lot: Pick<ExpiryLot, "sku_id" | "batch_no">): string => `${lot.sku_id}|${lot.batch_no}`;

/** The shelf by what to do: send back now, sell first until returns open, keep (an illness is rising nearby), too late. */
export function groupLots(lots: ExpiryLot[]): Record<"ret" | "wait" | "keep" | "late", ExpiryLot[]> {
  return {
    ret: lots.filter((l) => l.action === "return"),
    wait: lots.filter((l) => l.action === "wait"),
    keep: lots.filter((l) => l.action === "keep"),
    late: lots.filter((l) => l.action === "too_late"),
  };
}

/** The return as the endpoint takes it: each ticked batch, only the units that won't sell in time. */
export function returnLots(lots: ExpiryLot[], picked: ReadonlySet<string>): ReturnLotIn[] {
  return lots
    .filter((l) => l.action === "return" && picked.has(lotKey(l)) && l.at_risk > 0)
    .map((l) => ({ sku_id: l.sku_id, batch_no: l.batch_no, qty: l.at_risk }));
}

export function returnValue(lots: ExpiryLot[], picked: ReadonlySet<string>): number {
  return Math.round(lots.filter((l) => l.action === "return" && picked.has(lotKey(l))).reduce((n, l) => n + l.value_rs, 0) * 100) / 100;
}

/** "21 strips", "1 bottle". Units in the catalogue are singular. */
export function units(n: number, unit: string): string {
  if (n === 1 || !unit) return `${n} ${unit}`.trim();
  return `${n} ${/(s|x|ch|sh)$/.test(unit) ? `${unit}es` : `${unit}s`}`;
}
