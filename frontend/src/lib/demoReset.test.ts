import { describe, expect, it } from "vitest";
import { clearLocalDemoState } from "./demoReset";

function fakeStore(keys: string[]) {
  const data = new Map(keys.map((k) => [k, "x"]));
  return {
    data,
    get length() {
      return data.size;
    },
    key: (i: number) => [...data.keys()][i] ?? null,
    removeItem: (k: string) => void data.delete(k),
  };
}

describe("clearLocalDemoState", () => {
  it("drops ASHA visit caches and order drafts, and keeps theme and sign-in", () => {
    const s = fakeStore(["fs-theme", "fs-asha", "fs-asha-visits-A01", "fs-asha-visits-A02", "earlyrx-draft-CH020", "fs-approver",
      "earlyrx.chemist", "earlyrx.chemist.tab"]);
    expect(clearLocalDemoState(s).sort()).toEqual(["earlyrx-draft-CH020", "earlyrx.chemist", "earlyrx.chemist.tab", "fs-asha-visits-A01",
      "fs-asha-visits-A02"]);
    expect([...s.data.keys()]).toEqual(["fs-theme", "fs-asha", "fs-approver"]);
  });

  it("does nothing without storage", () => {
    expect(clearLocalDemoState(null)).toEqual([]);
  });
});
