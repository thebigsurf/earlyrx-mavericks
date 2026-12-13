import { describe, expect, it } from "vitest";
import { dataChecks } from "./AlertDetail";

const cell = (group: string, pin: string, ratio: number) => ({ group, pin, ratio });

describe("dataChecks", () => {
  it("never lists a respiratory rise as a reason against a diarrhoea alert", () => {
    const checks = dataChecks({ group: "diarrhoea", pins: ["400019", "400022"], breadth: 0.41 }, [cell("respiratory", "400022", 1.46), cell("respiratory", "400019", 1.12)]);
    expect(checks.map((c) => c.text).join(" ")).not.toMatch(/respiratory|air/i);
    expect(checks.every((c) => c.ok)).toBe(true);
  });
  it("keeps the respiratory check for a fever alert, where it is a real alternative", () => {
    const up = dataChecks({ group: "fever", pins: ["400043"], breadth: 0.3 }, [cell("respiratory", "400043", 1.5)]);
    expect(up.find((c) => /Respiratory/.test(c.text))).toMatchObject({ ok: false });
    const flat = dataChecks({ group: "fever", pins: ["400043"], breadth: 0.3 }, [cell("respiratory", "400043", 1.0)]);
    expect(flat.find((c) => /Respiratory/.test(c.text))).toMatchObject({ ok: true });
  });
});
