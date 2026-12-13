import { describe, expect, it } from "vitest";
import { DRAFT_PREFIX, loadDraft, saveDraft } from "./draft";

function kv() {
  const m = new Map<string, string>();
  return { m, getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
}

const draft = { text: "Dolo das patta", parsed: { lines: [{ raw_text: "Dolo" }] }, queue: [], asking: null, clarifications: [] };

describe("order draft through a reload", () => {
  it("comes back for the same shop only", () => {
    const s = kv();
    saveDraft("CH020", draft, s);
    expect(loadDraft("CH020", s)).toEqual(draft);
    expect(loadDraft("CH021", s)).toBeNull();
  });

  it("is gone after send or discard", () => {
    const s = kv();
    saveDraft("CH020", draft, s);
    saveDraft("CH020", null, s);
    expect(loadDraft("CH020", s)).toBeNull();
  });

  it("drops a broken or empty saved draft", () => {
    const s = kv();
    s.setItem(DRAFT_PREFIX + "CH020", "{not json");
    expect(loadDraft("CH020", s)).toBeNull();
    s.setItem(DRAFT_PREFIX + "CH020", JSON.stringify({ ...draft, parsed: { lines: [] } }));
    expect(loadDraft("CH020", s)).toBeNull();
    expect(s.m.has(DRAFT_PREFIX + "CH020")).toBe(false);
  });
});

it("retains a split attempt's send key through a reload and clears it on completion", () => {
  const s = kv();
  const split = { ...draft, splitAttempt: { sendKey: "split-123", names: ["A", "B"] } };
  saveDraft("CH020", split, s);
  expect(loadDraft<typeof split>("CH020", s)?.splitAttempt).toEqual(split.splitAttempt);
  saveDraft("CH020", null, s);
  saveDraft("CH020", draft, s);
  expect(loadDraft<typeof split>("CH020", s)?.splitAttempt).toBeUndefined();
});
