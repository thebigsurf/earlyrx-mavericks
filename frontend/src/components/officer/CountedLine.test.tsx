import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { countedText, type Counted } from "../../lib/counted";
import { CountedLines } from "./CountedLine";

const ORS = { pin: "400022", sku_id: "SKU0021", brand: "ORS Sachet", units: 5, unit: "sachet", orders: 1 };
const counted = (lines: Counted["lines"]): Counted => ({
  alert_id: "diarrhoea-400019",
  group: "diarrhoea",
  lines,
  total_units: lines.reduce((n, l) => n + l.units, 0),
});

describe("counted beat on the officer screen", () => {
  it("shows what an approved order added, with the pin", () => {
    const html = renderToStaticMarkup(<CountedLines counted={counted([ORS])} />);
    expect(html).toContain("+5 ORS Sachet from today&#x27;s approved orders, pin 400022");
  });

  it("shows nothing with no live orders, or before the data arrives", () => {
    expect(renderToStaticMarkup(<CountedLines counted={counted([])} />)).toBe("");
    expect(renderToStaticMarkup(<CountedLines counted={null} />)).toBe("");
  });

  it("caps the list at three and says how many more", () => {
    const lines = ["A", "B", "C", "D"].map((b, i) => ({ ...ORS, sku_id: `S${i}`, brand: b }));
    const html = renderToStaticMarkup(<CountedLines counted={counted(lines)} />);
    expect(html.match(/from today/g)).toHaveLength(3);
    expect(html).toContain("and 1 more");
  });

  it("writes fractional units with one decimal", () => {
    expect(countedText({ ...ORS, units: 2.5 })).toBe("+2.5 ORS Sachet from today's approved orders, pin 400022");
  });
});
