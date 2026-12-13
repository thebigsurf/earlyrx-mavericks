import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { OrderLine } from "../../types";
import { heldCount, nextStep, replyLines, SAMPLES, sentReply, WhatsAppChat } from "./WhatsAppChat";

const line = (over: Partial<OrderLine>): OrderLine => ({
  raw_text: "dolo", sku_id: "SKU1", brand: "Dolo 650", strength: "650 mg", form: "tablet", molecule: null, group: null,
  qty: 10, unit: "strip", confidence: 0.9, status: "matched", alternatives: [],
  ...over,
});

const pan = line({ raw_text: "Pan 40 ek peti", brand: "Pan 40", qty: 1, unit: "box", status: "uncertain", reason: "A whole case is unusual for this shop." });
const garbled = line({ raw_text: "xyzol", sku_id: null, brand: null, unit: null, status: "unknown" });

describe("replyLines", () => {
  it("numbers a matched line and does not mark it held", () => {
    expect(replyLines([line({})])).toEqual([{ text: "1. Dolo 650 × 10 strip", held: false }]);
  });
  it("holds an uncertain line and carries its reason", () => {
    const [, row] = replyLines([line({}), pan]);
    expect(row).toEqual({ text: "2. Pan 40 × 1 box · check hoga", held: true, note: "A whole case is unusual for this shop." });
  });
  it("shows the raw text of an unknown line with no brand, held", () => {
    const [row] = replyLines([garbled]);
    expect(row.held).toBe(true);
    expect(row.text).toBe('1. "xyzol" · samajh nahi aaya');
  });
  it("never shows a line with no product as certain, whatever its status says", () => {
    expect(replyLines([line({ brand: null })])[0].held).toBe(true);
  });
  it("leaves the unit off when the reader gave none", () => {
    expect(replyLines([line({ unit: null })])[0].text).toBe("1. Dolo 650 × 10");
  });
});

describe("heldCount", () => {
  it("counts exactly the lines the read-back marks held", () => {
    const lines = [line({}), pan, garbled];
    expect(heldCount(lines)).toBe(2);
    expect(heldCount(lines)).toBe(replyLines(lines).filter((r) => r.held).length);
    expect(heldCount([line({})])).toBe(0);
  });
});

describe("nextStep", () => {
  it("sends the waiting order on a plain yes, in any script", () => {
    for (const yes of ["haan", "Haan", "हाँ", "yes"]) expect(nextStep(true, yes)).toBe("send");
  });
  it("drops the waiting order on a no", () => {
    expect(nextStep(true, "nahi")).toBe("drop");
    expect(nextStep(true, "Nahi")).toBe("drop");
  });
  it("reads anything else as a new order", () => {
    expect(nextStep(true, "Crocin 5 aur")).toBe("order");
    for (const s of SAMPLES) expect(nextStep(true, s)).toBe("order");
  });
  it("treats every message as an order when nothing is waiting", () => {
    expect(nextStep(false, "haan")).toBe("order");
    expect(nextStep(false, SAMPLES[0])).toBe("order");
  });
  it("ignores an empty message", () => {
    expect(nextStep(true, "   ")).toBe("none");
    expect(nextStep(false, "")).toBe("none");
  });
});

describe("sentReply", () => {
  it("says how many lines went and how many the clerk will check", () => {
    expect(sentReply("Sai Krupa Pharma", [line({}), pan])).toEqual({
      text: "Bhej diya. Sai Krupa Pharma ko 2 line ka order mil gaya.",
      note: "1 line distributor ka clerk check karega.",
    });
  });
  it("says nothing about a clerk check when every line is clear", () => {
    expect(sentReply("Sai Krupa Pharma", [line({})]).note).toBeUndefined();
  });
});

describe("WhatsAppChat", () => {
  it("opens with the honest label, the greeting and both samples", () => {
    const html = renderToStaticMarkup(
      createElement(WhatsAppChat, { chemistId: "CH020", ownerName: "Imran", distributorName: "Sai Krupa Pharma", onSend: async () => true }),
    );
    expect(html).toContain("WhatsApp is not connected in this build");
    expect(html).toContain("Namaste Imran. Order likhiye ya voice note bhejiye.");
    for (const s of SAMPLES) expect(html).toContain(s);
    expect(html).not.toContain("Haan</button>");
  });
});
