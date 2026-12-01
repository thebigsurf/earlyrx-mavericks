import { describe, expect, it } from "vitest";
import { dayMonth, expiryLabel, groupLots, lotKey, monthLabel, returnLots, returnValue, units } from "./expiry";
import type { ExpiryAction, ExpiryLot } from "../types";

const lot = (batch_no: string, action: ExpiryAction, at_risk: number, value_rs: number, days_left = 10): ExpiryLot => ({
  sku_id: `S-${batch_no}`,
  brand: `Brand ${batch_no}`,
  strength: "",
  unit: "strip",
  group: "fever",
  batch_no,
  expiry: "2026-10",
  expires_on: "2026-10-31",
  days_left,
  delivered_on: "2026-09-01",
  left: at_risk + 2,
  sells: 2,
  at_risk,
  ptr_rs: value_rs / at_risk,
  value_rs,
  dormant: false,
  action,
  advice: "",
  return_opens: "2026-09-01",
  return_closes: "2026-11-30",
  claimed: 0,
});

describe("dates as a chemist reads them", () => {
  it("prints the strip's month and short days", () => {
    expect(monthLabel("2026-10")).toBe("Oct 2026");
    expect(dayMonth("2026-11-30")).toBe("30 Nov");
    expect(monthLabel("junk")).toBe("junk");
  });
  it("says expired, days left, or the month", () => {
    expect(expiryLabel({ expiry: "2026-10", days_left: -20 })).toEqual({ en: "Expired Oct 2026", hi: "एक्सपायर हो चुकी", tone: "alert" });
    expect(expiryLabel({ expiry: "2026-11", days_left: 1 }).en).toBe("Expires in 1 day");
    expect(expiryLabel({ expiry: "2026-12", days_left: 41 })).toMatchObject({ en: "Expires Dec 2026", tone: "watch" });
  });
});

describe("the return", () => {
  const lots = [lot("A", "return", 21, 1621.2, -20), lot("B", "return", 5, 176), lot("C", "wait", 15, 606), lot("D", "keep", 3, 90)];
  it("groups the shelf by what to do", () => {
    const g = groupLots([...lots, lot("E", "too_late", 2, 96)]);
    expect([g.ret.length, g.wait.length, g.keep.length, g.late.length]).toEqual([2, 1, 1, 1]);
  });
  it("sends only ticked batches that can go back now, at the units that won't sell", () => {
    const picked = new Set(lots.map(lotKey));
    expect(returnLots(lots, picked)).toEqual([
      { sku_id: "S-A", batch_no: "A", qty: 21 },
      { sku_id: "S-B", batch_no: "B", qty: 5 },
    ]);
    expect(returnValue(lots, picked)).toBe(1797.2);
    picked.delete("S-A|A");
    expect(returnLots(lots, picked).map((l) => l.batch_no)).toEqual(["B"]);
    expect(returnValue(lots, picked)).toBe(176);
  });
  it("counts units in plain words", () => {
    expect(units(21, "strip")).toBe("21 strips");
    expect(units(1, "bottle")).toBe("1 bottle");
    expect(units(3, "box")).toBe("3 boxes");
  });
});
