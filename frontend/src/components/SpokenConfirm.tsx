import { Mic, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { canSpeak, isNo, isYes, speak, stopSpeaking, useListen } from "../lib/speech";
import type { Lang } from "../types";

interface Props {
  /** What to read back, already in `lang`. Ends with the question. */
  text: string;
  lang: Lang;
  /** Called on a spoken yes. */
  onYes: () => void;
  /** Said back after a spoken no. */
  noReply: string;
  disabled?: boolean;
}

/**
 * Reads a summary aloud once, then listens for "haan" or "nahi". A yes does what the on-screen button does; a no
 * leaves the screen for correction. Nothing happens on an unclear answer.
 */
export function SpokenConfirm({ text, lang, onYes, noReply, disabled }: Props) {
  const [heard, setHeard] = useState("");
  const listen = useListen(lang, (said) => {
    if (disabled) return;
    setHeard(said);
    if (isNo(said)) void speak(noReply, lang);
    else if (isYes(said)) onYes();
  });

  const cancel = listen.cancel;
  useEffect(() => {
    if (disabled) cancel();
  }, [disabled, cancel]);

  // Speak on the next tick, not in the effect itself: React's StrictMode mounts, unmounts and mounts again in
  // development, and a "spoken once" flag set on the first mount left the second one silent.
  useEffect(() => {
    if (!canSpeak()) return;
    const id = window.setTimeout(() => void speak(text, lang), 0);
    return () => {
      window.clearTimeout(id);
      stopSpeaking();
    };
  }, [text, lang]);

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-accent bg-accentSoft p-3">
      <p className="m-0 min-w-[14rem] flex-1 text-base" lang={lang}>{text}</p>
      {canSpeak() && (
        <button type="button" onClick={() => void speak(text, lang)} aria-label="Read it again"
          className="flex min-h-11 min-w-11 items-center justify-center rounded-lg text-accentText hover:bg-surface">
          <Volume2 size={20} aria-hidden="true" />
        </button>
      )}
      {listen.supported && (
        <button type="button" disabled={disabled} onClick={() => (listen.listening ? listen.stop() : listen.start())}
          aria-pressed={listen.listening} aria-label={listen.listening ? "Stop listening" : "Answer yes or no by voice"}
          className="flex min-h-11 items-center gap-2 rounded-lg bg-accent px-3 font-semibold text-accentFg disabled:opacity-60">
          <Mic size={18} aria-hidden="true" />
          <span lang={lang === "mr" ? "mr" : "hi"}>{lang === "mr" ? (listen.listening ? "ऐकत आहोत" : "हो / नाही म्हणा") : listen.listening ? "सुन रहे हैं" : "हाँ / नहीं बोलिए"}</span>
        </button>
      )}
      {heard && <p className="m-0 w-full text-sm text-muted" lang={lang}>“{heard}”</p>}
    </div>
  );
}
