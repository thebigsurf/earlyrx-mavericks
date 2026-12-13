import { describe, expect, it } from "vitest";
import { clampQty, dueLabel, promptedFor, toSendLines, typedQty } from "./reorder";
import type { ReorderLine } from "../types";

const line = (over: Partial<ReorderLine>): ReorderLine => ({
  sku_id: "S1",
  brand: "Norflox",
  strength: "400 mg",
  unit: "strip",
  group: "diarrhoea",
  qty: 10,
  base_qty: 5,
  boost_qty: 5,
  per_week: 4,
  days_left: 3,
  runs_out: "2026-11-23",
  last_ordered: "2026-10-29",
  last_qty: 17,
  reason: "",
  boost_reason: "alert",
  ...over,
});

describe("promptedFor", () => {
  it("counts the whole extra when the suggestion is taken as is", () => {
    expect(promptedFor(line({}), 10)).toBe(5);
  });
  it("cuts the extra first when the chemist orders less", () => {
    expect(promptedFor(line({}), 7)).toBe(2);
    expect(promptedFor(line({}), 4)).toBe(0);
  });
  it("treats anything above the suggestion as the chemist's own demand", () => {
    expect(promptedFor(line({}), 20)).toBe(5);
  });
  it("counts all of a radar top-up as prompted, up to what was suggested", () => {
    const radar = line({ qty: 3, base_qty: 0, boost_qty: 3 });
    expect(promptedFor(radar, 2)).toBe(2);
    expect(promptedFor(radar, 6)).toBe(3);
  });
  it("is zero for a line with no alert", () => {
    expect(promptedFor(line({ boost_qty: 0, qty: 5 }), 5)).toBe(0);
  });
});

describe("toSendLines", () => {
  it("uses edits, keeps order and drops lines set to zero", () => {
    const lines = [line({ sku_id: "A" }), line({ sku_id: "B", qty: 4, base_qty: 4, boost_qty: 0 }), line({ sku_id: "C" })];
    expect(toSendLines(lines, { A: 6, B: 0 })).toEqual([
      { sku_id: "A", qty: 6, boost_qty: 1 },
      { sku_id: "C", qty: 10, boost_qty: 5 },
    ]);
  });
});

describe("clampQty", () => {
  it("rounds and keeps quantities between 0 and 999", () => {
    expect(clampQty(2.6)).toBe(3);
    expect(clampQty(-4)).toBe(0);
    expect(clampQty(5000)).toBe(999);
    expect(clampQty(Number.NaN)).toBe(0);
  });
});

describe("dueLabel", () => {
  it("says when the last delivery runs out", () => {
    expect(dueLabel({ days_left: -2, base_qty: 3 }).en).toBe("Ran out 2 days ago");
    expect(dueLabel({ days_left: -1, base_qty: 3 }).en).toBe("Ran out yesterday");
    expect(dueLabel({ days_left: 0, base_qty: 3 }).en).toBe("Runs out today");
    expect(dueLabel({ days_left: 1, base_qty: 3 }).en).toBe("Runs out tomorrow");
    expect(dueLabel({ days_left: 4, base_qty: 3 }).en).toBe("Runs out in 4 days");
  });
  it("labels a radar top-up as rising nearby", () => {
    expect(dueLabel({ days_left: 0, base_qty: 0 }).en).toBe("Rising nearby");
  });
});

describe("typedQty", () => {
  it("reads a typed count whole, never from its digits alone", () => {
    expect(typedQty("12")).toBe(12);
    expect(typedQty(" 7 ")).toBe(7);
    expect(typedQty("1.5")).toBe(2);
    expect(typedQty("-5")).toBe(0); // was 5
    expect(typedQty("1e3")).toBe(0); // was 13
    expect(typedQty("")).toBe(0);
    expect(typedQty("abc")).toBe(0);
  });
});
