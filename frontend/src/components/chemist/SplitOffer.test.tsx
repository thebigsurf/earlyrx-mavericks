import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { SplitPart, SplitPlan } from "../../types";
import { SplitOffer } from "./SplitOffer";

const part = (distributor_id: string, short_name: string, over_credit: boolean, simulated: boolean): SplitPart => ({
  distributor_id,
  name: short_name,
  short_name,
  delivers: "today",
  lines: [{ sku_id: "SKU0002", brand: "Dolo 500", qty: 10, unit: "strip", price_rs: 30, amount_rs: 300, why: "In stock here." }],
  total_rs: 300,
  credit_room_rs: 100,
  over_credit,
  simulated,
});

const plan = (over: boolean): SplitPlan => ({
  parts: [part("DIST01", "Sai Krupa", false, false), part("DIST02", "Om", over, true)],
  unfilled: [],
  saving_rs: 120,
  split: true,
  lines_moved_for_stock: 1,
  note: "Simulated.",
});

describe("SplitOffer", () => {
  it("offers Send when every part fits its credit room", () => {
    expect(renderToStaticMarkup(<SplitOffer plan={plan(false)} onSend={() => undefined} />)).toContain("Send split");
  });
  it("takes Send away and says why when a part is over credit (#7)", () => {
    const html = renderToStaticMarkup(<SplitOffer plan={plan(true)} onSend={() => undefined} />);
    expect(html).not.toContain("Send split");
    expect(html).toContain("over your credit room at Om");
  });
  it("says the whole order moves when the usual distributor has none of it", () => {
    const one: SplitPlan = { ...plan(false), parts: [part("DIST02", "Om", false, true)] };
    const html = renderToStaticMarkup(<SplitOffer plan={one} onSend={() => undefined} />);
    expect(html).toContain("Om has it all");
    expect(html).toContain("Send to Om");
    expect(html).not.toContain("Om is short");
  });
});
