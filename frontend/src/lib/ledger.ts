import type { LedgerCustomer } from "../types";
import { dayMonth } from "./expiry";

/** "Since 14 Sep, 67 days" for what is owed; "Settled" once it isn't. */
export function sinceLabel(c: Pick<LedgerCustomer, "status" | "since" | "days_open">): string {
  if (c.status === "settled" || !c.since) return "Settled";
  if (c.days_open === 0) return "Since today";
  return `Since ${dayMonth(c.since)}, ${c.days_open} ${c.days_open === 1 ? "day" : "days"}`;
}

/** A month or more behind, still running, and paid off. */
export function groupCustomers(customers: LedgerCustomer[]): Record<"overdue" | "open" | "settled", LedgerCustomer[]> {
  return {
    overdue: customers.filter((c) => c.status === "overdue"),
    open: customers.filter((c) => c.status === "open"),
    settled: customers.filter((c) => c.status === "settled"),
  };
}

/** How much of what the shop owes its distributors the overdue udhaar would pay, as a whole percent. */
export function coverShare(overdue: number, owedByYou: number): number | null {
  if (overdue <= 0 || owedByYou <= 0) return null;
  return Math.min(100, Math.round((overdue / owedByYou) * 100));
}

/** The latest entry as one line: "Took ₹120 on 20 Nov: Dolo 650, ORS" or "Paid ₹150 on 18 Nov". */
export function lastEntry(c: Pick<LedgerCustomer, "entries">, rupees: (n: number) => string): string {
  const e = c.entries[0];
  if (!e) return "";
  const what = e.kind === "paid" ? `Paid ${rupees(e.amount_rs)}` : `Took ${rupees(e.amount_rs)}`;
  return `${what} on ${dayMonth(e.day)}${e.note ? `: ${e.note}` : ""}`;
}
