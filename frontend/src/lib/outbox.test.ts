import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import { flush, isNetworkError, memoryStore, newPending } from "./outbox";

const item = (place: string, at: string) =>
  newPending({ ashaId: "A1", localityId: "L1", place, text: "5 ghar, 2 bukhar" }, new Date(at));

describe("ASHA outbox", () => {
  it("keeps only reports that failed for lack of network", () => {
    expect(isNetworkError(new ApiError(0, "We could not reach the server."))).toBe(true);
    expect(isNetworkError(new TypeError("Failed to fetch"))).toBe(true);
    expect(isNetworkError(new ApiError(429, "Too many requests"))).toBe(false);
    expect(isNetworkError(new ApiError(500, "Server problem"))).toBe(false);
    expect(isNetworkError(new DOMException("aborted", "AbortError"))).toBe(false);
  });

  it("sends oldest first and stops at the first network failure", async () => {
    const store = memoryStore();
    await store.put(item("Ward 3", "2026-12-13T09:00:00Z"));
    await store.put(item("Ward 1", "2026-12-13T08:00:00Z"));
    await store.put(item("Ward 2", "2026-12-13T08:30:00Z"));
    const order: string[] = [];
    const result = await flush(store, async (p) => {
      order.push(p.place);
      if (p.place === "Ward 2") throw new ApiError(0, "We could not reach the server.");
    });
    expect(order).toEqual(["Ward 1", "Ward 2"]);
    expect(result).toEqual({ sent: 1, refused: 0, left: 2 });
    expect((await store.all()).map((p) => p.place)).toEqual(["Ward 2", "Ward 3"]);
  });

  it("drops a report the server refuses instead of retrying it for ever", async () => {
    const store = memoryStore();
    await store.put(item("Ward 1", "2026-12-13T08:00:00Z"));
    await store.put(item("Ward 2", "2026-12-13T08:30:00Z"));
    const result = await flush(store, async (p) => {
      if (p.place === "Ward 1") throw new ApiError(400, "Unknown locality");
    });
    expect(result).toEqual({ sent: 1, refused: 1, left: 0 });
    expect(await store.all()).toEqual([]);
  });
});

describe("ASHA replay reliability", () => {
  it.each([408, 429, 500, 503])("keeps reports in order during transient HTTP %i errors", async (status) => {
    const store = memoryStore();
    await store.put(item("Ward 1", "2026-12-13T08:00:00Z"));
    await store.put(item("Ward 2", "2026-12-13T08:30:00Z"));
    const result = await flush(store, async () => { throw new ApiError(status, "Try later"); });
    expect(result).toEqual({ sent: 0, refused: 0, left: 2 });
    expect((await store.all()).map((p) => p.place)).toEqual(["Ward 1", "Ward 2"]);
  });

  it("coalesces simultaneous reconnect and manual replay for the same store", async () => {
    const store = memoryStore();
    await store.put(item("Ward 1", "2026-12-13T08:00:00Z"));
    let sends = 0;
    const send = async () => ++sends;
    const [auto, manual] = await Promise.all([flush(store, send), flush(store, send)]);
    expect(sends).toBe(1);
    expect(auto).toEqual({ sent: 1, refused: 0, left: 0 });
    expect(manual).toEqual(auto);
    expect((await flush(store, send)).sent).toBe(0);
  });

  it("never treats local storage failure as a rejection from the server", async () => {
    const store = memoryStore();
    await store.put(item("Ward 1", "2026-12-13T08:00:00Z"));
    let attempts = 0;
    store.remove = async () => { ++attempts; throw new Error("no storage"); };
    await expect(flush(store, async () => true)).rejects.toThrow("no storage");
    expect(attempts).toBe(1);
  });
});
