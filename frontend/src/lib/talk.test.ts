import { describe, expect, it } from "vitest";
import type { OrderLine } from "../types";
import { wantsContinuous } from "./speech";
import {
  correctionText,
  saysMore,
  findLine,
  isPlainNo,
  isRepeat,
  isReset,
  isUndo,
  linesText,
  mergeLines,
  optionByNumber,
  removeTarget,
  unitLabel,
} from "./talk";

const L = (raw_text: string, qty: number, sku_id: string | null = null, brand: string | null = null, unit: string | null = null): OrderLine => ({
  raw_text, sku_id, brand, strength: null, form: null, molecule: null, group: null, qty, unit, confidence: 0.9,
  status: sku_id ? "matched" : "unknown", alternatives: [],
});

describe("talk-back intents", () => {
  it("hears 'say it again' in Hinglish, Hindi and Marathi", () => {
    for (const s of ["samajh nahi aaya", "Samajh nahin aaya?", "phir se boliye", "dobara", "समझ नहीं आया", "पुन्हा सांगा"]) expect(isRepeat(s)).toBe(true);
    for (const s of ["advance wala", "haan", "ORS das"]) expect(isRepeat(s)).toBe(false);
  });

  it("undo only when that is all that was said", () => {
    for (const s of ["galat hai", "Galat.", "wapas", "undo", "गलत है"]) expect(isUndo(s)).toBe(true);
    for (const s of ["galat dawai di", "ORS galat"]) expect(isUndo(s)).toBe(false);
  });

  it("cancel and 'naya order' clear the order", () => {
    for (const s of ["cancel", "Cancel karo", "naya order", "नया ऑर्डर"]) expect(isReset(s)).toBe(true);
    expect(isReset("Crocin ek box")).toBe(false);
  });

  it("finds the medicine to remove", () => {
    expect(removeTarget("Crocin hata do")).toBe("crocin");
    expect(removeTarget("Crocin nahi chahiye")).toBe("crocin");
    expect(removeTarget("क्रोसिन हटा दो")).toBe("क्रोसिन");
    expect(removeTarget("ORS das")).toBeNull();
    expect(removeTarget("hata do")).toBeNull();
  });

  it("a plain no is only a no, a correction is not", () => {
    for (const s of ["nahi", "Nahi.", "abhi nahi", "nahi bhejna", "नहीं", "नाही"]) expect(isPlainNo(s)).toBe(true);
    for (const s of ["ORS paanch nahi das", "haan", "Crocin ek box"]) expect(isPlainNo(s)).toBe(false);
  });

  it("turns 'X paanch nahi das' into 'X das'", () => {
    expect(correctionText("ORS paanch nahi, das")).toBe("ors das");
    expect(correctionText("ORS 5 nahi 10")).toBe("ors 10");
    expect(correctionText("nahi 700 nahi 70")).toBe("70");
    expect(correctionText("ORS das")).toBeNull();
    expect(correctionText("ORS nahi")).toBeNull();
  });

  it("picks an option by its number", () => {
    expect(optionByNumber("1", 3)).toBe(0);
    expect(optionByNumber("doosra wala", 3)).toBe(1);
    expect(optionByNumber("तीसरा", 3)).toBe(2);
    expect(optionByNumber("teesra", 2)).toBe(-1);
    expect(optionByNumber("Crocin Advance", 3)).toBe(-1);
  });
});

describe("merging a correction into the waiting order", () => {
  const order = [L("dolo 650", 10, "SKU1", "Dolo 650", "strip"), L("ors", 5, "SKU21", "ORS", "sachet"), L("crocin", 1, "SKU5", "Crocin Advance", "box")];

  it("replaces the quantity of the same medicine and keeps the rest", () => {
    const m = mergeLines(order, [L("ors", 10, "SKU21", "ORS", "sachet")]);
    expect(m.lines.map((l) => l.qty)).toEqual([10, 10, 1]);
    expect(m.changed).toHaveLength(1);
    expect(m.added).toEqual([]);
  });

  it("keeps a confirmed product when only the quantity changes (matched by what was said)", () => {
    const m = mergeLines(order, [L("crocin", 2, "SKU9", "Crocin 650", "box")]);
    expect(m.lines[2].sku_id).toBe("SKU5");
    expect(m.lines[2].qty).toBe(2);
  });

  it("adds a new medicine at the end", () => {
    const m = mergeLines(order, [L("zincovit", 2, "SKU40", "Zincovit", "strip")]);
    expect(m.lines).toHaveLength(4);
    expect(m.added).toEqual([3]);
  });

  it("finds a line by what was said or by brand", () => {
    expect(findLine(order, "crocin")).toBe(2);
    expect(findLine(order, "dolo")).toBe(0);
    expect(findLine(order, "zincovit")).toBe(-1);
  });

  it("writes the order back as text the server reads the same way", () => {
    expect(linesText(order)).toBe("Dolo 650 10 strips, ORS 5 sachets, Crocin 1 box");
  });

  it("shows unit words, not codes", () => {
    expect(unitLabel(10, "strip")).toBe("strips");
    expect(unitLabel(1, "box")).toBe("box");
    expect(unitLabel(3, null)).toBe("");
  });
});

describe("mic turn", () => {
  it("listens continuously except on Android, where Chrome already stops on silence", () => {
    expect(wantsContinuous("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131")).toBe(true);
    expect(wantsContinuous("Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131 Mobile")).toBe(false);
  });
});

describe("language and pace by voice", () => {
  it("switches language when asked", async () => {
    const { langSwitch, isSlow } = await import("./talk");
    expect(langSwitch("Marathi mein bolo")).toBe("mr");
    expect(langSwitch("मराठीत बोला")).toBe("mr");
    expect(langSwitch("English please")).toBe("en");
    expect(langSwitch("Hindi mein boliye")).toBe("hi");
    expect(langSwitch("Dolo 650 das patta")).toBeNull();
    expect(isSlow("dheere boliye")).toBe(true);
    expect(isSlow("ek ek karke")).toBe(true);
    expect(isSlow("ORS das")).toBe(false);
  });
});

describe("saysMore", () => {
  it("reads 'aur kar do' as add more, a plain count as a change", () => {
    expect(saysMore("Dolo 650 ka do patta aur kar do")).toBe(true);
    expect(saysMore("ORS das")).toBe(false);
    expect(saysMore("aur Crocin ek box")).toBe(false);
  });
});
