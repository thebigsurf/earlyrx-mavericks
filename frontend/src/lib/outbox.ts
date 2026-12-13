/**
 * ASHA outbox: a report recorded where the network drops is kept on the phone and sent when it returns.
 *
 * Field visits happen where the signal is worst. Losing a recorded report to "We could not reach the server" is the
 * failure an ASHA remembers, so a report that fails for lack of network is saved in IndexedDB (audio and all) and
 * sent oldest first when the phone is back online, or when she taps Send now. A report the server refuses outright
 * (a 4xx) is not retried for ever: it is dropped and counted, so the banner never sticks.
 */
import { ApiError } from "../api";

export interface Pending {
  id: string;
  ashaId: string;
  localityId: string;
  /** Where the visit was, for the banner. Never a patient's name. */
  place: string;
  savedAt: string;
  text?: string;
  blob?: Blob;
  fileName?: string;
}

export interface OutboxStore {
  all(): Promise<Pending[]>;
  put(item: Pending): Promise<void>;
  remove(id: string): Promise<void>;
}

/** Only a failure to reach the server is worth keeping for later; anything the server answered is not. */
export function isNetworkError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === "AbortError") return false;
  if (err instanceof ApiError) return err.status === 0;
  return err instanceof TypeError;
}

export function newPending(fields: Omit<Pending, "id" | "savedAt">, now = new Date()): Pending {
  const rand = Math.random().toString(36).slice(2, 8);
  return { ...fields, id: `out_${now.getTime()}_${rand}`, savedAt: now.toISOString() };
}

export function memoryStore(): OutboxStore {
  const items = new Map<string, Pending>();
  return {
    all: async () => [...items.values()].sort((a, b) => a.savedAt.localeCompare(b.savedAt)),
    put: async (item) => void items.set(item.id, item),
    remove: async (id) => void items.delete(id),
  };
}

const DB = "earlyrx-outbox";
const STORE = "reports";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function run<T>(mode: IDBTransactionMode, body: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = body(tx.objectStore(STORE));
        tx.oncomplete = () => {
          db.close();
          resolve(req.result);
        };
        tx.onabort = tx.onerror = () => {
          db.close();
          reject(tx.error);
        };
      }),
  );
}

/** IndexedDB on the phone, or null where the browser has none (private mode on some phones, tests). */
export function idbStore(): OutboxStore | null {
  if (typeof indexedDB === "undefined") return null;
  return {
    all: async () => ((await run("readonly", (s) => s.getAll())) as Pending[]).sort((a, b) => a.savedAt.localeCompare(b.savedAt)),
    put: async (item) => void (await run("readwrite", (s) => s.put(item))),
    remove: async (id) => void (await run("readwrite", (s) => s.delete(id))),
  };
}

export interface FlushResult {
  sent: number;
  /** Refused by the server (not a network problem), so dropped rather than retried. */
  refused: number;
  left: number;
}

// Mount, network restoration and the retry button can all fire before IndexedDB answers.
const running = new WeakMap<OutboxStore, Promise<FlushResult>>();

export function flush(store: OutboxStore, send: (item: Pending) => Promise<unknown>): Promise<FlushResult> {
  const active = running.get(store);
  if (active) return active;
  const run = replay(store, send).finally(() => running.delete(store));
  running.set(store, run);
  return run;
}

/** Replay oldest first. Only a definitive client error is a reason to discard a queued visit. */
async function replay(store: OutboxStore, send: (item: Pending) => Promise<unknown>): Promise<FlushResult> {
  const items = await store.all();
  let sent = 0;
  let refused = 0;
  for (const [i, item] of items.entries()) {
    try {
      await send(item);
      sent += 1;
    } catch (err) {
      if (!(err instanceof ApiError) || err.status < 400 || err.status >= 500 || [408, 425, 429].includes(err.status)) {
        return { sent, refused, left: items.length - i };
      }
      refused += 1;
    }
    await store.remove(item.id);
  }
  return { sent, refused, left: 0 };
}
