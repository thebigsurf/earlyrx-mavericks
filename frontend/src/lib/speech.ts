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

/** A turn ends this long after the last word heard. */
export const SILENCE_MS = 1500;
/** Before the first word, wait this long. */
export const FIRST_WORD_MS = 7000;
/** No turn runs longer than this. */
export const MAX_TURN_MS = 15000;

/** Chrome on Android repeats results in continuous mode and already stops on silence, so it stays one-shot there. */
export function wantsContinuous(userAgent: string): boolean {
  return !/Android/i.test(userAgent);
}

export type ListenError = "denied" | "no-speech" | "network" | "unsupported" | "other";

export interface UseListen {
  /** True while a recognition is open (unlike `listening`, safe to read inside callbacks). */
  active: () => boolean;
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
  const interimRef = useRef("");
  const timers = useRef<{ silence?: ReturnType<typeof setTimeout>; cap?: ReturnType<typeof setTimeout> }>({});
  const mounted = useRef(true);
  const cb = useRef(onFinal);
  cb.current = onFinal;

  const clearTimers = useCallback(() => {
    clearTimeout(timers.current.silence);
    clearTimeout(timers.current.cap);
    timers.current = {};
  }, []);
  const stop = useCallback(() => {
    clearTimers();
    recRef.current?.stop();
  }, [clearTimers]);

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
    rec.continuous = typeof navigator !== "undefined" && wantsContinuous(navigator.userAgent);
    rec.interimResults = true;
    rec.maxAlternatives = 3;
    finalRef.current = "";
    interimRef.current = "";
    // The turn ends on our own silence timer (1.5 s after the last word), not on the browser's guess.
    const arm = (ms: number): void => {
      clearTimeout(timers.current.silence);
      timers.current.silence = setTimeout(() => {
        if (recRef.current === rec) rec.stop();
      }, ms);
    };
    clearTimers();
    arm(FIRST_WORD_MS);
    timers.current.cap = setTimeout(() => {
      if (recRef.current === rec) rec.stop();
    }, MAX_TURN_MS);
    rec.onresult = (e) => {
      if (recRef.current !== rec) return; // a replaced recognition's late results are ignored
      let live = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) finalRef.current += (finalRef.current ? " " : "") + r[0].transcript.trim();
        else live += r[0].transcript;
      }
      interimRef.current = live.trim();
      setInterim((finalRef.current + " " + live).trim());
      arm(SILENCE_MS);
    };
    rec.onerror = (e) => {
      if (recRef.current !== rec) return;
      setError(e.error === "not-allowed" || e.error === "service-not-allowed" ? "denied"
        : e.error === "no-speech" ? "no-speech" : e.error === "network" ? "network" : "other");
    };
    rec.onend = () => {
      if (recRef.current !== rec) return; // the aborted one ending late must not clear the live one
      clearTimers();
      setListening(false);
      // Words still showing as interim when the timer stopped the turn count as said.
      const text = (finalRef.current.trim() || interimRef.current).trim();
      recRef.current = null;
      if (text) cb.current(text);
      else setError((e) => e ?? "no-speech");
    };
    setError(null);
    setInterim("");
    recRef.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch {
      setError("other");
    }
  }, [lang, clearTimers]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimers();
      const rec = recRef.current;
      recRef.current = null;
      rec?.abort();
      stopSpeaking();
    };
  }, [clearTimers]);

  const active = useCallback(() => recRef.current !== null, []);

  return { supported, listening, interim, error, start, stop, active };
}

function pickVoice(tag: string): SpeechSynthesisVoice | undefined {
  const voices = window.speechSynthesis.getVoices();
  const base = tag.slice(0, 2);
  return voices.find((v) => v.lang === tag) ?? voices.find((v) => v.lang.startsWith(base)) ??
    (base === "mr" ? voices.find((v) => v.lang.startsWith("hi")) : undefined);
}

/**
 * Hindi and Marathi lines are spoken by a natural voice from the server when it has one (Gemini speech, kept on disk,
 * so a warmed demo plays offline); a 204, an error or a slow answer falls back to the browser's own voice. Most
 * phones have no Marathi voice at all, which is why this matters. English stays on the browser voice: it is good
 * and instant.
 */
const NATURAL_LANGS = new Set(["hi", "mr"]);
const NATURAL_WAIT_MS = 3500;
let generation = 0;
let playing: HTMLAudioElement | null = null;
let naturalOff = false;

async function naturalAudio(text: string, lang: string, signal: AbortSignal): Promise<Blob | null> {
  try {
    const res = await fetch("/api/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text.slice(0, 400), lang }),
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
  if (NATURAL_LANGS.has(base) && !naturalOff && typeof fetch !== "undefined") {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), NATURAL_WAIT_MS);
    const blob = await naturalAudio(text, base, ctl.signal);
    clearTimeout(timer);
    if (gen !== generation) return; // interrupted while fetching
    if (blob && (await playBlob(blob, rate, gen))) return;
    if (gen !== generation) return;
  }
  await speakWithBrowser(text, lang, rate);
}

export function stopSpeaking(): void {
  generation += 1;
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
    // "ORS Sachet (WHO formula)" is said as "ORS Sachet": brackets read aloud sound clunky.
    const name = (x.brand || x.raw_text).replace(/\s*\([^)]*\)/g, "").trim() || x.raw_text;
    return `${name}, ${x.qty} ${units[x.unit ?? ""] ?? ""}`.trim();
  });
  if (l === "en") return `Your order: ${parts.join(". ")}. ${lines.length} item${lines.length === 1 ? "" : "s"} in all.`;
  if (l === "mr") return `तुमची ऑर्डर: ${parts.join(". ")}. एकूण ${lines.length} वस्तू.`;
  return `Aapka order: ${parts.join(". ")}. Kul ${lines.length} ${lines.length === 1 ? "cheez" : "cheezein"}.`;
}

export const NO_WORDS = new Set([
  "nahi", "nahin", "nai", "no", "na", "nope", "nako", "naka", "mat", "ruko", "ruk", "thamba", "thaamba", "cancel",
  "wait", "stop", "dont", "don't", "not", "galat", "never", "abhi", "baad",
  "नहीं", "नही", "नाही", "नको", "मत", "रुको", "रुकिए", "थांबा", "गलत", "बाद",
]);
/** Words that mean yes by themselves. */
export const YES_WORDS = new Set([
  "haan", "han", "haa", "ha", "hā", "ho", "yes", "yeah", "yep", "ok", "okay", "theek", "thik", "sahi", "bhej", "bhejo",
  "bhejdo", "bhejiye", "send", "it", "chalega", "done", "correct", "perfect", "confirm", "pakka",
  "हाँ", "हां", "हा", "हो", "ठीक", "सही", "भेज", "भेजो", "भेजिए", "पाठवा", "पाठव", "चालेल", "बरोबर", "पक्का",
]);
/** Words that may sit beside a yes without changing it ("haan bhej do ji"). */
export const YES_FILLER = new Set(["do", "de", "dijiye", "kar", "karo", "kardo", "ji", "hai", "please", "bhai", "bhaiya", "sir",
  "जी", "है", "दो", "दीजिए", "करो", "आहे", "करा", "द्या"]);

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

/** Spoken yes, for "shall I send it?" moments. */
export function isYes(text: string): boolean {
  return yesNo(text) === "yes";
}

export function isNo(text: string): boolean {
  return yesNo(text) === "no";
}
