import { describe, expect, it } from "vitest";
import type { OrderLine } from "../types";
import { ADDING, linesToAsk, MAX_QUESTIONS } from "./SpeakOrder";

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

describe("ADDING", () => {
  it("spots a follow-up that adds to the waiting order", () => {
    for (const s of ["aur Crocin bhi", "और ORS पांच", "आणि डोलो", "and five ORS"]) expect(ADDING.test(s)).toBe(true);
    for (const s of ["Dolo 650 das patta", "aurobindo"]) expect(ADDING.test(s)).toBe(false);
  });
});
