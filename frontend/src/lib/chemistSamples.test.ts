import { expect, it } from "vitest";
import type { InboxMessage } from "../types";
import { pickSamples } from "./chemistSamples";

it("offers bundled samples only, even when the latest uploads appear first", () => {
  const voice: InboxMessage = {
    id: "sample", type: "voice", status: "new", media: "samples/order_01.mp3",
    received_at: "2026-12-13T09:00:00Z", chemist_id: "CH020",
  };
  const uploaded = { ...voice, id: "upload", media: "uploads/new.mp3", media_url: "/api/media/upload" };
  expect(pickSamples([uploaded, voice], () => "Shop").map((x) => x.id)).toEqual(["sample"]);
});
