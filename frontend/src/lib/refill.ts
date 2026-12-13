import type { RefillPatient, RefillStock } from "../types";
import { dayMonth } from "./expiry";

export type RefillTone = "alert" | "watch" | "normal" | "muted";

const days = (n: number): string => `${n} ${n === 1 ? "day" : "days"}`;

/** When the patient's medicine runs out, in the shop's words, and how loud to say it. */
export function dueLabel(p: Pick<RefillPatient, "status" | "due_on" | "days_to_due">): { en: string; hi: string; tone: RefillTone } {
  const d = p.days_to_due;
  switch (p.status) {
    case "lapsed":
      return { en: `Ran out ${dayMonth(p.due_on)}, ${days(-d)} ago`, hi: `${-d} दिन से नहीं आए`, tone: "alert" };
    case "due":
      if (d < 0) return { en: `Ran out ${days(-d)} ago`, hi: "दवा ख़त्म", tone: "alert" };
      if (d === 0) return { en: "Runs out today", hi: "आज ख़त्म होगी", tone: "alert" };
      return { en: d === 1 ? "Runs out tomorrow" : `Runs out in ${days(d)}`, hi: d === 1 ? "कल ख़त्म होगी" : `${d} दिन में ख़त्म`, tone: "watch" };
    case "soon":
      return { en: `Runs out ${dayMonth(p.due_on)}`, hi: `${d} दिन में`, tone: "watch" };
    case "stopped":
      return { en: "Stopped", hi: "बंद", tone: "muted" };
    default:
      return { en: `Next ${dayMonth(p.due_on)}`, hi: `${dayMonth(p.due_on)} को`, tone: "normal" };
  }
}

/** Who needs the shop now (ran out or runs out within two days), who is coming up this week, and everyone else. */
export function groupPatients(patients: RefillPatient[]): Record<"now" | "soon" | "rest", RefillPatient[]> {
  return {
    now: patients.filter((p) => p.status === "lapsed" || p.status === "due"),
    soon: patients.filter((p) => p.status === "soon"),
    rest: patients.filter((p) => p.status === "ok" || p.status === "stopped"),
  };
}

/** "2 strips", "1 strip", "3 bottles": the unit the shop sells it in. */
export function units(qty: number, unit: string): string {
  const u = unit || "unit";
  return `${qty} ${qty === 1 ? u : u.endsWith("s") ? u : `${u}s`}`;
}

/** "every month", "every 2 weeks", "every 10 days". */
export function every(n: number): string {
  if (n === 30 || n === 31) return "every month";
  if (n === 7) return "every week";
  if (n % 7 === 0) return `every ${n / 7} weeks`;
  return `every ${n} days`;
}

export const remindedToday = (p: Pick<RefillPatient, "reminded_on">, today: string): boolean => p.reminded_on === today;

/** What the week's refills need, and how much of it only a reminder will sell. */
export function stockTotals(stock: RefillStock[]): { lines: number; qty: number; lapsed: number } {
  return {
    lines: stock.length,
    qty: stock.reduce((a, s) => a + s.qty, 0),
    lapsed: stock.reduce((a, s) => a + s.lapsed_qty, 0),
  };
}
