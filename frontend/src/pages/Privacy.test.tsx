import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Privacy } from "./Privacy";

describe("Privacy", () => {
  it("says it is not medical advice, names who processes speech and how to ask for deletion", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <Privacy />
      </MemoryRouter>,
    );
    expect(html).toContain("Not medical advice");
    expect(html).toContain("Google processes that audio");
    expect(html).toContain("Digital Personal Data Protection Act, 2023");
    expect(html).toContain("Write to the team that runs this site");
    // The patient read-back: what it is not, and what happens to what is entered.
    expect(html).toContain("does not replace what the doctor or pharmacist told you");
    expect(html).toContain("are not saved there");
  });
});
