import { describe, expect, it } from "vitest";
import { applySwap, fractionOf, janAushadhiRows, paise, swapAnswer, swapItems, swapKey, swapReply, wantsSwap } from "./swap";
import type { OrderLine, SaltLine, SwapLine } from "../types";

const line = (raw_text: string, sku_id: string | null, qty: number): OrderLine => ({
  raw_text,
  sku_id,
  brand: sku_id ? `Brand ${sku_id}` : null,
  strength: null,
  form: null,
  molecule: null,
  group: "diarrhoea",
  qty,
  unit: "sachet",
  confidence: 1,
  status: "matched",
  alternatives: [],
});

const ors: SwapLine = {
  ref: 1,
  sku_id: "SKU0021",
  brand: "ORS Sachet (WHO formula)",
  qty: 50,
  unit: "sachet",
  group: "diarrhoea",
  to_sku_id: "SKU0022",
  to_brand: "Electral Powder",
  to_group: "diarrhoea",
  to_qty: 50,
  from_price_rs: 16.8,
  to_price_rs: 19.2,
  why: "Sai Krupa is out of ORS Sachet (WHO formula). Electral Powder is the same salt and strength, and in stock.",
};

const salt = (brand: string, mrp: number | null, ja: number | null): SaltLine => ({
  sku_id: brand,
  brand,
  pack: "10 tablets",
  brand_mrp_rs: mrp,
  jan_aushadhi:
    ja == null ? null : { drug_code: "1", name: "x", unit_size: "10's", mrp_rs: ja, per_pack_rs: ja, pack: "10 tablets", match: "exact", note: "" },
});

describe("wantsSwap", () => {
  it("hears the ways a chemist takes the same salt", () => {
    for (const s of ["badal do", "haan badal do", "jo hai wo bhej do", "same salt wala", "dusri company chalegi", "बदल दो", "swap"]) {
      expect(wantsSwap(s), s).toBe(true);
    }
  });
  it("leaves yes, no and new orders alone", () => {
    for (const s of ["haan", "nahi", "Dolo das patta", "baant do"]) expect(wantsSwap(s), s).toBe(false);
  });
});

describe("swapItems", () => {
  it("keeps each matched line's place on the slip", () => {
    const items = swapItems([line("dolo", "SKU0001", 10), line("??", null, 3), line("ors", "SKU0021", 50)]);
    expect(items).toEqual([
      { ref: 0, sku_id: "SKU0001", qty: 10 },
      { ref: 2, sku_id: "SKU0021", qty: 50 },
    ]);
    expect(swapKey(items)).toBe("0:SKU0001:10|2:SKU0021:50");
  });
});

describe("applySwap", () => {
  it("changes the line and sends the swap as the chemist's answer on it", () => {
    const lines = [line("dolo das patta", "SKU0001", 10), line("ORS pachaas", "SKU0021", 50)];
    const out = applySwap(lines, ors)!;
    expect(out.lines[1]).toMatchObject({ sku_id: "SKU0022", brand: "Electral Powder", group: "diarrhoea", qty: 50 });
    expect(out.lines[0]).toBe(lines[0]);
    expect(out.clarification).toEqual({
      raw_text: "ORS pachaas",
      sku_id: "SKU0022",
      answer: "Same salt: Electral Powder. Sai Krupa is out of ORS Sachet (WHO formula).",
    });
    expect(swapAnswer(ors)).toBe(out.clarification.answer);
  });
  it("turns the swapped line green only when its count was said", () => {
    const unsaid = { ...line("ORS", "SKU0021", 1), status: "uncertain" as const, reason: "Quantity was not stated; 1 is assumed." };
    const held = { ...line("ORS pachaas", "SKU0021", 50), status: "uncertain" as const, reason: "Check which one is meant." };
    expect(applySwap([line("dolo", "SKU0001", 10), unsaid], { ...ors, to_qty: 0 })!.lines[1]).toMatchObject({ sku_id: "SKU0022", qty: 1, status: "uncertain" });
    expect(applySwap([line("dolo", "SKU0001", 10), held], ors)!.lines[1]).toMatchObject({ qty: 50, status: "matched" });
  });
  it("does nothing once the slip has changed under it", () => {
    expect(applySwap([line("dolo", "SKU0001", 10)], ors)).toBeNull();
    expect(applySwap([line("a", "SKU0001", 1), line("ORS", "SKU0099", 50)], ors)).toBeNull();
  });
});

describe("Jan Aushadhi rows", () => {
  it("lists salts with a generic, biggest saving first", () => {
    const rows = janAushadhiRows([salt("Dolo 650", 34.27, 15), salt("Zinc", null, null), salt("Ondem 4", 58.27, 6.6), salt("ORS", null, 10)]);
    expect(rows.map((r) => r.brand)).toEqual(["Ondem 4", "Dolo 650", "ORS"]);
  });
  it("says how much cheaper only when the brand MRP is known and the gap is real", () => {
    expect(fractionOf(58.27, 6.6)).toBe("about 1/9 of the brand's MRP");
    expect(fractionOf(34.27, 15)).toBe("about 1/2 of the brand's MRP");
    expect(fractionOf(20, 15)).toBe("25% less than the brand's MRP");
    expect(fractionOf(null, 6.6)).toBeNull();
    expect(fractionOf(10, 9.5)).toBeNull();
  });
  it("shows paise under a hundred rupees", () => {
    expect(paise(6.6)).toBe("₹6.60");
    expect(paise(1234.5)).toBe("₹1,235");
  });
});

describe("swapReply", () => {
  it("says what was swapped in the chemist's language", () => {
    expect(swapReply("hi", [ors])).toBe("Badal diya: ORS Sachet (WHO formula) ki jagah Electral Powder.");
    expect(swapReply("en", [ors])).toBe("Swapped: Electral Powder for ORS Sachet (WHO formula).");
    expect(swapReply("mr", [ors])).toContain("ऐवजी Electral Powder");
  });
});

describe("review fixes", () => {
  it("a swap request that says no keeps the brand (#4)", () => {
    for (const s of ["badalna nahi", "mat badlo", "don't swap", "बदल मत", "same salt nahi chahiye"]) expect(wantsSwap(s)).toBe(false);
    expect(wantsSwap("badal do")).toBe(true);
  });
  it("takes the converted pack count when the new brand's strip is smaller (#12)", () => {
    const dolo: SwapLine = {
      ...ors,
      ref: 0,
      sku_id: "SKU0002",
      brand: "Dolo 500",
      qty: 10,
      to_sku_id: "SKU0013",
      to_brand: "Pacimol 500",
      to_qty: 15,
    };
    const out = applySwap([line("Dolo das", "SKU0002", 10)], dolo);
    expect(out?.lines[0]).toMatchObject({ sku_id: "SKU0013", qty: 15 });
  });
});
