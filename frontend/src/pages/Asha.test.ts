import { expect, it } from "vitest";
import { confirmedCorrection } from "./Asha";

const visit = {
  households_visited: 30, fever: 2, diarrhoea: 3, cough: 4, breathing: 5, rash: 6,
  children_affected: 1, referred: 1, water_issue_reported: true, language: "hi",
  alert_id: null, new_confidence: null, notes: "", transcript: "30 ghar", report_id: "rep14",
};

it("leaves a settled visit unchanged after a plain yes", () => {
  expect(confirmedCorrection(visit, visit)).toBeNull();
});

it("settles uncertain counts after explicit confirmation even if the number was right", () => {
  const text = confirmedCorrection({ ...visit, unsure: ["fever"] }, visit);
  expect(text).toBe("Corrected figures: homes visited 30, fever 2, diarrhoea 3, cough 4, breathing 5, rash 6, children affected 1, referred 1, water problem yes.");
});

it("includes the edited figures and water toggle in a correction", () => {
  const text = confirmedCorrection(visit, { ...visit, fever: 8, water_issue_reported: false });
  expect(text).toContain("fever 8");
  expect(text).toContain("water problem no.");
});
