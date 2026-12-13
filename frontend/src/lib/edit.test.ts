import { describe, expect, it } from "vitest";
import { editText, followUpText, isFollowUp, wantsEdit, isRepeatOrder } from "./edit";

describe("spoken changes to a waiting order", () => {
  it("hears a change that names an item", () => {
    for (const s of ["Crocin hatao", "Crocin mat bhejo", "Crocin nahi chahiye", "Dolo bees karo", "Dolo das nahi bees", "ORS tees kar do", "क्रोसिन हटाओ", "Crocin nahi"])
      expect(wantsEdit(s)).toBe(true);
  });
  it("keeps a plain no a no", () => {
    for (const s of ["nahi", "nahi nahi", "abhi mat bhejo", "mat bhejo", "sab cancel", "नहीं", "nahi bhaiya baad mein"]) expect(wantsEdit(s)).toBe(false);
  });
  it("leaves a fresh order or a repeat alone", () => {
    for (const s of ["Dolo 650 das patta", "pichli baar wala", "Pan 40 teen strip bhejo", "Karvol plus das"]) expect(wantsEdit(s)).toBe(false);
  });
  it("reads a trailing no after a name as taking it off", () => {
    expect(editText("Crocin nahi")).toBe("Crocin hatao");
    expect(editText("Dolo das nahi bees")).toBe("Dolo das nahi bees");
  });

  it("adds a plain follow-up to the waiting order, as a change when it names an item with a count", () => {
    expect(followUpText("haan bhej do but ORS tees")).toBe("ORS tees karo");
    expect(followUpText("Pan 40 das")).toBe("Pan 40 das karo");
    expect(followUpText("Crocin bhi")).toBe("Crocin bhi");
    expect(isFollowUp("Pan 40 das")).toBe(true);
    for (const r of ["pichli baar wala", "last time wala bhejo", "पिछली बार वाला"]) expect(isFollowUp(r)).toBe(false);
  });
});

describe("isRepeatOrder", () => {
  it("knows 'pichli baar wala' as a new order even with a 'mat' in it", () => {
    for (const s of ["pichli baar wala, bas Dolo mat bhejna", "same as last time but no Dolo", "पिछली बार वाला भेजो"]) expect(isRepeatOrder(s)).toBe(true);
    for (const s of ["Dolo mat bhejna", "Calpol 650", "chhodo"]) expect(isRepeatOrder(s)).toBe(false);
  });
});

describe("English 'no <item>'", () => {
  it("takes that item off instead of dropping the whole order", () => {
    for (const s of ["no Dolo", "No Dolo.", "not the ORS", "without Crocin"]) expect(wantsEdit(s)).toBe(true);
    expect(editText("no Dolo")).toBe("Dolo hatao");
    expect(editText("not the ORS")).toBe("ORS hatao");
  });
  it("leaves a plain no, a wait and a not-now alone", () => {
    for (const s of ["no", "no no", "no wait", "not now", "no thanks", "not yet", "no problem", "no, send it"]) expect(wantsEdit(s)).toBe(false);
  });
});
