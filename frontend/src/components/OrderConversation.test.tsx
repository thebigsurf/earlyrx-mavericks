import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../api";
import type { VoiceTurn } from "./VoiceBar";
import { canConfirmHere } from "./chemist/SayBox";
import { SpeakOrder } from "./SpeakOrder";
import { HandsFreeReview } from "./inbox/HandsFreeReview";
import type { ParsedOrder } from "../types";
import { toEditable } from "../lib/order";

// Exercise the real conversation handlers without a microphone or browser.
let say: (text: string) => Promise<VoiceTurn>;
vi.mock("./VoiceBar", () => ({
  VoiceBar: ({ onUtterance }: { onUtterance: typeof say }) => {
    say = onUtterance;
    return null;
  },
}));

afterEach(() => vi.restoreAllMocks());

const parsed: ParsedOrder = {
  message_id: null, chemist_id: "CH020", language: "en", transcript: "ORS five",
  lines: [{ raw_text: "ORS", qty: 5, sku_id: "SKU1", brand: "ORS", status: "matched",
    strength: null, form: null, molecule: null, group: null, unit: "sachet", confidence: 1, alternatives: [] }],
  notes: "", not_available: [], model: "offline", latency_ms: 10,
};

it("does not announce delivery on failure and uses the original receipt key for an explicit retry", async () => {
  const send = vi.fn().mockResolvedValueOnce(false).mockResolvedValue(true);
  vi.spyOn(api, "voicePreview").mockResolvedValue(parsed);
  renderToStaticMarkup(<SpeakOrder chemistId="CH020" defaultLang="en" onSend={send} />);
  await say("ORS five");
  const receipt = await say("yes");
  expect(receipt.ok).toBe(false);
  expect(receipt.reply).not.toContain("Sent.");
  expect(send).toHaveBeenCalledTimes(1);
  const retried = await say("yes");
  expect(retried.ok).toBe(true);
  expect(send).toHaveBeenCalledTimes(2);
  expect(send.mock.calls[0][3]).toEqual(expect.any(String));
  expect(send.mock.calls[1]).toEqual(send.mock.calls[0]);
});

it("submits the revised count only once even with two simultaneous confirmations", async () => {
  const send = vi.fn(async () => true);
  vi.spyOn(api, "voicePreview").mockResolvedValueOnce(parsed).mockResolvedValue({
    ...parsed, lines: [{ ...parsed.lines[0], qty: 7 }],
  });
  renderToStaticMarkup(<SpeakOrder chemistId="CH020" defaultLang="en" onSend={send} />);
  await say("ORS five");
  await say("ORS seven karo");
  await Promise.all([say("yes"), say("yes")]);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledWith(expect.any(String), [], [{ sku_id: "SKU1", qty: 7 }], expect.any(String));
});

it("rejects an out-of-range line confirmation instead of confirming every uncertain line", async () => {
  const update = vi.fn();
  vi.spyOn(api, "voiceCommand").mockResolvedValue({
    action: "confirm", line: 2, qty: null, sku_id: null, brand: null, heard: "line two is right",
    reply: "Confirmed", reply_lang: "en", confidence: 1, source: "rules",
  });
  const lines = toEditable({ ...parsed, lines: [{ ...parsed.lines[0], status: "uncertain" }] });
  renderToStaticMarkup(<HandsFreeReview lines={lines} catalogue={[]} defaultLang="en" pending={1}
    canApprove={false} blockReason="" onUpdateLine={update} onAddLine={vi.fn()} onApprove={vi.fn()} />);
  expect((await say("line two is right")).ok).toBe(false);
  expect(update).not.toHaveBeenCalled();
});

it("a hidden or unmounted book cannot receive a confirmation from another microphone", () => {
  expect(canConfirmHere(null)).toBe(false);
  expect(canConfirmHere({ closest: () => ({ hidden: true }) } as unknown as HTMLElement)).toBe(false);
  expect(canConfirmHere({ closest: () => null } as unknown as HTMLElement)).toBe(true);
});
