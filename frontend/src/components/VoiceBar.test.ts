import { describe, expect, it } from "vitest";
import { PHASE_LABEL, voicePhase } from "./VoiceBar";

const base = { live: false, busy: false, speaking: false, waitingFor: null };

describe("voicePhase", () => {
  it("is idle with nothing going on", () => {
    expect(voicePhase(base)).toBe("idle");
  });
  it("puts the chemist's own voice first, even mid-reply", () => {
    expect(voicePhase({ ...base, live: true, busy: true, speaking: true, waitingFor: "confirm" })).toBe("listening");
  });
  it("shows reading before speaking, and speaking before the wait", () => {
    expect(voicePhase({ ...base, busy: true, speaking: true })).toBe("thinking");
    expect(voicePhase({ ...base, speaking: true, waitingFor: "confirm" })).toBe("speaking");
  });
  it("asks for haan, or for an answer, once the reply has been said", () => {
    expect(voicePhase({ ...base, waitingFor: "confirm" })).toBe("confirm");
    expect(voicePhase({ ...base, waitingFor: "answer" })).toBe("answer");
  });
  it("has an English and a Hindi label for every state", () => {
    for (const l of Object.values(PHASE_LABEL)) {
      expect(l.en.length).toBeGreaterThan(0);
      expect(l.hi).toMatch(/[ऀ-ॿ]/);
    }
  });
});
