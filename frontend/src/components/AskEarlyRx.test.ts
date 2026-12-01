import { describe, expect, it } from "vitest";
import { tuckNext } from "./AskEarlyRx";
import { days } from "./officer/TimelinessStrip";

describe("tuckNext", () => {
  it("tucks while scrolling down past the top", () => expect(tuckNext(false, 400, 300, false)).toBe(true));
  it("comes back on scroll up", () => expect(tuckNext(true, 300, 400, false)).toBe(false));
  it("stays out near the top and at the end of the page", () => {
    expect(tuckNext(true, 40, 20, false)).toBe(false);
    expect(tuckNext(true, 900, 800, true)).toBe(false);
  });
  it("ignores tiny jitters", () => expect(tuckNext(true, 402, 400, false)).toBe(true));
});

describe("7-1-7 day labels", () => {
  it("reads whole and part days", () => {
    expect(days(1)).toBe("1 day");
    expect(days(3)).toBe("3 days");
    expect(days(2.5)).toBe("2.5 days");
  });
  it("reads same day, hours and missing", () => {
    expect(days(0)).toBe("same day");
    expect(days(0.25)).toBe("6 h");
    expect(days(null)).toBe("–");
  });
});
