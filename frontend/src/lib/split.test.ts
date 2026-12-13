import { describe, expect, it } from "vitest";
import {
  rupees,
  splitConfirmQuestion,
  splitItems,
  splitKey,
  splitOverCreditReply,
  splitSentReply,
  stockOutSentence,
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

describe("splitItems with a line the slip holds", () => {
  const peti = "A carton (peti, case) was said: check how many boxes that is.";
  const held = (sku_id: string, qty: number, raw_text: string): OrderLine => ({ ...line(sku_id, qty), raw_text, status: "uncertain", confidence: 0.75, reason: peti });

  it("carries the hold, its reason and the chemist's words to the split", () => {
    // "Dolo 650 das patta, Pan 40 ek peti, ORS pachaas": the slip holds Pan 40 for the clerk.
    const items = splitItems([line("DOLO", 10), held("PAN", 1, "pan 40"), line("ORS", 50)]);
    expect(items).toEqual([
      { sku_id: "DOLO", qty: 10 },
      { sku_id: "PAN", qty: 1, status: "uncertain", reason: peti, raw_text: "pan 40" },
      { sku_id: "ORS", qty: 50 },
    ]);
    // The plan is by item and count only, so a hold never refetches or changes it.
    expect(splitKey(items)).toBe("DOLO:10|PAN:1|ORS:50");
  });
  it("holds the whole item when any of its lines is held", () => {
    expect(splitItems([line("PAN", 2), held("PAN", 1, "pan 40 ek peti")])).toEqual([
      { sku_id: "PAN", qty: 3, status: "uncertain", reason: peti, raw_text: "pan 40 ek peti" },
    ]);
  });
  it("sends a certain slip exactly as before, with no hold fields", () => {
    const items = splitItems([line("DOLO", 10), line("ORS", 50)]);
    expect(JSON.stringify(items)).toBe('[{"sku_id":"DOLO","qty":10},{"sku_id":"ORS","qty":50}]');
  });
});

describe("worthOffering", () => {
  const two = [{}, {}] as SplitPlan["parts"];
  it("offers a split for stock or a real saving", () => {
    expect(worthOffering(plan({ split: true, parts: two, lines_moved_for_stock: 1 }))).toBe(true);
    expect(worthOffering(plan({ split: true, parts: two, saving_rs: 80 }))).toBe(true);
  });
  it("offers it when the whole order has to go to one other distributor", () => {
    expect(worthOffering(plan({ split: true, parts: [{}] as SplitPlan["parts"], lines_moved_for_stock: 3 }))).toBe(true);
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

describe("stockOutSentence", () => {
  const line = (brand: string, why: string) => ({ sku_id: "S", brand, unit: "strip", qty: 1, price_rs: 1, amount_rs: 1, why });
  const part = (short_name: string, lines: ReturnType<typeof line>[]) =>
    ({ distributor_id: short_name, name: short_name, short_name, delivers: "", lines, total_rs: 0, credit_room_rs: 0, over_credit: false, simulated: true });
  const plan = (parts: ReturnType<typeof part>[], unfilled: ReturnType<typeof line>[] = []): SplitPlan =>
    ({ parts, unfilled, saving_rs: 0, split: true, lines_moved_for_stock: 1, note: "" });
  it("names what the usual distributor is out of and who has it, in each language", () => {
    const p = plan([part("Sai Krupa", [line("Dolo 650", "")]), part("Mehta", [line("ORS Sachet", "Sai Krupa is out of stock.")])]);
    expect(stockOutSentence("hi", p)).toBe("Aapke usual distributor ke paas ORS Sachet stock mein nahi hai; Mehta ke paas hai.");
    expect(stockOutSentence("en", p)).toBe("Your usual distributor is out of ORS Sachet; Mehta has it.");
    expect(stockOutSentence("mr", p)).toContain("ORS Sachet स्टॉकमध्ये नाही; Mehta कडे आहे.");
  });
  it("says nothing when the usual distributor can fill everything, even if a line moved for price", () => {
    expect(stockOutSentence("hi", plan([part("Sai Krupa", [line("Dolo 650", "")]), part("Om", [line("Pan 40", "₹4 a strip less a strip than Sai Krupa.")])]))).toBe("");
  });
  it("covers a part-filled line and one nobody has", () => {
    const p = plan([part("Mehta", [line("Zinc", "Sai Krupa has only 4 strip.")])], [line("Sporlac", "None of your distributors has it in stock.")]);
    expect(stockOutSentence("en", p)).toBe("Your usual distributor is short of Zinc; Mehta can send the rest. None of your distributors has Sporlac in stock.");
  });
});
