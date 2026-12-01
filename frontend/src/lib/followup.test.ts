import { describe, expect, it } from "vitest";
import {
  FOLLOWUP_SAMPLES,
  STAGES,
  answerTo,
  changeText,
  countText,
  lineChangeText,
  listenLang,
  noteChanges,
  rupees,
  stageIndex,
  type FollowUpChange,
} from "./followup";

const change = (over: Partial<FollowUpChange>): FollowUpChange => ({
  op: "add",
  sku_id: "SKU0001",
  name: "Dolo 650",
  qty: 2,
  qty_before: null,
  unit: "strip",
  status: "matched",
  raw_text: "dolo 650",
  note: "",
  ...over,
});

describe("answerTo (while a change waits)", () => {
  it("reads haan and its forms as yes", () => {
    expect(answerTo("haan")).toBe("yes");
    expect(answerTo("हाँ")).toBe("yes");
    expect(answerTo("haan jod do")).toBe("yes");
    expect(answerTo("haan, daal do")).toBe("yes");
  });
  it("reads nahi as no", () => {
    expect(answerTo("nahi")).toBe("no");
    expect(answerTo("नहीं")).toBe("no");
  });
  it("never reads silence or a new request as yes", () => {
    expect(answerTo("")).toBe("other");
    expect(answerTo("aur Crocin bhi daal do")).toBe("other");
    expect(answerTo("mera order kahan hai")).toBe("other");
  });
});

describe("plain words on screen", () => {
  it("says counts with units, no codes", () => {
    expect(countText(1, "strip")).toBe("1 strip");
    expect(countText(3, "box")).toBe("3 boxes");
    expect(countText(4, null)).toBe("4");
  });
  it("describes each change", () => {
    expect(changeText(change({}))).toBe("Add Dolo 650, 2 strips");
    expect(changeText(change({ op: "remove", name: "Azithral 500" }))).toBe("Remove Azithral 500");
    expect(changeText(change({ op: "set", name: "Augmentin 625 Duo", qty: 3, qty_before: 2 }))).toBe("Augmentin 625 Duo: 2 to 3 strips");
  });
  it("groups rupees the Indian way", () => {
    expect(rupees(1059.4)).toBe("₹1,059");
    expect(rupees(125000)).toBe("₹1,25,000");
    expect(rupees(85)).toBe("₹85");
  });
});

describe("order stages", () => {
  it("has only the real states, in order", () => {
    expect(STAGES.map((s) => s.id)).toEqual(["received", "checking", "billed"]);
    expect(stageIndex("billed")).toBe(2);
    expect(STAGES.some((s) => /deliver/i.test(s.label))).toBe(false);
  });
});

describe("clerk markers", () => {
  it("marks added and changed lines", () => {
    expect(lineChangeText({ change: "added" })).toMatch(/Added by the chemist/);
    expect(lineChangeText({ change: "count changed", qty_before: 2, qty: 3 })).toBe("Count changed by the chemist: was 2, now 3");
    expect(lineChangeText({})).toBeNull();
    expect(lineChangeText(null)).toBeNull();
  });
  it("flattens notes before and after billing", () => {
    expect(noteChanges({ changes: [{ said: "x", changes: ["Added Pan-D, 1 strip"] }, { changes: ["Removed Azithral 500"] }] })).toEqual([
      "Added Pan-D, 1 strip",
      "Removed Azithral 500",
    ]);
    expect(noteChanges({ after_billing: true, changes: ["Added Crocin Advance, 1 strip"] })).toEqual(["Added Crocin Advance, 1 strip"]);
    expect(noteChanges(null)).toEqual([]);
  });
});

describe("samples and language", () => {
  it("offers status and add-on samples for judges without a mic", () => {
    expect(FOLLOWUP_SAMPLES.length).toBeGreaterThanOrEqual(4);
    expect(FOLLOWUP_SAMPLES.some((s) => /kahan/.test(s.text))).toBe(true);
    expect(FOLLOWUP_SAMPLES.some((s) => /add karo/.test(s.text))).toBe(true);
  });
  it("falls back to Hindi", () => {
    expect(listenLang("mr")).toBe("mr");
    expect(listenLang(undefined)).toBe("hi");
  });
});
