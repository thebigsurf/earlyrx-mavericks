import { Keyboard, Mic, Square, Volume2, WifiOff, Zap } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type MutableRefObject, type PointerEvent, type ReactNode } from "react";
import { api } from "../api";
import { cx } from "../lib/format";
import { useRefData } from "../lib/refdata";
import { canListen, canSpeak, speak, useListen } from "../lib/speech";
import type { Lang } from "../types";
import { useRecorder } from "./ui/Recorder";

export interface VoiceTurn {
  heard: string;
  reply: string;
  replyLang: string;
  ok: boolean;
  /** The reply is a question: start listening again as soon as it has been spoken (talk-back). */
  listenNext?: boolean;
  /** Say it slower (a repeated question). */
  slow?: boolean;
  /** Shown in small type beside what was heard ("sample"). */
  tag?: string;
}

/** Spoken once when a question gets silence; the second silence leaves the mic closed. Silence is never a no. */
export const NUDGE: Record<Lang, string> = {
  hi: "Jawab boliye, ya neeche button dabaiye.",
  mr: "उत्तर सांगा, किंवा खालचे बटण दाबा.",
  en: "Say your answer, or tap a button below.",
};

/** Hold the mic longer than this and it works as push-to-talk: letting go ends the turn. */
export const HOLD_MS = 300;

interface Props {
  title: string;
  hint: string;
  examples: string[];
  lang: Lang;
  onLangChange?: (lang: Lang) => void;
  /** Handle one utterance; return what to say back, or null to stay quiet. */
  onUtterance: (text: string) => Promise<VoiceTurn | null>;
  disabled?: boolean;
  compact?: boolean;
  /** Speak replies aloud (default on). */
  speakReplies?: boolean;
  /** Lets a parent feed text in as if it were spoken (a tapped option), with the same reply and read-back. */
  submitRef?: MutableRefObject<((text: string, tag?: string) => void) | null>;
  /** What the conversation is waiting on, so the state label can say "say haan" or "answer". */
  waitingFor?: "confirm" | "answer" | null;
  /** "hero": the big centred mic of a voice-first screen. */
  size?: "hero" | "default";
  /** Extra controls under the transcript (sample orders). */
  below?: ReactNode;
}

export type VoicePhase = "idle" | "listening" | "thinking" | "speaking" | "confirm" | "answer";

/** One state at a time, in the order the chemist would notice them: their own voice, then ours, then the wait. */
export function voicePhase(s: { live: boolean; busy: boolean; speaking: boolean; waitingFor?: "confirm" | "answer" | null }): VoicePhase {
  if (s.live) return "listening";
  if (s.busy) return "thinking";
  if (s.speaking) return "speaking";
  return s.waitingFor ?? "idle";
}

export const PHASE_LABEL: Record<VoicePhase, { en: string; hi: string }> = {
  idle: { en: "Tap and speak", hi: "बोलिए" },
  listening: { en: "Listening", hi: "सुन रहे हैं" },
  thinking: { en: "Reading your order", hi: "समझ रहे हैं" },
  speaking: { en: "Speaking", hi: "बोल रहे हैं" },
  confirm: { en: "Say haan to send", hi: "हाँ बोलिए, तो भेजेंगे" },
  answer: { en: "Answer the question", hi: "जवाब दीजिए" },
};

const LANGS: { id: Lang; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "mr", label: "मराठी" },
  { id: "en", label: "English" },
];

/**
 * The one control every voice-first screen uses: tap the mic, speak, see the words appear, hear the answer.
 * In-browser recognition first; otherwise record and let the server transcribe; typing always works.
 */
export function VoiceBar({ title, hint, examples, lang, onLangChange, onUtterance, disabled, compact, speakReplies = true, submitRef, waitingFor, size = "default", below }: Props) {
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [turn, setTurn] = useState<VoiceTurn | null>(null);
  const [typing, setTyping] = useState(() => !canListen());
  const [typed, setTyped] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const inputId = useId();
  const listenAgain = useRef<(() => void) | null>(null);
  const nudged = useRef(false);
  const downAt = useRef(0);

  const handle = useCallback(
    async (text: string, tag?: string) => {
      const said = text.trim();
      if (!said) return;
      nudged.current = false;
      setBusy(true);
      setNote(null);
      try {
        const res = await onUtterance(said);
        const out = res && tag ? { ...res, tag } : res;
        if (out) {
          setTurn(out);
          const spoken = speakReplies && out.reply ? speak(out.reply, out.replyLang, out.slow ? 0.85 : 1) : Promise.resolve();
          if (speakReplies && out.reply) {
            setSpeaking(true);
            void spoken.finally(() => setSpeaking(false));
          }
          // listenAgain is null once this screen is gone, so a late "haan" can't act on an order left behind.
          if (out.listenNext) void spoken.then(() => listenAgain.current?.());
        }
      } catch (err) {
        setTurn({ heard: said, reply: err instanceof Error ? err.message : "Something went wrong.", replyLang: "en", ok: false });
      } finally {
        setBusy(false);
      }
    },
    [onUtterance, speakReplies],
  );

  const listen = useListen(lang, (text) => void handle(text));
  listenAgain.current = disabled || !listen.supported ? null : () => {
    if (!listen.active()) listen.start(); // the chemist may already have tapped the mic mid-reply
  };
  useEffect(() => () => {
    listenAgain.current = null;
  }, []);
  useEffect(() => {
    if (!submitRef) return;
    submitRef.current = (text, tag) => void handle(text, tag);
    return () => {
      submitRef.current = null;
    };
  }, [handle, submitRef]);

  // Fallback for browsers without in-browser recognition: record, then transcribe on the server.
  const recorder = useRecorder(15, (audio) => {
    if (!audio) return;
    setBusy(true);
    api
      .transcribe(audio.blob, audio.fileName)
      .then((t) => handle(t.transcript))
      .catch((err: unknown) => {
        setBusy(false);
        setTyping(true);
        setNote(err instanceof Error ? err.message : "Could not transcribe. Please type it.");
      });
  });

  useEffect(() => {
    if (listen.error === "denied") {
      setTyping(true);
      setNote("Microphone is blocked. Click the lock icon in the address bar, allow the microphone, then tap the mic again. Or type your order below.");
    } else if (listen.error === "no-speech") {
      if (waitingFor && !nudged.current && !disabled) {
        // One gentle spoken nudge, then the mic opens once more. A second silence leaves it closed.
        nudged.current = true;
        setNote(null);
        setSpeaking(true);
        void speak(NUDGE[lang], lang).finally(() => {
          setSpeaking(false);
          listenAgain.current?.();
        });
      } else if (waitingFor) setNote("Tap the mic to answer, or tap a button.");
      else setNote("Kuch sunai nahi diya. Mic dabaiye aur boliye.");
    } else if (listen.error === "network") {
      setTyping(true);
      setNote("Your browser's speech service is not reachable. Type instead, it works the same.");
    }
    // Only a new error should act; the wait state and language are read as they are at that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listen.error]);

  const usingBrowser = listen.supported;
  // In demo mode the server reads no new recordings, so without in-browser recognition the mic would record
  // 15 seconds and then fail. Say so before, and go straight to typing.
  const health = useRefData().health;
  const offline = Boolean(health?.offline);
  const live = usingBrowser ? listen.listening : recorder.status === "recording";
  const toggle = (): void => {
    if (disabled || busy) return;
    if (!usingBrowser && offline) {
      setTyping(true);
      setNote("This browser can't turn speech into text, and demo mode can't read new recordings. Please type it, or use Chrome.");
      return;
    }
    if (usingBrowser) {
      if (listen.listening) listen.stop();
      else listen.start();
    } else if (recorder.status === "recording") recorder.stop();
    else void recorder.start();
  };

  const submitTyped = (e: FormEvent): void => {
    e.preventDefault();
    const t = typed;
    setTyped("");
    void handle(t);
  };

  const phase = voicePhase({ live, busy, speaking, waitingFor });
  const label = PHASE_LABEL[phase];
  const hero = size === "hero";
  const micDisabled = disabled || busy || (!usingBrowser && recorder.status === "unsupported");

  const langSwitch = onLangChange && (
    <div role="radiogroup" aria-label="Language you will speak" className="flex rounded-md border border-border bg-surface p-0.5">
      {LANGS.map((l) => (
        <button
          key={l.id}
          type="button"
          role="radio"
          aria-checked={lang === l.id}
          onClick={() => onLangChange(l.id)}
          className={cx(
            "min-h-11 md:min-h-9 rounded-[5px] px-3 text-[0.9375rem] font-semibold transition-colors",
            lang === l.id ? "bg-accent text-accentFg" : "text-muted hover:text-text",
          )}
        >
          {l.label}
        </button>
      ))}
    </div>
  );

  // Tap to start or stop; hold longer than HOLD_MS and letting go ends the turn (push-to-talk).
  const onPointerDown = (e: PointerEvent<HTMLButtonElement>): void => {
    if (e.button !== 0) return;
    downAt.current = Date.now();
    nudged.current = false;
    toggle();
  };
  const onPointerUp = (): void => {
    const held = downAt.current ? Date.now() - downAt.current : 0;
    downAt.current = 0;
    if (held > HOLD_MS && usingBrowser && listen.active()) listen.stop();
  };

  const mic = (
    <button
      type="button"
      onPointerDown={onPointerDown}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggle();
        }
      }}
      disabled={micDisabled}
      style={{ touchAction: "none" }}
      aria-pressed={live}
      aria-label={live ? "Stop listening" : "Tap and speak"}
      data-phase={phase}
      className={cx("voice-mic select-none", hero ? "voice-mic--hero" : "voice-mic--default")}
    >
      <span className="voice-mic__ring" aria-hidden="true" />
      {live ? <Square size={hero ? 30 : 22} fill="currentColor" aria-hidden="true" /> : <Mic size={hero ? 38 : 24} strokeWidth={1.75} aria-hidden="true" />}
    </button>
  );

  const stateLine = (
    <p className="m-0 flex items-baseline gap-2" data-phase={phase} role="status">
      <span className={cx("voice-state", hero ? "text-h3" : "text-base")}>{label.en}</span>
      <span lang="hi" className="text-sm text-muted">{label.hi}</span>
    </p>
  );

  const transcript = (
    <div className={cx("min-h-[3.25rem]", hero && "md:text-center")} aria-live="polite">
      {live ? (
        <p className={cx("m-0", hero ? "text-xl" : "text-base")} lang={lang}>
          {listen.interim || <span className="text-muted">{usingBrowser ? "…" : "Recording, tap to stop"}</span>}
        </p>
      ) : turn ? (
        <>
          <p className="m-0 text-sm italic text-muted" lang={lang}>
            “{turn.heard}”{turn.tag && <span className="label-xs ml-2 not-italic text-accentText">{turn.tag}</span>}
          </p>
          <p className={cx("m-0 font-semibold", hero ? "line-clamp-3 text-base md:line-clamp-none md:text-lg" : "text-base", turn.ok ? "" : "text-alert")} lang={turn.replyLang}>
            {turn.reply}
            {canSpeak() && turn.reply && (
              <button type="button" aria-label="Say it again" onClick={() => void speak(turn.reply, turn.replyLang)} className="-my-2 ml-1 inline-flex min-h-11 min-w-11 items-center justify-center align-middle text-accentText">
                <Volume2 size={16} aria-hidden="true" />
              </button>
            )}
          </p>
        </>
      ) : (
        <p className="m-0 text-sm text-muted">
          Try {examples.map((x, i) => <span key={x} lang={lang}>{i ? " · " : ""}“{x}”</span>)}
        </p>
      )}
    </div>
  );

  const typeToggle = (
    <button
      type="button"
      onClick={() => setTyping((t) => !t)}
      aria-expanded={typing}
      aria-controls={inputId}
      className="inline-flex min-h-11 items-center gap-2 rounded-md px-3 text-[0.9375rem] font-semibold text-accentText hover:bg-sunken"
    >
      <Keyboard size={18} aria-hidden="true" /> {typing ? "Hide keyboard" : "Type instead"}
    </button>
  );

  const typeForm = typing && (
    <form onSubmit={submitTyped} className="mt-3 flex gap-2">
      <label htmlFor={inputId} className="sr-only">Type what you would say</label>
      <input id={inputId} className="input" lang={lang} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={examples[0]} disabled={disabled || busy} />
      <button type="submit" className="min-h-11 rounded-md bg-accent px-4 font-semibold text-accentFg disabled:opacity-60" disabled={disabled || busy || !typed.trim()}>
        Go
      </button>
    </form>
  );
  const typeHelp = typing && !usingBrowser && (
    <p className="m-0 mt-1 text-sm text-muted">Typing works the same. You can also dictate into this box with Wispr Flow.</p>
  );

  // No key: speech is heard by the browser and read by our own rules. Say so plainly, it is on purpose.
  const keyChip = health && (
    <span
      className={cx(
        "inline-flex min-h-7 items-center gap-1.5 whitespace-nowrap rounded-md border px-2 text-[0.8125rem] font-medium",
        health.offline ? "border-border bg-sunken text-muted" : "border-accent bg-accentSoft text-accentText",
      )}
      title={health.offline ? "Speech is heard by your browser and read by our rules. Nothing needs a key." : "Voice AI is on for transcription and natural voice."}
    >
      {health.offline ? <WifiOff size={14} aria-hidden="true" /> : <Zap size={14} aria-hidden="true" />}
      {health.offline ? "Offline mode: voice key not set" : "Voice AI on"}
    </span>
  );

  const noteLine = note && <p className="m-0 mt-2 text-sm text-watch" role="status">{note}</p>;

  if (hero) {
    // Phone: a dock in thumb reach (mic left, state and transcript beside it). From md up: the centred desk.
    return (
      <section aria-label={title} className="voice-desk rounded-xl border border-accent/45 bg-surface p-3 shadow-3 sm:p-4 md:p-6 md:shadow-2" data-phase={phase}>
        <div className="flex flex-wrap items-center justify-between gap-2 md:gap-3">
          <div className="min-w-0">
            <h2 className="m-0 font-display text-lg font-semibold leading-tight md:text-h3">{title}</h2>
            <p className="m-0 hidden max-w-[46ch] text-sm text-muted md:block">{hint}</p>
            <div className="mt-1 hidden md:block">{keyChip}</div>
          </div>
          {langSwitch}
        </div>
        <div className="mt-3 flex items-center gap-4 pl-2 md:mt-6 md:flex-col md:gap-3 md:pl-0">
          {mic}
          <div className="min-w-0 flex-1 space-y-1 md:flex md:w-full md:flex-col md:items-center">
            {stateLine}
            {transcript}
          </div>
        </div>
        {below}
        <div className="mt-1 flex items-center justify-between gap-2 md:mt-2 md:justify-center">
          <span className="md:hidden">{keyChip}</span>
          {typeToggle}
        </div>
        {typeForm}
        {typeHelp}
        {noteLine}
      </section>
    );
  }

  return (
    <section aria-label={title} className={cx("voice-desk rounded-lg border border-border bg-surface", compact ? "p-3" : "p-4")} data-phase={phase}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h3 className="m-0 text-base font-semibold">{title}</h3>
          <p className="m-0 text-sm text-muted">{hint}</p>
        </div>
        {langSwitch}
      </div>
      <div className="mt-3 flex items-start gap-3">
        {mic}
        <div className="min-w-0 flex-1 space-y-1">
          {stateLine}
          {transcript}
        </div>
      </div>
      <div className="mt-1 flex justify-end">{typeToggle}</div>
      {typeForm}
      {typeHelp}
      {noteLine}
    </section>
  );
}
