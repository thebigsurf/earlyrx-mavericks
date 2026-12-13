import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { api } from "../../api";
import { BillingExport } from "./BillingExport";

describe("BillingExport", () => {
  it("links to the order's CSV export with the plain label", () => {
    const html = renderToStaticMarkup(<BillingExport orderId="ord_abc123" />);
    expect(html).toContain('href="/api/orders/ord_abc123/export.csv"');
    expect(html).toContain("download");
    expect(html).toContain("Download for billing (CSV)");
    expect(html.toLowerCase()).not.toContain("integration");
  });

  it("escapes the order id in the URL", () => {
    expect(api.orderExportUrl("ord/1 2")).toBe("/api/orders/ord%2F1%202/export.csv");
  });
});
