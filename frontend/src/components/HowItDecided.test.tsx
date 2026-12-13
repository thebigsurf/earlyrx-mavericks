import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { OrderLine } from "../types";
import { HowItDecided, lineName, readerName } from "./HowItDecided";

const line = (over: Partial<OrderLine>): OrderLine => ({
  raw_text: "dolo 5 patta", sku_id: "SKU1", brand: "Dolo 650", strength: "650 mg", form: null, molecule: null,
  group: null, qty: 5, unit: "strip", confidence: 0.75, status: "uncertain", alternatives: [], ...over,
});

describe("HowItDecided", () => {
  it("shows the order steps and each traced line", () => {
    const html = renderToStaticMarkup(
      <HowItDecided
        decided={["Read on this machine by EarlyRx's own rules: no AI call, works without internet."]}
        lines={[line({ how: ["Next best: Dolo 500 (0.92).", "Held at 0.75 by a doubt check, so a person looks first."] })]}
      />,
    );
    expect(html).toContain("How EarlyRx decided this order");
    expect(html).toContain("own rules: no AI call");
    expect(html).toContain("Next best: Dolo 500 (0.92).");
    expect(html).toContain("75%");
  });

  it("renders nothing when the backend sent no trace", () => {
    expect(renderToStaticMarkup(<HowItDecided lines={[line({})]} />)).toBe("");
  });

  it("never shows a raw reader code", () => {
    expect(readerName("offline-rules")).toBe("EarlyRx's own rules (no AI call)");
    expect(readerName("offline-sample")).toBe("a pre-recorded demo reading");
    expect(readerName("gemini-2.5-flash")).toBe("gemini-2.5-flash");
    expect(lineName(line({ brand: null, raw_text: "pantocid dsr" }))).toBe("“pantocid dsr”");
  });
});
