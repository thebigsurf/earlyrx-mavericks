import { Check, Keyboard, Mic, PhoneCall, Square, Undo2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  FOLLOWUP_SAMPLES,
  STAGES,
  answerTo,
  changeText,
  followupApi,
  listenLang,
  rupees,
  stageIndex,
  type ApplyResult,
  type FollowUpResult,
} from "../../lib/followup";
import { cx } from "../../lib/format";
import { canListen, speak, stopSpeaking, useListen } from "../../lib/speech";
import { Button } from "../ui/Button";

interface Props {
  chemistId: string;
  lang: string;
  distributorName: string;
  /** Opens the distributor inbox on this message (the original order, or the after-billing mini-order). */
  onOpenInbox?: (messageId: string) => void;
}

const LISTEN_NOTE: Record<string, string> = {
  denied: "Microphone is blocked. Allow it from the lock icon in the address bar, or type below.",
  "no-speech": "Kuch sunai nahi diya. Mic dabaiye aur boliye, ya neeche likhiye.",
  network: "Your browser's speech service is not reachable. Type instead, it works the same.",
  unsupported: "This browser cannot listen. Type instead, it works the same.",
  other: "Could not hear that. Try again, or type below.",
};

/**
 * The phone call to the distributor, by voice: "mera order kahan hai", "kitna bill hua", "ek aur add karo, Dolo 650
 * do patta". A change is read back and applied only after "haan" or a tap. Answers come from the order's real state.
 */
export function FollowUp({ chemistId, lang, distributorName, onOpenInbox }: Props) {
  const l = listenLang(lang);
  const [result, setResult] = useState<FollowUpResult | null>(null);
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<ApplyResult | null>(null);
  const [typed, setTyped] = useState("");
  const [typing, setTyping] = useState(() => !canListen());
  const pendingRef = useRef<{ result: FollowUpResult; said: string } | null>(null);
  const fromVoice = useRef(false);
  const handleRef = useRef<(text: string) => void>(() => undefined);

  const listen = useListen(l, (text) => {
    fromVoice.current = true;
    handleRef.current(text);
  });
  const listenRef = useRef(listen);
  listenRef.current = listen;

  const say = useCallback(
    async (text: string, thenListen: boolean) => {
      await speak(text, l);
      if (thenListen && fromVoice.current && listenRef.current.supported && !listenRef.current.active()) listenRef.current.start();
    },
    [l],
  );

  const confirm = useCallback(async () => {
    const p = pendingRef.current;
    if (!p) return;
    pendingRef.current = null;
    setBusy(true);
    setError(null);
    try {
      const res = await followupApi.apply(chemistId, p.result.changes, p.said, p.result.order?.message_id);
      setDone(res);
      setResult((cur) => (cur ? { ...cur, needs_confirm: false, reply: res.reply } : cur));
      void say(res.reply, false);
    } catch (err) {
      pendingRef.current = p;
      setError(err instanceof Error ? err.message : "Could not save the change.");
    } finally {
      setBusy(false);
    }
  }, [chemistId, say]);

  const decline = useCallback(() => {
    pendingRef.current = null;
    setResult((cur) => (cur ? { ...cur, needs_confirm: false, changes: [], reply: KEPT[l] } : cur));
    void say(KEPT[l], false);
  }, [l, say]);

  const handle = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || !chemistId) return;
      if (pendingRef.current) {
        const a = answerTo(text);
        if (a === "yes") return void confirm();
        if (a === "no") return void decline();
      }
      stopSpeaking();
      setSaid(text);
      setBusy(true);
      setError(null);
      setDone(null);
      try {
        const res = await followupApi.understand(chemistId, text);
        setResult(res);
        pendingRef.current = res.needs_confirm && res.changes.length ? { result: res, said: text } : null;
        void say(res.reply, res.needs_confirm);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not reach the server.");
      } finally {
        setBusy(false);
      }
    },
    [chemistId, confirm, decline, say],
  );
  handleRef.current = (t) => void handle(t);

  // A new shop starts clean.
  useEffect(() => {
    pendingRef.current = null;
    setResult(null);
    setDone(null);
    setSaid("");
  }, [chemistId]);
  useEffect(() => () => stopSpeaking(), []);

  const order = result?.order ?? null;
  const waiting = Boolean(result?.needs_confirm && result.changes.length);
  const note = listen.error ? LISTEN_NOTE[listen.error] : null;

  return (
    <section aria-labelledby="fu-h" className="overflow-hidden rounded-lg border border-border bg-surface/70" data-testid="followup">
      <header className="border-b border-border px-4 py-3">
        <h2 id="fu-h" className="m-0 flex items-center gap-2 font-display text-lg font-semibold leading-tight">
          <PhoneCall size={18} aria-hidden="true" className="text-accentText" />
          Already sent? Ask or add by voice
        </h2>
        <p className="m-0 text-sm text-muted">
          <span lang="hi">ऑर्डर कहाँ है, बिल कितना हुआ, या कुछ और जोड़ना है:</span> the call you make to {distributorName}, without the call.
        </p>
      </header>

      <div className="space-y-3 px-4 py-3">
        <div className="flex items-center gap-3">
          {listen.supported && (
            <button
              type="button"
              onClick={() => {
                if (listen.listening) listen.stop();
                else {
                  stopSpeaking();
                  listen.start();
                }
              }}
              disabled={busy || !chemistId}
              aria-label={listen.listening ? "Stop listening" : "Ask or add by voice"}
              aria-pressed={listen.listening}
              className={cx(
                "flex h-12 w-12 shrink-0 items-center justify-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-60 motion-reduce:transition-none",
                listen.listening
                  ? "bg-alert text-onAlert ring-4 ring-alert/30"
                  : waiting
                    ? "bg-surface text-watch ring-4 ring-watch/40"
                    : "border-2 border-accent bg-accentSoft text-accentText hover:bg-accent hover:text-accentFg",
              )}
            >
              {listen.listening ? <Square size={20} fill="currentColor" aria-hidden="true" /> : <Mic size={24} strokeWidth={1.75} aria-hidden="true" />}
            </button>
          )}
          <div className="min-w-0 flex-1" aria-live="polite">
            <p className="m-0 text-sm font-semibold">
              {listen.listening ? (
                <>
                  Listening · <span lang="hi">सुन रहे हैं</span>
                </>
              ) : busy ? (
                "Checking your order..."
              ) : waiting ? (
                <>
                  Say haan to apply · <span lang="hi">हाँ बोलिए</span>
                </>
              ) : (
                <>
                  Tap and ask · <span lang="hi">दबाइए और पूछिए</span>
                </>
              )}
            </p>
            <p lang={l} className="m-0 truncate text-sm text-muted">
              {listen.interim || (said ? `“${said}”` : "“Mera order kahan hai?”")}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setTyping((v) => !v)}
            aria-label={typing ? "Hide the typing box" : "Type instead"}
            aria-pressed={typing}
            className="flex min-h-11 min-w-11 items-center justify-center rounded-md text-muted hover:bg-sunken hover:text-text"
          >
            <Keyboard size={20} aria-hidden="true" />
          </button>
        </div>
        {note && (
          <p className="m-0 rounded-md bg-watchBg px-3 py-2 text-sm text-watch" role="status">
            {note}
          </p>
        )}

        {typing && (
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const t = typed;
              setTyped("");
              fromVoice.current = false;
              void handle(t);
            }}
          >
            <label className="min-w-0 flex-1">
              <span className="sr-only">Type what you would say on the phone</span>
              <input
                className="input w-full"
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder={waiting ? "haan / nahi" : "ek aur add karo, Dolo 650 do patta"}
                autoComplete="off"
                data-testid="followup-input"
              />
            </label>
            <Button type="submit" disabled={busy || !typed.trim()}>
              Ask
            </Button>
          </form>
        )}

        {!waiting && (
          <div>
            <p className="label-xs m-0 mb-1.5 text-muted">No mic? Try one</p>
            <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
              {FOLLOWUP_SAMPLES.map((s) => (
                <li key={s.text}>
                  <button
                    type="button"
                    disabled={busy || !chemistId}
                    onClick={() => {
                      fromVoice.current = false;
                      void handle(s.text);
                    }}
                    className="min-h-11 rounded-full border border-border bg-sunken px-3 text-sm hover:border-accent hover:text-accentText disabled:opacity-60"
                  >
                    <span lang="hi">{s.label}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {error && (
          <p className="m-0 rounded-md bg-alertBg px-3 py-2 text-sm text-alert" role="alert">
            {error}
          </p>
        )}

        {result && (
          <div className="space-y-3 rounded-md border border-border bg-bg p-3" data-testid="followup-answer">
            {order && (
              <ol className="m-0 grid list-none grid-cols-3 gap-1 p-0" aria-label="Where your order is">
                {STAGES.map((s, i) => {
                  const reached = i <= stageIndex(order.stage);
                  const current = i === stageIndex(order.stage);
                  return (
                    <li
                      key={s.id}
                      aria-current={current ? "step" : undefined}
                      className={cx(
                        "rounded-md border px-2 py-1.5 text-center text-xs leading-tight",
                        current ? "border-normal bg-normalBg font-semibold text-normal" : reached ? "border-border text-text" : "border-dashed border-border text-muted",
                      )}
                    >
                      {reached && <Check size={12} aria-hidden="true" className="mr-0.5 inline" />}
                      {s.label}
                      <span lang="hi" className="block text-muted">
                        {s.hi}
                      </span>
                    </li>
                  );
                })}
              </ol>
            )}
            <p lang={l} className="m-0 text-[1.0625rem] leading-snug" data-testid="followup-reply">
              {result.reply}
            </p>
            {order && result.intent === "status" && (
              <p className="m-0 text-sm text-muted">
                {order.total_rs != null && (
                  <>
                    {order.total_is_estimate ? "So far about " : "Bill about "}
                    <span className="mono font-semibold text-text">{rupees(order.total_rs)}</span> at the distributor&apos;s listed rate (simulated).{" "}
                  </>
                )}
                {order.delivers && <>Delivery: {order.distributor} says &ldquo;{order.delivers}&rdquo;.</>}
              </p>
            )}

            {waiting && (
              <div className="space-y-2 rounded-md border-2 border-watch bg-surface p-3" data-testid="followup-confirm">
                <p className="label-xs m-0 text-watch">{result.after_billing ? "Already billed: goes as a small new order" : "Change to today's order"}</p>
                <ul className="m-0 list-none space-y-1 p-0">
                  {result.changes.map((c, i) => (
                    <li key={`${c.op}-${c.name}-${i}`} className="flex items-baseline gap-2">
                      <span className={cx("badge shrink-0", c.op === "remove" ? "text-alert" : c.status === "matched" ? "text-normal" : "text-watch")}>
                        {c.op === "add" ? "Add" : c.op === "remove" ? "Remove" : "Change"}
                      </span>
                      <span className="min-w-0">
                        {changeText(c)}
                        {c.status !== "matched" && c.op === "add" && <span className="block text-sm text-watch">Not sure which one; {distributorName} will check.</span>}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Button className="w-full sm:w-auto" onClick={() => void confirm()} disabled={busy} data-testid="followup-yes">
                    <span>{result.after_billing ? "Haan, send it" : "Haan, apply it"}</span>
                  </Button>
                  <Button variant="secondary" className="w-full sm:w-auto" onClick={decline} disabled={busy} icon={<Undo2 size={16} aria-hidden="true" />}>
                    <span>Nahi, leave it</span>
                  </Button>
                </div>
              </div>
            )}

            {done && (
              <div className="flex flex-wrap items-center justify-between gap-3" data-testid="followup-done">
                <span className="stamp stamp-press text-normal">{done.after_billing ? "Sent" : "Added"}</span>
                {onOpenInbox && (
                  <Button variant="secondary" onClick={() => onOpenInbox(done.after_billing ? done.message_id : done.order_message_id)}>
                    See it at the distributor
                  </Button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

const KEPT: Record<string, string> = {
  hi: "Theek hai, kuch nahi badla.",
  mr: "ठीक आहे, काही बदललं नाही.",
  en: "Okay, nothing changed.",
};
