import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { phoneUrl, PUBLIC_DEMO_URL, QrToPhone, qrPath } from "./QrToPhone";

describe("QrToPhone", () => {
  it("points a phone at the public demo from a laptop, and at the site itself when it is already public", () => {
    expect(phoneUrl({ protocol: "http:", hostname: "localhost", origin: "http://localhost:8000" })).toBe(PUBLIC_DEMO_URL);
    expect(phoneUrl({ protocol: "http:", hostname: "127.0.0.1", origin: "http://127.0.0.1:8000" })).toBe(PUBLIC_DEMO_URL);
    expect(phoneUrl({ protocol: "http:", hostname: "192.168.1.7", origin: "http://192.168.1.7:8000" })).toBe(PUBLIC_DEMO_URL); // no mic without https
    expect(phoneUrl({ protocol: "https:", hostname: "earlyrx.example.org", origin: "https://earlyrx.example.org" })).toBe("https://earlyrx.example.org");
    expect(phoneUrl(undefined)).toBe(PUBLIC_DEMO_URL);
  });
  it("draws a QR code with its three corner markers and says where it leads", () => {
    const { size, d } = qrPath(PUBLIC_DEMO_URL);
    expect(size).toBeGreaterThanOrEqual(21);
    expect(d.startsWith("M0,0h1v1h-1z")).toBe(true); // the top-left finder pattern starts dark
    const html = renderToStaticMarkup(<QrToPhone />);
    expect(html).toContain("earlyrx.metacache.in");
    expect(html).toContain("Try it on your phone");
  });
});
