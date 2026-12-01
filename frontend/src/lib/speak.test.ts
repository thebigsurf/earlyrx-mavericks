import { afterEach, describe, expect, it, vi } from "vitest";
import { speak, stopSpeaking } from "./speech";

type Spoken = { text: string; lang: string };

function stubBrowser(status: number) {
  const said: Spoken[] = [];
  const played: string[] = [];
  vi.stubGlobal("window", {
    speechSynthesis: {
      cancel: () => {},
      getVoices: () => [],
      speak: (u: { text: string; lang: string; onend?: () => void }) => {
        said.push({ text: u.text, lang: u.lang });
        u.onend?.();
      },
    },
  });
  vi.stubGlobal("SpeechSynthesisUtterance", class { lang = ""; voice = null; rate = 1; onend?: () => void; onerror?: () => void; constructor(public text: string) {} });
  vi.stubGlobal("fetch", vi.fn(async () => ({ status, blob: async () => new Blob([new Uint8Array(2000)]) })));
  vi.stubGlobal("URL", { createObjectURL: () => "blob:x", revokeObjectURL: () => {} });
  vi.stubGlobal("Audio", class {
    playbackRate = 1; onended?: () => void; onpause?: () => void; onerror?: () => void;
    constructor(public src: string) {}
    play() { played.push(this.src); queueMicrotask(() => this.onended?.()); return Promise.resolve(); }
    pause() { this.onpause?.(); }
  });
  return { said, played };
}

afterEach(() => vi.unstubAllGlobals());

describe("speak", () => {
  it("plays the natural Marathi voice when the server has one", async () => {
    const b = stubBrowser(200);
    await speak("Dolo 650 ki Dolo 500?", "mr");
    expect(b.played).toHaveLength(1);
    expect(b.said).toHaveLength(0);
  });

  it("falls back to the browser voice on 204", async () => {
    const b = stubBrowser(204);
    await speak("Order approve kar doon?", "hi");
    expect(b.played).toHaveLength(0);
    expect(b.said).toEqual([{ text: "Order approve kar doon?", lang: "hi-IN" }]);
  });

  it("keeps English on the browser voice without a server call", async () => {
    const b = stubBrowser(200);
    await speak("Approve the order?", "en");
    expect(fetch).not.toHaveBeenCalled();
    expect(b.said).toHaveLength(1);
  });

  it("says nothing if interrupted while the audio is fetched", async () => {
    const b = stubBrowser(200);
    const p = speak("Dolo 650 ki Dolo 500?", "mr");
    stopSpeaking();
    await p;
    expect(b.played).toHaveLength(0);
    expect(b.said).toHaveLength(0);
  });
});
