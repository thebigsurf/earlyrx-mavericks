import { describe, expect, it } from "vitest";
import { justIn } from "./MessageList";

describe("justIn", () => {
  const now = Date.parse("2026-12-13T12:00:00Z");
  it("marks an order received in the last ten minutes", () => {
    expect(justIn("2026-12-13T11:55:00Z", now)).toBe(true);
    expect(justIn("2026-12-13T11:49:59Z", now)).toBe(false);
  });
  it("never marks the demo's own messages, which are dated on the demo day", () => {
    expect(justIn("2026-11-20T08:05:00", now)).toBe(false);
    expect(justIn("not a date", now)).toBe(false);
    expect(justIn("2026-12-13T12:05:00Z", now)).toBe(false); // a clock ahead of ours is not "just in"
  });
});
