import { describe, expect, it } from "vitest";
import { isNo, isYes, readBackText, speechTag } from "./speech";

describe("speech helpers", () => {
  it("maps languages to Indian speech tags", () => {
    expect(speechTag("hi")).toBe("hi-IN");
    expect(speechTag("mr")).toBe("mr-IN");
    expect(speechTag("en")).toBe("en-IN");
    expect(speechTag(undefined)).toBe("hi-IN");
  });

  it("reads an order back in the speaker's language", () => {
    const lines = [{ brand: "Dolo 650", raw_text: "dolo", qty: 10, unit: "strip" }, { brand: null, raw_text: "ors", qty: 5, unit: "sachet" }];
    expect(readBackText(lines, "hi")).toBe("Aapka order: Dolo 650, 10 patte. ors, 5 packet. Kul 2 cheezein.");
    expect(readBackText(lines, "en")).toBe("Your order: Dolo 650, 10 strips. ors, 5 sachets. 2 items in all.");
    expect(readBackText(lines, "mr")).toContain("एकूण 2 वस्तू");
  });

  it("uses the singular unit for a quantity of one", () => {
    const one = [{ brand: "Crocin Advance", raw_text: "crocin", qty: 1, unit: "box" }];
    expect(readBackText(one, "hi")).toBe("Aapka order: Crocin Advance, 1 dabba. Kul 1 cheez.");
    expect(readBackText(one, "en")).toBe("Your order: Crocin Advance, 1 box. 1 item in all.");
  });

  it("hears yes and no in Hindi, Marathi and English", () => {
    for (const y of ["haan bhej do", "हाँ", "yes", "theek hai", "हो"]) expect(isYes(y)).toBe(true);
    for (const n of ["nahi", "नहीं", "no wait", "नको"]) expect(isNo(n)).toBe(true);
    expect(isYes("line 3 hatao")).toBe(false);
    for (const n of ["नाही हो", "don't send", "nako", "थांबा", "abhi nahi"]) {
      expect(isNo(n)).toBe(true);
      expect(isYes(n)).toBe(false);
    }
    for (const notYes of ["aur Crocin bhi bhej do", "हाँ, लेकिन एक और चीज़ होगी", "Dolo 650 das patta"]) expect(isYes(notYes)).toBe(false);
    for (const y of ["haan bhej do ji", "हो पाठवा", "ok send it", "bilkul"]) expect(isYes(y)).toBe(y !== "bilkul");
  });
});
