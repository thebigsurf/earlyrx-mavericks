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

  it("asks the server for the natural voice in English too", async () => {
    const b = stubBrowser(200);
    await speak("Approve the order?", "en-IN");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toEqual({ text: "Approve the order?", lang: "en" });
    expect(b.played).toHaveLength(1);
    expect(b.said).toHaveLength(0);
  });

  it("falls back to the device voice in English only when the server has no audio", async () => {
    const b = stubBrowser(204);
    await speak("Approve the order?", "en");
    expect(b.played).toHaveLength(0);
    expect(b.said).toEqual([{ text: "Approve the order?", lang: "en-IN" }]);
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

it("reads the complete order when the server speech limit would cut off the confirmation", async () => {
  const b = stubBrowser(200);
  const reply = "Dolo 650, das patte. ".repeat(22) + "Bhej doon?";
  await speak(reply, "hi");
  expect(fetch).not.toHaveBeenCalled();
  expect(b.said[0].text).toBe(reply);
});

describe("speak, sentence by sentence", () => {
  const reply = "Aapka order: Dolo 650, 10 patte. ORS Sachet, 50 packet. Zinc Dispersible Tablet, 20 patte. Kul 3 cheezein. Bhej doon? Haan ya nahi boliye.";
  const sentences = ["Aapka order: Dolo 650, 10 patte.", "ORS Sachet, 50 packet.", "Zinc Dispersible Tablet, 20 patte.", "Kul 3 cheezein.",
    "Bhej doon? Haan ya nahi boliye."];
  const sent = () => vi.mocked(fetch).mock.calls.map(([, init]) => (JSON.parse(init?.body as string) as { text: string }).text);

  /** The server answers each sentence when the test says so, and remembers the signal it was given. */
  function slowServer(statusOf: (text: string) => number = () => 200) {
    const pending = new Map<string, () => void>();
    const signals: AbortSignal[] = [];
    vi.stubGlobal("fetch", vi.fn((_url: string, init: { body: string; signal: AbortSignal }) => {
      const { text } = JSON.parse(init.body) as { text: string };
      signals.push(init.signal);
      return new Promise((resolve, reject) => {
        init.signal.addEventListener("abort", () => reject(new DOMException("stopped", "AbortError")));
        pending.set(text, () => resolve({ status: statusOf(text), blob: async () => new Blob([new Uint8Array(2000)]) }));
      });
    }));
    const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
    return {
      signals, settle,
      answer: async (text: string) => {
        pending.get(text)?.();
        await settle();
      },
    };
  }

  it("asks for each sentence of a long reply and plays them all in the natural voice", async () => {
    const b = stubBrowser(200);
    await speak(reply, "hi", 1.1);
    expect(sent()).toEqual(sentences);
    expect(vi.mocked(fetch).mock.calls.every(([url, init]) => url === "/api/voice/speak" && JSON.parse(init?.body as string).lang === "hi")).toBe(true);
    expect(b.played).toHaveLength(5);
    expect(b.said).toHaveLength(0);
  });

  it("asks for two sentences at a time", async () => {
    const b = stubBrowser(200);
    const server = slowServer();
    const done = speak(reply, "hi");
    await server.settle();
    expect(sent()).toEqual(sentences.slice(0, 2));
    await server.answer(sentences[1]);
    expect(sent()).toEqual(sentences.slice(0, 3));
    expect(b.played).toHaveLength(0); // the second sentence is ready, the first is not: nothing plays yet
    for (const sentence of [sentences[0], ...sentences.slice(2)]) await server.answer(sentence);
    await done;
    expect(sent()).toEqual(sentences);
    expect(b.played).toHaveLength(5);
  });

  it("says the rest with the device voice, once, when a later sentence has no audio", async () => {
    const b = stubBrowser(200);
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: { body: string }) => (
      { status: init.body.includes("Zinc") ? 204 : 200, blob: async () => new Blob([new Uint8Array(2000)]) })));
    await speak(reply, "hi");
    expect(b.played).toHaveLength(2);
    expect(b.said).toEqual([{ text: sentences.slice(2).join(" "), lang: "hi-IN" }]);
    expect(sent()).not.toContain(sentences[4]); // nothing is asked for after the failure
  });

  it("says the whole reply with the device voice when the first sentence has no audio", async () => {
    const b = stubBrowser(204);
    await speak(reply, "hi");
    expect(b.played).toHaveLength(0);
    expect(b.said).toEqual([{ text: reply, lang: "hi-IN" }]);
    expect(sent()).toEqual(sentences.slice(0, 2)); // a server with no voice is asked twice, not five times
  });

  it("stops the requests in flight and plays nothing more when the mic is tapped", async () => {
    const b = stubBrowser(200);
    const server = slowServer();
    const done = speak(reply, "hi");
    await server.settle();
    expect(server.signals.map((signal) => signal.aborted)).toEqual([false, false]);
    stopSpeaking();
    await done; // resolves at once: the mic is open again
    expect(server.signals.map((signal) => signal.aborted)).toEqual([true, true]);
    for (const sentence of sentences) await server.answer(sentence);
    expect(sent()).toEqual(sentences.slice(0, 2));
    expect(b.played).toHaveLength(0);
    expect(b.said).toHaveLength(0);
  });

  it("drops the sentences of the reply before when a new reply is spoken", async () => {
    const b = stubBrowser(200);
    const server = slowServer();
    const first = speak(reply, "hi");
    await server.settle();
    const second = speak("Theek hai, cancel kar diya.", "hi");
    await first;
    expect(server.signals.slice(0, 2).map((signal) => signal.aborted)).toEqual([true, true]);
    await server.answer("Theek hai, cancel kar diya.");
    await second;
    expect(server.signals[2].aborted).toBe(false);
    expect(b.played).toHaveLength(1);
    expect(b.said).toHaveLength(0);
  });
});
