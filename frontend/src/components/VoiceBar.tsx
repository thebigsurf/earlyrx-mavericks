import { Keyboard, Mic, Square, Volume2 } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type MutableRefObject } from "react";
import { api } from "../api";
import { cx } from "../lib/format";
import { useRefData } from "../lib/refdata";
import { canSpeak, speak, stopSpeaking, useListen } from "../lib/speech";
import type { Lang } from "../types";
import { useRecorder } from "./ui/Recorder";

export interface VoiceTurn {
  heard: string;
  reply: string;
  replyLang: string;
  ok: boolean;
  /** The reply is a question: start listening again as soon as it has been spoken (talk-back). */
  listenNext?: boolean;
  /** Shown under the reply and not spoken: why nothing was read (a symptom, a count of 0, a question about stock). */
  detail?: string;
}

interface Props {
  title: string;
  hint: string;
  examples: string[];
  lang: Lang;
  onLangChange?: (lang: Lang) => void;
  /** Handle one utterance; return what to say back, or null to stay quiet. */
  onUtterance: (text: string) => Promise<VoiceTurn | null>;
  disabled?: boolean;
  onBusyChange?: (busy: boolean) => void;
  compact?: boolean;
  /** Speak replies aloud (default on). */
  speakReplies?: boolean;
  /** Lets a parent feed text in as if it were spoken (a tapped option), with the same reply and read-back. */
  submitRef?: MutableRefObject<((text: string) => void) | null>;
  /** What the conversation is waiting on, so the state label can say "say haan" or "answer". */
  waitingFor?: "confirm" | "answer" | null;
  /** "hero": the big centred mic of a voice-first screen. */
  size?: "hero" | "default";
  /** This screen's own words for a state: what it is working on, what its yes will do. The rest keep the defaults. */
  labels?: Partial<Record<VoicePhase, { en: string; hi: string }>>;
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
  speaking: { en: "EarlyRx is speaking", hi: "EarlyRx बोल रहा है" },
  confirm: { en: "Say haan to send", hi: "हाँ बोलिए, तो भेजेंगे" },
  answer: { en: "Answer the question", hi: "जवाब दीजिए" },
};

/** The words a tap on the yes and no buttons stands for, and what the buttons say. */
export const ANSWER_WORDS: Record<Lang, { yes: string; no: string; yesLabel: string; noLabel: string }> = {
  hi: { yes: "haan", no: "nahi", yesLabel: "Haan · हाँ", noLabel: "Nahi · नहीं" },
  mr: { yes: "हो", no: "नाही", yesLabel: "हो · Yes", noLabel: "नाही · No" },
  en: { yes: "yes", no: "no", yesLabel: "Yes · हाँ", noLabel: "No · नहीं" },
};

/**
 * What the conversation waits for. A host that tracks it says so (`waitingFor`, null when nothing waits); one that
 * doesn't (hands-free review's "approve?", a visit note's "save?") is waiting for a yes whenever the last reply was
 * a question.
 */
export function expecting(waitingFor: "confirm" | "answer" | null | undefined, lastReplyAsked: boolean): "confirm" | "answer" | null {
  return waitingFor !== undefined ? waitingFor : lastReplyAsked ? "confirm" : null;
}

/**
 * Whether the mic opens by itself after this reply. A question does, when the turn was spoken. After one reply that
 * did not understand it still does, so an unclear answer can simply be said again; after two in a row it waits for
 * a tap, because in a loud room it was hearing the room and would go round for ever.
 */
export function reopensMic(out: { listenNext?: boolean }, byVoice: boolean, missesInARow: number): boolean {
  return Boolean(out.listenNext) && byVoice && missesInARow < 2;
}

/** What to type while the conversation waits: a new-order example would be the wrong hint. */
export const WAITING_HINT: Record<"confirm" | "answer", Record<Lang, string>> = {
  confirm: { hi: "haan, nahi, ya badlav: Dolo bees karo", mr: "हो, नाही, किंवा बदल: डोलो वीस करा", en: "yes, no, or a change: make Dolo twenty" },
  answer: { hi: "jawab likhiye, ya 'chhodo'", mr: "उत्तर लिहा, किंवा 'सोडा'", en: "type your answer, or 'skip'" },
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
export function VoiceBar({ title, hint, examples, lang, onLangChange, onUtterance, disabled, onBusyChange, compact, speakReplies = true, submitRef, waitingFor, size = "default", labels }: Props) {
  const [busy, setBusyState] = useState(false);
  const processing = useRef(false);
  const mounted = useRef(true);
  const turnId = useRef(0);
  const setBusy = useCallback((value: boolean) => {
    processing.current = value;
    setBusyState(value);
    onBusyChange?.(value);
  }, [onBusyChange]);
  const [speaking, setSpeaking] = useState(false);
  const [turn, setTurn] = useState<VoiceTurn | null>(null);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const inputId = useId();
  const listenAgain = useRef<(() => void) | null>(null);

  // True while the chemist is talking to the mic; a typed line turns it off, so a typed answer is not followed by
  // the mic opening by itself (in a loud hall it would take the room's noise as the next answer).
  const byVoice = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  /** Replies in a row that did not understand. One is a slip and the question is asked again; two is a loud room. */
  const misses = useRef(0);

  const handle = useCallback(
    async (text: string) => {
      const said = text.trim();
      if (!said || !mounted.current || disabled || processing.current) return;
      const id = ++turnId.current;
      stopSpeaking();
      setSpeaking(false);
      setBusy(true);
      setNote(null);
      try {
        const out = await onUtterance(said);
        if (out && mounted.current) {
          setTurn(out);
          const spoken = speakReplies && out.reply ? speak(out.reply, out.replyLang) : Promise.resolve();
          if (speakReplies && out.reply) {
            setSpeaking(true);
            void spoken.finally(() => { if (mounted.current && turnId.current === id) setSpeaking(false); });
          }
          // listenAgain is null once this screen is gone, so a late "haan" can't act on an order left behind.
          misses.current = out.ok ? 0 : misses.current + 1;
          if (reopensMic(out, byVoice.current, misses.current)) {
            void spoken.then(() => { if (turnId.current === id) listenAgain.current?.(); });
          }
        }
      } catch (err) {
        setTurn({ heard: said, reply: err instanceof Error ? err.message : "Something went wrong.", replyLang: "en", ok: false });
      } finally {
        setBusy(false);
        // The box is disabled while the line is read, which drops the cursor: put it back for the next typed line.
        if (!byVoice.current) setTimeout(() => inputRef.current?.focus({ preventScroll: true }), 0);
      }
    },
    [disabled, onUtterance, setBusy, speakReplies],
  );

  const listen = useListen(lang, (text) => void handle(text));
  const { supported, active, start } = listen;
  useEffect(() => {
    listenAgain.current = disabled || !supported ? null : () => {
      if (!active()) start(); // the chemist may already have tapped the mic mid-reply
    };
    return () => { listenAgain.current = null; };
  }, [disabled, active, start, supported]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  // The order was sent or dropped by a tap while the mic was open or about to open: nothing waits now, so the mic
  // closes. What it would hear next is the room, and that must not wipe the "Sent" slip or start an order.
  const wasWaiting = useRef(waitingFor);
  useEffect(() => {
    if (wasWaiting.current && waitingFor === null) {
      turnId.current += 1;
      setSpeaking(false);
      listen.cancel();
    }
    wasWaiting.current = waitingFor;
  }, [waitingFor, listen]);

  // Fallback for browsers without in-browser recognition: record, then transcribe on the server.
  const recorder = useRecorder(15, (audio) => {
    if (!audio || disabled || processing.current || !mounted.current) return;
    setBusy(true);
    api
      .transcribe(audio.blob, audio.fileName)
      .then((t) => {
        if (!mounted.current) return;
        if (!t.transcript.trim()) throw new Error("No speech detected. Please try again or type.");
        processing.current = false;
        return handle(t.transcript);
      })
      .catch((err: unknown) => {
        setBusy(false);
        setTyping(true);
        setNote(err instanceof Error ? err.message : "Could not transcribe. Please type it.");
      });
  });

  const cancelListen = listen.cancel;
  const resetRecorder = recorder.reset;
  const submitText = useCallback((text: string) => {
    if (disabled || processing.current || !text.trim()) return;
    byVoice.current = false;
    cancelListen();
    resetRecorder();
    void handle(text);
  }, [cancelListen, disabled, handle, resetRecorder]);
  useEffect(() => {
    if (!submitRef) return;
    submitRef.current = submitText;
    return () => { submitRef.current = null; };
  }, [submitText, submitRef]);

  useEffect(() => {
    if (listen.error === "denied") setNote("Microphone blocked. Allow it in the browser, or type instead.");
    else if (listen.error === "no-speech") setNote("I didn't hear anything. Tap the mic and speak.");
    else if (listen.error === "network") setNote("Speech recognition needs the internet. You can type instead.");
  }, [listen.error]);

  const usingBrowser = listen.supported;
  // In demo mode the server reads no new recordings, so without in-browser recognition the mic would record
  // 15 seconds and then fail. Say so before, and go straight to typing.
  const offline = Boolean(useRefData().health?.offline);
  const live = usingBrowser ? listen.listening : recorder.status === "recording";
  const toggle = (): void => {
    if (disabled || busy) return;
    if (!usingBrowser && offline) {
      setTyping(true);
      setNote("This browser can't turn speech into text, and demo mode can't read new recordings. Please type it, or use Chrome.");
      return;
    }
    byVoice.current = true;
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
    submitText(t);
  };

  const waits = expecting(waitingFor, Boolean(turn?.listenNext));
  const phase = voicePhase({ live, busy, speaking, waitingFor: waits });
  const label = labels?.[phase] ?? PHASE_LABEL[phase];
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
            "min-h-9 rounded-[5px] px-3 text-[0.9375rem] font-semibold transition-colors",
            lang === l.id ? "bg-accent text-accentFg" : "text-muted hover:text-text",
          )}
        >
          {l.label}
        </button>
      ))}
    </div>
  );

  const mic = (
    <button
      type="button"
      onClick={toggle}
      disabled={micDisabled}
      aria-pressed={live}
      aria-label={live ? "Stop listening" : "Tap and speak"}
      data-phase={phase}
      className={cx("voice-mic", hero ? "voice-mic--hero" : "voice-mic--default")}
    >
      <span className="voice-mic__ring" aria-hidden="true" />
      {live ? <Square size={hero ? 30 : 22} fill="currentColor" aria-hidden="true" /> : <Mic size={hero ? 38 : 24} strokeWidth={1.75} aria-hidden="true" />}
    </button>
  );

  const stateLine = (
    <p className="m-0 flex items-baseline gap-2" data-phase={phase}>
      <span className={cx("voice-state", hero ? "text-h3" : "text-base")}>{label.en}</span>
      <span lang="hi" className="text-sm text-muted">{label.hi}</span>
    </p>
  );

  const transcript = (
    <div className={cx("min-h-[3.25rem]", hero && "md:text-center")} aria-live="polite">
      {live ? (
        <>
          {/* The question being answered stays on screen: in a loud room it may not have been heard. */}
          {turn?.reply && (turn.listenNext || waitingFor) && (
            <p className={cx("m-0 font-semibold", hero ? "text-base" : "text-sm")} lang={turn.replyLang}>{turn.reply}</p>
          )}
          <p className={cx("m-0", hero ? "text-xl" : "text-base")} lang={lang}>
            {listen.interim || <span className="text-muted">{usingBrowser ? "…" : "Recording, tap to stop"}</span>}
          </p>
        </>
      ) : turn ? (
        <>
          <p className="m-0 text-sm italic text-muted" lang={lang}>“{turn.heard}”</p>
          <p className={cx("m-0 font-semibold", hero ? "text-lg" : "text-base", turn.ok ? "" : "text-alert")} lang={turn.replyLang}>
            {turn.reply}
            {canSpeak() && turn.reply && (
              <button type="button" aria-label="Say it again" onClick={() => void speak(turn.reply, turn.replyLang)} className="ml-2 inline-flex min-h-8 min-w-8 items-center justify-center align-middle text-accentText">
                <Volume2 size={16} aria-hidden="true" />
              </button>
            )}
          </p>
          {turn.detail && <p className="m-0 mt-1 text-sm text-muted">{turn.detail}</p>}
        </>
      ) : (
        <p className="m-0 text-sm text-muted">
          {/* An order kept from before a reload waits for its yes: a new-order example would be the wrong hint. */}
          {waitingFor ? <span lang={lang}>{WAITING_HINT[waitingFor][lang]}</span> : <>Try {examples.map((x, i) => <span key={x} lang={lang}>{i ? " · " : ""}“{x}”</span>)}</>}
        </p>
      )}
    </div>
  );

  // A loud room: the yes or no can be tapped. A tap is the same as saying the word.
  const words = ANSWER_WORDS[lang];
  const answerRow = waits === "confirm" && !busy && !disabled && (
    <div role="group" aria-label="Answer yes or no" className={cx("mt-2 flex flex-wrap gap-2", hero && "md:justify-center")}>
      <button type="button" onClick={() => submitText(words.yes)} className="min-h-11 rounded-md bg-accent px-5 font-semibold text-accentFg">
        {words.yesLabel}
      </button>
      <button type="button" onClick={() => submitText(words.no)} className="min-h-11 rounded-md border-[1.5px] border-borderStrong bg-surface px-5 font-semibold hover:border-accent hover:text-accentText">
        {words.noLabel}
      </button>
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
      <input ref={inputRef} id={inputId} className="input" lang={lang} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={waitingFor ? WAITING_HINT[waitingFor][lang] : examples[0]} disabled={disabled || busy} autoFocus />
      <button type="submit" className="min-h-11 rounded-md bg-accent px-4 font-semibold text-accentFg disabled:opacity-60" disabled={disabled || busy || !typed.trim()}>
        Go
      </button>
    </form>
  );

  const noteLine = note && <p className="m-0 mt-2 text-sm text-watch" role="status">{note}</p>;

  if (hero) {
    // Phone: a dock in thumb reach (mic left, state and transcript beside it). From md up: the centred desk.
    return (
      <section aria-label={title} className="voice-desk rounded-xl border border-border bg-surface p-3 shadow-3 sm:p-4 md:p-6 md:shadow-none" data-phase={phase}>
        <div className="flex flex-wrap items-center justify-between gap-2 md:gap-3">
          <div className="min-w-0">
            <h2 className="m-0 text-base font-semibold md:font-display md:text-h3 md:font-semibold">{title}</h2>
            {!turn && !waits && <p className="m-0 hidden max-w-[46ch] text-sm text-muted md:block">{hint}</p>}
          </div>
          {langSwitch}
        </div>
        <div className="mt-3 flex items-center gap-4 pl-2 md:mt-6 md:flex-col md:gap-3 md:pl-0">
          {mic}
          <div className="min-w-0 flex-1 space-y-1 md:flex md:w-full md:flex-col md:items-center">
            {stateLine}
            {transcript}
            {answerRow}
          </div>
        </div>
        <div className="mt-1 flex justify-end md:mt-2 md:justify-center">{typeToggle}</div>
        {typeForm}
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
          {answerRow}
        </div>
      </div>
      <div className="mt-1 flex justify-end">{typeToggle}</div>
      {typeForm}
      {noteLine}
    </section>
  );
}
