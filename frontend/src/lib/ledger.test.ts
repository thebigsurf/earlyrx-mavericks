import { describe, expect, it } from "vitest";
import type { LedgerCustomer } from "../types";
import { coverShare, groupCustomers, lastEntry, sinceLabel } from "./ledger";
import { rupees } from "./split";

const c = (status: LedgerCustomer["status"], days_open = 0, since = "2026-09-14"): LedgerCustomer => ({
  customer_id: `c${status}${days_open}`,
  label: "Kulkarni aunty",
  balance_rs: 2000,
  since,
  days_open,
  last_paid: "",
  status,
  reminded_on: "",
  lang: "hi",
  message: "",
  entries: [{ entry_id: "e", day: "2026-11-20", kind: "credit", amount_rs: 120, note: "Dolo 650, ORS", simulated: false }],
  simulated: true,
});

describe("udhaar book", () => {
  it("says since when something is owed", () => {
    expect(sinceLabel(c("overdue", 67))).toBe("Since 14 Sep, 67 days");
    expect(sinceLabel(c("open", 1))).toBe("Since 14 Sep, 1 day");
    expect(sinceLabel(c("open", 0))).toBe("Since today");
    expect(sinceLabel(c("settled", 0, ""))).toBe("Settled");
  });

  it("groups who is a month behind, still running, and paid off", () => {
    const g = groupCustomers([c("overdue", 40), c("open", 3), c("settled"), c("overdue", 31)]);
    expect([g.overdue.length, g.open.length, g.settled.length]).toEqual([2, 1, 1]);
  });

  it("sets overdue udhaar against what the shop owes", () => {
    expect(coverShare(5020, 52134)).toBe(10);
    expect(coverShare(9000, 3000)).toBe(100);
    expect(coverShare(0, 52134)).toBeNull();
    expect(coverShare(500, 0)).toBeNull();
  });

  it("reads the latest entry in one line", () => {
    expect(lastEntry(c("open", 1), rupees)).toBe("Took ₹120 on 20 Nov: Dolo 650, ORS");
    expect(lastEntry({ entries: [] }, rupees)).toBe("");
  });
});
