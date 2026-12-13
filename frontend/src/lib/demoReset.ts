import { api } from "../api";
import { DRAFT_PREFIX } from "./draft";

/**
 * Browser-side demo leftovers: ASHA visit caches, half-spoken order drafts, the shop and back-office tab picked last
 * on the chemist page, and the offline outbox. Theme and sign-in stay.
 */
export const LOCAL_PREFIXES = ["fs-asha-visits-", DRAFT_PREFIX, "earlyrx.chemist"];
export const OUTBOX_DB = "earlyrx-outbox";

interface KeyStore {
  readonly length: number;
  key(index: number): string | null;
  removeItem(key: string): void;
}

export function clearLocalDemoState(store: KeyStore | null | undefined): string[] {
  if (!store) return [];
  const gone: string[] = [];
  for (let i = store.length - 1; i >= 0; i -= 1) {
    const k = store.key(i);
    if (k && LOCAL_PREFIXES.some((p) => k.startsWith(p))) gone.push(k);
  }
  gone.forEach((k) => store.removeItem(k));
  return gone;
}

function dropOutbox(): Promise<void> {
  if (typeof indexedDB === "undefined") return Promise.resolve();
  return new Promise((resolve) => {
    const req = indexedDB.deleteDatabase(OUTBOX_DB);
    req.onsuccess = req.onerror = req.onblocked = () => resolve();
  });
}

/** One tap before a rerun: server orders, approvals, audit and ASHA reports, then this browser's leftovers. */
export async function resetDemo(): Promise<void> {
  await api.demoReset();
  clearLocalDemoState(typeof localStorage === "undefined" ? null : localStorage);
  clearLocalDemoState(typeof sessionStorage === "undefined" ? null : sessionStorage);
  await dropOutbox();
}
