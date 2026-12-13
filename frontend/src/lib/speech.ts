/**
 * Speech in the browser: listening (Web Speech API) and speaking back (speechSynthesis).
 *
 * Listening runs in the browser where it can (Chrome and Edge on desktop and Android support hi-IN, mr-IN, en-IN),
 * so a spoken command costs no model call. Where it cannot, callers fall back to recording and
 * POST /api/voice/transcribe (Gemini), or to typing.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "../types";

export const speechTag = (lang: string | null | undefined): string =>
  lang === "mr" ? "mr-IN" : lang === "en" ? "en-IN" : "hi-IN";

/* Minimal typings: the Web Speech API is not in lib.dom for every TypeScript version. */
interface RecognitionAlternative {
  transcript: string;
  confidence: number;
}
interface RecognitionResult {
  isFinal: boolean;
  length: number;
  [index: number]: RecognitionAlternative;
}
interface RecognitionEvent {
  resultIndex: number;
  results: { length: number; [index: number]: RecognitionResult };
}
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((e: RecognitionEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const canListen = (): boolean => recognitionCtor() !== null;
export const canSpeak = (): boolean => typeof window !== "undefined" && "speechSynthesis" in window;

export type ListenError = "denied" | "no-speech" | "network" | "unsupported" | "other";

export interface UseListen {
  /** True while a recognition is open (unlike `listening`, safe to read inside callbacks). */
  active: () => boolean;
  /** Drop any late transcript when a button or typed answer has already taken this turn. */
  cancel: () => void;
  supported: boolean;
  listening: boolean;
  interim: string;
  error: ListenError | null;
  start: () => void;
  stop: () => void;
}

/** One utterance at a time: start, speak, and `onFinal` gets the text when the speaker pauses. */
export function useListen(lang: Lang, onFinal: (text: string) => void): UseListen {
  const supported = canListen();
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<ListenError | null>(null);
  const recRef = useRef<Recognition | null>(null);
  const finalRef = useRef("");
  const mounted = useRef(true);
  const cb = useRef(onFinal);
  cb.current = onFinal;

  const stop = useCallback(() => recRef.current?.stop(), []);
  const cancel = useCallback(() => {
    const rec = recRef.current;
    if (!rec) return;
    recRef.current = null;
    finalRef.current = "";
    rec.abort();
    setListening(false);
    setInterim("");
  }, []);

  const start = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor) {
      setError("unsupported");
      return;
    }
    if (!mounted.current) return;
    stopSpeaking(); // barge-in: opening the mic cuts the spoken reply
    const prev = recRef.current;
    recRef.current = null;
    prev?.abort();
    const rec = new Ctor();
    rec.lang = speechTag(lang);
    rec.continuous = false;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    finalRef.current = "";
    rec.onresult = (e) => {
      if (recRef.current !== rec) return; // a replaced recognition's late results are ignored
      let live = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalRef.current += r[0].transcript;
        else live += r[0].transcript;
      }
      setInterim((finalRef.current + " " + live).trim());
    };
    rec.onerror = (e) => {
      if (recRef.current !== rec) return;
      setError(e.error === "not-allowed" || e.error === "service-not-allowed" ? "denied"
        : e.error === "no-speech" ? "no-speech" : e.error === "network" ? "network" : "other");
    };
    rec.onend = () => {
      if (recRef.current !== rec) return; // the aborted one ending late must not clear the live one
      setListening(false);
      const text = finalRef.current.trim();
      recRef.current = null;
      if (text) cb.current(text);
    };
    setError(null);
    setInterim("");
    recRef.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch {
      recRef.current = null;
      setListening(false);
      setError("other");
    }
  }, [lang]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      const rec = recRef.current;
      recRef.current = null;
      rec?.abort();
      stopSpeaking();
    };
  }, []);

  const active = useCallback(() => recRef.current !== null, []);

  return { supported, listening, interim, error, start, stop, active, cancel };
}

function pickVoice(tag: string): SpeechSynthesisVoice | undefined {
  const voices = window.speechSynthesis.getVoices();
  const base = tag.slice(0, 2);
  return voices.find((v) => v.lang === tag) ?? voices.find((v) => v.lang.startsWith(base)) ??
    (base === "mr" ? voices.find((v) => v.lang.startsWith("hi")) : undefined);
}

/**
 * Every spoken reply, in Hindi, Marathi or English, asks the server for a natural voice first (a speech model, kept
 * on disk, so a warmed demo plays offline). The device's own voice is only the fallback: after a 204, an error or a
 * slow answer. Most phones have no Marathi voice at all, and the device's English voice sounds robotic.
 */
const NATURAL_LANGS = new Set(["hi", "mr", "en"]);
// How long the first sentence may take before the device voice says the whole reply instead. The chosen speech model
// needs about 3 s for a sentence and 4 s for a long one, so 3.5 s gave up on it too early. The reply text is already
// on screen while the audio loads.
const NATURAL_WAIT_MS = 6000;
// A later sentence has the whole of the earlier ones' playing time to load; after that it gets this long.
const NEXT_CHUNK_WAIT_MS = 4000;
// The server speaks four lines at a time and refuses a fifth. Two at once leaves room for another tab, and a refused
// sentence would otherwise fall to the device voice on its own.
const MAX_IN_FLIGHT = 2;
let generation = 0;
let playing: HTMLAudioElement | null = null;
let fetching: AbortController | null = null;
let naturalOff = false;

const ONE_CHUNK_BELOW = 90;
const MIN_CHUNK = 12;
const MAX_CHUNKS = 6;
/** A full stop after one of these, or after a single letter, does not end a sentence: "Dr. Rao", "Tab. Dolo", "No. 2". */
const ABBREVIATIONS = new Set(["dr", "mr", "mrs", "ms", "no", "nos", "rs", "st", "vs", "etc", "eg", "ie", "approx", "qty",
  "tab", "tabs", "cap", "caps", "syp", "inj", "susp", "oint", "डॉ"]);

function endsSentence(line: string, start: number, at: number, marks: string): boolean {
  if (marks !== ".") return true; // "?", "!", "।" and "..." always end one
  const token = /(\S+)$/.exec(line.slice(start, at))?.[1].replace(/^[^\p{L}\p{N}]+/u, "").replace(/\./g, "") ?? "";
  return !/^[A-Za-z]$/.test(token) && !ABBREVIATIONS.has(token.toLowerCase());
}

/**
 * A reply cut into sentences, so the first one starts playing in 2 to 3 seconds whatever the length of the whole,
 * and a sentence said in every order ("Bhej doon? Haan ya nahi boliye.") is spoken by the server once and kept.
 *
 * A sentence ends at ".", "?", "!" or "।" followed by a space or the end, and at a line break. So "2.5" and "21.8 g"
 * stay whole, and so does a full stop after an abbreviation or a single letter. A piece under 12 characters joins the
 * one after it (the last joins the one before), at most 6 come back (the tail is joined), and a text under 90
 * characters is one chunk. Joined with spaces, the chunks are the text again.
 */
export function speechChunks(text: string): string[] {
  const lines = text.split(/[\r\n]+/).map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
  const whole = lines.join(" ");
  if (whole.length < ONE_CHUNK_BELOW) return whole ? [whole] : [];
  const pieces: string[] = [];
  for (const line of lines) {
    let start = 0;
    for (const m of line.matchAll(/([.?!।]+)["'”’)\]]*(?=\s|$)/g)) {
      if (!endsSentence(line, start, m.index, m[1])) continue;
      pieces.push(line.slice(start, m.index + m[0].length).trim());
      start = m.index + m[0].length;
    }
    if (line.slice(start).trim()) pieces.push(line.slice(start).trim());
  }
  const chunks: string[] = [];
  let short = "";
  for (const piece of pieces) {
    const chunk = short ? `${short} ${piece}` : piece;
    if (chunk.length < MIN_CHUNK) short = chunk;
    else {
      chunks.push(chunk);
      short = "";
    }
  }
  if (short) chunks.push(chunks.length ? `${chunks.pop()} ${short}` : short);
  return chunks.length > MAX_CHUNKS ? [...chunks.slice(0, MAX_CHUNKS - 1), chunks.slice(MAX_CHUNKS - 1).join(" ")] : chunks;
}

/** What playSequence needs from the outside. Tests hand it fakes: there is no Audio and no network in node. */
export interface SequenceDeps<A> {
  /** Natural audio for one chunk; null when there is none (no key on the server, an error, the request stopped). */
  fetchChunk: (chunk: string) => Promise<A | null>;
  /** Plays one clip to its end, or until it is interrupted; false when it could not be played. */
  play: (audio: A) => Promise<boolean>;
  /** The device voice says chunk `from` and everything after it, in one go. */
  speakRest: (from: number) => Promise<void>;
  /** False once stopSpeaking() or a newer speak() has taken over. */
  isCurrent: () => boolean;
  /** Stops the requests still in flight. */
  abandon: () => void;
  firstWaitMs?: number;
  nextWaitMs?: number;
}

/** The promise's value, or null when it has not come within `ms`. */
function within<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms);
    void promise.then((value) => {
      clearTimeout(timer);
      resolve(value);
    });
  });
}

/**
 * Plays the chunks in order, one clip at a time, asking the server for at most two at once: the first two at the
 * start, each further one when an earlier request finishes.
 *
 * The first chunk gets `firstWaitMs`; a later one gets `nextWaitMs` from the moment the clip before it ends. A chunk
 * that has no audio, comes too late or will not play hands itself and everything after it to the device voice, once:
 * the two voices never alternate. Nothing is asked for, played or spoken after an interruption. Resolves when the
 * last clip or the device voice has finished, because the mic opens again at that moment.
 */
export async function playSequence<A>(chunks: string[], deps: SequenceDeps<A>): Promise<void> {
  const { fetchChunk, play, speakRest, isCurrent, abandon, firstWaitMs = NATURAL_WAIT_MS, nextWaitMs = NEXT_CHUNK_WAIT_MS } = deps;
  const settle: ((audio: A | null) => void)[] = [];
  const ready = chunks.map((_chunk, i) => new Promise<A | null>((resolve) => (settle[i] = resolve)));
  let next = 0;
  let inFlight = 0;
  let stopped = false;
  const pump = (): void => {
    while (!stopped && inFlight < MAX_IN_FLIGHT && next < chunks.length && isCurrent()) {
      const i = next++;
      inFlight += 1;
      void fetchChunk(chunks[i]).catch(() => null).then((audio) => {
        inFlight -= 1;
        if (audio === null) stopped = true; // this chunk and the rest go to the device voice: ask for no more
        settle[i](audio);
        pump();
      });
    }
  };
  const giveUp = (): void => {
    stopped = true;
    abandon();
  };
  pump();
  for (let i = 0; i < chunks.length; i++) {
    const audio = await within(ready[i], i === 0 ? firstWaitMs : nextWaitMs);
    if (!isCurrent()) return giveUp();
    if (audio === null || !(await play(audio))) {
      giveUp();
      if (isCurrent()) await speakRest(i);
      return;
    }
    if (!isCurrent()) return giveUp();
  }
}

async function naturalAudio(text: string, lang: string, signal: AbortSignal): Promise<Blob | null> {
  try {
    const res = await fetch("/api/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, lang }),
      signal,
    });
    if (res.status === 404) naturalOff = true; // an older server without the endpoint
    if (res.status !== 200) return null;
    const blob = await res.blob();
    return blob.size > 44 ? blob : null;
  } catch {
    return null;
  }
}

function playBlob(blob: Blob, rate: number, gen: number): Promise<boolean> {
  return new Promise((resolve) => {
    if (gen !== generation || typeof Audio === "undefined") return resolve(gen !== generation);
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audio.playbackRate = rate;
    playing = audio;
    const done = (ok: boolean) => {
      URL.revokeObjectURL(url);
      if (playing === audio) playing = null;
      resolve(ok);
    };
    audio.onended = () => done(true);
    audio.onpause = () => done(true); // stopSpeaking() pauses it: barge-in
    audio.onerror = () => done(false);
    audio.play().catch(() => done(false));
  });
}

function speakWithBrowser(text: string, lang: string | null | undefined, rate: number): Promise<void> {
  if (!canSpeak()) return Promise.resolve();
  return new Promise((resolve) => {
    const synth = window.speechSynthesis;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = speechTag(lang);
    const voice = pickVoice(u.lang);
    if (voice) u.voice = voice;
    u.rate = rate;
    u.onend = () => resolve();
    u.onerror = () => resolve();
    synth.speak(u);
  });
}

/** Speak `text` in `lang`. Resolves when finished, when interrupted, or at once if nothing can speak. */
export async function speak(text: string, lang: string | null | undefined, rate = 1): Promise<void> {
  if (!text.trim()) return;
  stopSpeaking();
  const gen = generation;
  const base = (lang ?? "").slice(0, 2);
  // Never request a truncated order that drops the last lines or the confirmation question. The server takes 400
  // characters a request, so a text within that limit has no sentence beyond it either.
  if (text.length <= 400 && NATURAL_LANGS.has(base) && !naturalOff && typeof fetch !== "undefined") {
    const ctl = new AbortController();
    fetching = ctl;
    const chunks = speechChunks(text);
    await playSequence<Blob>(chunks, {
      fetchChunk: (chunk) => naturalAudio(chunk, base, ctl.signal),
      play: (blob) => playBlob(blob, rate, gen),
      speakRest: (from) => speakWithBrowser(from === 0 ? text : chunks.slice(from).join(" "), lang, rate),
      isCurrent: () => gen === generation,
      abandon: () => ctl.abort(),
    });
    return;
  }
  await speakWithBrowser(text, lang, rate);
}

export function stopSpeaking(): void {
  generation += 1;
  fetching?.abort(); // sentences still being fetched are dropped; the generation keeps a finished one from playing
  fetching = null;
  if (playing) {
    const a = playing;
    playing = null;
    a.pause();
  }
  if (canSpeak()) window.speechSynthesis.cancel();
}

/** Spoken units for read-back, by language. */
const UNIT_WORDS: Record<string, Record<string, string>> = {
  hi: { strip: "patte", box: "dabbe", bottle: "botal", sachet: "packet", tube: "tube", vial: "vial" },
  mr: { strip: "पट्ट्या", box: "डबे", bottle: "बाटल्या", sachet: "पाकिटे", tube: "ट्यूब", vial: "वायल" },
  en: { strip: "strips", box: "boxes", bottle: "bottles", sachet: "sachets", tube: "tubes", vial: "vials" },
};
/** The same units for a quantity of one ("1 dabba", not "1 dabbe"). */
const UNIT_ONE: Record<string, Record<string, string>> = {
  hi: { strip: "patta", box: "dabba", bottle: "botal", sachet: "packet", tube: "tube", vial: "vial" },
  mr: { strip: "पट्टी", box: "डबा", bottle: "बाटली", sachet: "पाकीट", tube: "ट्यूब", vial: "वायल" },
  en: { strip: "strip", box: "box", bottle: "bottle", sachet: "sachet", tube: "tube", vial: "vial" },
};

export interface SpokenLine {
  brand?: string | null;
  raw_text: string;
  qty: number;
  unit?: string | null;
}

/** "Aapka order: Dolo 650, 10 patte. ORS, 5 packet. Kul 2 cheezein." */
export function readBackText(lines: SpokenLine[], lang: string | null | undefined): string {
  const l = lang === "mr" || lang === "en" ? lang : "hi";
  const parts = lines.map((x) => {
    const units = x.qty === 1 ? UNIT_ONE[l] : UNIT_WORDS[l];
    return `${x.brand || x.raw_text}, ${x.qty} ${units[x.unit ?? ""] ?? ""}`.trim();
  });
  if (l === "en") return `Your order: ${parts.join(". ")}. ${lines.length} item${lines.length === 1 ? "" : "s"} in all.`;
  if (l === "mr") return `तुमची ऑर्डर: ${parts.join(". ")}. एकूण ${lines.length} वस्तू.`;
  return `Aapka order: ${parts.join(". ")}. Kul ${lines.length} ${lines.length === 1 ? "cheez" : "cheezein"}.`;
}

const NO_WORDS = new Set([
  "nahi", "nahin", "nai", "no", "na", "nope", "nako", "naka", "mat", "ruko", "ruk", "thamba", "thaamba", "cancel",
  "wait", "stop", "dont", "don't", "not", "galat", "never", "baad", "later", "hold",
  "नहीं", "नही", "नाही", "नको", "मत", "रुको", "रुकिए", "थांबा", "गलत", "बाद",
  "नो", "कैंसल", "कैंसिल", "स्टॉप", "वेट", // "no", "cancel", "stop", "wait" as the hi-IN recogniser writes them
]);
/** Words that mean yes by themselves. */
const YES_WORDS = new Set([
  "haan", "han", "haa", "ha", "hā", "ho", "yes", "yeah", "yep", "ok", "okay", "theek", "thik", "sahi", "bhej", "bhejo",
  "bhejdo", "bhejiye", "send", "chalega", "done", "correct", "perfect", "confirm", "pakka",
  "ओके", "ओक", "यस", "येस", "सेंड", "डन", // "ok", "yes", "send", "done" as the hi-IN recogniser writes them
  "hoy", "हाँ", "हां", "हा", "हो", "होय", "ठीक", "सही", "भेज", "भेजो", "भेजिए", "पाठवा", "पाठव", "चालेल", "बरोबर", "पक्का",
]);
/** Words that may sit beside a yes without changing it ("haan bhej do ji"). */
const YES_FILLER = new Set(["it", "do", "de", "dijiye", "kar", "karo", "kardo", "ji", "hai", "please", "bhai", "bhaiya", "sir",
  "abhi", "turant", "jaldi", "now", "अभी", "तुरंत", "जल्दी", "आता", "लगेच",
  "जी", "है", "दो", "दे", "कर", "दीजिए", "करो", "आहे", "करा", "द्या"]);

function words(text: string): string[] {
  return text.toLowerCase().replace(/[‘’]/g, "'").split(/[\s,.!?।"“”]+/u).filter(Boolean);
}

/**
 * Reads a short spoken answer to "shall I send it?". Only a short, plain yes counts as yes: "haan, lekin ek aur cheez"
 * or "aur Crocin bhi bhej do" is not a yes, and any no word ("nahi", "don't", "नाही हो") makes it a no.
 */
export function yesNo(text: string): "yes" | "no" | null {
  const w = words(text);
  if (w.length === 0) return null;
  if (w.length <= 6 && w.some((x) => NO_WORDS.has(x))) return "no";
  if (w.length <= 5 && w.every((x) => YES_WORDS.has(x) || YES_FILLER.has(x)) && w.some((x) => YES_WORDS.has(x))) return "yes";
  return null;
}

/** "Wait", "send it later", "abhi mat bhejo": not now, but keep the order. A no that only says when is a hold. */
const HOLD_WORDS = new Set(["ruko", "ruk", "rukiye", "rukna", "wait", "hold", "thamba", "thaamba", "baad", "later", "minute",
  "second", "रुको", "रुकिए", "रुकिये", "थांबा", "बाद", "नंतर", "मिनट", "मिनिट"]);
const CANCEL_WORDS = new Set(["cancel", "galat", "रद्द", "गलत", "chhodo", "rehne", "rahne"]);

export function wantsHold(text: string): boolean {
  const w = words(text);
  if (w.length === 0 || w.length > 6 || w.some((x) => CANCEL_WORDS.has(x))) return false;
  if (w.some((x) => HOLD_WORDS.has(x))) return true;
  // "abhi mat bhejo", "abhi nahi": not now.
  return w.some((x) => x === "abhi" || x === "अभी" || x === "आता") && w.some((x) => NO_WORDS.has(x));
}

/** Spoken yes, for "shall I send it?" moments. */
export function isYes(text: string): boolean {
  return yesNo(text) === "yes";
}

export function isNo(text: string): boolean {
  return yesNo(text) === "no";
}
