import { CheckCheck, Image as ImageIcon, Mic, Send, Square, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../lib/AuthContext";
import { BackOfficeTabs, isBackOfficeTab, type BackOfficeTab } from "../components/chemist/BackOfficeTabs";
import { ExpirySlip } from "../components/chemist/ExpirySlip";
import { FollowUp } from "../components/chemist/FollowUp";
import { LedgerSlip } from "../components/chemist/LedgerSlip";
import { RefillSlip } from "../components/chemist/RefillSlip";
import { ReorderSlip } from "../components/chemist/ReorderSlip";
import { WhatsAppChat } from "../components/chemist/WhatsAppChat";
import { heardLines, SpeakOrder, splitRefused } from "../components/SpeakOrder";
import { Button } from "../components/ui/Button";
import { mmss, useRecorder, type RecordedAudio } from "../components/ui/Recorder";
import { useToast } from "../components/ui/Toast";
import { baseName, pickSamples, type Sample } from "../lib/chemistSamples";
import { cx, fmtDate, fmtTime, langName, readStored, writeStored } from "../lib/format";
import { toApiError, useAsync, useDocumentTitle } from "../lib/hooks";
import { TOOL_EVENT, TOOL_TAB, type ToolDetail } from "../lib/route";
import { useRefData } from "../lib/refdata";
import type { Clarification, HeardLine, Lang, SplitItem, SplitSent } from "../types";

const CHEMIST_KEY = "earlyrx.chemist";
const TAB_KEY = "earlyrx.chemist.tab";
/** Unity Medical, the chemist seat's own shop and the one the demo script uses: where an any-shop seat starts. */
const DEMO_SHOP = "CH020";

type Draft = { kind: "audio"; blob: Blob; name: string; seconds: number; url: string } | { kind: "image"; blob: Blob; name: string; url: string };

interface Bubble {
  key: string;
  chemistId: string;
  kind: "text" | "audio" | "image";
  text?: string;
  url?: string;
  at: string;
  state: "sending" | "sent" | "failed";
  messageId?: string;
  retry?: () => void;
}

interface Payload {
  chemistId: string;
  file?: Blob;
  fileName?: string;
  text?: string;
  clarifications?: Clarification[];
  heard?: HeardLine[];
}

function BubbleView({ b }: { b: Bubble }) {
  return (
    <li className="flex justify-end">
      <div className="max-w-[90%] rounded-md rounded-tr-none border border-border bg-accentSoft px-3 py-2 text-sm text-text">
        {b.kind === "text" && <p className="m-0 whitespace-pre-wrap break-words">{b.text}</p>}
        {b.kind === "audio" && b.url && <audio controls src={b.url} className="h-10 w-56 max-w-full" aria-label="Your voice note" />}
        {b.kind === "image" && b.url && <img src={b.url} alt="Photo of your handwritten list" className="max-h-48 rounded-md" />}
        <p className="m-0 mt-1 flex items-center justify-end gap-1 text-xs text-muted">
          {fmtTime(b.at)}
          {b.state === "sent" && (
            <>
              <CheckCheck size={14} aria-hidden="true" className="text-accentText" />
              <span className="sr-only">Delivered</span>
            </>
          )}
          {b.state === "sending" && <span>Sending...</span>}
          {b.state === "failed" && (
            <span className="inline-flex items-center gap-1 font-semibold text-alert">
              <TriangleAlert size={14} aria-hidden="true" /> Delivery unconfirmed
              {b.retry && (
                <button type="button" onClick={b.retry} className="ml-1 min-h-8 underline">
                  Try again
                </button>
              )}
            </span>
          )}
        </p>
      </div>
    </li>
  );
}

const STEPS = [
  "It lands in the distributor's inbox, already matched to their catalogue.",
  "Any line we're unsure about is marked for the clerk to check.",
  "The clerk approves it, and it's ready to bill.",
];

export function Chemist() {
  useDocumentTitle("Chemist");
  const { chemists, distributor, areaOf, chemistById } = useRefData();
  const toast = useToast();
  const navigate = useNavigate();
  const { user } = useAuth();
  const canOpenInbox = !!user?.workspaces.includes("distributor");
  const fixedChemist = user?.roleId === "chemist" ? user.chemistId : undefined;
  const [chemistId, setChemistId] = useState<string>(() => fixedChemist ?? readStored(CHEMIST_KEY) ?? "");
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [busy, setBusy] = useState(false);
  /** Goes up with each order sent, so the reorder list is fetched again and stops suggesting what was just ordered. */
  const [sentCount, setSentCount] = useState(0);
  const urls = useRef<string[]>([]);
  const logRef = useRef<HTMLUListElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const chemist = chemistById(chemistId) ?? chemistById(DEMO_SHOP) ?? chemists[0];
  const effectiveId = chemist?.chemist_id ?? "";
  const shopBubbles = bubbles.filter((b) => b.chemistId === effectiveId);
  const distName = distributor?.name?.replace(/ Distributors$/, "") ?? "Sai Krupa Pharma";
  // The language picked on the speak card is the one the udhaar book and refills listen in too. A new shop starts
  // in its own language.
  const shopLang: Lang = chemist?.language === "mr" || chemist?.language === "en" ? chemist.language : "hi";
  const [langPick, setLangPick] = useState<{ shop: string; lang: Lang } | null>(null);
  const micLang: Lang = langPick?.shop === effectiveId ? langPick.lang : shopLang;
  const setMicLang = useCallback((lang: Lang) => setLangPick({ shop: effectiveId, lang }), [effectiveId]);

  const inbox = useAsync((s) => api.inbox(s), []);
  const samples = useMemo(
    () => pickSamples(inbox.data ?? [], (id) => chemistById(id)?.shop_name ?? id),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [inbox.data, chemists],
  );

  useEffect(
    () => () => {
      urls.current.forEach((u) => URL.revokeObjectURL(u));
    },
    [],
  );
  useEffect(() => {
    logRef.current?.lastElementChild?.scrollIntoView({ block: "nearest" });
  }, [bubbles]);

  const makeUrl = (blob: Blob): string => {
    const u = URL.createObjectURL(blob);
    urls.current.push(u);
    return u;
  };

  const onRecorded = useCallback((a: RecordedAudio | null) => {
    if (!a) {
      setDraft(null);
      return;
    }
    const u = URL.createObjectURL(a.blob);
    urls.current.push(u);
    setDraft({ kind: "audio", blob: a.blob, name: a.fileName, seconds: a.seconds, url: u });
  }, []);
  const rec = useRecorder(60, onRecorded);

  const choose = (id: string): void => {
    if (id !== effectiveId) {
      rec.reset();
      setText("");
      if (fileRef.current) fileRef.current.value = "";
    }
    setChemistId(id);
    writeStored(CHEMIST_KEY, id);
  };

  const deliver = useCallback(
    async (key: string, payload: Payload): Promise<boolean> => {
      setBubbles((cur) => cur.map((b) => (b.key === key ? { ...b, state: "sending", retry: undefined } : b)));
      try {
        const res = await api.chemistSend({
          chemistId: payload.chemistId,
          file: payload.file,
          fileName: payload.fileName,
          text: payload.text,
          clarifications: payload.clarifications,
          heard: payload.heard,
          // The bubble's key stays the same on "Try again", so a send whose answer was lost is not ordered twice.
          sendKey: key,
        });
        setBubbles((cur) => cur.map((b) => (b.key === key ? { ...b, state: "sent", messageId: res.message_id, retry: undefined } : b)));
        setSentCount((n) => n + 1);
        const again = res.status === "already_sent";
        toast.show(
          "success",
          again ? "Already sent. It reached the distributor once; nothing was ordered twice." : "Sent. It is now in the distributor's inbox.",
          canOpenInbox ? { label: "Open the inbox", onClick: () => navigate(`/distributor/inbox?msg=${encodeURIComponent(res.message_id)}`) } : undefined,
        );
        return true;
      } catch (err) {
        // Voice retries live on the editable slip. A stale bubble must never re-send an earlier revision.
        const retry = payload.heard ? undefined : (): void => void deliver(key, payload);
        setBubbles((cur) => cur.map((b) => (b.key === key ? { ...b, state: "failed", retry } : b)));
        toast.show("error", `Could not send. ${toApiError(err).message}`);
        return false;
      }
    },
    [navigate, toast, canOpenInbox],
  );

  const send = async (kind: Bubble["kind"], payload: Payload, url?: string, sendKey?: string): Promise<boolean> => {
    const key = sendKey ?? `b${Date.now()}${Math.random().toString(36).slice(2, 6)}`;
    // A retry of the same order (same key) reuses its bubble; anything else gets a new one.
    setBubbles((cur) => cur.some((b) => b.key === key) ? cur : [
      ...cur, { key, kind, chemistId: payload.chemistId, text: payload.text, url, at: new Date().toISOString(), state: "sending" },
    ]);
    setBusy(true);
    const ok = await deliver(key, payload);
    setBusy(false);
    return ok;
  };

  const sendSplit = async (said: string, items: SplitItem[], unmatched: { raw_text: string; qty: number }[], sendKey: string): Promise<SplitSent | null> => {
    setBusy(true);
    try {
      const res = await api.sendSplit(effectiveId, items, said, unmatched, sendKey);
      setSentCount((n) => n + 1);
      const others = res.elsewhere.map((e) => e.distributor).join(" and ");
      const msgId = res.message_id;
      toast.show(
        "success",
        msgId ? `Sent. Your usual distributor has its part; ${others} has the rest (simulated).` : `Sent to ${others} (simulated).`,
        msgId && canOpenInbox ? { label: "Open the inbox", onClick: () => navigate(`/distributor/inbox?msg=${encodeURIComponent(msgId)}`) } : undefined,
      );
      return res;
    } catch (err) {
      toast.show("error", `Could not send the split. ${toApiError(err).message}`);
      if (splitRefused(err)) throw err; // a definite refusal: the order card drops the split attempt and asks again
      return null;
    } finally {
      setBusy(false);
    }
  };

  const submit = async (): Promise<void> => {
    if (!effectiveId || busy) return;
    if (draft) {
      const d = draft;
      setDraft(null);
      rec.reset();
      await send(d.kind, { chemistId: effectiveId, file: d.blob, fileName: d.name }, d.url);
    } else if (text.trim()) {
      const t = text.trim();
      setText("");
      await send("text", { chemistId: effectiveId, text: t });
    }
  };

  const onPhoto = (file: File | undefined): void => {
    if (!file) return;
    rec.reset();
    setDraft({ kind: "image", blob: file, name: file.name, url: makeUrl(file) });
  };

  const sendSample = async (s: Sample): Promise<void> => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await fetch(s.url);
      if (!res.ok) throw new Error("sample missing");
      const blob = await res.blob();
      if (!fixedChemist) choose(s.chemistId);
      setBusy(false);
      await send(s.kind, { chemistId: fixedChemist ?? s.chemistId, file: blob, fileName: baseName(s.media) }, makeUrl(blob));
    } catch {
      toast.show("error", "Could not load that sample. Check the server is running.");
      setBusy(false);
    }
  };

  const health = useAsync((sig) => api.health(sig), []);
  const [tab, setTab] = useState<BackOfficeTab>(() => {
    const fromHash = typeof window !== "undefined" ? window.location.hash.replace("#", "") : "";
    if (isBackOfficeTab(fromHash)) return fromHash;
    const stored = readStored(TAB_KEY);
    return isBackOfficeTab(stored) ? stored : "reorder";
  });
  const pickTab = (t: BackOfficeTab): void => {
    setTab(t);
    writeStored(TAB_KEY, t);
    try {
      window.history.replaceState(null, "", `#${t}`);
    } catch {
      /* history unavailable: the tab still switches */
    }
  };

  // "udhaar dikhao" or a credit entry said into the order mic opens that tool's tab (see lib/route.ts).
  const pickTabRef = useRef(pickTab);
  pickTabRef.current = pickTab;
  useEffect(() => {
    const onTool = (e: Event): void => {
      const tool = (e as CustomEvent<ToolDetail>).detail?.tool;
      if (tool) pickTabRef.current(TOOL_TAB[tool]);
    };
    window.addEventListener(TOOL_EVENT, onTool);
    return () => window.removeEventListener(TOOL_EVENT, onTool);
  }, []);

  const recording = rec.status === "recording";
  const hasContent = Boolean(draft) || text.trim().length > 0;
  const micUnavailable = rec.status === "unsupported" || rec.status === "denied";

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-5 md:px-6 md:py-8 xl:px-8">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="m-0 text-h1">{chemist ? chemist.shop_name : <span lang="hi">अपना ऑर्डर भेजें</span>}</h1>
          {chemist && (
            <p className="m-0 mt-1 text-muted">
              {chemist.owner_first_name} · {areaOf(chemist.pin)} <span className="mono">{chemist.pin}</span> · speaks{" "}
              <span lang={chemist.language}>{langName(chemist.language)}</span> · orders go to {distName} · simulated shop
            </p>
          )}
          {health.data?.demo_day && (
            <p className="m-0 mt-1 text-sm text-muted">
              Demo day <span className="font-semibold text-text">{fmtDate(health.data.demo_day)}</span>: the shop&apos;s dates (runs out, due,
              send back by) count from this day, not today.
            </p>
          )}
        </div>
        {!fixedChemist && (
          <label className="block w-full text-sm font-medium sm:w-auto">
            Ordering as
            <select
              className="input mt-1 w-full sm:w-72"
              value={effectiveId}
              onChange={(e) => choose(e.target.value)}
              disabled={chemists.length === 0 || busy || recording || hasContent}
            >
              {chemists.map((c) => (
                <option key={c.chemist_id} value={c.chemist_id}>
                  {c.shop_name}, {areaOf(c.pin)} ({c.pin})
                </option>
              ))}
            </select>
          </label>
        )}
      </header>

      <div className={cx("grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] lg:gap-8", sentCount > 0 && "lg:grid-rows-[auto_1fr]")}>
        <SpeakOrder
          key={effectiveId}
          chemistId={effectiveId}
          defaultLang={micLang}
          onLangChange={setMicLang}
          disabled={busy}
          onSend={(t, clarifications, heard, sendKey) => send("text", { chemistId: effectiveId, text: t, clarifications, heard }, undefined, sendKey)}
          onSendSplit={sendSplit}
          health={health.data}
        />
        {/* After an order is sent: the follow-up call (where is it, add one more) by voice. On a wide screen it takes
            the second row of the first column, so the order card above it and the column beside it stay where they are. */}
        {effectiveId && sentCount > 0 && (
          <div className="min-w-0 lg:col-start-1 lg:row-start-2">
            <FollowUp
              key={`fu-${effectiveId}`}
              chemistId={effectiveId}
              lang={micLang}
              distributorName={distName}
              onOpenInbox={canOpenInbox ? (id) => navigate(`/distributor/inbox?msg=${encodeURIComponent(id)}`) : undefined}
            />
          </div>
        )}

        <div className={cx("space-y-4", sentCount > 0 && "lg:col-start-2 lg:row-start-1 lg:row-span-2")}>
          <BackOfficeTabs value={tab} onChange={pickTab} />
          <div role="tabpanel" id="bo-panel-reorder" aria-labelledby="bo-tab-reorder" hidden={tab !== "reorder"}>
            {effectiveId && chemist && <ReorderSlip key={`${effectiveId}-${sentCount}`} chemistId={effectiveId} area={areaOf(chemist.pin)} canOpenInbox={canOpenInbox} />}
          </div>
          <div role="tabpanel" id="bo-panel-refills" aria-labelledby="bo-tab-refills" hidden={tab !== "refills"}>
            {effectiveId && chemist && <RefillSlip key={`rf-${effectiveId}`} chemistId={effectiveId} lang={micLang} />}
          </div>
          <div role="tabpanel" id="bo-panel-expiry" aria-labelledby="bo-tab-expiry" hidden={tab !== "expiry"}>
            {effectiveId && <ExpirySlip key={`exp-${effectiveId}`} chemistId={effectiveId} />}
          </div>
          <div role="tabpanel" id="bo-panel-udhaar" aria-labelledby="bo-tab-udhaar" hidden={tab !== "udhaar"}>
            {effectiveId && chemist && <LedgerSlip key={`ud-${effectiveId}`} chemistId={effectiveId} lang={micLang} />}
          </div>

          <div role="tabpanel" id="bo-panel-whatsapp" aria-labelledby="bo-tab-whatsapp" hidden={tab !== "whatsapp"} className="space-y-5">
          {effectiveId && chemist && (
            <WhatsAppChat
              key={`wa-${effectiveId}`}
              chemistId={effectiveId}
              ownerName={chemist.owner_first_name}
              distributorName={distName}
              onSend={(t, lines, sendKey) => send("text", { chemistId: effectiveId, text: t, heard: heardLines(lines) }, undefined, sendKey)}
              onOpenInbox={canOpenInbox ? () => navigate("/distributor/inbox") : undefined}
            />
          )}
          <section aria-labelledby="other-h" className="overflow-hidden rounded-lg border border-border bg-surface">
            <header className="border-b border-border px-4 py-3">
              <h2 id="other-h" className="m-0 text-h3">
                The WhatsApp way
              </h2>
              <p className="m-0 text-sm text-muted">
                <span lang="hi">वॉइस नोट, पर्ची की फ़ोटो, या लिखकर।</span> Sent as is; the distributor&apos;s clerk reads it. Simulated, no real
                WhatsApp message.
              </p>
            </header>

            <div role="log" aria-live="polite" aria-label="Messages you sent" className="max-h-64 overflow-y-auto bg-sunken px-3 py-3" tabIndex={0}>
              {shopBubbles.length === 0 ? (
                <p className="m-0 py-3 text-center text-sm text-muted">Nothing sent yet today.</p>
              ) : (
                <ul ref={logRef} className="m-0 list-none space-y-2 p-0">
                  {shopBubbles.map((b) => (
                    <BubbleView key={b.key} b={b} />
                  ))}
                </ul>
              )}
            </div>

            {recording && (
              <div className="flex items-center gap-3 border-t border-border bg-alertBg px-4 py-2 text-alert" role="status">
                <span aria-hidden="true" className="h-3 w-3 animate-pulse rounded-full bg-alert motion-reduce:animate-none" />
                <span className="font-semibold">Recording</span> <span lang="hi">रिकॉर्डिंग</span>
                <span className="mono ml-auto">{mmss(rec.seconds)}</span>
              </div>
            )}
            {draft && (
              <div className="flex items-center gap-2 border-t border-border bg-surface px-3 py-2">
                {draft.kind === "audio" ? (
                  <audio controls src={draft.url} className="h-10 min-w-0 flex-1" aria-label="Play back your voice note before sending" />
                ) : (
                  <img src={draft.url} alt="Photo ready to send" className="h-12 w-12 rounded-md object-cover" />
                )}
                <button
                  type="button"
                  aria-label="Remove this attachment"
                  onClick={() => {
                    setDraft(null);
                    rec.reset();
                  }}
                  className="flex min-h-11 min-w-11 items-center justify-center rounded-md hover:bg-sunken"
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </div>
            )}

            <form
              className="flex items-center gap-2 border-t border-border bg-surface p-2"
              onSubmit={(e) => {
                e.preventDefault();
                void submit();
              }}
            >
              <input
                ref={fileRef}
                type="file"
                accept="image/*"
                className="hidden"
                tabIndex={-1}
                aria-label="Choose a photo of your list"
                onChange={(e) => onPhoto(e.target.files?.[0])}
              />
              <button
                type="button"
                aria-label="Attach a photo of your list"
                onClick={() => fileRef.current?.click()}
                className="flex min-h-11 min-w-11 items-center justify-center rounded-md text-muted hover:bg-sunken hover:text-text"
              >
                <ImageIcon size={22} strokeWidth={1.75} aria-hidden="true" />
              </button>
              <label className="min-w-0 flex-1">
                <span className="sr-only">Type your order</span>
                <input
                  className="input w-full"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="ऑर्डर लिखें / Type your order"
                  disabled={recording}
                  autoComplete="off"
                />
              </label>
              {hasContent ? (
                <button
                  type="submit"
                  disabled={busy || !effectiveId}
                  aria-label="Send"
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-accent text-accentFg disabled:opacity-60"
                >
                  <Send size={20} strokeWidth={1.75} aria-hidden="true" />
                </button>
              ) : (
                <button
                  type="button"
                  disabled={micUnavailable || busy}
                  aria-label={recording ? "Stop recording" : "Record a voice note"}
                  aria-pressed={recording}
                  onClick={recording ? rec.stop : () => void rec.start()}
                  className={cx(
                    "flex h-11 w-11 shrink-0 items-center justify-center rounded-full disabled:opacity-60",
                    recording ? "bg-alert text-onAlert" : "border-[1.5px] border-accent text-accentText hover:bg-accentSoft",
                  )}
                >
                  {recording ? <Square size={18} fill="currentColor" aria-hidden="true" /> : <Mic size={20} strokeWidth={1.75} aria-hidden="true" />}
                </button>
              )}
            </form>
            {micUnavailable && (
              <p className="m-0 border-t border-border bg-watchBg px-3 py-2 text-sm text-watch" role="status">
                Microphone isn&apos;t available here. Type, attach a photo, or send a sample.
              </p>
            )}
          </section>

          <section aria-labelledby="sample-h" className="space-y-2">
            <h2 id="sample-h" className="m-0 text-h3">
              Send a real sample
            </h2>
            <p className="m-0 text-sm text-muted">Recorded voice notes and handwritten lists from the demo shops, {fixedChemist ? "sent as your current shop" : "sent as the shop they came from"}.</p>
            {inbox.loading && !inbox.data ? (
              <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Loading samples">
                {[0, 1, 2].map((i) => (
                  <li key={i} className="h-11 w-36 animate-pulse rounded-md bg-sunken motion-reduce:animate-none" />
                ))}
              </ul>
            ) : inbox.error ? (
              <p className="m-0 text-sm text-alert" role="status">
                Couldn&apos;t load the samples. Check the server is running, then reload.
              </p>
            ) : samples.length === 0 ? (
              <p className="m-0 text-sm text-muted">No samples in this demo. Speak, record a voice note or type an order.</p>
            ) : (
              <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border bg-surface p-0">
                {samples.map((s) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      disabled={busy || recording || hasContent}
                      onClick={() => void sendSample(s)}
                      className="flex min-h-12 w-full items-center gap-3 px-4 py-2 text-left hover:bg-accentSoft disabled:opacity-60"
                    >
                      {s.kind === "audio" ? (
                        <Mic size={18} className="shrink-0 text-accentText" aria-hidden="true" />
                      ) : (
                        <ImageIcon size={18} className="shrink-0 text-accentText" aria-hidden="true" />
                      )}
                      <span className="min-w-0 flex-1 truncate font-medium">{s.label}</span>
                      <Send size={16} className="shrink-0 text-muted" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="next-h" className="rounded-lg border border-dashed border-borderStrong px-4 py-3">
            <h2 id="next-h" className="label-xs m-0 text-muted">
              What happens next
            </h2>
            <ol className="m-0 mt-2 list-none space-y-1.5 p-0 text-[0.9375rem]">
              {STEPS.map((t, i) => (
                <li key={t} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-2">
                  <span className="mono text-accentText" aria-hidden="true">
                    {i + 1}
                  </span>
                  {t}
                </li>
              ))}
            </ol>
            {canOpenInbox && (
              <Button variant="ghost" className="mt-2 -ml-3" onClick={() => navigate("/distributor/inbox")}>
                Open the distributor inbox
              </Button>
            )}
          </section>
          </div>
        </div>
      </div>
    </div>
  );
}
