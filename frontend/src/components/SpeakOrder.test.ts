import { describe, expect, it } from "vitest";
import type { OrderLine } from "../types";
import { ApiError } from "../api";
import { followUpText, isFollowUp, wantsEdit } from "../lib/edit";
import { awaitingSay, setAwaitingSay } from "../lib/route";
import { yesNo } from "../lib/speech";
import { ADDING, answersSayBox, askSplit, EDITING, guardNote, heardLines, heldForCount, linesToAsk, MAX_QUESTIONS, namesBrand, sendSig, splitRefused, splitRetryAnswer } from "./SpeakOrder";

const line = (status: OrderLine["status"]): OrderLine => ({
  raw_text: "x", sku_id: null, brand: null, strength: null, form: null, molecule: null, group: null,
  qty: 1, unit: null, confidence: 0.5, status, alternatives: [],
});

describe("linesToAsk", () => {
  it("asks only about lines that are not matched, in order", () => {
    expect(linesToAsk([line("matched"), line("uncertain"), line("unknown")])).toEqual([1, 2]);
  });
  it("caps the questions so talk-back never becomes a phone call", () => {
    const many = Array.from({ length: 6 }, () => line("uncertain"));
    expect(linesToAsk(many)).toHaveLength(MAX_QUESTIONS);
  });
  it("asks nothing when every line is clear", () => {
    expect(linesToAsk([line("matched")])).toEqual([]);
  });
});

describe("heardLines", () => {
  it("sends the read-back as heard: each named item with its count, nothing unnamed", () => {
    const named = { ...line("matched"), sku_id: "SKU0001", qty: 10 };
    expect(heardLines([named, line("unknown")])).toEqual([{ sku_id: "SKU0001", qty: 10 }]);
  });
});

describe("ADDING", () => {
  it("spots a follow-up that adds to the waiting order", () => {
    for (const s of ["aur Crocin bhi", "और ORS पांच", "आणि डोलो", "and five ORS"]) expect(ADDING.test(s)).toBe(true);
    for (const s of ["Dolo 650 das patta", "aurobindo"]) expect(ADDING.test(s)).toBe(false);
  });
});

describe("EDITING", () => {
  it("hears a change to the waiting order", () => {
    for (const s of ["Crocin hatao", "Crocin mat bhejo", "Dolo bees karo", "Dolo das nahi bees", "ORS tees kar do", "Crocin nahi chahiye", "क्रोसिन हटाओ", "Crocin cancel"])
      expect(EDITING.test(s)).toBe(true);
  });
  it("leaves a fresh order or a repeat alone", () => {
    for (const s of ["Dolo 650 das patta", "pichli baar wala", "Pan 40 teen strip bhejo", "Karvol plus das"])
      expect(EDITING.test(s)).toBe(false);
  });
});

describe("a spoken swap that names a brand", () => {
  it("takes only the brand named", () => {
    expect(namesBrand("Crocin badal do", "Crocin Advance")).toBe(true);
    expect(namesBrand("Crocin badal do", "Dolo 650")).toBe(false);
    expect(namesBrand("badal do", "Crocin Advance")).toBe(false);
  });
});

describe("sendSig", () => {
  it("is the same for the same order, so a retry after a failed send reuses its key and is never ordered twice", () => {
    const heard = [{ sku_id: "SKU0001", qty: 10 }];
    expect(sendSig("Dolo 650 das patta", heard, [])).toBe(sendSig("Dolo 650 das patta", [{ sku_id: "SKU0001", qty: 10 }], []));
  });
  it("changes when the order changes, so an edited order is a new send", () => {
    const a = sendSig("Dolo 650 das patta", [{ sku_id: "SKU0001", qty: 10 }], []);
    expect(sendSig("Dolo 650 das patta, Dolo bees karo", [{ sku_id: "SKU0001", qty: 20 }], [])).not.toBe(a);
    expect(sendSig("Dolo 650 das patta", [{ sku_id: "SKU0001", qty: 10 }], [{ raw_text: "dolo", sku_id: "SKU0001", answer: "650" }])).not.toBe(a);
  });
});

describe("lines held for their count", () => {
  const dolo = (over: Partial<OrderLine>): OrderLine => ({ ...line("uncertain"), raw_text: "dolo 650", brand: "Dolo 650", sku_id: "SKU0001", ...over });

  it("are not asked 'which brand?': the name was said in full, and the answer would turn an unsaid count green", () => {
    // "Dolo 650 0 patta", "Dolo 650 ek peti", "Dolo 650 tees tablet": held with 1, 1 box, 2 strips
    expect(heldForCount(dolo({ qty: 1 }))).toBe(true);
    expect(linesToAsk([dolo({ qty: 1 })])).toEqual([]);
  });
  it("still asks when the name itself is the doubt", () => {
    expect(heldForCount(dolo({ raw_text: "dolo" }))).toBe(false); // "Dolo das patta": 650 or 500?
    expect(linesToAsk([dolo({ raw_text: "dolo" })])).toEqual([0]);
    expect(heldForCount(dolo({ raw_text: "Azithromycin 500", brand: "Azee 500" }))).toBe(false); // a salt: which brand?
    expect(heldForCount(dolo({ status: "matched" }))).toBe(false);
  });
});

describe("guardNote", () => {
  it("keeps why nothing was read and drops the reader's opening line", () => {
    expect(guardNote("A symptom was named, not a medicine. Ask which medicine they want.")).toBe("A symptom was named, not a medicine. Ask which medicine they want.");
    expect(guardNote("Read by the offline speech reader (no Gemini call). A count of 0 was heard and left out: ask how many.")).toBe("A count of 0 was heard and left out: ask how many.");
    expect(guardNote("Read by the offline speech reader (no Gemini call).")).toBeUndefined();
    expect(guardNote(null)).toBeUndefined();
  });
});

describe("a yes while an udhaar say box waits", () => {
  it("goes to the order once 'send it split?' has been asked, not to the say box left waiting", () => {
    setAwaitingSay("udhaar-say", true);
    try {
      expect(awaitingSay(true)).toBe("udhaar-say"); // the box asked last: the next "haan" would be its
      const asked = { current: null as string | null };
      askSplit(asked, "plan-1");
      expect(asked.current).toBe("plan-1");
      expect(awaitingSay(true)).toBeNull(); // the split question is the last one asked
    } finally {
      setAwaitingSay("udhaar-say", false);
    }
  });
  it("hands the say box its own Save label, which is not a plain yes", () => {
    for (const s of ["haan likho", "Haan, likho", "haan", "nahi"]) expect(answersSayBox(s, "hi")).toBe(true);
    expect(answersSayBox("हो, लिहा", "mr")).toBe(true);
    expect(answersSayBox("yes save it", "en")).toBe(true);
    // Another language's label is not this box's: it would be taken as a new line, so it is not handed over.
    for (const s of ["Dolo 650 das patta", "likho Ramesh 200 udhaar", "haan Dolo bhi likho", "yes save it"]) expect(answersSayBox(s, "hi")).toBe(false);
  });
});

describe("a split that failed", () => {
  it("is over only when the server turned it down: the order slip comes back and the chemist can speak again", () => {
    for (const status of [400, 403, 404, 409, 422]) expect(splitRefused(new ApiError(status, "no"))).toBe(true);
  });
  it("keeps its retry state, and its key, when delivery is unknown", () => {
    // no network (0), a timeout, a rate limit, a server error, a 200 without a receipt, or anything that is not an API error
    for (const status of [0, 408, 429, 500, 502, 503, 200]) expect(splitRefused(new ApiError(status, "?"))).toBe(false);
    for (const err of [new Error("offline"), null, undefined, "timeout"]) expect(splitRefused(err)).toBe(false);
  });
  it("is retried by a spoken yes and dropped by a plain no; anything else is asked again", () => {
    for (const s of ["haan", "हाँ", "yes"]) expect(splitRetryAnswer(s)).toBe("retry");
    for (const s of ["nahi", "नहीं", "no"]) expect(splitRetryAnswer(s)).toBe("drop");
    for (const s of ["ruko", "abhi mat bhejo", "Dolo 650 das patta", "aur Crocin bhi"]) expect(splitRetryAnswer(s)).toBeNull();
  });
});

describe("counts while an order slip waits for 'haan'", () => {
  it("takes 'bhej do' as a yes to sending, never as words for the order (the verb 'do' is not a 2)", () => {
    for (const s of ["bhej do", "haan bhej do", "theek hai de do", "भेज दो"]) expect(yesNo(s)).toBe("yes");
  });
  it("takes a bare 'do', 'de do', 'kar do' or 'likh do' as neither a yes nor a no", () => {
    for (const s of ["do", "de do", "kar do", "likh do", "दो"]) expect(yesNo(s)).toBeNull();
  });
  it("adds an item named again with no count to the order's words: it never replaces the slip", () => {
    // "aur ORS" is appended as said; "ORS bhi" is a follow-up left as said, with no "karo" that would set a count.
    expect(ADDING.test("aur ORS")).toBe(true);
    expect(ADDING.test("ORS bhi")).toBe(false);
    expect(wantsEdit("ORS bhi")).toBe(false);
    expect(isFollowUp("ORS bhi")).toBe(true);
    expect(followUpText("ORS bhi")).toBe("ORS bhi");
    for (const s of ["aur ORS", "ORS bhi"]) expect(yesNo(s)).toBeNull();
  });
  it("asks about a re-mentioned item, and leaves a line held only for its count alone", () => {
    const ors = { ...line("uncertain"), raw_text: "ors", sku_id: "SKU0003", brand: "ORS Sachet (WHO formula)" };
    const dolo = { ...line("uncertain"), raw_text: "dolo 650", sku_id: "SKU0001", brand: "Dolo 650" };
    expect(linesToAsk([{ ...ors, qty: 50 }, ors, dolo])).toEqual([0, 1]);
  });
});
