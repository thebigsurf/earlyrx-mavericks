import { Mic, Send, Square } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { SAY_EVENT, setAwaitingSay, type SayDetail } from "../../lib/route";
import { cx } from "../../lib/format";
import { canSpeak, speak, useListen, yesNo } from "../../lib/speech";
import type { Lang } from "../../types";
import { Button } from "../ui/Button";

/** What the book or register answered: the line said back, whether it understood, and whether it waits for a yes. */
export interface Heard {
  reply: string;
  ok: boolean;
  /** Read back and not saved yet: Save (or a spoken yes) sends the same words again to write them. */
  confirm?: boolean;
}

const READ_BACK: Record<Lang, { save: string; drop: string; dropped: string; ask: string }> = {
  hi: { save: "Haan, likho", drop: "Nahi", dropped: "Theek hai, nahi likha.", ask: "Haan ya nahi boliye." },
  mr: { save: "हो, लिहा", drop: "नाही", dropped: "ठीक आहे, लिहिले नाही.", ask: "हो किंवा नाही म्हणा." },
  en: { save: "Yes, save it", drop: "No", dropped: "OK, nothing was saved.", ask: "Say yes or no." },
};

const bare = (s: string): string => s.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, " ").trim();

/** "Haan, likho", "हो, लिहा", "Yes, save it": saying what the Save button says is a yes. */
export function saysSave(said: string, label: string): boolean {
  return bare(said) === bare(label);
}

/**
 * One line said or typed into a shop's book (refills, udhaar), sent as is, with the answer shown and spoken back in the
 * shop's language. Listening runs in the browser where it can; typing always works.
 */
export function SayBox({
  id,
  lang,
  label,
  examples,
  action,
  onSay,
}: {
  id: string;
  lang: Lang;
  label: ReactNode;
  examples: [string, string];
  action: string;
  onSay: (text: string, confirmed?: boolean) => Promise<Heard | null>;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [heard, setHeard] = useState<(Heard & { said: string }) | null>(null);
  const rb = READ_BACK[lang];
  const inFlight = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const send = async (line: string, confirmed: boolean): Promise<void> => {
    if (inFlight.current || !mounted.current) return;
    inFlight.current = true;
    setBusy(true);
    // A failed replacement must not leave the previous amount waiting for a yes.
    setHeard(null);
    try {
      const res = await onSay(line, confirmed);
      if (res && mounted.current) {
        setHeard({ ...res, said: line });
        setText("");
        if (canSpeak()) void speak(res.confirm ? `${res.reply} ${rb.ask}` : res.reply, lang);
      }
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  };

  const drop = (): void => {
    if (!heard) return;
    setHeard({ said: heard.said, reply: rb.dropped, ok: true });
    if (canSpeak()) void speak(rb.dropped, lang);
  };

  const say = async (said: string): Promise<void> => {
    const line = said.trim();
    if (!line || busy) return;
    if (heard?.confirm) {
      // The read-back waits: a yes saves what was read back, a no drops it, anything else is a new line.
      const yn = saysSave(line, rb.save) ? "yes" : yesNo(line);
      if (yn === "yes") return send(heard.said, true);
      if (yn === "no") return drop();
    }
    return send(line, false);
  };

  const listen = useListen(lang, (t) => void say(t));

  // Words said into the order box that belong here ("Rao ji ne 50 de diye") arrive as an event; see lib/route.ts.
  const sayRef = useRef(say);
  sayRef.current = say;
  useEffect(() => {
    const onHanded = (e: Event): void => {
      const d = (e as CustomEvent<SayDetail>).detail;
      if (d?.id !== id || !d.text) return;
      // A hidden tab can receive a new dictation while opening, never a bare confirmation.
      if (yesNo(d.text) && !canConfirmHere(document.getElementById(id))) return;
      void sayRef.current(d.text);
    };
    window.addEventListener(SAY_EVENT, onHanded);
    return () => window.removeEventListener(SAY_EVENT, onHanded);
  }, [id]);

  // While a read-back waits here, a "haan" or "nahi" said into the order mic is passed on to this box.
  const waiting = !!heard?.confirm;
  useEffect(() => {
    setAwaitingSay(id, waiting);
    return () => setAwaitingSay(id, false);
  }, [id, waiting]);

  const submit = (e: FormEvent): void => {
    e.preventDefault();
    void say(text);
  };

  return (
    <form onSubmit={submit} className="space-y-2 border-t border-border bg-sunken px-4 py-3">
      <label htmlFor={id} className="label-xs block text-muted">
        {label}
      </label>
      <div className="flex gap-2">
        {listen.supported && (
          <Button
            variant={listen.listening ? "danger" : "secondary"}
            aria-label={listen.listening ? "Stop listening" : `Speak to ${action}`}
            aria-pressed={listen.listening}
            disabled={busy}
            onClick={listen.listening ? listen.stop : listen.start}
            icon={listen.listening ? <Square size={16} aria-hidden="true" /> : <Mic size={18} strokeWidth={1.75} aria-hidden="true" />}
          />
        )}
        <input
          id={id}
          value={listen.listening ? listen.interim : text}
          onChange={(e) => setText(e.target.value)}
          placeholder={examples[0]}
          maxLength={300}
          autoComplete="off"
          lang={lang}
          className="min-h-11 min-w-0 flex-1 rounded-md border border-border bg-surface px-3 text-base"
        />
        <Button
          type="submit"
          variant="secondary"
          aria-label={`Update ${action}`}
          loading={busy}
          disabled={!text.trim()}
          icon={<Send size={16} strokeWidth={1.75} aria-hidden="true" />}
        />
      </div>
      {/* One live region, always in the page, so a screen reader is already listening when the first reply lands. */}
      <p className={cx("m-0", heard ? "text-sm" : "text-xs text-muted")} aria-live="polite">
        {heard ? (
          <>
            <span className="text-muted">“{heard.said}”</span> <span className={cx("font-medium", !heard.ok && "text-watch")}>{heard.reply}</span>
            {heard.confirm && <span className="text-muted"> Nothing is saved until you say yes.</span>}
          </>
        ) : (
          <>
            For example: <span lang="hi">“{examples[0]}”</span> or <span lang="hi">“{examples[1]}”</span>
          </>
        )}
      </p>
      {(listen.error === "network" || listen.error === "denied") && (
        <p className="m-0 text-sm text-watch" role="status">
          {listen.error === "network" ? (
            <>No internet for the mic. Type it here. <span lang="hi">· इंटरनेट नहीं है, यहीं लिखिए।</span></>
          ) : (
            "Microphone blocked. Allow it in the browser, or type it here."
          )}
        </p>
      )}
      {heard?.confirm && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" loading={busy} onClick={() => void send(heard.said, true)}>
            <span lang={lang}>{rb.save}</span>
          </Button>
          <Button size="sm" variant="secondary" disabled={busy} onClick={drop}>
            <span lang={lang}>{rb.drop}</span>
          </Button>
        </div>
      )}
    </form>
  );
}


export function canConfirmHere(input: HTMLElement | null): boolean {
  return !!input && !input.closest("[hidden]");
}
