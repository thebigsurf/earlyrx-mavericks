import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SayBox } from "./SayBox";

describe("SayBox", () => {
  it("has its live region in the page before the first reply, so the first answer is read out (#14)", () => {
    const html = renderToStaticMarkup(
      <SayBox id="t" lang="hi" label="Say it" examples={["Sharma ji 200 udhaar", "Sharma ji ne 100 diye"]} action="Add" onSay={async () => null} />,
    );
    expect(html).toContain('aria-live="polite"');
    expect(html).toMatch(/aria-live="polite"[^>]*>For example/);
  });
});
