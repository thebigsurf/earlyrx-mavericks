import { MessageCircleQuestion, Send, SkipForward, X } from "lucide-react";
import { cx, fmtTime } from "../lib/format";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { loadDraft, saveDraft } from "../lib/draft";
import { editText, followUpText, isFollowUp, isRepeatOrder, wantsEdit } from "../lib/edit";
export { EDITING } from "../lib/edit";
import { api, ApiError } from "../api";
import { readBackText, wantsHold, yesNo } from "../lib/speech";
import {
  splitConfirmQuestion,
  splitItems,
  splitOverCreditReply,
  splitKey,
  splitSentReply,
  unmatchedLines,
  wantsSplit,
  worthOffering,
} from "../lib/split";
import { applySwap, swapItems, swapKey, swapReply, wantsSwap } from "../lib/swap";
import type { Alternative, Clarification, HeardLine, Health, Lang, OrderLine, ParsedOrder, SplitItem, SplitPlan, SplitSent, SwapLine, SwapPlan } from "../types";
import { saysSave } from "./chemist/SayBox";
import { SplitOffer } from "./chemist/SplitOffer";
import { HowItDecided, readerName } from "./HowItDecided";
import { answerSay, awaitingSay, goToTool, helpReply, isHelp, orderAsked, routeReply, routeSaid } from "../lib/route";
import { SwapOffer } from "./chemist/SwapOffer";
import { Button } from "./ui/Button";
import { EngineChip } from "./EngineChip";
import { VoiceBar, type VoiceTurn } from "./VoiceBar";

interface Props {
  /** The server's health, when the page has it: shown under the mic as what reads and what speaks. */
  health?: Health | null;
  chemistId: string;
  defaultLang: string;
  disabled?: boolean;
  /** Sends the order text exactly as the chemist said it, with what they settled by voice. */
  /** Resolves true once the distributor has it, false when it couldn't be sent. */
  /** `heard` is the read-back the chemist confirmed; only that order is billed. */
  /** `sendKey` names this order: sending it again with the same key (after a failure) can never order twice. */
  onSend: (text: string, clarifications: Clarification[], heard: HeardLine[], sendKey: string) => Promise<boolean>;
  /** Sends the order split across the chemist's distributors; resolves null when it couldn't be sent. */
  onSendSplit?: (text: string, items: SplitItem[], unmatched: { raw_text: string; qty: number }[], sendKey: string) => Promise<SplitSent | null>;
  /** Told when the chemist picks another language, so the udhaar book and refills listen in the same one. */
  onLangChange?: (lang: Lang) => void;
}

interface Sent {
  lines: OrderLine[];
  at: string;
  note?: string;
}

/** At most this many questions per order: talk-back should save a phone call, not become one. */
export const MAX_QUESTIONS = 3;
/** Wrong answers allowed per line before it is left for the distributor. */
const MAX_TRIES = 2;

/** "Crocin badal do" names Crocin Advance: the first word of the brand is said. */
export function namesBrand(said: string, brand: string): boolean {
  const first = brand.toLowerCase().split(/[\s-]+/)[0];
  return first.length >= 3 && said.toLowerCase().split(/[\s,.!?।]+/u).some((w) => w === first || (w.length >= 4 && first.startsWith(w)));
}

/** A follow-up that adds to the waiting order rather than replacing it. */
export const ADDING = /^(aur|and|also|plus|bhi|ek aur|और|आणि|अजून|शिवाय)(?=[\s,]|$)/iu;

/** The say box's Save button in each language, as SayBox shows it. */
const SAY_SAVE: Record<Lang, string> = { hi: "Haan, likho", mr: "हो, लिहा", en: "Yes, save it" };

/** Words a waiting say box (udhaar, refills) should get: a yes, a no, or its own Save label said aloud ("haan likho"). */
export function answersSayBox(said: string, lang: Lang): boolean {
  return yesNo(said) !== null || saysSave(said, SAY_SAVE[lang]);
}

/** "Send it split?" was just asked: note the plan, and that the next "haan" is the order's, not a waiting say box's. */
export function askSplit(asked: { current: string | null }, key: string): void {
  asked.current = key;
  orderAsked();
}

/** A split the server turned down outright (a 4xx, but not a timeout or a rate limit): nothing went, nothing to retry. */
export function splitRefused(err: unknown): boolean {
  return err instanceof ApiError && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429;
}

/** What a word means while a split's delivery is unknown: "haan" sends the same split again, a plain "nahi" drops it here. */
export function splitRetryAnswer(said: string): "retry" | "drop" | null {
  const yn = yesNo(said);
  return yn === "yes" ? "retry" : yn === "no" && !wantsHold(said) ? "drop" : null;
}

const asLang = (x: string): Lang => (x === "mr" || x === "en" ? x : "hi");

const T: Record<
  Lang,
  {
    ask: string;
    unclear: (n: number) => string;
    heldLines: (n: number) => string;
    sent: string;
    notSent: string;
    splitFailed: string;
    splitRetry: string;
    splitRefused: string;
    splitDropped: string;
    dropped: string;
    empty: string;
    questions: (n: number) => string;
    givenUp: string;
    skip: string;
    added: string;
    changed: string;
    notUnderstood: string;
    held: string;
  }
> = {
  hi: {
    ask: "Bhej doon? Haan ya nahi boliye.",
    unclear: (n) => `${n} ${n === 1 ? "cheez samajh nahi aayi" : "cheezein samajh nahi aayin"}, distributor check karega.`,
    splitFailed: "Split ki delivery pakki nahi hui. Distributor se check kijiye.",
    splitRetry: "Split ki delivery pakki nahi hui. Wahi split phir bhejne ke liye haan boliye, chhodne ke liye nahi.",
    splitRefused: "Split nahi ho paya, kuch nahi bheja. Order yahin rakha hai.",
    splitDropped: "Theek hai, yahan se hata diya. Agar split pahunch gaya ho to yeh use cancel nahi karta.",
    heldLines: (n) => `${n} line pakki nahi ${n === 1 ? "hai" : "hain"}, distributor check karega.`,
    sent: "Bhej diya. Distributor ke inbox mein hai.",
    notSent: "Delivery pakki nahi hui. Order yahin rakha hai. Phir se koshish karne ke liye haan boliye.",
    dropped: "Theek hai, nahi bheja. Phir se boliye.",
    empty: "Koi dawa samajh nahi aayi. Phir se boliye.",
    questions: (n) => (n > 1 ? `${n} cheezein pakki karni hain.` : ""),
    givenUp: "Koi baat nahi, yeh line distributor dekh lega.",
    skip: "chhodo",
    added: "Jod diya.",
    changed: "Badal diya.",
    notUnderstood: "Samjha nahi.",
    held: "Theek hai, abhi nahi bheja. Order yahin rakha hai; bhejna ho to 'haan bhej do' boliye.",
  },
  mr: {
    ask: "पाठवू का? हो किंवा नाही म्हणा.",
    unclear: (n) => `${n} वस्तू ${n === 1 ? "समजली नाही" : "समजल्या नाहीत"}, वितरक तपासेल.`,
    splitFailed: "वाटून पाठवलेली ऑर्डर पोहोचल्याची खात्री नाही. वितरकाशी तपासा.",
    splitRetry: "वाटून पाठवलेली ऑर्डर पोहोचल्याची खात्री नाही. तीच पुन्हा पाठवण्यासाठी हो म्हणा, सोडण्यासाठी नाही म्हणा.",
    splitRefused: "ऑर्डर वाटून पाठवता आली नाही, काहीही पाठवले नाही. ऑर्डर इथेच आहे.",
    splitDropped: "ठीक आहे, इथून काढली. वाटलेली ऑर्डर पोहोचली असेल तर ती यामुळे रद्द होत नाही.",
    heldLines: (n) => `${n} ${n === 1 ? "ओळ नक्की नाही" : "ओळी नक्की नाहीत"}, वितरक तपासेल.`,
    sent: "पाठवले. वितरकाच्या इनबॉक्समध्ये आहे.",
    notSent: "ऑर्डर पोहोचल्याची खात्री नाही. ऑर्डर इथेच आहे. पुन्हा प्रयत्न करण्यासाठी हो म्हणा.",
    dropped: "ठीक आहे, पाठवले नाही. पुन्हा बोला.",
    empty: "कोणतेही औषध समजले नाही. पुन्हा बोला.",
    questions: (n) => (n > 1 ? `${n} गोष्टी नक्की करायच्या आहेत.` : ""),
    givenUp: "हरकत नाही, ही ओळ वितरक पाहील.",
    skip: "सोडा",
    added: "जोडले.",
    changed: "बदलले.",
    notUnderstood: "समजले नाही.",
    held: "ठीक आहे, आत्ता पाठवली नाही. ऑर्डर इथेच ठेवली आहे; पाठवायची असेल तर 'हो पाठवा' म्हणा.",
  },
  en: {
    ask: "Shall I send it? Say yes or no.",
    unclear: (n) => `I couldn't make out ${n} item${n === 1 ? "" : "s"}; the distributor will check.`,
    splitFailed: "Split delivery unconfirmed. Check with the distributors before sending again.",
    splitRetry: "Split delivery unconfirmed. Say yes to retry the same split, or no to drop it here.",
    splitRefused: "The split was not accepted, so nothing was sent. The order is still here.",
    splitDropped: "OK, dropped here. If the split did go through, this does not cancel it.",
    heldLines: (n) => `${n} line${n === 1 ? " is" : "s are"} not certain; the distributor will check.`,
    sent: "Sent. It's in the distributor's inbox.",
    notSent: "Delivery unconfirmed. The order is still here. Say yes to retry the same order.",
    dropped: "OK, not sent. Say your order again.",
    empty: "I didn't catch any medicines. Please say it again.",
    questions: (n) => (n > 1 ? `${n} things to confirm.` : ""),
    givenUp: "No problem, the distributor will check that line.",
    skip: "skip",
    added: "Added.",
    changed: "Changed.",
    notUnderstood: "I didn't get that.",
    held: "OK, not sent yet. The order stays here; say 'yes, send it' when you're ready.",
  },
};

interface Asking {
  index: number;
  question: string;
  options: Alternative[];
  tries: number;
}

interface Pending {
  text: string;
  parsed: ParsedOrder;
  /** Line indexes still to ask about, in order. */
  queue: number[];
  asking: Asking | null;
  clarifications: Clarification[];
  /** A send of exactly this order that failed: the same key goes with the retry, so it can't be ordered twice. */
  failed?: { key: string; sig: string };
  /** Persist before sending. A lost response must retry the original split, even after a reload. */
  splitAttempt?: { sendKey: string; names: string[] };
}

/** What a send would carry, as one string: a retry reuses its key only while this is unchanged. */
export function sendSig(text: string, heard: HeardLine[], clarifications: Clarification[]): string {
  return JSON.stringify([text, heard, clarifications]);
}

/** The read-back as the chemist heard it: every line that names an item, with its count. */
export function heardLines(lines: OrderLine[]): HeardLine[] {
  return lines.flatMap((l) => (l.sku_id ? [{ sku_id: l.sku_id, qty: l.qty }] : []));
}

const bareName = (s: string | null | undefined): string => (s ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/**
 * A line held for something other than its name: the chemist said the product in full ("Dolo 650"), and what is
 * unsure is the count or the pack ("0 patta", "ek peti", "tees tablet"). A "which brand?" question can't settle
 * that, and its answer would turn the line green at a count nobody said, so it stays held for the clerk.
 */
export function heldForCount(l: OrderLine): boolean {
  return l.status !== "matched" && !!l.sku_id && !!l.brand && bareName(l.raw_text) === bareName(l.brand);
}

/** Lines worth a question: not matched, and either named something (a pick to confirm) or need a name. */
export function linesToAsk(lines: OrderLine[]): number[] {
  return lines
    .map((l, i) => (l.status === "matched" || heldForCount(l) ? -1 : i))
    .filter((i) => i >= 0)
    .slice(0, MAX_QUESTIONS);
}

/** The reader's own note on why nothing was read, without its "Read by ..." opening. */
export function guardNote(notes: string | null | undefined): string | undefined {
  const rest = (notes ?? "").replace(/^Read by [^.]*\.\s*/u, "").trim();
  return rest || undefined;
}

/**
 * Speak an order, hear it read back, say "haan" to send. When a line is unclear ("dolo": 650 or 500?), EarlyRx
 * asks a short question by voice and listens for the answer, so the distributor doesn't have to phone back.
 * Nothing is sent without a yes.
 */
export function SpeakOrder({ chemistId, defaultLang, disabled, onSend, onSendSplit, onLangChange, health }: Props) {
  const [lang, setLangState] = useState<Lang>(asLang(defaultLang));
  const setLang = useCallback(
    (l: Lang) => {
      setLangState(l);
      onLangChange?.(l);
    },
    [onLangChange],
  );
  const [pending, setPendingState] = useState<Pending | null>(null);
  const [reading, setReading] = useState(false);
  const locked = disabled || reading;
  // A tap on the slip replaces the voice turn. Abort the pending microphone and its auto-listen.
  const [session, setSession] = useState(0);
  const tap = (action: () => unknown) => {
    if (locked) return;
    setSession((n) => n + 1);
    void action();
  };
  const [sent, setSent] = useState<Sent | null>(null);
  const pendingRef = useRef(pending);
  const submitRef = useRef<((text: string) => void) | null>(null);
  const [split, setSplitState] = useState<{ key: string; plan: SplitPlan } | null>(null);
  const splitRef = useRef(split);
  const [swap, setSwapState] = useState<{ key: string; plan: SwapPlan } | null>(null);
  const swapRef = useRef(swap);
  /** The split plan EarlyRx just asked "send it split?" about by voice; the next yes sends that plan, a no keeps one order. */
  const splitAskRef = useRef<string | null>(null);
  const t = T[lang];

  // Once the order is settled (no question open), see how it would split across the chemist's distributors.
  const ready = pending && !pending.asking && !pending.splitAttempt && !pending.failed ? splitItems(pending.parsed.lines) : [];
  const readyKey = onSendSplit ? splitKey(ready) : "";
  useEffect(() => {
    if (!readyKey || splitRef.current?.key === readyKey) return;
    const ctrl = new AbortController();
    api
      .splitPlan(chemistId, ready, ctrl.signal)
      .then((plan) => {
        splitRef.current = { key: readyKey, plan };
        setSplitState(splitRef.current);
      })
      .catch(() => undefined); // no plan, no offer: sending to the usual distributor still works
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readyKey, chemistId]);
  const offer = split && split.key === readyKey && worthOffering(split.plan) ? split.plan : null;

  // Same salt: lines the usual distributor can't fill that another brand of the same salt can, and the Jan Aushadhi
  // price for each salt. Keyed by each line's place on the slip, since a swap changes that one line.
  const swapReady = pending && !pending.asking && !pending.splitAttempt && !pending.failed ? swapItems(pending.parsed.lines) : [];
  const swapReadyKey = swapKey(swapReady);
  useEffect(() => {
    if (!swapReadyKey || swapRef.current?.key === swapReadyKey) return;
    const ctrl = new AbortController();
    api
      .swapPlan(chemistId, swapReady, ctrl.signal)
      .then((plan) => {
        swapRef.current = { key: swapReadyKey, plan };
        setSwapState(swapRef.current);
      })
      .catch(() => undefined); // no plan, no offer: the order still goes as said
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [swapReadyKey, chemistId]);
  const swapPlan = swap && swap.key === swapReadyKey ? swap.plan : null;

  const [restored, setRestored] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const setPending = useCallback(
    (p: Pending | null) => {
      if (!mounted.current) return;
      splitAskRef.current = null;
      pendingRef.current = p;
      setPendingState(p);
      setRestored(false);
      saveDraft(chemistId, p);
      if (p && !p.asking && !p.splitAttempt) orderAsked(); // the order has just been read back: the next "haan" is for it
    },
    [chemistId],
  );

  // An order spoken before an accidental reload comes back as it was, question and answers included.
  useEffect(() => {
    if (pendingRef.current || !chemistId) return;
    const d = loadDraft<Pending>(chemistId);
    if (!d) return;
    pendingRef.current = d;
    setPendingState(d);
    setRestored(true);
  }, [chemistId]);

  // A tap and a voice confirmation can arrive in the same render. Reserve the order synchronously.
  const sending = useRef(false);
  const send = useCallback(async (): Promise<boolean> => {
    const p = pendingRef.current;
    if (!p || p.asking || p.splitAttempt || sending.current) return false;
    const heard = heardLines(p.parsed.lines);
    const sig = sendSig(p.text, heard, p.clarifications);
    const key = p.failed?.sig === sig ? p.failed.key : globalThis.crypto?.randomUUID?.() ?? `v${Date.now()}${Math.random().toString(36).slice(2)}`;
    // Keep the exact key through an interrupted response or reload. A revision gets a fresh key.
    sending.current = true;
    setPending({ ...p, failed: { key, sig } });
    try {
      const ok = await onSend(p.text, p.clarifications, heard, key);
      if (ok) {
        setPending(null);
        setSent({ lines: p.parsed.lines, at: new Date().toISOString() });
      }
      return ok;
    } finally {
      sending.current = false;
    }
  }, [onSend, setPending]);

  /** Take same-salt swaps on the waiting order. Returns the swaps that applied. */
  const takeSwaps = useCallback(
    (refs: number[]): SwapLine[] => {
      const p = pendingRef.current;
      const s = swapRef.current;
      if (!p || p.asking || !s || s.key !== swapKey(swapItems(p.parsed.lines))) return [];
      let lines = p.parsed.lines;
      let clarifications = p.clarifications;
      const done: SwapLine[] = [];
      for (const sw of s.plan.swaps.filter((x) => refs.includes(x.ref))) {
        const out = applySwap(lines, sw);
        if (!out) continue;
        lines = out.lines;
        clarifications = [...clarifications.filter((c) => c.raw_text !== out.clarification.raw_text), out.clarification];
        done.push(sw);
      }
      if (done.length) setPending({ ...p, parsed: { ...p.parsed, lines }, clarifications });
      return done;
    },
    [setPending],
  );

  /** The distributors' names once it has gone; "refused" when the server turned it down; null when delivery is unknown. */
  const sendSplit = useCallback(async (): Promise<string[] | "refused" | null> => {
    const p = pendingRef.current;
    const s = splitRef.current;
    if (!p || p.asking || p.failed || !onSendSplit || sending.current) return null;
    const items = splitItems(p.parsed.lines);
    let attempt = p.splitAttempt;
    if (!attempt) {
      if (!s || splitKey(items) !== s.key) return null;
      attempt = {
        sendKey: globalThis.crypto?.randomUUID?.() ?? `s${Date.now()}${Math.random().toString(36).slice(2)}`,
        names: s.plan.parts.map((x) => x.short_name),
      };
      setPending({ ...p, splitAttempt: attempt });
    }
    sending.current = true;
    let res: SplitSent | null = null;
    let refused = false;
    try {
      res = await onSendSplit(p.text, items, unmatchedLines(p.parsed.lines), attempt.sendKey);
    } catch (err) {
      refused = splitRefused(err); // any other failure leaves delivery unknown, like a null
    } finally {
      sending.current = false;
    }
    if (refused) {
      // Nothing was sent, so there is nothing to retry: the order is whole again, to send as one or to split afresh.
      const now = pendingRef.current;
      if (now?.splitAttempt?.sendKey === attempt.sendKey) setPending({ ...now, splitAttempt: undefined });
      return "refused";
    }
    if (!res) return null; // delivery unknown: the attempt and its key stay, so a retry can never order twice
    setPending(null);
    const names = attempt.names;
    setSent({
      lines: p.parsed.lines,
      at: new Date().toISOString(),
      note: `Split between ${names.join(" and ")}. Each part is with its distributor.`,
    });
    return names;
  }, [onSendSplit, setPending]);

  /** Ask about the next queued line, or move on to "Bhej doon?". */
  const next = useCallback(
    async (p: Pending, lead: string): Promise<{ p: Pending; reply: string; listenNext: boolean }> => {
      const [index, ...rest] = p.queue;
      if (index === undefined) {
        const lines = p.parsed.lines;
        const known = lines.filter((l) => l.sku_id);
        const unknown = lines.length - known.length;
        const back = known.length ? readBackText(known, lang) : "";
        // A line still held after the questions is said to be held: its count is read, but not as settled.
        const held = known.filter((l) => l.status !== "matched").length;
        const reply = [lead, back, held ? t.heldLines(held) : "", unknown ? t.unclear(unknown) : "", t.ask].filter(Boolean).join(" ");
        return { p: { ...p, queue: [], asking: null }, reply, listenNext: true };
      }
      const q = await api.voiceClarify({ line: p.parsed.lines[index], lang });
      const asking = { index, question: q.question, options: q.options, tries: 0 };
      return { p: { ...p, queue: rest, asking }, reply: [lead, q.question].filter(Boolean).join(" "), listenNext: true };
    },
    [lang, t],
  );

  const answer = useCallback(
    async (p: Pending, said: string): Promise<VoiceTurn> => {
      const a = p.asking!;
      const line = p.parsed.lines[a.index];
      const r = await api.voiceClarify({ line, lang, answer: said, options: a.options });
      if (r.outcome === "resolved" && r.line) {
        const lines = p.parsed.lines.map((l, i) => (i === a.index ? r.line! : l));
        const clarifications = [...p.clarifications, { raw_text: line.raw_text, sku_id: r.line.sku_id, answer: said }];
        const out = await next({ ...p, parsed: { ...p.parsed, lines }, clarifications }, r.reply);
        setPending(out.p);
        return { heard: said, reply: out.reply, replyLang: lang, ok: true, listenNext: out.listenNext };
      }
      if (r.outcome === "removed") {
        // "Dolo mat bhejna" as the answer: the line goes, and the words say so, so the order sent matches.
        const lines = p.parsed.lines.filter((_, i) => i !== a.index);
        const queue = p.queue.map((i) => (i > a.index ? i - 1 : i));
        const text = `${p.text}, ${line.raw_text} hatao`;
        if (!lines.length) {
          setPending(null);
          return { heard: said, reply: t.dropped, replyLang: lang, ok: true };
        }
        const out = await next({ ...p, text, queue, parsed: { ...p.parsed, lines } }, r.reply);
        setPending(out.p);
        return { heard: said, reply: out.reply, replyLang: lang, ok: true, listenNext: out.listenNext };
      }
      if (r.outcome === "skipped" || a.tries + 1 >= MAX_TRIES) {
        const out = await next(p, r.outcome === "skipped" ? r.reply : t.givenUp);
        setPending(out.p);
        return { heard: said, reply: out.reply, replyLang: lang, ok: true, listenNext: out.listenNext };
      }
      setPending({ ...p, asking: { ...a, question: r.question, options: r.options, tries: a.tries + 1 } });
      return { heard: said, reply: r.question, replyLang: lang, ok: false, listenNext: true };
    },
    [lang, next, setPending, t],
  );

  const handle = useCallback(
    async (said: string): Promise<VoiceTurn> => {
      const p = pendingRef.current;
      if (sending.current) return { heard: said, reply: "", replyLang: lang, ok: false };
      const splitTurn = (out: string[] | "refused" | null): VoiceTurn =>
        out === "refused"
          ? { heard: said, reply: `${t.splitRefused} ${t.ask}`, replyLang: lang, ok: false, listenNext: true }
          : out
            ? { heard: said, reply: splitSentReply(lang, out), replyLang: lang, ok: true }
            : pendingRef.current?.splitAttempt
              ? { heard: said, reply: t.splitRetry, replyLang: lang, ok: false, listenNext: true }
              : { heard: said, reply: t.splitFailed, replyLang: lang, ok: false };
      if (p?.splitAttempt) {
        // A split whose delivery is unknown waits for one answer: yes sends the same split again under the same key,
        // no drops it here (as Discard does). Anything else is asked again; a new order must not ride over it.
        const wants = splitRetryAnswer(said);
        if (wants === "retry") return splitTurn(await sendSplit());
        if (wants === "drop") {
          setPending(null);
          return { heard: said, reply: t.splitDropped, replyLang: lang, ok: true };
        }
        return { heard: said, reply: t.splitRetry, replyLang: lang, ok: false, listenNext: true };
      }
      // "pichli baar wala ..." while a question is open is a new order, not an answer: "bas Dolo mat bhejna" in it must
      // never confirm Dolo, and its "mat" must not read as a no that drops everything.
      const repeat = isRepeatOrder(said);
      if (p?.asking && !repeat) return answer(p, said);
      // An udhaar or refill line handed over from here is read back in its own box and saved only on a yes. With no
      // order open, that yes or no said into this mic belongs to that box, which shows and speaks the result itself.
      const sayBox = awaitingSay(!!p);
      if (sayBox && answersSayBox(said, lang)) {
        answerSay(sayBox, said);
        return { heard: said, reply: "", replyLang: lang, ok: true };
      }
      if (p && !p.failed && wantsSwap(said) && swapRef.current?.plan.swaps.length) {
        // "Crocin badal do" takes only Crocin's swap; "badal do" alone takes every swap that was offered.
        const all = swapRef.current.plan.swaps;
        const named = all.filter((s) => namesBrand(said, s.brand));
        const done = takeSwaps((named.length ? named : all).map((s) => s.ref));
        if (done.length) return { heard: said, reply: `${swapReply(lang, done)} ${t.ask}`, replyLang: lang, ok: true, listenNext: true };
      }
      // "Crocin mat bhejo" names an item, so it changes the order; "nahi" or "abhi mat bhejo" alone is a no to sending.
      const editing = !!p && !repeat && !ADDING.test(said.trim()) && wantsEdit(said);
      const yn = p && !editing && !repeat ? yesNo(said) : null;
      const askedSplit = splitAskRef.current;
      splitAskRef.current = null;
      const currentPlan = p && !p.failed && splitRef.current?.key === splitKey(splitItems(p.parsed.lines)) ? splitRef.current : null;
      if (p && askedSplit && yn) {
        // The answer to "send it split?": only a yes about the same plan sends it; a no sends nothing and asks again.
        if (yn === "no") return { heard: said, reply: t.ask, replyLang: lang, ok: true, listenNext: true };
        if (currentPlan?.key !== askedSplit) return { heard: said, reply: t.ask, replyLang: lang, ok: false, listenNext: true };
        return splitTurn(await sendSplit());
      }
      if (currentPlan && worthOffering(currentPlan.plan) && wantsSplit(said)) {
        const over = currentPlan.plan.parts.filter((pt) => pt.over_credit).map((pt) => pt.short_name);
        if (over.length) return { heard: said, reply: `${splitOverCreditReply(lang, over)} ${t.ask}`, replyLang: lang, ok: false, listenNext: true };
        askSplit(splitAskRef, currentPlan.key);
        const parts = currentPlan.plan.parts.map((pt) => ({ short_name: pt.short_name, lines: pt.lines.length }));
        return { heard: said, reply: splitConfirmQuestion(lang, parts), replyLang: lang, ok: true, listenNext: true };
      }
      if (p && yn === "yes") {
        const ok = await send();
        return { heard: said, reply: ok ? t.sent : t.notSent, replyLang: lang, ok };
      }
      if (p && yn === "no" && wantsHold(said)) {
        // "ruko", "baad mein bhejna", "abhi mat bhejo": not now, but the order stays for a later "haan".
        return { heard: said, reply: t.held, replyLang: lang, ok: true };
      }
      if (p && yn === "no") {
        setPending(null);
        return { heard: said, reply: t.dropped, replyLang: lang, ok: true };
      }
      // "hello, sun rahe ho?", "help", "kya kya kar sakte ho": say what to say. A waiting order stays as it is.
      if (isHelp(said)) return { heard: said, reply: p ? `${helpReply(lang)} ${t.ask}` : helpReply(lang), replyLang: lang, ok: true, listenNext: !!p };
      // One microphone for the counter: "udhaar dikhao" opens the udhaar book, a credit entry is written there.
      const route = routeSaid(said);
      if (route) {
        goToTool(route, said);
        return { heard: said, reply: routeReply(lang, route), replyLang: lang, ok: true };
      }
      // "aur Crocin bhi" while an order waits adds to it, "Crocin hatao" or "Dolo bees karo" changes it; anything
      // else is a fresh order. The whole order is read again, so the read-back after a change is fresh.
      const adding = !!p && ADDING.test(said.trim());
      // Anything else said while the order waits ("Pan 40 das", "haan but ORS tees", "Crocin bhi") is more of the same
      // order, never a silent replacement of it; only "pichli baar wala" starts again.
      const following = !!p && !adding && !editing && isFollowUp(said);
      const text = !p ? said : adding ? `${p.text}, ${said}` : editing ? `${p.text}, ${editText(said)}` : following ? `${p.text}, ${followUpText(said)}` : said;
      const parsed = await api.voicePreview({ chemist_id: chemistId, text });
      const sig = (o: ParsedOrder) => o.lines.map((l) => `${l.sku_id ?? l.raw_text}:${l.qty}:${l.unit ?? ""}`).join("|");
      if (following && p && sig(parsed) === sig(p.parsed)) {
        // Nothing in it changed the order ("hmm, kya?"): keep it as it was and ask again.
        return { heard: said, reply: `${t.notUnderstood} ${t.ask}`, replyLang: lang, ok: false, listenNext: true };
      }
      if (parsed.lines.length === 0 && editing) {
        setPending(null);
        return { heard: said, reply: t.dropped, replyLang: lang, ok: true };
      }
      if (parsed.lines.length === 0) {
        if (p) return { heard: said, reply: `${t.notUnderstood} ${t.ask}`, replyLang: lang, ok: false, listenNext: true };
        // Why nothing was read ("a symptom was named, not a medicine") is shown under the reply.
        return { heard: said, reply: t.empty, replyLang: lang, ok: false, detail: guardNote(parsed.notes) };
      }
      setSent(null); // a new order was understood: the last one's "Sent" slip makes way for it
      const queue = linesToAsk(parsed.lines);
      const grew = !!p && parsed.lines.length > p.parsed.lines.length;
      const lead = [adding || (following && grew) ? t.added : editing || following ? t.changed : "", t.questions(queue.length)].filter(Boolean).join(" ");
      const keep = (adding || editing || following) && p ? p.clarifications : [];
      const out = await next({ text, parsed, queue, asking: null, clarifications: keep }, lead);
      setPending(out.p);
      return { heard: said, reply: out.reply, replyLang: lang, ok: true, listenNext: out.listenNext };
    },
    [answer, chemistId, lang, next, send, sendSplit, setPending, t, takeSwaps],
  );

  const asking = pending?.asking ?? null;
  const settled = new Set(pending?.clarifications.map((c) => c.raw_text));
  const examples = lang === "en" ? ["Dolo ten strips, ORS five"] : lang === "mr" ? ["डोलो दहा पट्ट्या, ORS पाच"] : ["Dolo das patta, ORS paanch"];

  return (
    <div className="flex flex-col gap-4">
      <div className="sticky bottom-[calc(var(--bottom-chrome,0px)+0.75rem)] z-20 order-last md:static md:order-first">
        <VoiceBar
          key={session}
          onBusyChange={setReading}
          size="hero"
          title="Speak your order"
          hint="Say it like a voice note. If something is unclear we ask, and you hear it back before anything is sent."
          examples={examples}
          lang={lang}
          onLangChange={setLang}
          onUtterance={handle}
          disabled={disabled || !chemistId}
          submitRef={submitRef}
          waitingFor={asking ? "answer" : pending ? "confirm" : null}
        />
        <div className="mt-3">
          <EngineChip health={health} />
        </div>
      </div>

      {pending && asking && (
        <section className="rounded-lg border-2 border-watch bg-surface p-4" aria-live="polite" aria-label="Question about one line">
          <p className="m-0 flex items-start gap-2 text-lg font-semibold">
            <MessageCircleQuestion size={20} aria-hidden="true" className="mt-1 shrink-0 text-watch" />
            <span lang={lang}>{asking.question}</span>
          </p>
          <p className="m-0 mt-1 text-sm text-muted">Answer out loud, or tap one.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {asking.options.map((o) => (
              <button
                key={o.sku_id}
                type="button"
                disabled={locked}
                onClick={() => submitRef.current?.(o.brand)}
                className="min-h-11 rounded-md border-[1.5px] border-borderStrong bg-surface px-4 font-semibold hover:border-accent hover:text-accentText"
              >
                {o.brand}
              </button>
            ))}
            <button
              type="button"
              disabled={locked}
              onClick={() => submitRef.current?.(t.skip)}
              className="inline-flex min-h-11 items-center gap-1.5 rounded-md px-3 font-semibold text-muted hover:bg-sunken"
            >
              <SkipForward size={16} aria-hidden="true" /> Leave it to the distributor
            </button>
          </div>
        </section>
      )}

      {pending && (
        <OrderSlip
          title={pending.splitAttempt ? "Split delivery unconfirmed" : pending.failed ? "Delivery unconfirmed" : asking ? "Your order so far" : "Ready to send"}
          lines={pending.parsed.lines}
          settled={settled}
          note={pending.splitAttempt
            ? "Say yes or tap Retry to send the same split again; it cannot be ordered twice. Discarding here will not cancel a delivery."
            : pending.failed
            ? "Retry to check delivery. Editing creates a new order. Discarding here will not cancel a delivery."
            : `${restored ? "Kept from before the page reloaded. " : ""}Read by ${readerName(pending.parsed.model)}. Sent as you said it, with your answers, so the distributor sees both.`}
          how={<HowItDecided decided={pending.parsed.decided} lines={pending.parsed.lines} />}
          actions={
            !asking && (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => tap(pending.splitAttempt ? sendSplit : send)} disabled={locked} icon={<Send size={16} aria-hidden="true" />}>
                  {pending.splitAttempt ? "Retry same split" : pending.failed ? "Retry same order" : "Send to distributor"}
                </Button>
                <Button variant="ghost" disabled={locked} onClick={() => tap(() => setPending(null))} icon={<X size={16} aria-hidden="true" />}>
                  Discard
                </Button>
              </div>
            )
          }
        />
      )}

      {pending && !asking && !pending.splitAttempt && swapPlan && <SwapOffer plan={swapPlan} disabled={locked} onSwap={(refs) => tap(() => takeSwaps(refs))} />}

      {pending && !asking && !pending.splitAttempt && offer && <SplitOffer plan={offer} disabled={locked} onSend={() => tap(sendSplit)} />}

      {!pending && !sent && (
        <section className="rounded-lg border border-dashed border-borderStrong bg-surface/60" aria-label="Your order">
          <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
            <h3 className="m-0 text-h3">Your order</h3>
            <span className="label-xs text-muted">0 lines</span>
          </header>
          <ol className="m-0 hidden list-none p-0 sm:block" aria-hidden="true">
            {[1, 2, 3].map((n) => (
              <li key={n} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-3 px-4 py-2.5">
                <span className="mono text-muted/60">{n}</span>
                <span className="h-px border-b border-dashed border-border" />
                <span className="mono text-muted/60">–</span>
              </li>
            ))}
          </ol>
          <p className="m-0 px-4 py-3 text-sm text-muted sm:border-t sm:border-border">
            Lines appear here as you speak, numbered like your bill book. <span lang="hi">बोलते ही यहाँ दिखेगा।</span>
          </p>
        </section>
      )}

      {!pending && sent && (
        <OrderSlip
          title={`Sent at ${fmtTime(sent.at)}`}
          lines={sent.lines}
          settled={new Set()}
          note={sent.note ?? "It's in the distributor's inbox. Speak again for a new order."}
          stamp
        />
      )}
    </div>
  );
}

/** The order as a carbon-copy slip: numbered lines, what was matched, the quantity. Stamped once it has gone. */
function OrderSlip({
  title,
  lines,
  settled,
  note,
  actions,
  how,
  stamp,
}: {
  title: string;
  lines: OrderLine[];
  settled: Set<string>;
  note: string;
  actions?: ReactNode;
  how?: ReactNode;
  stamp?: boolean;
}) {
  return (
    <section className="relative overflow-hidden rounded-lg border border-border bg-surface" aria-live="polite" aria-label={title}>
      <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-dashed border-borderStrong px-4 py-2.5">
        <div className="flex items-baseline gap-3">
          <h3 className="m-0 text-h3">{title}</h3>
          <span className="label-xs text-muted">
            {lines.length} {lines.length === 1 ? "line" : "lines"}
          </span>
        </div>
        {/* Send sits at the top of the slip, so it is on screen without scrolling past the lines. */}
        {actions}
      </header>
      <ol className="m-0 list-none divide-y divide-border p-0">
        {lines.map((l, i) => (
          <li key={`${l.raw_text}-${i}`} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-baseline gap-3 px-4 py-2.5">
            <span className="mono text-muted">{i + 1}</span>
            <span className="min-w-0">
              {l.brand ? (
                <span className="font-semibold">{l.brand}</span>
              ) : (
                <span className="text-watch">
                  “{l.raw_text}” <span className="text-sm">distributor will check</span>
                </span>
              )}
              {settled.has(l.raw_text) && l.chemist_answer && (
                <span className="ml-2 label-xs text-normal">{l.chemist_answer.startsWith("Same salt:") ? "same salt" : "you confirmed"}</span>
              )}
              {/* A held line looks held, and says why: the count is shown, but a person settles it. */}
              {l.brand && l.status !== "matched" && !stamp && (
                <>
                  <span className="ml-2 label-xs text-watch">
                    held for the clerk <span lang="hi">· क्लर्क देखेगा</span>
                  </span>
                  {l.reason && <span className="block text-sm text-watch">{l.reason}</span>}
                </>
              )}
            </span>
            <span className="mono text-lg">
              {l.qty}
              <span className="ml-1 text-sm font-medium text-muted">{l.unit ?? ""}</span>
            </span>
          </li>
        ))}
      </ol>
      <div className={cx("space-y-3 border-t border-border px-4 py-3", stamp && "min-h-[5.5rem] pr-36")}>
        <p className="m-0 text-sm text-muted">{note}</p>
        {how}
      </div>
      {stamp && (
        <span className="stamp stamp-press pointer-events-none absolute bottom-3 right-4 text-normal" aria-hidden="true">
          <span className="text-2xl">Sent</span>
          <span lang="hi" className="text-sm">
            भेज दिया
          </span>
        </span>
      )}
    </section>
  );
}
