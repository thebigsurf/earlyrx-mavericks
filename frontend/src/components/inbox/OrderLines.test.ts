import { describe, expect, it } from "vitest";
import { qtyTextShows } from "./OrderLines";

describe("qtyTextShows", () => {
  it("says the box is stale after a spoken change, so it is redrawn with the new quantity", () => {
    expect(qtyTextShows("5", 10)).toBe(false); // "line 2 ko 10 karo" while the box still reads 5
    expect(qtyTextShows("10", 10)).toBe(true);
  });

  it("leaves what the clerk is typing alone", () => {
    expect(qtyTextShows("", 0)).toBe(true); // cleared box, quantity not valid yet
    expect(qtyTextShows("0", 0)).toBe(true);
    expect(qtyTextShows("abc", 0)).toBe(true);
    expect(qtyTextShows("12.7", 12)).toBe(true);
    expect(qtyTextShows("012", 12)).toBe(true);
  });
});
