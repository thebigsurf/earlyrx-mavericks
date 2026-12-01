import { describe, expect, it } from "vitest";
import {
  rupees,
  splitConfirmQuestion,
  splitItems,
  splitKey,
  splitOverCreditReply,
  splitSentReply,
  unmatchedLines,
  wantsSplit,
  worthOffering,
} from "./split";
import type { OrderLine, SplitPlan } from "../types";

const line = (sku_id: string | null, qty: number): OrderLine => ({
  raw_text: "x",
  sku_id,
  brand: null,
  strength: null,
  form: null,
  molecule: null,
  group: null,
  qty,
  unit: "strip",
  confidence: 1,
  status: "matched",
  alternatives: [],
});

const plan = (over: Partial<SplitPlan>): SplitPlan => ({
  parts: [],
  unfilled: [],
  saving_rs: 0,
  split: false,
  lines_moved_for_stock: 0,
  note: "",
  ...over,
});

describe("wantsSplit", () => {
  it("hears the ways a chemist asks to split", () => {
    for (const s of ["baant do", "split karo", "alag alag bhejo", "बाँट दो", "वाटून पाठवा", "Baant ke bhejo"]) expect(wantsSplit(s)).toBe(true);
  });
  it("does not fire on a yes or an order", () => {
    for (const s of ["haan", "bhej do", "Dolo das patta", "ORS paanch"]) expect(wantsSplit(s)).toBe(false);
  });
});

describe("splitItems", () => {
  it("sums matched lines per item and drops unmatched ones", () => {
    const items = splitItems([line("A", 2), line(null, 5), line("A", 3), line("B", 1)]);
    expect(items).toEqual([
      { sku_id: "A", qty: 5 },
      { sku_id: "B", qty: 1 },
    ]);
    expect(splitKey(items)).toBe("A:5|B:1");
  });
});

describe("worthOffering", () => {
  const two = [{}, {}] as SplitPlan["parts"];
  it("offers a split for stock or a real saving", () => {
    expect(worthOffering(plan({ split: true, parts: two, lines_moved_for_stock: 1 }))).toBe(true);
    expect(worthOffering(plan({ split: true, parts: two, saving_rs: 80 }))).toBe(true);
  });
  it("stays quiet otherwise", () => {
    expect(worthOffering(null)).toBe(false);
    expect(worthOffering(plan({ split: false, parts: [{}] as SplitPlan["parts"] }))).toBe(false);
    expect(worthOffering(plan({ split: true, parts: two, saving_rs: 12 }))).toBe(false);
  });
});

describe("words", () => {
  it("formats rupees the Indian way", () => {
    expect(rupees(123456.4)).toBe("₹1,23,456");
  });
  it("says where it went", () => {
    expect(splitSentReply("hi", ["Sai Krupa", "Mehta"])).toBe("Bhej diya, Sai Krupa aur Mehta mein baant kar.");
    expect(splitSentReply("en", ["Sai Krupa", "Mehta"])).toBe("Sent, split between Sai Krupa and Mehta.");
  });
});

describe("review fixes", () => {
  it("does not hear 'baat' or a word that only contains a split word (#4)", () => {
    for (const s of ["baat karo", "meri baat suno", "Bantu ko bolo", "splitter"]) expect(wantsSplit(s)).toBe(false);
  });
  it("does not split when the chemist says not to (#4)", () => {
    for (const s of ["baant mat", "baant nahi", "don't split", "do not split", "alag alag nahi", "बाँट मत", "वाटू नका"])
      expect(wantsSplit(s)).toBe(false);
    expect(wantsSplit("baant do na")).toBe(true);
  });
  it("asks before sending a split by voice (#4)", () => {
    const q = splitConfirmQuestion("en", [
      { short_name: "Sai Krupa", lines: 3 },
      { short_name: "Om", lines: 1 },
    ]);
    expect(q).toBe("Sai Krupa 3, Om 1 lines. Send it split like this?");
    expect(splitConfirmQuestion("hi", [{ short_name: "Om", lines: 1 }])).toMatch(/bhej doon\?$/);
  });
  it("keeps the lines nothing matched, so the split never drops them (#11)", () => {
    const lines = [line("SKU0002", 10), { ...line(null, 4), raw_text: "Zifi 200" }, line("SKU0021", 5)];
    expect(unmatchedLines(lines)).toEqual([{ raw_text: "Zifi 200", qty: 4 }]);
  });
  it("says why an over-credit split wasn't sent (#7)", () => {
    expect(splitOverCreditReply("en", ["Om"])).toBe("That goes over your credit room at Om, so I haven't sent the split.");
  });
});
