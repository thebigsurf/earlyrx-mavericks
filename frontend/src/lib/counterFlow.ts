/**
 * Dawa Samjho teach-back rules, as a pure state machine (tested in counterFlow.test.ts).
 *
 * The server scores what the patient said (correct / partial / wrong / unclear) and runs the safety gate. This file
 * decides what happens next, so the rules a patient feels live in one place:
 * - never say "wrong" twice in a row: the second miss replays calmly;
 * - silence is never a wrong answer (one spoken nudge, then the tap pictures);
 * - "samajh nahi aaya" means explain again, more simply, not a miss;
 * - a bare "haan" never counts as understanding;
 * - a misheard number is read back before it can count;
 * - after three misses the card is marked "needs help" for the chemist and we move on.
 */

export type PatientLang = "hi" | "mr" | "en";
export type Verdict = "correct" | "partial" | "wrong" | "unclear";
export type HearKind =
  | "silence"
  | "emergency"
  | "clinical"
  | "not_in_plan"
  | "confused"
  | "only_yes"
  | "score"
  | "number_check";
export type PartState = "ok" | "wrong" | "missing";

export interface Part {
  key: string;
  state: PartState;
}

export interface HearResult {
  kind: HearKind;
  verdict?: Verdict | null;
  parts?: Part[];
  reply?: string;
  said_days?: number | null;
  heard?: string;
}

export const MAX_MISSES = 3;

export interface CardProgress {
  misses: number;
  lastWasMiss: boolean;
  unclear: number;
  silences: number;
  firstTryOk: boolean | null;
  status: "pending" | "understood" | "needs_help";
  parts: Part[];
  showTaps: boolean;
  pendingDays: number | null;
}

export const freshProgress = (): CardProgress => ({
  misses: 0,
  lastWasMiss: false,
  unclear: 0,
  silences: 0,
  firstTryOk: null,
  status: "pending",
  parts: [],
  showTaps: false,
  pendingDays: null,
});

export type Step =
  | { type: "praise" }
  | { type: "show_missed"; phrase: "partial" | "first_miss" }
  | { type: "calm_replay" }
  | { type: "ask_again" }
  | { type: "simpler" }
  | { type: "nudge" }
  | { type: "ask_own_words" }
  | { type: "confirm_number"; days: number }
  | { type: "refuse"; kind: "emergency" | "clinical" | "not_in_plan" }
  | { type: "move_on" };

/** What to do after the patient said (or tapped) something about the current card. */
export function onHeard(p: CardProgress, res: HearResult): { progress: CardProgress; step: Step } {
  const next: CardProgress = { ...p };
  switch (res.kind) {
    case "emergency":
    case "clinical":
    case "not_in_plan":
      return { progress: next, step: { type: "refuse", kind: res.kind } };
    case "silence":
      next.silences += 1;
      next.showTaps = true;
      return { progress: next, step: { type: "nudge" } };
    case "confused":
      return { progress: next, step: { type: "simpler" } };
    case "only_yes":
      return { progress: next, step: { type: "ask_own_words" } };
    case "number_check":
      next.pendingDays = res.said_days ?? null;
      return res.said_days != null
        ? { progress: next, step: { type: "confirm_number", days: res.said_days } }
        : { progress: next, step: { type: "ask_again" } };
    case "score":
      break;
  }
  next.pendingDays = null;
  const verdict = res.verdict ?? "unclear";
  if (verdict === "unclear") {
    next.unclear += 1;
    if (next.unclear >= 2) {
      next.showTaps = true;
      return { progress: next, step: { type: "simpler" } };
    }
    return { progress: next, step: { type: "ask_again" } };
  }
  next.parts = res.parts ?? [];
  if (verdict === "correct") {
    if (next.firstTryOk === null) next.firstTryOk = true;
    next.status = "understood";
    next.lastWasMiss = false;
    return { progress: next, step: { type: "praise" } };
  }
  // partial or wrong
  if (next.firstTryOk === null) next.firstTryOk = false;
  next.misses += 1;
  const wasMiss = next.lastWasMiss;
  next.lastWasMiss = true;
  if (next.misses >= MAX_MISSES) {
    next.status = "needs_help";
    return { progress: next, step: { type: "move_on" } };
  }
  if (wasMiss) return { progress: next, step: { type: "calm_replay" } };
  return { progress: next, step: { type: "show_missed", phrase: verdict === "partial" ? "partial" : "first_miss" } };
}

/** The phrase key (in the server's fixed phrases) to say for a step, or null when the step has its own words. */
export function phraseFor(step: Step): string | null {
  switch (step.type) {
    case "praise":
      return "correct";
    case "show_missed":
      return step.phrase;
    case "calm_replay":
      return "calm_replay";
    case "ask_again":
      return "unclear";
    case "simpler":
      return "simpler";
    case "nudge":
      return "silence";
    case "ask_own_words":
      return "only_yes";
    case "move_on":
      return "move_on";
    default:
      return null;
  }
}

/** Steps after which the card is read out again. */
export const replays = (step: Step): boolean =>
  step.type === "show_missed" || step.type === "calm_replay" || step.type === "simpler";

/** Never two "wrong" phrases in a row, whatever the sequence: used by tests and as a guard in the page. */
export const isWrongPhrase = (key: string | null): boolean => key === "first_miss";

const PART_LABEL: Record<string, string> = {
  morning: "morning dose",
  afternoon: "afternoon dose",
  evening: "evening dose",
  night: "night dose",
  bedtime: "bedtime dose",
  food: "food rule",
  days: "number of days",
  as_needed: "only when needed",
};

export function partLabel(key: string): string {
  if (key.startsWith("extra_")) return `${PART_LABEL[key.slice(6)] ?? key.slice(6)} (not on the prescription)`;
  return PART_LABEL[key] ?? key;
}

export interface ChemistRecord {
  understood: string[];
  needsHelp: { name: string; on: string[] }[];
}

/** The short record for the chemist: who understood what, and where the patient needs help. */
export function chemistRecord(names: string[], progress: CardProgress[]): ChemistRecord {
  const rec: ChemistRecord = { understood: [], needsHelp: [] };
  names.forEach((name, i) => {
    const p = progress[i] ?? freshProgress();
    if (p.status === "understood") rec.understood.push(name);
    else {
      const on = p.parts.filter((x) => x.state !== "ok").map((x) => partLabel(x.key));
      rec.needsHelp.push({ name, on: p.status === "pending" ? ["not checked yet"] : on.length ? on : ["the whole schedule"] });
    }
  });
  return rec;
}
