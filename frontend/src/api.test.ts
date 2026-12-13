import { afterEach, expect, it, vi } from "vitest";
import { api } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("reports interrupted response bodies as delivery failures", async () => {
  vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, text: async () => { throw new TypeError("Disconnected"); } }));
  await expect(api.chemistSend({ chemistId: "CH020", text: "ORS 5" })).rejects.toMatchObject({ status: 0 });
});

it.each(["", "null", "<html>Oops</html>"])("rejects an invalid success body %j instead of accepting a receipt", async (body) => {
  vi.stubGlobal("fetch", async () => new Response(body));
  await expect(api.chemistSend({ chemistId: "CH020", text: "ORS 5" })).rejects.toMatchObject({ status: 200 });
});

it("includes the original split key and unmatched lines in retries", async () => {
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
    requests.push(String(init.body));
    if (requests.length === 1) throw new TypeError("Disconnected");
    return new Response(JSON.stringify({ message_id: "msg", elsewhere: [], saving_rs: 0 }));
  });
  const send = () => api.sendSplit("CH020", [{ sku_id: "ORS", qty: 7 }], "ORS seven", [{ raw_text: "unknown", qty: 3 }], "split-123");
  await expect(send()).rejects.toMatchObject({ status: 0 });
  expect((await send()).message_id).toBe("msg");
  expect(requests[0]).toBe(requests[1]);
  expect(JSON.parse(requests[1])).toMatchObject({ send_key: "split-123", unmatched: [{ raw_text: "unknown", qty: 3 }] });
});

it.each([{}, { status: "new" }, { message_id: "" }])("requires an actual distributor receipt %j", async (response) => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(response)));
  await expect(api.chemistSend({ chemistId: "CH020", text: "ORS 5" })).rejects.toMatchObject({ status: 200 });
});

it("requires a split receipt from at least one distributor", async () => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ message_id: null, elsewhere: [] })));
  await expect(api.sendSplit("CH020", [{ sku_id: "ORS", qty: 7 }], "ORS seven", [], "split-123")).rejects.toMatchObject({ status: 200 });
});
