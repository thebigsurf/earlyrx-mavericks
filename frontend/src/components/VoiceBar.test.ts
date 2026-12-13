import { describe, expect, it } from "vitest";
import { ANSWER_WORDS, expecting, PHASE_LABEL, reopensMic, voicePhase, WAITING_HINT } from "./VoiceBar";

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
  it("says it is EarlyRx that is speaking, so the label never reads as the user talking", () => {
    expect(PHASE_LABEL.speaking).toEqual({ en: "EarlyRx is speaking", hi: "EarlyRx बोल रहा है" });
  });
  it("hints at a yes, a no or a change while an order waits, never at a new order", () => {
    for (const lang of ["hi", "mr", "en"] as const) {
      expect(WAITING_HINT.confirm[lang].length).toBeGreaterThan(0);
      expect(WAITING_HINT.answer[lang].length).toBeGreaterThan(0);
    }
    expect(WAITING_HINT.confirm.hi).toContain("haan");
  });
  it("knows a yes is awaited: from the host when it says, else from the last reply being a question", () => {
    expect(expecting("confirm", false)).toBe("confirm");
    expect(expecting(null, true)).toBeNull(); // the chemist screen says nothing waits: a stale question doesn't count
    expect(expecting(undefined, true)).toBe("confirm"); // hands-free review's "approve?" passes no waitingFor
    expect(expecting(undefined, false)).toBeNull();
  });
  it("has yes and no buttons whose words the app itself hears as yes and no", async () => {
    const { yesNo } = await import("../lib/speech");
    for (const lang of ["hi", "mr", "en"] as const) {
      expect(yesNo(ANSWER_WORDS[lang].yes)).toBe("yes");
      expect(yesNo(ANSWER_WORDS[lang].no)).toBe("no");
    }
  });
  it("re-opens the mic after a question, once more after a miss, and not after two misses in a row", () => {
    expect(reopensMic({ listenNext: true }, true, 0)).toBe(true); // a read-back or a "which one?" question
    expect(reopensMic({ listenNext: true }, true, 1)).toBe(true); // the answer was unclear: asked again, still listening
    expect(reopensMic({ listenNext: true }, true, 2)).toBe(false); // a loud room: wait for a tap
    expect(reopensMic({ listenNext: true }, false, 0)).toBe(false); // a typed turn never opens the mic
    expect(reopensMic({}, true, 0)).toBe(false);
  });
});
