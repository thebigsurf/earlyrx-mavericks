import { Mic, Send, Square } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { cx } from "../../lib/format";
import { canSpeak, speak, useListen } from "../../lib/speech";
import type { Lang } from "../../types";
import { Button } from "../ui/Button";

/** What the book or register answered: the line said back, and whether it understood. */
export interface Heard {
  reply: string;
  ok: boolean;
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
  onSay: (text: string) => Promise<Heard | null>;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [heard, setHeard] = useState<(Heard & { said: string }) | null>(null);

  const say = async (said: string): Promise<void> => {
    const line = said.trim();
    if (!line || busy) return;
    setBusy(true);
    try {
      const res = await onSay(line);
      if (res) {
        setHeard({ ...res, said: line });
        setText("");
        if (canSpeak()) void speak(res.reply, lang);
      }
    } finally {
      setBusy(false);
    }
  };

  const listen = useListen(lang, (t) => void say(t));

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
          </>
        ) : (
          <>
            For example: <span lang="hi">“{examples[0]}”</span> or <span lang="hi">“{examples[1]}”</span>
          </>
        )}
      </p>
    </form>
  );
}
