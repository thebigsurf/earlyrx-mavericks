import { ArrowRight, ChevronDown, Lightbulb, MessageCircleQuestion, PlayCircle, Send, SkipForward, Undo2, X } from "lucide-react";
import { cx, fmtTime } from "../lib/format";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { readBackText, speak, yesNo } from "../lib/speech";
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
import {
  correctionText,
  findLine,
  isPlainNo,
  isRepeat,
  isReset,
  isSlow,
  isUndo,
  langSwitch,
  linesText,
  mergeLines,
  saysMore,
  optionByNumber,
  removeTarget,
  unitLabel,
} from "../lib/talk";
import type { Alternative, Clarification, Lang, OrderLine, ParsedOrder, SplitItem, SplitPlan, SplitSent } from "../types";
import { SplitOffer } from "./chemist/SplitOffer";
import { Button } from "./ui/Button";
import { VoiceBar, type VoiceTurn } from "./VoiceBar";

interface Props {
  chemistId: string;
  defaultLang: string;
  disabled?: boolean;
  /** Sends the order text with what the chemist settled by voice. Resolves the message id, or null when it failed. */
  onSend: (text: string, clarifications: Clarification[]) => Promise<string | null>;
  /** Sends the order split across the chemist's distributors; resolves null when it couldn't be sent. */
  onSendSplit?: (text: string, items: SplitItem[], unmatched: { raw_text: string; qty: number }[]) => Promise<SplitSent | null>;
  /** Opens the distributor's inbox on the order just sent. */
  onHandoff?: (messageId: string) => void;
  /** Whose list the order is checked against ("Sai Krupa Pharma"). */
  distributorName?: string;
}

interface Sent {
  lines: OrderLine[];
  at: string;
  note?: string;
  messageId?: string | null;
}

/** At most this many questions per order: talk-back should save a phone call, not become one. */
export const MAX_QUESTIONS = 3;
/** Wrong answers allowed per line before it is left for the distributor. */
const MAX_TRIES = 2;
/** Changes that "galat hai" / Undo can take back. */
export const MAX_UNDO = 5;

/** A follow-up that adds to the waiting order rather than replacing it. Kept for the tests: merging now covers it. */
export const ADDING = /^(aur|and|also|plus|bhi|ek aur|और|आणि|अजून|शिवाय)(?=[\s,]|$)/iu;

/** Sample orders a judge without a mic can play. Each runs the same talk-back as a spoken order. */
export const SAMPLES: { id: string; label: string; short: string; lang: Lang; text: string }[] = [
  { id: "hi", label: "Hindi: Dolo, ORS, Crocin", short: "Hindi", lang: "hi", text: "Dolo 650 das patta, ORS paanch, Crocin ek box" },
  { id: "mr", label: "मराठी: डोलो, ORS, क्रोसिन", short: "मराठी", lang: "mr", text: "डोलो 650 दहा पट्ट्या, ओआरएस पाच, क्रोसिन एक डबा" },
  { id: "en", label: "English: Dolo, ORS, Crocin", short: "English", lang: "en", text: "Dolo 650 ten strips, ORS five, Crocin one box" },
];

const HINT_KEY = "earlyrx.hint.seen";

/** Said in the new language after "Marathi mein bolo" and the like. */
const SWITCHED: Record<Lang, string> = {
  hi: "Theek hai, ab Hindi mein baat karenge.",
  mr: "ठीक आहे, आता मराठीत बोलू.",
  en: "OK, English from now on.",
};

const asLang = (x: string): Lang => (x === "mr" || x === "en" ? x : "hi");

const T: Record<
  Lang,
  {
    ask: string;
    unclear: (n: number) => string;
    sent: string;
    whatToChange: string;
    empty: string;
    questions: (n: number) => string;
    givenUp: string;
    skip: string;
    added: string;
    notUnderstood: string;
    changed: (what: string) => string;
    removed: (name: string) => string;
    notFound: string;
    undone: string;
    nothingToUndo: string;
    reset: string;
    sayName: (names: string[]) => string;
  }
> = {
  hi: {
    ask: "Bhej doon? Haan ya nahi boliye.",
    unclear: (n) => `${n} cheez samajh nahi aayi, distributor check karega.`,
    sent: "Bhej diya. Distributor ke inbox mein hai.",
    whatToChange: "Theek hai, nahi bheja. Kya badalna hai? Line boliye, jaise 'ORS das'. Ya 'cancel' boliye.",
    empty: "Koi dawa samajh nahi aayi. Phir se boliye.",
    questions: (n) => (n > 1 ? `${n} cheezein pakki karni hain.` : ""),
    givenUp: "Koi baat nahi, yeh line distributor dekh lega.",
    skip: "chhodo",
    added: "Jod diya.",
    notUnderstood: "Samjha nahi.",
    changed: (w) => `Badal diya: ${w}.`,
    removed: (n) => `${n} hata diya.`,
    notFound: "Yeh dawa order mein nahi hai.",
    undone: "Pichla badlav hata diya.",
    nothingToUndo: "Wapas lene ke liye kuch nahi hai.",
    reset: "Order hata diya. Naya order boliye.",
    sayName: (n) => `Naam boliye: ${n.slice(0, -1).join(", ")}${n.length > 1 ? " ya " : ""}${n[n.length - 1]}.`,
  },
  mr: {
    ask: "पाठवू का? हो किंवा नाही म्हणा.",
    unclear: (n) => `${n} वस्तू समजल्या नाहीत, वितरक तपासेल.`,
    sent: "पाठवले. वितरकाच्या इनबॉक्समध्ये आहे.",
    whatToChange: "ठीक आहे, पाठवले नाही. काय बदलायचे? ओळ सांगा, जसे 'ORS दहा'. किंवा 'cancel' म्हणा.",
    empty: "कोणतेही औषध समजले नाही. पुन्हा बोला.",
    questions: (n) => (n > 1 ? `${n} गोष्टी नक्की करायच्या आहेत.` : ""),
    givenUp: "हरकत नाही, ही ओळ वितरक पाहील.",
    skip: "सोडा",
    added: "जोडले.",
    notUnderstood: "समजले नाही.",
    changed: (w) => `बदलले: ${w}.`,
    removed: (n) => `${n} काढले.`,
    notFound: "हे औषध ऑर्डरमध्ये नाही.",
    undone: "मागचा बदल काढला.",
    nothingToUndo: "परत घेण्यासारखे काही नाही.",
    reset: "ऑर्डर काढली. नवीन ऑर्डर सांगा.",
    sayName: (n) => `नाव सांगा: ${n.join(", ")}.`,
  },
  en: {
    ask: "Shall I send it? Say yes or no.",
    unclear: (n) => `I couldn't make out ${n} item${n === 1 ? "" : "s"}; the distributor will check.`,
    sent: "Sent. It's in the distributor's inbox.",
    whatToChange: "OK, not sent. What should I change? Say a line, like 'ORS ten'. Or say 'cancel'.",
    empty: "I didn't catch any medicines. Please say it again.",
    questions: (n) => (n > 1 ? `${n} things to confirm.` : ""),
    givenUp: "No problem, the distributor will check that line.",
    skip: "skip",
    added: "Added.",
    notUnderstood: "I didn't get that.",
    changed: (w) => `Changed: ${w}.`,
    removed: (n) => `Removed ${n}.`,
    notFound: "That medicine is not on the order.",
    undone: "Took back the last change.",
    nothingToUndo: "Nothing to undo.",
    reset: "Order cleared. Say a new order.",
    sayName: (n) => `Say the name: ${n.slice(0, -1).join(", ")}${n.length > 1 ? " or " : ""}${n[n.length - 1]}.`,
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
  /** Changed by voice after it was first read: send the lines as they now stand, not the first sentence. */
  edited?: boolean;
}

/** Lines worth a question: not matched, and either named something (a pick to confirm) or need a name. */
export function linesToAsk(lines: OrderLine[]): number[] {
  return lines
    .map((l, i) => (l.status === "matched" ? -1 : i))
    .filter((i) => i >= 0)
    .slice(0, MAX_QUESTIONS);
}

/** "ORS Sachet (WHO formula), 10 packet": one line as the read-back says it. */
function spokenLine(l: OrderLine, lang: Lang): string {
  return readBackText([l], lang)
    .replace(/^[^:]*:\s*/, "")
    .replace(/\.\s*[^.]*\.$/, "");
}

function hintSeen(): boolean {
  try {
    return window.localStorage.getItem(HINT_KEY) === "1";
  } catch {
    return false;
  }
}
function markHintSeen(): void {
  try {
    window.localStorage.setItem(HINT_KEY, "1");
  } catch {
    /* storage blocked: the hint just shows again next time */
  }
}

/**
 * Speak an order, hear it read back, say "haan" to send. When a line is unclear ("Crocin": Advance, 650 or DS?),
 * EarlyRx asks a short question by voice and listens for the answer. "Nahi" keeps the order and asks what to change;
 * a line can be corrected, removed or undone by voice. Nothing is sent without a yes.
 */
export function SpeakOrder({ chemistId, defaultLang, disabled, onSend, onSendSplit, onHandoff, distributorName }: Props) {
  const [lang, setLang] = useState<Lang>(asLang(defaultLang));
  const [pending, setPendingState] = useState<Pending | null>(null);
  const [sent, setSent] = useState<Sent | null>(null);
  // On a phone the voice dock sits over the bottom of the page. When the slip's buttons appear (Send, then
  // "See it at the distributor"), bring the slip to the top of the screen so its buttons sit above the dock.
  const slipRef = useRef<HTMLDivElement>(null);
  const slipStage = sent ? `sent-${sent.messageId ?? sent.at}` : pending && !pending.asking ? "ready" : null;
  useEffect(() => {
    if (!slipStage || !slipRef.current) return;
    if (!window.matchMedia?.("(max-width: 767px)").matches) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    slipRef.current.scrollIntoView?.({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [slipStage]);
  const [flash, setFlash] = useState<string | null>(null);
  const [undoCount, setUndoCount] = useState(0);
  const [hint, setHint] = useState(() => !hintSeen());
  const [queued, setQueued] = useState<{ text: string; lang: Lang } | null>(null);
  const pendingRef = useRef(pending);
  const undoRef = useRef<(Pending | null)[]>([]);
  const submitRef = useRef<((text: string, tag?: string) => void) | null>(null);
  const [split, setSplitState] = useState<{ key: string; plan: SplitPlan } | null>(null);
  const splitRef = useRef(split);
  /** The split plan EarlyRx just asked "send it split?" about by voice; the next yes sends that plan, a no keeps one order. */
  const splitAskRef = useRef<string | null>(null);
  const t = T[lang];

  // Once the order is settled (no question open), see how it would split across the chemist's distributors.
  const ready = pending && !pending.asking ? splitItems(pending.parsed.lines) : [];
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

  // A sample order switches the language first, then runs once the handlers speak that language.
  useEffect(() => {
    if (!queued || queued.lang !== lang) return;
    setQueued(null);
    submitRef.current?.(queued.text, "sample");
  }, [queued, lang]);

  // A changed line glows amber for a moment so the eye finds it.
  useEffect(() => {
    if (!flash) return;
    const id = setTimeout(() => setFlash(null), 1200);
    return () => clearTimeout(id);
  }, [flash]);

  const setPending = useCallback((p: Pending | null) => {
    pendingRef.current = p;
    setPendingState(p);
  }, []);

  /** Every voice change goes through here, so "galat hai" can take it back. */
  const change = useCallback(
    (p: Pending | null) => {
      undoRef.current = [...undoRef.current, pendingRef.current].slice(-MAX_UNDO);
      setUndoCount(undoRef.current.length);
      setPending(p);
    },
    [setPending],
  );

  const undo = useCallback((): boolean => {
    if (undoRef.current.length === 0) return false;
    const prev = undoRef.current[undoRef.current.length - 1];
    undoRef.current = undoRef.current.slice(0, -1);
    setUndoCount(undoRef.current.length);
    setPending(prev);
    return true;
  }, [setPending]);

  const clearUndo = useCallback(() => {
    undoRef.current = [];
    setUndoCount(0);
  }, []);

  const send = useCallback(async (): Promise<boolean> => {
    const p = pendingRef.current;
    if (!p || p.asking) return false;
    setPending(null);
    const text = p.edited ? linesText(p.parsed.lines) : p.text;
    const id = await onSend(text, p.clarifications);
    if (!id) {
      setPending(p); // not sent: keep the order on screen so nothing has to be said again
      return false;
    }
    clearUndo();
    setSent({ lines: p.parsed.lines, at: new Date().toISOString(), messageId: id });
    return true;
  }, [clearUndo, onSend, setPending]);

  const sendSplit = useCallback(async (): Promise<string[] | null> => {
    const p = pendingRef.current;
    const s = splitRef.current;
    if (!p || p.asking || !s || !onSendSplit) return null;
    const items = splitItems(p.parsed.lines);
    if (splitKey(items) !== s.key) return null;
    setPending(null);
    const res = await onSendSplit(p.edited ? linesText(p.parsed.lines) : p.text, items, unmatchedLines(p.parsed.lines));
    if (!res) {
      setPending(p); // not sent: keep the order on screen so nothing has to be said again
      return null;
    }
    clearUndo();
    const names = s.plan.parts.map((x) => x.short_name);
    setSent({
      lines: p.parsed.lines,
      at: new Date().toISOString(),
      note: `Split between ${names.join(" and ")}. Each part is with its distributor.`,
      messageId: res.message_id,
    });
    return names;
  }, [clearUndo, onSendSplit, setPending]);

  /** Ask about the next queued line, or move on to "Bhej doon?". */
  const next = useCallback(
    async (p: Pending, lead: string): Promise<{ p: Pending; reply: string; listenNext: boolean }> => {
      const [index, ...rest] = p.queue;
      if (index === undefined) {
        const lines = p.parsed.lines;
        // Only settled lines are read as items. A skipped or unclear line is named as "the distributor will check",
        // never read back as the guessed brand, so "haan" is never a yes to a brand he did not pick.
        const known = lines.filter((l) => l.sku_id && l.status === "matched");
        const unsure = lines.filter((l) => !(l.sku_id && l.status === "matched"));
        const back = known.length ? readBackText(known, lang) : "";
        const names = unsure.map((l) => l.raw_text).filter(Boolean).join(", ");
        const check = unsure.length ? `${names ? `${names}: ` : ""}${t.unclear(unsure.length)}` : "";
        const reply = [lead, back, check, t.ask].filter(Boolean).join(" ");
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
      // "Samajh nahi aaya": say the same question again, slower. Not a wrong try.
      if (isRepeat(said)) return { heard: said, reply: a.question, replyLang: lang, ok: true, listenNext: true, slow: true };
      // "Haan" to a choice question is not an answer: ask for the name, again not a wrong try.
      if (yesNo(said) === "yes" && a.options.length > 1)
        return { heard: said, reply: t.sayName(a.options.map((o) => o.brand)), replyLang: lang, ok: true, listenNext: true };
      // "1", "pehla wala": the numbered button.
      const n = optionByNumber(said, a.options.length);
      const spoken = n >= 0 ? a.options[n].brand : said;
      const line = p.parsed.lines[a.index];
      const r = await api.voiceClarify({ line, lang, answer: spoken, options: a.options });
      if (r.outcome === "resolved" && r.line) {
        const lines = p.parsed.lines.map((l, i) => (i === a.index ? r.line! : l));
        const clarifications = [...p.clarifications, { raw_text: line.raw_text, sku_id: r.line.sku_id, answer: said }];
        const out = await next({ ...p, parsed: { ...p.parsed, lines }, clarifications }, r.reply);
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

  /** A waiting order hears more: same medicine gets the new quantity, a new one is added (and asked about if unclear). */
  const merge = useCallback(
    async (p: Pending, said: string, text: string): Promise<VoiceTurn> => {
      const parsed = await api.voicePreview({ chemist_id: chemistId, text });
      if (parsed.lines.length === 0) return { heard: said, reply: `${t.notUnderstood} ${t.ask}`, replyLang: lang, ok: false, listenNext: true };
      const m = mergeLines(p.parsed.lines, parsed.lines, saysMore(said));
      const queue = m.added.filter((i) => m.lines[i].status !== "matched").slice(0, MAX_QUESTIONS);
      const changedText = m.changed.map((l) => spokenLine(l, lang)).join(", ");
      const addedText = m.added.map((i) => spokenLine(m.lines[i], lang)).join(", ");
      const lead = [m.changed.length ? t.changed(changedText) : "", m.added.length ? `${t.added} ${addedText}.` : ""].filter(Boolean).join(" ");
      const base: Pending = { ...p, parsed: { ...p.parsed, lines: m.lines }, queue, asking: null, edited: true };
      const out = queue.length ? await next(base, lead) : { p: base, reply: `${lead} ${t.ask}`.trim(), listenNext: true };
      change(out.p);
      const first = m.changed[0] ?? m.lines[m.added[0]];
      if (first) setFlash(first.raw_text);
      return { heard: said, reply: out.reply, replyLang: lang, ok: true, listenNext: out.listenNext };
    },
    [change, chemistId, lang, next, t],
  );

  const handle = useCallback(
    async (said: string): Promise<VoiceTurn> => {
      if (hint) {
        setHint(false);
        markHintSeen();
      }
      const p = pendingRef.current;
      // "Marathi mein bolo": switch and carry on in that language.
      const to = langSwitch(said);
      if (to) {
        setLang(to);
        return { heard: said, reply: SWITCHED[to], replyLang: to, ok: true, listenNext: true };
      }
      if (p?.asking) return isSlow(said) ? answer(p, "phir se") : answer(p, said);
      const turn = (reply: string, more: Partial<VoiceTurn> = {}): VoiceTurn => ({ heard: said, reply, replyLang: lang, ok: true, ...more });

      if (p) {
        if (isReset(said)) {
          change(null);
          return turn(t.reset);
        }
        if (isUndo(said)) return undo() ? turn(`${t.undone} ${t.ask}`, { listenNext: true }) : turn(t.nothingToUndo, { listenNext: true });
        if (isRepeat(said) || isSlow(said)) return turn((await next(p, "")).reply, { listenNext: true, slow: true });
        const gone = removeTarget(said);
        if (gone) {
          let i = findLine(p.parsed.lines, gone);
          if (i < 0) {
            const parsed = await api.voicePreview({ chemist_id: chemistId, text: gone }).catch(() => null);
            if (parsed?.lines[0]) i = findLine(p.parsed.lines, parsed.lines[0].raw_text);
          }
          if (i < 0) return turn(`${t.notFound} ${t.ask}`, { ok: false, listenNext: true });
          const removed = p.parsed.lines[i];
          const lines = p.parsed.lines.filter((_, j) => j !== i);
          if (lines.length === 0) {
            change(null);
            return turn(t.reset);
          }
          change({
            ...p,
            parsed: { ...p.parsed, lines },
            clarifications: p.clarifications.filter((c) => c.raw_text !== removed.raw_text),
            edited: true,
          });
          return turn(`${t.removed(removed.brand ?? removed.raw_text)} ${t.ask}`, { listenNext: true });
        }
      }

      const yn = p ? yesNo(said) : null;
      const askedSplit = splitAskRef.current;
      splitAskRef.current = null;
      if (p && askedSplit && yn) {
        // The answer to "send it split?": only a yes about the same plan sends it; a no sends nothing and asks again.
        if (yn === "no") return turn(t.ask, { listenNext: true });
        if (splitRef.current?.key === askedSplit) {
          const names = await sendSplit();
          if (names) return turn(splitSentReply(lang, names));
        }
        // The plan changed under the yes (or the send failed): never fall through to sending it all to one place.
        if (!splitRef.current || !worthOffering(splitRef.current.plan)) return turn(t.ask, { listenNext: true });
      }
      const offerSplit = p && splitRef.current && worthOffering(splitRef.current.plan) && (wantsSplit(said) || (askedSplit && yn === "yes"));
      if (offerSplit && splitRef.current) {
        const over = splitRef.current.plan.parts.filter((pt) => pt.over_credit).map((pt) => pt.short_name);
        if (over.length) return turn(`${splitOverCreditReply(lang, over)} ${t.ask}`, { ok: false, listenNext: true });
        splitAskRef.current = splitRef.current.key;
        const parts = splitRef.current.plan.parts.map((pt) => ({ short_name: pt.short_name, lines: pt.lines.length }));
        return turn(splitConfirmQuestion(lang, parts), { listenNext: true });
      }
      if (p && yn === "yes") {
        const ok = await send();
        return ok ? turn(t.sent) : turn(t.ask, { ok: false });
      }
      // "Nahi" keeps the order and asks what to change. The order stays on screen.
      if (p && isPlainNo(said)) return turn(t.whatToChange, { listenNext: true });

      // "ORS paanch nahi, das", "ORS das" or "aur Crocin ek box": fold it into the waiting order.
      if (p) return merge(p, said, correctionText(said) ?? said);

      // A fresh order.
      setSent(null);
      const parsed = await api.voicePreview({ chemist_id: chemistId, text: said });
      if (parsed.lines.length === 0) return turn(t.empty, { ok: false });
      const queue = linesToAsk(parsed.lines);
      const out = await next({ text: said, parsed, queue, asking: null, clarifications: [] }, t.questions(queue.length));
      clearUndo();
      setPending(out.p);
      return turn(out.reply, { listenNext: out.listenNext });
    },
    [answer, change, chemistId, clearUndo, hint, lang, merge, next, send, sendSplit, setPending, t, undo],
  );

  const asking = pending?.asking ?? null;
  const settled = new Set(pending?.clarifications.map((c) => c.raw_text));
  const examples = lang === "en" ? ["Dolo ten strips, ORS five"] : lang === "mr" ? ["डोलो दहा पट्ट्या, ORS पाच"] : ["Dolo das patta, ORS paanch"];
  const listName = distributorName ? `${distributorName}'s list` : "your distributor's list";

  const samples = !pending && (
    <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1.5 md:flex-col">
      <p className="label-xs m-0 text-muted">No mic? Play a sample order</p>
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0 md:justify-center">
        {SAMPLES.map((s) => (
          <li key={s.id}>
            <button
              type="button"
              disabled={disabled || !chemistId}
              onClick={() => {
                setPending(null);
                clearUndo();
                setSent(null);
                setLang(s.lang);
                setQueued({ text: s.text, lang: s.lang });
              }}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-borderStrong bg-surface px-3 text-sm font-semibold hover:border-accent hover:text-accentText disabled:opacity-60"
            >
              <PlayCircle size={16} aria-hidden="true" className="text-accentText" />
              <span lang={s.lang} className="sm:hidden">
                {s.short}
              </span>
              <span lang={s.lang} className="hidden sm:inline">
                {s.label}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      {hint && (
        <div className="flex items-start gap-3 rounded-lg border border-accent/40 bg-accentSoft px-4 py-3" role="note">
          <Lightbulb size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-accentText" />
          <p className="m-0 flex-1 text-[0.9375rem]">
            Tap once and say your order the way you would on a call. We read it back. Say haan to send.{" "}
            <span lang="hi" className="text-muted">
              एक बार दबाइए, ऑर्डर बोलिए, हम पढ़कर सुनाएंगे, &lsquo;हाँ&rsquo; बोलिए तो भेजेंगे।
            </span>
          </p>
          <button
            type="button"
            aria-label="Hide this tip"
            onClick={() => {
              setHint(false);
              markHintSeen();
            }}
            className="-my-1 -mr-1 flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-md text-muted hover:bg-surface"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Always in the flow, so it never covers the tip, the order or the answer options. On phones it drops below the read-back or question while one is open. */}
      <div className={pending ? "order-last md:order-none" : undefined}>
        <VoiceBar
          size="hero"
          title="Speak your order"
          hint="Say it the way you would on a call. If something is unclear we ask, and you hear it back before anything is sent."
          examples={examples}
          lang={lang}
          onLangChange={setLang}
          onUtterance={handle}
          disabled={disabled || !chemistId}
          submitRef={submitRef}
          waitingFor={asking ? "answer" : pending ? "confirm" : null}
          below={samples}
        />
      </div>

      {pending && asking && (
        <section className="rounded-lg border-2 border-watch bg-surface p-4" aria-live="polite" aria-label="Question about one line">
          <p className="m-0 flex items-start gap-2 text-lg font-semibold">
            <MessageCircleQuestion size={20} aria-hidden="true" className="mt-1 shrink-0 text-watch" />
            <span lang={lang}>{asking.question}</span>
          </p>
          <p className="m-0 mt-1 text-sm text-muted">Answer out loud, say the number, or tap one. Say &ldquo;samajh nahi aaya&rdquo; to hear it again.</p>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            {asking.options.map((o, i) => (
              <button
                key={o.sku_id}
                type="button"
                onClick={() => submitRef.current?.(o.brand)}
                className="inline-flex min-h-11 w-full items-center gap-2 rounded-md border-[1.5px] border-borderStrong bg-surface px-4 text-left font-semibold hover:border-accent hover:text-accentText sm:w-auto"
              >
                <span className="mono flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sunken text-sm" aria-hidden="true">
                  {i + 1}
                </span>
                {o.brand}
              </button>
            ))}
            <button
              type="button"
              onClick={() => submitRef.current?.(t.skip)}
              className="inline-flex min-h-11 items-center gap-1.5 rounded-md px-3 font-semibold text-muted hover:bg-sunken"
            >
              <SkipForward size={16} aria-hidden="true" /> Leave it to the distributor
            </button>
          </div>
        </section>
      )}

      {pending && (
        <div ref={slipRef} className="scroll-mt-20">
        <OrderSlip
          title={asking ? "Your order so far" : "Ready to send"}
          lines={pending.parsed.lines}
          settled={settled}
          flash={flash}
          note={`Checked against ${listName}. It goes as you said it, with your answers, so the distributor sees both.`}
          actions={
            <div className="flex flex-wrap gap-2">
              {!asking && (
                <Button onClick={() => void send().then((ok) => { if (ok) void speak(t.sent, lang).catch(() => undefined); })} disabled={disabled} icon={<Send size={16} aria-hidden="true" />} className="w-full sm:w-auto">
                  Send to distributor
                </Button>
              )}
              {undoCount > 0 && (
                <Button variant="ghost" onClick={() => void undo()} icon={<Undo2 size={16} aria-hidden="true" />}>
                  Undo last change
                </Button>
              )}
              <Button
                variant="ghost"
                onClick={() => {
                  setPending(null);
                  clearUndo();
                }}
                icon={<X size={16} aria-hidden="true" />}
              >
                Discard
              </Button>
            </div>
          }
        />
        </div>
      )}

      {pending && !asking && offer && (
        <details className="group rounded-lg border border-border bg-surface">
          <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-4 text-sm font-semibold text-muted [&::-webkit-details-marker]:hidden">
            <span className="flex-1">Other ways to send this order</span>
            <ChevronDown size={16} aria-hidden="true" className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
          </summary>
          <div className="p-2">
            <SplitOffer plan={offer} disabled={disabled} onSend={() => void sendSplit()} />
          </div>
        </details>
      )}

      {!pending && !sent && (
        <section className="rounded-lg border border-dashed border-borderStrong bg-surface/60" aria-label="Your order">
          <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
            <h3 className="m-0 text-h3">Your order</h3>
            <span className="label-xs text-muted">0 lines</span>
          </header>
          <ol className="m-0 list-none p-0" aria-hidden="true">
            {[1, 2, 3].map((n) => (
              <li key={n} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-3 px-4 py-2.5">
                <span className="mono text-muted/60">{n}</span>
                <span className="h-px border-b border-dashed border-border" />
                <span className="mono text-muted/60">–</span>
              </li>
            ))}
          </ol>
          <p className="m-0 border-t border-border px-4 py-3 text-sm text-muted">
            Lines appear here as you speak, numbered like your bill book. <span lang="hi">बोलते ही यहाँ दिखेगा।</span>
          </p>
        </section>
      )}

      {!pending && sent && (
        <div ref={slipRef} className="scroll-mt-20">
        <OrderSlip
          title={`Sent at ${fmtTime(sent.at)}`}
          lines={sent.lines}
          settled={new Set()}
          note={sent.note ?? `Sent to ${distributorName ?? "your distributor"}. Speak again for a new order.`}
          stamp
          actions={
            sent.messageId && onHandoff ? (
              <Button onClick={() => onHandoff(sent.messageId as string)} icon={<ArrowRight size={16} aria-hidden="true" />}>
                See it at the distributor
              </Button>
            ) : undefined
          }
        />
        </div>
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
  stamp,
  flash,
}: {
  title: string;
  lines: OrderLine[];
  settled: Set<string>;
  note: string;
  actions?: ReactNode;
  stamp?: boolean;
  flash?: string | null;
}) {
  return (
    <section className="relative overflow-hidden rounded-lg border border-border bg-surface" aria-live="polite" aria-label={title}>
      <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
        <h3 className="m-0 text-h3">{title}</h3>
        <span className="label-xs text-muted">
          {lines.length} {lines.length === 1 ? "line" : "lines"}
        </span>
      </header>
      <ol className="m-0 list-none divide-y divide-border p-0">
        {lines.map((l, i) => (
          <li
            key={`${l.raw_text}-${i}`}
            className={cx(
              "grid grid-cols-[2rem_minmax(0,1fr)_auto] items-baseline gap-3 px-4 py-2.5 transition-colors duration-500 motion-reduce:transition-none",
              flash === l.raw_text && "bg-watchBg",
            )}
          >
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
            </span>
            <span className="mono whitespace-nowrap text-lg">
              {l.qty}
              <span className="ml-1 text-sm font-medium text-muted">{unitLabel(l.qty, l.unit)}</span>
            </span>
          </li>
        ))}
      </ol>
      <div className={cx("space-y-3 border-t border-border px-4 py-3", stamp && "min-h-[5.5rem] pr-36")}>
        <p className="m-0 text-sm text-muted">{note}</p>
        {actions}
      </div>
      {stamp && (
        <span className="stamp stamp-press pointer-events-none absolute bottom-3 right-4 text-stamp" aria-hidden="true">
          <span className="text-2xl">Sent</span>
          <span lang="hi" className="text-sm">
            भेजा
          </span>
        </span>
      )}
    </section>
  );
}
