import { Send, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../../api";
import { yesNo } from "../../lib/speech";
import type { OrderLine } from "../../types";

/** One row of the order as EarlyRx reads it back in the chat. */
export interface ReplyRow {
  text: string;
  held: boolean;
  note?: string;
}

/** Hold, don't guess: a line is certain only when the reader matched it and it names a product. */
const isHeld = (l: OrderLine): boolean => l.status !== "matched" || !l.brand;

/** The numbered read-back. A held line says so in its own text, and carries the reader's reason as a note. */
export function replyLines(lines: OrderLine[]): ReplyRow[] {
  return lines.map((l, i) => {
    const n = `${i + 1}. `;
    const note = l.reason?.trim() || undefined;
    if (!l.brand) return { text: `${n}"${l.raw_text}" · samajh nahi aaya`, held: true, note };
    const item = `${n}${l.brand} × ${l.qty}${l.unit ? ` ${l.unit}` : ""}`;
    if (!isHeld(l)) return { text: item, held: false };
    return { text: `${item} · check hoga`, held: true, note };
  });
}

/** How many lines the distributor's clerk will have to check. Always the number of warning marks shown. */
export function heldCount(lines: OrderLine[]): number {
  return lines.filter(isHeld).length;
}

export type Step = "send" | "drop" | "order" | "none";

/**
 * What a message means. With an order waiting, a plain yes sends it and a no drops it; anything else is a new
 * order that replaces the waiting one. With nothing waiting, every message is an order.
 */
export function nextStep(waiting: boolean, said: string): Step {
  if (!said.trim()) return "none";
  if (!waiting) return "order";
  const answer = yesNo(said);
  if (answer === "yes") return "send";
  if (answer === "no") return "drop";
  return "order";
}

/** The receipt after a send: what reached the distributor, and how much of it a clerk still has to check. */
export function sentReply(distributorName: string, lines: OrderLine[]): { text: string; note?: string } {
  const k = heldCount(lines);
  return {
    text: `Bhej diya. ${distributorName} ko ${lines.length} line ka order mil gaya.`,
    note: k > 0 ? `${k} line distributor ka clerk check karega.` : undefined,
  };
}

export const SAMPLES = ["Dolo 650 das patta, ORS pachaas, zinc bees patta", "Dolo 650 10 patta, Pan 40 ek peti"];
export const NOT_UNDERSTOOD = "Samajh nahi aaya. Dawa ka naam aur ginti likhiye, jaise: Dolo 650 das patta.";

type Msg =
  | { id: number; from: "me"; text: string }
  | { id: number; from: "bot"; kind: "text"; text: string; note?: string; inbox?: boolean }
  | { id: number; from: "bot"; kind: "order"; orderKey: string; rows: ReplyRow[] };

type NewMsg = Msg extends infer M ? (M extends Msg ? Omit<M, "id"> : never) : never;

interface Waiting {
  /** The send key for this order. A retried "haan" reuses it, so one order can never land twice. */
  key: string;
  text: string;
  lines: OrderLine[];
}

interface Props {
  chemistId: string;
  ownerName: string;
  distributorName: string;
  /** Sends the waiting order. `sendKey` stays the same when the same order is retried. */
  onSend: (text: string, lines: OrderLine[], sendKey: string) => Promise<boolean>;
  onOpenInbox?: () => void;
}

const LEFT = "max-w-[90%] rounded-md rounded-tl-none border border-border bg-surface px-3 py-2 text-sm text-text";
const RIGHT = "max-w-[90%] rounded-md rounded-tr-none border border-border bg-accentSoft px-3 py-2 text-sm text-text";
const CHIP = "min-h-11 rounded-md border border-border bg-surface px-3 py-2 text-left text-sm text-accentText hover:bg-accentSoft disabled:opacity-60";

export function WhatsAppChat({ chemistId, ownerName, distributorName, onSend, onOpenInbox }: Props) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [waiting, setWaiting] = useState<Waiting | null>(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const waitingRef = useRef<Waiting | null>(null);
  const busyRef = useRef(false);
  const alive = useRef(true);
  const seq = useRef(0);
  const refocus = useRef(false);
  const endRef = useRef<HTMLLIElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // Keep the newest bubble in view, but never move the page before the chat has been used.
  useEffect(() => {
    if (msgs.length === 0 && !busy) return;
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [msgs.length, busy]);

  // A disabled input drops focus; give it back when the reply lands, if the chemist was typing.
  useEffect(() => {
    if (busy || !refocus.current) return;
    refocus.current = false;
    inputRef.current?.focus?.({ preventScroll: true });
  }, [busy]);

  const hold = (w: Waiting | null): void => {
    waitingRef.current = w;
    setWaiting(w);
  };
  const push = (m: NewMsg): void => {
    seq.current += 1;
    const id = seq.current;
    setMsgs((cur) => [...cur, { ...m, id } as Msg]);
  };
  const bot = (text: string): void => push({ from: "bot", kind: "text", text });

  const submit = async (raw: string, typed = false): Promise<void> => {
    const said = raw.trim();
    const w = waitingRef.current;
    const step = nextStep(!!w, said);
    if (step === "none" || busyRef.current || !chemistId) return;
    busyRef.current = true;
    refocus.current = typed;
    setBusy(true);
    setDraft("");
    push({ from: "me", text: said });
    try {
      if (step === "drop") {
        hold(null);
        bot("Theek hai, nahi bheja.");
      } else if (step === "send" && w) {
        let ok = false;
        try {
          ok = await onSend(w.text, w.lines, w.key);
        } catch {
          ok = false;
        }
        if (!alive.current) return;
        if (ok) {
          hold(null);
          push({ from: "bot", kind: "text", ...sentReply(distributorName, w.lines), inbox: true });
        } else {
          bot("Nahi gaya. Dobara 'haan' likhiye.");
        }
      } else {
        // A new order replaces whatever was waiting: the old read-back can no longer be sent.
        hold(null);
        let lines: OrderLine[] | null = null;
        try {
          lines = (await api.voicePreview({ chemist_id: chemistId, text: said })).lines;
        } catch {
          lines = null;
        }
        if (!alive.current) return;
        if (!lines) {
          bot("Abhi padh nahi paaya, network dekhiye. Order dobara bhejiye.");
        } else if (lines.length === 0) {
          bot(NOT_UNDERSTOOD);
        } else {
          const key = `w${Date.now()}${Math.random().toString(36).slice(2, 6)}`;
          hold({ key, text: said, lines });
          push({ from: "bot", kind: "order", orderKey: key, rows: replyLines(lines) });
        }
      }
    } finally {
      busyRef.current = false;
      if (alive.current) setBusy(false);
    }
  };

  const onSubmit = (e: FormEvent): void => {
    e.preventDefault();
    void submit(draft, true);
  };

  return (
    <section aria-labelledby="wa-chat-h" className="overflow-hidden rounded-lg border border-border bg-surface">
      <header className="border-b border-border px-4 py-3">
        <h2 id="wa-chat-h" className="m-0 text-h3">
          Order on WhatsApp{" "}
          <span lang="hi" className="text-base font-normal text-muted">
            व्हाट्सऐप पर ऑर्डर
          </span>
        </h2>
        <p className="m-0 mt-1 text-sm text-muted">
          <strong className="font-semibold text-text">Prototype</strong> · WhatsApp is not connected in this build. The order is real: it is
          read by the same reader and lands in the distributor&apos;s inbox.
        </p>
      </header>

      <p className="m-0 border-b border-border px-4 py-2 text-sm font-semibold text-text">EarlyRx on WhatsApp</p>

      <div role="log" aria-live="polite" aria-label="Chat with EarlyRx" tabIndex={0} className="max-h-80 overflow-y-auto bg-sunken p-3">
      <ul className="m-0 list-none space-y-2 p-0">
        <li className="flex justify-start">
          <div className={LEFT}>
            <p className="m-0">Namaste {ownerName}. Order likhiye ya voice note bhejiye.</p>
          </div>
        </li>

        {msgs.length === 0 && !busy && (
          <li className="flex flex-col items-start gap-2">
            <span className="text-xs text-muted">Try one:</span>
            {SAMPLES.map((s) => (
              <button key={s} type="button" className={CHIP} disabled={busy || !chemistId} onClick={() => void submit(s)}>
                {s}
              </button>
            ))}
          </li>
        )}

        {msgs.map((m) => {
          if (m.from === "me") {
            return (
              <li key={m.id} className="flex justify-end">
                <div className={RIGHT}>
                  <p className="m-0 whitespace-pre-wrap break-words">{m.text}</p>
                </div>
              </li>
            );
          }
          if (m.kind === "order") {
            const live = waiting?.key === m.orderKey;
            return (
              <li key={m.id} className="flex flex-col items-start gap-2">
                <div className={LEFT}>
                  <ol className="m-0 list-none space-y-1 p-0">
                    {m.rows.map((r) => (
                      <li key={r.text}>
                        <span className={r.held ? "font-semibold" : undefined}>
                          {r.held && (
                            <>
                              <TriangleAlert size={14} aria-hidden="true" className="mr-1 inline-block align-[-2px] text-watch" />
                              <span className="sr-only">Held: </span>
                            </>
                          )}
                          {r.text}
                        </span>
                        {r.note && <span className="block text-xs text-muted">{r.note}</span>}
                      </li>
                    ))}
                  </ol>
                  <p className="m-0 mt-2">Bhej doon? Haan ya Nahi likhiye.</p>
                </div>
                {live && (
                  <div className="flex gap-2">
                    <button type="button" className={CHIP} disabled={busy} onClick={() => void submit("Haan")}>
                      Haan
                    </button>
                    <button type="button" className={CHIP} disabled={busy} onClick={() => void submit("Nahi")}>
                      Nahi
                    </button>
                  </div>
                )}
              </li>
            );
          }
          return (
            <li key={m.id} className="flex justify-start">
              <div className={LEFT}>
                <p className="m-0 whitespace-pre-wrap break-words">{m.text}</p>
                {m.note && <p className="m-0 mt-1 text-xs text-muted">{m.note}</p>}
                {m.inbox && onOpenInbox && (
                  <button type="button" onClick={onOpenInbox} className="mt-1 min-h-11 text-sm font-semibold text-accentText underline">
                    Open the distributor&apos;s inbox
                  </button>
                )}
              </div>
            </li>
          );
        })}

        {busy && (
          <li className="flex justify-start">
            <div className={LEFT}>
              <p className="m-0 text-muted">typing…</p>
            </div>
          </li>
        )}
        <li ref={endRef} aria-hidden="true" />
      </ul>
      </div>

      <form onSubmit={onSubmit} className="flex items-center gap-2 border-t border-border px-3 py-2">
        <label className="min-w-0 flex-1">
          <span className="sr-only">Type your order</span>
          <input
            ref={inputRef}
            className="input min-h-11 w-full"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={waiting ? "Haan / Nahi, ya naya order" : "ऑर्डर लिखें / Type your order"}
            disabled={busy || !chemistId}
            autoComplete="off"
          />
        </label>
        <button
          type="submit"
          disabled={busy || !chemistId || !draft.trim()}
          aria-label="Send"
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-accent text-accentFg disabled:opacity-60"
        >
          <Send size={20} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </form>
    </section>
  );
}
