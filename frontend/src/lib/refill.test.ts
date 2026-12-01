import { describe, expect, it } from "vitest";
import type { RefillPatient } from "../types";
import { dueLabel, every, groupPatients, remindedToday, stockTotals, units } from "./refill";

const p = (status: RefillPatient["status"], days_to_due: number, due_on = "2026-11-22"): RefillPatient => ({
  patient_id: `${status}${days_to_due}`,
  label: "Sharma ji",
  sku_id: "SKU0123",
  brand: "Glycomet 500",
  unit: "strip",
  group: "chronic_diabetes",
  qty: 2,
  every_days: 30,
  last_bought: "2026-10-23",
  due_on,
  days_to_due,
  status,
  reminded_on: "",
  lang: "hi",
  message: "",
  simulated: true,
});

describe("refill reminders", () => {
  it("says when the medicine runs out, loudest for a patient who stopped coming", () => {
    expect(dueLabel(p("lapsed", -10, "2026-11-10"))).toEqual({ en: "Ran out 10 Nov, 10 days ago", hi: "10 दिन से नहीं आए", tone: "alert" });
    expect(dueLabel(p("due", 0)).en).toBe("Runs out today");
    expect(dueLabel(p("due", 1)).en).toBe("Runs out tomorrow");
    expect(dueLabel(p("due", 2))).toMatchObject({ en: "Runs out in 2 days", tone: "watch" });
    expect(dueLabel(p("soon", 5, "2026-11-25")).en).toBe("Runs out 25 Nov");
    expect(dueLabel(p("ok", 20, "2026-12-10"))).toMatchObject({ en: "Next 10 Dec", tone: "normal" });
    expect(dueLabel(p("stopped", 20)).tone).toBe("muted");
  });

  it("groups who needs the shop now, this week and later", () => {
    const g = groupPatients([p("lapsed", -9), p("due", 1), p("soon", 5), p("ok", 20), p("stopped", 0)]);
    expect(g.now.map((x) => x.status)).toEqual(["lapsed", "due"]);
    expect(g.soon).toHaveLength(1);
    expect(g.rest.map((x) => x.status)).toEqual(["ok", "stopped"]);
  });

  it("counts in the shop's units and its rhythm", () => {
    expect(units(1, "strip")).toBe("1 strip");
    expect(units(3, "strip")).toBe("3 strips");
    expect(units(2, "")).toBe("2 units");
    expect([every(30), every(7), every(14), every(10)]).toEqual(["every month", "every week", "every 2 weeks", "every 10 days"]);
  });

  it("knows a reminder went today and what only a reminder will sell", () => {
    expect(remindedToday({ reminded_on: "2026-11-20" }, "2026-11-20")).toBe(true);
    expect(remindedToday({ reminded_on: "" }, "2026-11-20")).toBe(false);
    const s = stockTotals([
      { sku_id: "a", brand: "Concor 5", unit: "strip", qty: 3, patients: 2, lapsed_qty: 0 },
      { sku_id: "b", brand: "Amlong 5", unit: "strip", qty: 2, patients: 1, lapsed_qty: 2 },
    ]);
    expect(s).toEqual({ lines: 2, qty: 5, lapsed: 2 });
  });
});
