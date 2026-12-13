import { MessageCircleQuestion, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { cx } from "../lib/format";
import { stopSpeaking } from "../lib/speech";
import type { AskAnswer, AskRole, Lang } from "../types";
import { VoiceBar, type VoiceTurn } from "./VoiceBar";

const EXAMPLES: Record<AskRole, string[]> = {
  officer: ["aaj ASHA ko kahan bhejna hai?", "400070 mein kya chal raha hai?"],
  owner: ["kya stock karun?", "kitne order baaki hain?"],
  clerk: ["kitne order baaki hain?", "kya stock karun?"],
  chemist: ["what can you do?"],
  asha: ["what can you do?"],
  founder: ["where should ASHAs go today?", "what should we stock?"],
};

/** Whether the floating button should be tucked away after a scroll from `last` to `y`. */
export function tuckNext(tucked: boolean, y: number, last: number, atEnd: boolean): boolean {
  if (y < 80 || atEnd) return false;
  if (y > last + 6) return true;
  if (y < last - 6) return false;
  return tucked;
}

/** On phone the floating Ask button steps out of the way while the page scrolls down, and comes back on scroll up. */
function useTuckOnScroll(active: boolean): boolean {
  const [tucked, setTucked] = useState(false);
  useEffect(() => {
    if (!active) {
      setTucked(false);
      return;
    }
    let last = window.scrollY;
    const onScroll = (): void => {
      const y = window.scrollY;
      const atEnd = window.innerHeight + y >= document.documentElement.scrollHeight - 8;
      setTucked((t) => tuckNext(t, y, last, atEnd));
      last = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [active]);
  return tucked;
}

/** "Ask EarlyRx": a spoken question, answered only from EarlyRx's own (simulated) data, with links to act on. */
export function AskEarlyRx({ role, raised, variant = "fab" }: { role: AskRole; raised?: boolean; variant?: "fab" | "rail" }) {
  const [open, setOpen] = useState(false);
  const [lang, setLang] = useState<Lang>("hi");
  const [answer, setAnswer] = useState<AskAnswer | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const tucked = useTuckOnScroll(variant === "fab" && !open);

  useEffect(() => {
    if (!open) {
      stopSpeaking();
      return;
    }
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    panelRef.current?.querySelector<HTMLButtonElement>("button[aria-label='Tap and speak']")?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const handle = useCallback(
    async (text: string): Promise<VoiceTurn> => {
      const out = await api.voiceAsk({ text, lang, role });
      setAnswer(out);
      return { heard: text, reply: out.answer, replyLang: out.answer_lang, ok: out.intent !== "unknown" };
    },
    [lang, role],
  );

  return (
    <div
      className={
        variant === "rail"
          ? "relative"
          : cx(
              "fixed right-4 z-50 transition-transform duration-200 ease-out motion-reduce:transition-none",
              raised ? "bottom-20" : "bottom-6",
              tucked && "pointer-events-none translate-y-[calc(100%+6rem)]",
            )
      }
    >
      {open && (
        <div
          ref={panelRef}
          role="dialog"
          aria-label="Ask EarlyRx"
          className={cx(
            "max-h-[calc(100dvh-7rem)] w-[min(92vw,420px)] space-y-3 overflow-y-auto overscroll-contain rounded-xl border border-border bg-surface p-4 text-text shadow-3",
            variant === "rail" ? "fixed bottom-4 left-[244px] z-50 xl:left-[268px]" : "mb-3",
          )}
        >
          <div className="flex items-center justify-between">
            <p className="m-0 font-display text-h3">Ask EarlyRx</p>
            <button
              type="button"
              aria-label="Close"
              onClick={() => setOpen(false)}
              className="flex min-h-11 min-w-11 items-center justify-center rounded-lg hover:bg-sunken"
            >
              <X size={18} aria-hidden="true" />
            </button>
          </div>
          <VoiceBar
            title="Ask out loud"
            hint="Answers come only from EarlyRx's data."
            examples={EXAMPLES[role]}
            lang={lang}
            onLangChange={setLang}
            onUtterance={handle}
            compact
            labels={{ thinking: { en: "Looking it up", hi: "देख रहे हैं" } }}
          />
          {answer && (answer.facts.length > 0 || answer.links.length > 0) && (
            <div className="space-y-2 text-sm">
              {answer.facts.length > 0 && (
                <ul className="m-0 list-disc space-y-1 pl-5">
                  {answer.facts.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              )}
              {answer.links.length > 0 && (
                <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
                  {answer.links.map((l) => (
                    <li key={l.href}>
                      <Link
                        to={l.href}
                        onClick={() => setOpen(false)}
                        className="inline-flex min-h-9 items-center rounded-full border border-border px-3 font-semibold text-accentText hover:bg-sunken"
                      >
                        {l.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              <p className="m-0 text-xs text-muted">{answer.source}</p>
            </div>
          )}
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label={open ? "Close Ask EarlyRx" : "Ask EarlyRx by voice"}
        className={
          variant === "rail"
            ? "flex min-h-11 w-full items-center gap-3 rounded-md border border-white/15 px-3 text-[0.9375rem] font-medium text-shellFg hover:bg-shellActive"
            : "ml-auto flex min-h-12 items-center gap-2 rounded-full bg-accent px-4 font-semibold text-accentFg shadow-3 hover:brightness-110"
        }
      >
        <MessageCircleQuestion size={variant === "rail" ? 18 : 20} aria-hidden="true" />
        <span>{variant === "rail" ? "Ask EarlyRx" : "Ask"}</span>
        {variant === "rail" && (
          <span lang="hi" className="ml-auto text-sm text-shellMuted">
            पूछिए
          </span>
        )}
      </button>
    </div>
  );
}
