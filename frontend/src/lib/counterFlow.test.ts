import { describe, expect, it } from "vitest";
import {
  chemistRecord,
  freshProgress,
  isWrongPhrase,
  MAX_MISSES,
  onHeard,
  phraseFor,
  replays,
  type CardProgress,
  type HearResult,
} from "./counterFlow";

const score = (verdict: "correct" | "partial" | "wrong" | "unclear", parts = [] as HearResult["parts"]): HearResult => ({
  kind: "score",
  verdict,
  parts,
});

function run(results: HearResult[]): { progress: CardProgress; phrases: (string | null)[] } {
  let p = freshProgress();
  const phrases: (string | null)[] = [];
  for (const r of results) {
    const out = onHeard(p, r);
    p = out.progress;
    phrases.push(phraseFor(out.step));
  }
  return { progress: p, phrases };
}

describe("teach-back state machine", () => {
  it("a right first answer is understood on the first try", () => {
    const { progress, phrases } = run([score("correct")]);
    expect(progress.status).toBe("understood");
    expect(progress.firstTryOk).toBe(true);
    expect(phrases).toEqual(["correct"]);
  });

  it("never says wrong twice in a row: the second miss replays calmly", () => {
    const { phrases } = run([score("wrong"), score("wrong")]);
    expect(phrases).toEqual(["first_miss", "calm_replay"]);
  });

  it("no two consecutive wrong phrases over any miss sequence", () => {
    const { phrases } = run([score("wrong"), score("partial"), score("unclear"), score("wrong")]);
    for (let i = 1; i < phrases.length; i++) expect(isWrongPhrase(phrases[i - 1]) && isWrongPhrase(phrases[i])).toBe(false);
  });

  it("a partial answer shows which part was missed and replays the card", () => {
    const parts = [
      { key: "morning", state: "ok" as const },
      { key: "evening", state: "wrong" as const },
    ];
    const out = onHeard(freshProgress(), score("partial", parts));
    expect(out.step).toEqual({ type: "show_missed", phrase: "partial" });
    expect(replays(out.step)).toBe(true);
    expect(out.progress.parts).toEqual(parts);
  });

  it("silence is never a miss and brings up the tap pictures", () => {
    const { progress, phrases } = run([{ kind: "silence" }, { kind: "silence" }]);
    expect(progress.misses).toBe(0);
    expect(progress.showTaps).toBe(true);
    expect(phrases).toEqual(["silence", "silence"]);
  });

  it("'samajh nahi aaya' explains again more simply and is not a miss", () => {
    const out = onHeard(freshProgress(), { kind: "confused" });
    expect(out.step.type).toBe("simpler");
    expect(out.progress.misses).toBe(0);
  });

  it("unclear asks again once, then goes simpler with pictures", () => {
    const { progress, phrases } = run([score("unclear"), score("unclear")]);
    expect(phrases).toEqual(["unclear", "simpler"]);
    expect(progress.showTaps).toBe(true);
    expect(progress.misses).toBe(0);
  });

  it("a bare haan asks for the patient's own words", () => {
    const out = onHeard(freshProgress(), { kind: "only_yes" });
    expect(out.step.type).toBe("ask_own_words");
    expect(out.progress.status).toBe("pending");
  });

  it("a different number is read back before it can count", () => {
    const out = onHeard(freshProgress(), { kind: "number_check", said_days: 7 });
    expect(out.step).toEqual({ type: "confirm_number", days: 7 });
    expect(out.progress.misses).toBe(0);
    expect(out.progress.pendingDays).toBe(7);
  });

  it("safety answers never change the score", () => {
    for (const kind of ["emergency", "clinical", "not_in_plan"] as const) {
      const out = onHeard(freshProgress(), { kind });
      expect(out.step).toEqual({ type: "refuse", kind });
      expect(out.progress).toEqual(freshProgress());
    }
  });

  it(`after ${MAX_MISSES} misses the card needs help and we move on`, () => {
    const { progress, phrases } = run([score("wrong"), score("wrong"), score("wrong")]);
    expect(progress.status).toBe("needs_help");
    expect(phrases[2]).toBe("move_on");
  });

  it("a correct answer after a miss is understood but not first-try", () => {
    const { progress } = run([score("wrong"), score("correct")]);
    expect(progress.status).toBe("understood");
    expect(progress.firstTryOk).toBe(false);
  });

  it("builds the chemist record in plain words", () => {
    const a = run([score("correct")]).progress;
    const b = run([score("wrong", [{ key: "night", state: "wrong" }, { key: "food", state: "ok" }]), score("wrong"), score("wrong", [{ key: "food", state: "missing" }])]).progress;
    const rec = chemistRecord(["Augmentin 625 Duo", "Dolo 650", "Pan 40"], [a, b]);
    expect(rec.understood).toEqual(["Augmentin 625 Duo"]);
    expect(rec.needsHelp).toEqual([
      { name: "Dolo 650", on: ["food rule"] },
      { name: "Pan 40", on: ["not checked yet"] },
    ]);
  });
});
