/**
 * The order being spoken survives an accidental reload (a mentor's tap, a phone rotating, a dropped tab):
 * kept in this tab's sessionStorage only, per shop, and dropped on send or discard.
 */
export const DRAFT_PREFIX = "earlyrx-draft-";

interface KV {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function store(): KV | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

export function saveDraft<T>(chemistId: string, draft: T | null, kv: KV | null = store()): void {
  if (!kv || !chemistId) return;
  try {
    if (draft === null) kv.removeItem(DRAFT_PREFIX + chemistId);
    else kv.setItem(DRAFT_PREFIX + chemistId, JSON.stringify(draft));
  } catch {
    // storage full or blocked: the order still works, it just won't survive a reload
  }
}

/** A saved draft only if it still looks like one: text, a parsed order with lines, a queue and clarifications. */
export function loadDraft<T>(chemistId: string, kv: KV | null = store()): T | null {
  if (!kv || !chemistId) return null;
  try {
    const raw = kv.getItem(DRAFT_PREFIX + chemistId);
    if (!raw) return null;
    const d = JSON.parse(raw);
    const ok =
      d &&
      typeof d.text === "string" &&
      d.parsed &&
      Array.isArray(d.parsed.lines) &&
      d.parsed.lines.length > 0 &&
      Array.isArray(d.queue) &&
      Array.isArray(d.clarifications);
    if (!ok) {
      kv.removeItem(DRAFT_PREFIX + chemistId);
      return null;
    }
    return d as T;
  } catch {
    return null;
  }
}
