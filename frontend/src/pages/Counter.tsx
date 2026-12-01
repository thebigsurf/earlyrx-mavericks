/**
 * Dawa Samjho: the chemist reads a prescription to the patient, in the patient's language, and checks it was
 * understood. Entry (speak or tap the Rx lines, unclear ones are asked back) -> chemist says "haan" -> one card at
 * a time, read from fixed templates -> the patient says it back -> printable slip + a short record for the chemist.
 * Works with no key: browser speech recognition and the browser's own voice, typing and sample prescriptions.
 */
import {
  BedDouble,
  Check,
  ChevronLeft,
  ChevronRight,
  Mic,
  Moon,
  Phone,
  Printer,
  RotateCcw,
  Square,
  Sun,
  Sunrise,
  Sunset,
  Trash2,
  TriangleAlert,
  Utensils,
  Volume2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Button } from "../components/ui/Button";
import {
  answerRx,
  cardsFor,
  hear,
  parseRx,
  RX_SAMPLES,
  type CardsResponse,
  type Food,
  type RxCard,
  type RxLine,
  type Slot,
  type Tapped,
} from "../lib/counterApi";
import {
  chemistRecord,
  freshProgress,
  onHeard,
  partLabel,
  phraseFor,
  replays,
  type CardProgress,
  type HearResult,
  type PatientLang,
} from "../lib/counterFlow";
import { cx } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { canSpeak, speak, stopSpeaking, useListen, yesNo } from "../lib/speech";

const LANGS: { id: PatientLang; label: string; tag: string }[] = [
  { id: "hi", label: "हिंदी", tag: "hi-IN" },
  { id: "mr", label: "मराठी", tag: "mr-IN" },
  { id: "en", label: "English", tag: "en-IN" },
];

const SLOT_ORDER: Slot[] = ["morning", "afternoon", "evening", "night", "bedtime"];
const SLOT_LABEL: Record<PatientLang, Record<Slot, string>> = {
  hi: { morning: "सुबह", afternoon: "दोपहर", evening: "शाम", night: "रात", bedtime: "सोने से पहले" },
  mr: { morning: "सकाळी", afternoon: "दुपारी", evening: "संध्याकाळी", night: "रात्री", bedtime: "झोपण्यापूर्वी" },
  en: { morning: "Morning", afternoon: "Afternoon", evening: "Evening", night: "Night", bedtime: "Bedtime" },
};
const FOOD_LABEL: Record<PatientLang, Record<Food, string>> = {
  hi: { after: "खाने के बाद", before: "खाने से पहले", empty: "खाली पेट" },
  mr: { after: "जेवणानंतर", before: "जेवणापूर्वी", empty: "उपाशीपोटी" },
  en: { after: "After food", before: "Before food", empty: "Empty stomach" },
};
const EN_SLOT: Record<Slot, string> = { morning: "Morning", afternoon: "Afternoon", evening: "Evening", night: "Night", bedtime: "Bedtime" };
const EN_FOOD: Record<Food, string> = { after: "After food", before: "Before food", empty: "Empty stomach" };
const SLOT_ICON: Record<Slot, typeof Sun> = { morning: Sunrise, afternoon: Sun, evening: Sunset, night: Moon, bedtime: BedDouble };

type Phase = "entry" | "confirm" | "explain" | "slip";

/** Speak, but never wait forever: some browsers never fire "end" when no voice is installed. */
function say(text: string, lang: string, rate: number): Promise<void> {
  const cap = 2500 + (text.length * 140) / Math.max(rate, 0.5);
  return Promise.race([speak(text, lang, rate), new Promise<void>((r) => setTimeout(r, cap))]);
}

function useIndianVoice(tag: string): boolean | null {
  const [has, setHas] = useState<boolean | null>(null);
  useEffect(() => {
    if (!canSpeak()) {
      setHas(false);
      return;
    }
    const check = () => {
      const voices = window.speechSynthesis.getVoices();
      if (voices.length) setHas(voices.some((v) => v.lang.replace("_", "-") === tag));
    };
    check();
    window.speechSynthesis.addEventListener("voiceschanged", check);
    return () => window.speechSynthesis.removeEventListener("voiceschanged", check);
  }, [tag]);
  return has;
}

function Pictos({ slots, lang, asNeeded, highlight }: { slots: Slot[]; lang: PatientLang; asNeeded?: boolean; highlight?: Record<string, "ok" | "wrong" | "missing"> }) {
  if (asNeeded) {
    return <p className="m-0 rounded-md border border-dashed border-borderStrong px-3 py-2 font-semibold">{lang === "en" ? "Only when needed" : lang === "mr" ? "फक्त गरज असेल तेव्हा" : "सिर्फ़ ज़रूरत पर"}</p>;
  }
  return (
    <ul className="m-0 grid list-none grid-cols-5 gap-1 p-0" aria-label="When to take it">
      {SLOT_ORDER.map((s) => {
        const on = slots.includes(s);
        const Icon = SLOT_ICON[s];
        const mark = highlight?.[s];
        return (
          <li
            key={s}
            className={cx(
              "relative flex flex-col items-center gap-0.5 rounded-md border px-1 py-2 text-center text-[0.75rem] leading-tight",
              on ? "border-accent bg-accentSoft text-text" : "border-border text-muted opacity-50",
            )}
          >
            <Icon size={22} aria-hidden="true" />
            <span lang={lang}>{SLOT_LABEL[lang][s]}</span>
            <span className="sr-only">{on ? "take" : "no dose"}</span>
            {mark && (
              <span className={cx("absolute -right-1 -top-1 grid h-5 w-5 place-items-center rounded-full text-white", mark === "ok" ? "bg-normal" : "bg-watch")} aria-label={mark === "ok" ? "said right" : "missed"}>
                {mark === "ok" ? <Check size={13} aria-hidden="true" /> : <X size={13} aria-hidden="true" />}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function LineView({ line, onAnswer, onRemove, busy }: { line: RxLine; onAnswer: (field: string, value: string) => void; onRemove: () => void; busy: boolean }) {
  const amber = line.match !== "sure" || line.lasa.length > 0 || line.amount_assumed;
  const when = line.as_needed
    ? `Only when needed${line.condition === "fever" ? " (fever)" : line.condition === "pain" ? " (pain)" : ""}${line.max_per_day ? `, up to ${line.max_per_day} a day` : ""}`
    : line.slots.map((s) => EN_SLOT[s]).join(", ") || "Time not said";
  const q = line.questions[0];
  return (
    <li className={cx("rounded-lg border bg-surface p-3", amber ? "border-watch" : "border-border")}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="m-0 font-display text-h3 font-semibold">{line.name}</p>
          <p className="m-0 text-sm text-muted">Heard: “{line.said}”</p>
        </div>
        <button type="button" onClick={onRemove} className="grid min-h-11 min-w-11 place-items-center rounded-md text-muted hover:text-alert" aria-label={`Remove ${line.name}`}>
          <Trash2 size={18} aria-hidden="true" />
        </button>
      </div>
      <dl className="m-0 mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[0.9375rem] sm:grid-cols-4">
        <div><dt className="label-xs">When</dt><dd className="m-0">{when}</dd></div>
        <div><dt className="label-xs">Each time</dt><dd className="m-0">{line.amount != null ? `${line.amount} ${line.amount_unit ?? ""}` : "Not said"}{line.amount_assumed && <span className="text-watch"> (not said, check)</span>}</dd></div>
        <div><dt className="label-xs">Food</dt><dd className="m-0">{line.food ? EN_FOOD[line.food] : "Not said"}</dd></div>
        <div><dt className="label-xs">Days</dt><dd className="m-0">{line.as_needed ? "As needed" : line.ongoing ? "Ongoing" : line.days ? `${line.days} days` : line.days_unknown ? "Not written" : "Not said"}</dd></div>
      </dl>
      {line.lasa.length > 0 && (
        <p className="m-0 mt-2 flex items-center gap-1.5 rounded-md bg-watchBg px-2 py-1.5 text-sm text-watch">
          <TriangleAlert size={16} aria-hidden="true" /> Look-alike name: {line.name} and {line.lasa.join(", ")}. Check the strip.
        </p>
      )}
      {q && (
        <div className="mt-3 rounded-md border border-watch bg-watchBg p-2">
          <p className="m-0 text-sm font-semibold text-watch">{q.ask_en}</p>
          <p className="m-0 text-sm text-muted">Say it, or tap: <span lang="hi">{q.ask}</span></p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {q.options.map((o) => (
              <button key={o.value} type="button" disabled={busy} onClick={() => onAnswer(q.field, o.value)} className="min-h-11 rounded-md border border-borderStrong bg-surface px-3 text-sm font-semibold hover:border-accent">
                {o.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </li>
  );
}

function TapAnswer({ card, lang, onSubmit, busy }: { card: RxCard; lang: PatientLang; onSubmit: (t: Tapped) => void; busy: boolean }) {
  const [slots, setSlots] = useState<Slot[]>([]);
  const [food, setFood] = useState<Food | null>(null);
  const [days, setDays] = useState<number | null>(null);
  const [asNeeded, setAsNeeded] = useState(false);
  const dayChoices = Array.from(new Set([3, 5, 7, 10, 14, 30, ...(card.days ? [card.days] : [])])).sort((a, b) => a - b);
  const toggle = (s: Slot) => setSlots((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]));
  return (
    <div className="mt-3 rounded-lg border border-border bg-sunken p-3">
      <p className="label-xs m-0">Tap instead</p>
      <div className="mt-2 grid grid-cols-5 gap-1">
        {SLOT_ORDER.map((s) => {
          const Icon = SLOT_ICON[s];
          return (
            <button key={s} type="button" aria-pressed={slots.includes(s)} onClick={() => toggle(s)} className={cx("flex min-h-14 flex-col items-center justify-center rounded-md border text-[0.75rem]", slots.includes(s) ? "border-accent bg-accentSoft" : "border-border bg-surface")}>
              <Icon size={20} aria-hidden="true" />
              <span lang={lang}>{SLOT_LABEL[lang][s]}</span>
            </button>
          );
        })}
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <button type="button" aria-pressed={asNeeded} onClick={() => setAsNeeded((v) => !v)} className={cx("min-h-11 rounded-md border px-3 text-sm", asNeeded ? "border-accent bg-accentSoft" : "border-border bg-surface")}>
          {lang === "en" ? "Only when needed" : lang === "mr" ? "गरज असेल तेव्हा" : "ज़रूरत पर"}
        </button>
        {(["after", "before", "empty"] as Food[]).map((f) => (
          <button key={f} type="button" aria-pressed={food === f} onClick={() => setFood(food === f ? null : f)} className={cx("inline-flex min-h-11 items-center gap-1 rounded-md border px-3 text-sm", food === f ? "border-accent bg-accentSoft" : "border-border bg-surface")}>
            <Utensils size={14} aria-hidden="true" /> <span lang={lang}>{FOOD_LABEL[lang][f]}</span>
          </button>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span className="text-sm text-muted">{lang === "en" ? "Days" : lang === "mr" ? "दिवस" : "दिन"}:</span>
        {dayChoices.map((d) => (
          <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(days === d ? null : d)} className={cx("min-h-11 min-w-11 rounded-md border px-2 font-display text-base", days === d ? "border-accent bg-accentSoft" : "border-border bg-surface")}>
            {d}
          </button>
        ))}
      </div>
      <Button className="mt-3 w-full" disabled={busy} onClick={() => onSubmit({ slots, food, days, as_needed: asNeeded, ongoing: false })}>
        Check my answer
      </Button>
    </div>
  );
}

function Slip({ cards, lang, intro }: { cards: RxCard[]; lang: PatientLang; intro: string }) {
  return (
    <article className="rx-slip rounded-lg bg-surface p-4 text-text shadow-2" lang={lang}>
      <header className="flex items-baseline justify-between border-b border-dashed border-borderStrong pb-2">
        <h2 className="m-0 font-display text-h2">{lang === "en" ? "Your medicines" : lang === "mr" ? "तुमची औषधे" : "आपकी दवाइयाँ"}</h2>
        <span className="text-sm text-muted">{new Date().toLocaleDateString("en-IN")}</span>
      </header>
      <p className="m-0 mt-2 text-sm text-muted">{intro}</p>
      <ol className="m-0 mt-3 list-none space-y-4 p-0">
        {cards.map((c) => (
          <li key={c.number} className="break-inside-avoid border-b border-border pb-3">
            <p className="m-0 font-display text-h3 font-semibold">
              <span className="mr-2 font-display text-muted">{c.number}.</span>
              <span lang="en">{c.name}</span>
            </p>
            <div className="mt-2">
              <Pictos slots={c.slots} lang={lang} asNeeded={c.as_needed} />
            </div>
            <ul className="m-0 mt-2 list-none space-y-0.5 p-0 text-[0.9375rem]">
              {c.rows.map((r, i) => (
                <li key={i} className={cx(r.key === "lasa" || r.key === "missing" ? "text-watch" : undefined)}>
                  {r.key === "food" && <Utensils size={14} className="mr-1 inline" aria-hidden="true" />}
                  {r.text}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      <p className="m-0 mt-3 text-sm">108 · {lang === "en" ? "In an emergency call 108." : lang === "mr" ? "आणीबाणीत 108 वर फोन करा." : "इमरजेंसी में 108 पर कॉल करें।"}</p>
    </article>
  );
}

const PRINT_CSS = `@media print { body * { visibility: hidden !important; } .rx-slip, .rx-slip * { visibility: visible !important; } .rx-slip { position: absolute; inset: 0 auto auto 0; width: 100%; box-shadow: none; } }`;

export function Counter() {
  useDocumentTitle("Dawa Samjho");
  const [lang, setLang] = useState<PatientLang>("hi");
  const [phase, setPhase] = useState<Phase>("entry");
  const [lines, setLines] = useState<RxLine[]>([]);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deck, setDeck] = useState<CardsResponse | null>(null);
  const [idx, setIdx] = useState(0);
  const [progress, setProgress] = useState<CardProgress[]>([]);
  const [slow, setSlow] = useState(false);
  const [reply, setReply] = useState<{ text: string; tone: "info" | "ok" | "watch" | "alert" } | null>(null);
  const [emergency, setEmergency] = useState(false);
  const [patientTyped, setPatientTyped] = useState("");
  const [numberCheck, setNumberCheck] = useState<{ days: number; said: string } | null>(null);
  const [tapMode, setTapMode] = useState(false);
  const lastSaid = useRef("");
  /** Bumped whenever a read-aloud chain must stop: a new chain, the mic opening, reset, unmount. */
  const runRef = useRef(0);
  const tag = LANGS.find((l) => l.id === lang)!.tag;
  const hasVoice = useIndianVoice(tag);
  const rate = slow ? 0.7 : 0.9;

  // ------------------------------------------------------------ chemist side
  const addLines = useCallback(async (text: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await parseRx(text);
      setLines((cur) => [...cur, ...res.lines]);
      const q = res.lines.find((l) => l.questions.length)?.questions[0];
      if (q) void say(q.ask, "hi", 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, []);

  const answer = useCallback(async (i: number, field: string, value: string) => {
    setBusy(true);
    try {
      const fixed = await answerRx(lines[i], field, value);
      setLines((cur) => cur.map((l, j) => (j === i ? fixed : l)));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [lines]);

  const pendingIdx = lines.findIndex((l) => l.questions.length > 0);

  const toConfirm = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const d = await cardsFor(lines, lang);
      setDeck(d);
      setProgress(d.cards.map(() => freshProgress()));
      setIdx(0);
      setPhase("confirm");
      void say(d.chemist_readback, "hi", 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [lines, lang]);

  const playCard = useCallback(async (d: CardsResponse, i: number, simple = false, withIntro = false) => {
    const c = d.cards[i];
    if (!c) return;
    const run = ++runRef.current;
    if (withIntro) {
      await say(d.intro, lang, rate);
      if (runRef.current !== run) return;
    }
    await say(simple ? c.simple : c.speech, lang, simple ? 0.7 : rate);
    if (runRef.current !== run) return;
    await say(c.ask, lang, rate);
  }, [lang, rate]);

  const startExplain = useCallback(() => {
    if (!deck) return;
    setPhase("explain");
    setReply(null);
    void playCard(deck, 0, false, true);
  }, [deck, playCard]);

  const onChemist = useCallback((text: string) => {
    if (phase === "confirm") {
      const yn = yesNo(text);
      if (yn === "yes") startExplain();
      else if (yn === "no") setPhase("entry");
      return;
    }
    if (phase !== "entry") return;
    if (pendingIdx >= 0) {
      const q = lines[pendingIdx].questions[0];
      void answer(pendingIdx, q.field, q.field === "name" ? text : text);
      return;
    }
    void addLines(text);
  }, [phase, pendingIdx, lines, answer, addLines, startExplain]);

  const chemistMic = useListen("hi", onChemist);

  // ------------------------------------------------------------ patient side
  const handle = useCallback(async (res: HearResult) => {
    if (!deck) return;
    const { progress: p, step } = onHeard(progress[idx] ?? freshProgress(), res);
    setProgress((cur) => cur.map((x, j) => (j === idx ? p : x)));
    if (step.type === "refuse") {
      if (step.kind === "emergency") setEmergency(true);
      setReply({ text: res.reply ?? "", tone: step.kind === "emergency" ? "alert" : "watch" });
      await say(res.reply ?? "", lang, rate);
      return;
    }
    if (step.type === "confirm_number") {
      setNumberCheck({ days: step.days, said: lastSaid.current });
      setReply({ text: res.reply ?? "", tone: "info" });
      await say(res.reply ?? "", lang, rate);
      return;
    }
    const key = phraseFor(step);
    const text = key ? deck.phrases[key] : "";
    setReply({ text, tone: step.type === "praise" ? "ok" : "watch" });
    if (step.type === "show_missed" || step.type === "calm_replay") setTapMode(false);
    const run = runRef.current;
    await say(text, lang, rate);
    if (replays(step)) {
      if (runRef.current === run) void playCard(deck, idx, step.type !== "show_missed");
      return;
    }
    if (step.type === "praise" || step.type === "move_on") {
      const nxt = idx + 1;
      if (nxt < deck.cards.length) {
        setIdx(nxt);
        setReply(null);
        setTapMode(false);
        void say(deck.phrases.next, lang, rate).then(() => {
          if (runRef.current === run) void playCard(deck, nxt);
        });
      } else {
        setPhase("slip");
        void say(deck.phrases.done, lang, rate);
      }
    }
  }, [deck, idx, progress, lang, rate, playCard]);

  const sendPatient = useCallback(async (said: string, extra: { confirmed_days?: number; tapped?: Tapped } = {}) => {
    if (!deck) return;
    setBusy(true);
    setError(null);
    try {
      lastSaid.current = said;
      const res = await hear(lines, idx, lang, said, extra);
      await handle(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [deck, lines, idx, lang, handle]);

  const onPatient = useCallback((text: string) => {
    if (numberCheck) {
      const yn = yesNo(text);
      const nc = numberCheck;
      setNumberCheck(null);
      if (yn === "yes") void sendPatient(nc.said, { confirmed_days: nc.days });
      else void sendPatient(yn === "no" ? "" : text);
      return;
    }
    void sendPatient(text);
  }, [numberCheck, sendPatient]);

  const patientMic = useListen(lang, onPatient);

  // Silence is never a wrong answer: one calm nudge, then the tap pictures.
  useEffect(() => {
    if (phase === "explain" && patientMic.error === "no-speech" && !busy) void sendPatient("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patientMic.error]);

  useEffect(() => () => {
    runRef.current += 1;
    stopSpeaking();
  }, []);

  const reset = () => {
    runRef.current += 1;
    stopSpeaking();
    setPhase("entry");
    setLines([]);
    setDeck(null);
    setProgress([]);
    setReply(null);
    setEmergency(false);
    setIdx(0);
  };

  const card = deck?.cards[idx];
  const prog = progress[idx];
  const marks = Object.fromEntries((prog?.parts ?? []).map((p) => [p.key, p.state])) as Record<string, "ok" | "wrong" | "missing">;
  const record = deck ? chemistRecord(deck.cards.map((c) => c.name), progress) : null;

  const micButton = (mic: ReturnType<typeof useListen>, label: string): ReactNode => (
    <button
      type="button"
      onClick={() => {
        if (mic.listening) {
          mic.stop();
          return;
        }
        runRef.current += 1; // the mic cuts the read-aloud; the rest of the card must not play into it
        mic.start();
      }}
      disabled={!mic.supported}
      className={cx(
        "inline-flex min-h-14 flex-1 items-center justify-center gap-2 rounded-lg px-4 text-base font-semibold text-accentFg shadow-1 disabled:opacity-50",
        mic.listening ? "bg-alert" : "bg-accent",
      )}
      aria-pressed={mic.listening}
    >
      {mic.listening ? <Square size={18} aria-hidden="true" /> : <Mic size={20} aria-hidden="true" />}
      {mic.listening ? "Listening… tap to stop" : label}
    </button>
  );

  return (
    <div className="mx-auto max-w-[880px] px-4 pb-32 pt-5 md:px-6 md:py-8">
      <style>{PRINT_CSS}</style>
      <header className="mb-4">
        <p className="label-xs m-0">At the counter</p>
        <h1 className="m-0 text-h1">
          Dawa Samjho <span lang="hi" className="whitespace-nowrap text-muted">· दवा समझो</span>
        </h1>
        <p className="m-0 mt-1 max-w-[60ch] text-muted">
          Read the prescription to the patient in their language, then let them say it back. Only what is on the prescription is said. Nothing here is medical advice.
        </p>
      </header>

      <section aria-labelledby="lang-h" className="mb-4 rounded-lg border border-border bg-surface p-3">
        <h2 id="lang-h" className="label-xs m-0">Patient's language</h2>
        <div className="mt-2 grid grid-cols-3 gap-1.5" role="radiogroup" aria-label="Patient's language">
          {LANGS.map((l) => (
            <button
              key={l.id}
              type="button"
              role="radio"
              aria-checked={lang === l.id}
              disabled={phase !== "entry"}
              onClick={() => setLang(l.id)}
              className={cx("min-h-12 rounded-md border text-base font-semibold disabled:opacity-60", lang === l.id ? "border-accent bg-accent text-accentFg" : "border-borderStrong bg-surface")}
              lang={l.id}
            >
              {l.label}
            </button>
          ))}
        </div>
        {hasVoice === false && (
          <p className="m-0 mt-2 text-sm text-watch">
            This browser has no {tag} voice installed, so a nearby voice reads aloud. The text on screen is exact.
          </p>
        )}
      </section>

      {error && (
        <p role="alert" className="mb-3 rounded-md border border-alert bg-alertBg px-3 py-2 text-alert">
          {error}
        </p>
      )}

      {phase === "entry" && (
        <section aria-labelledby="rx-h">
          <h2 id="rx-h" className="m-0 text-h2">1. The prescription</h2>
          <p className="m-0 mt-1 text-muted">
            Speak one medicine at a time, the way you would say it: <span lang="hi">“Augmentin 625 subah shaam khane ke baad paanch din”</span>.
          </p>
          <div className="mt-3 flex gap-2">{micButton(chemistMic, pendingIdx >= 0 ? "Answer the question" : "Speak a line")}</div>
          {chemistMic.interim && <p className="m-0 mt-2 text-muted">“{chemistMic.interim}”</p>}
          {!chemistMic.supported && <p className="m-0 mt-2 text-sm text-muted">This browser cannot hear speech. Type a line or use a sample below.</p>}
          <form
            className="mt-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!typed.trim()) return;
              const t = typed;
              setTyped("");
              if (pendingIdx >= 0) onChemist(t);
              else void addLines(t);
            }}
          >
            <label className="sr-only" htmlFor="rx-typed">Type a prescription line</label>
            <input id="rx-typed" className="input min-h-12 flex-1" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Dolo 650 bukhar ho to, din mein teen baar tak" />
            <Button type="submit" size="lg" disabled={busy}>Add</Button>
          </form>
          <div className="mt-3">
            <p className="label-xs m-0">Sample prescriptions</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {RX_SAMPLES.map((s) => (
                <button key={s.label} type="button" disabled={busy} onClick={() => void addLines(s.lines.join("\n"))} className="min-h-11 rounded-md border border-borderStrong bg-surface px-3 text-sm hover:border-accent">
                  <span className="mr-1 rounded bg-sunken px-1 text-[0.6875rem] uppercase text-muted">sample</span>
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          {lines.length > 0 && (
            <ol className="m-0 mt-4 list-none space-y-2 p-0">
              {lines.map((l, i) => (
                <LineView key={`${i}-${l.said}`} line={l} busy={busy} onAnswer={(f, v) => void answer(i, f, v)} onRemove={() => setLines((cur) => cur.filter((_, j) => j !== i))} />
              ))}
            </ol>
          )}
          {lines.length > 0 && (
            <Button className="mt-4 w-full" size="lg" disabled={busy || pendingIdx >= 0} onClick={() => void toConfirm()}>
              {pendingIdx >= 0 ? "Answer the questions above first" : "Read it back to me"}
            </Button>
          )}
        </section>
      )}

      {phase === "confirm" && deck && (
        <section aria-labelledby="confirm-h">
          <h2 id="confirm-h" className="m-0 text-h2">2. Is this right?</h2>
          <p className="m-0 mt-2 rounded-lg border border-border bg-surface p-3" lang="hi">{deck.chemist_readback}</p>
          <p className="m-0 mt-2 text-muted">Say “haan” to start explaining to the patient, or “nahi” to fix a line.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {micButton(chemistMic, "Say haan or nahi")}
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <Button size="lg" onClick={startExplain}>Haan, sahi hai</Button>
            <Button size="lg" variant="secondary" onClick={() => setPhase("entry")}>Nahi, fix a line</Button>
          </div>
        </section>
      )}

      {phase === "explain" && deck && card && (
        <section aria-labelledby="card-h">
          {emergency && (
            <div role="alert" className="mb-3 rounded-lg border-2 border-alert bg-alertBg p-4 text-alert">
              <p className="m-0 font-display text-h2 font-semibold">Call 108 now</p>
              <p className="m-0 mt-1" lang={lang}>{deck.phrases.emergency}</p>
              <a href="tel:108" className="mt-2 inline-flex min-h-12 items-center gap-2 rounded-md bg-alert px-4 font-semibold text-onAlert">
                <Phone size={18} aria-hidden="true" /> Call 108
              </a>
              <button type="button" className="ml-2 min-h-12 px-2 text-sm underline" onClick={() => setEmergency(false)}>Dismiss</button>
            </div>
          )}
          <div className="flex items-center justify-between">
            <h2 id="card-h" className="m-0 text-h2">3. Medicine {idx + 1} of {deck.cards.length}</h2>
            <label className="inline-flex min-h-11 items-center gap-2 text-sm">
              <input type="checkbox" checked={slow} onChange={(e) => setSlow(e.target.checked)} /> Slow
            </label>
          </div>
          <article className={cx("mt-2 rounded-lg border bg-surface p-4 shadow-1", card.lasa.length ? "border-watch" : "border-border")} lang={lang}>
            <p className="m-0 font-display text-[2rem] font-semibold leading-tight" lang="en">{card.name}</p>
            <div className="mt-3">
              <Pictos slots={card.slots} lang={lang} asNeeded={card.as_needed} highlight={prog && prog.parts.length ? marks : undefined} />
            </div>
            <ul className="m-0 mt-3 list-none space-y-1 p-0 text-lg">
              {card.rows.map((r, i) => {
                const m = r.key === "food" ? marks.food : r.key === "days" ? marks.days : undefined;
                return (
                  <li key={i} className={cx("flex items-start gap-2", r.key === "lasa" || r.key === "missing" ? "text-watch" : undefined)}>
                    {m && (m === "ok" ? <Check size={18} className="mt-1 shrink-0 text-normal" aria-label="said right" /> : <X size={18} className="mt-1 shrink-0 text-watch" aria-label="missed" />)}
                    <span>{r.text}</span>
                  </li>
                );
              })}
            </ul>
          </article>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button variant="secondary" size="lg" icon={<Volume2 size={18} aria-hidden="true" />} onClick={() => void playCard(deck, idx)}>Play again</Button>
            <Button variant="secondary" size="lg" icon={<RotateCcw size={18} aria-hidden="true" />} onClick={() => void playCard(deck, idx, true)}>Simpler</Button>
          </div>

          <div className="mt-4 rounded-lg border border-border bg-surface p-3">
            <p className="m-0 font-semibold" lang={lang}>{card.ask}</p>
            {reply && (
              <p role="status" className={cx("m-0 mt-2 rounded-md px-2 py-1.5", reply.tone === "ok" ? "bg-normalBg text-normal" : reply.tone === "alert" ? "bg-alertBg text-alert" : reply.tone === "watch" ? "bg-watchBg text-watch" : "bg-sunken")} lang={lang}>
                {reply.text}
              </p>
            )}
            {numberCheck && (
              <div className="mt-2 grid grid-cols-2 gap-2">
                <Button onClick={() => { const nc = numberCheck; setNumberCheck(null); void sendPatient(nc.said, { confirmed_days: nc.days }); }}>Haan</Button>
                <Button variant="secondary" onClick={() => { setNumberCheck(null); void sendPatient(""); }}>Nahi</Button>
              </div>
            )}
            {prog && prog.parts.some((p) => p.state !== "ok") && (
              <p className="m-0 mt-2 text-sm text-muted">Missed: {prog.parts.filter((p) => p.state !== "ok").map((p) => partLabel(p.key)).join(", ")}</p>
            )}
            <div className="mt-3 flex gap-2">{micButton(patientMic, "Patient speaks")}</div>
            {patientMic.interim && <p className="m-0 mt-2 text-muted" lang={lang}>“{patientMic.interim}”</p>}
            <form
              className="mt-2 flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const t = patientTyped;
                setPatientTyped("");
                onPatient(t);
              }}
            >
              <label className="sr-only" htmlFor="pt-typed">Type what the patient said</label>
              <input id="pt-typed" className="input min-h-12 flex-1" value={patientTyped} onChange={(e) => setPatientTyped(e.target.value)} placeholder="subah shaam khane ke baad paanch din" lang={lang} />
              <Button type="submit" disabled={busy}>Check</Button>
            </form>
            {(prog?.showTaps || tapMode || !patientMic.supported) ? (
              <TapAnswer key={`${idx}`} card={card} lang={lang} busy={busy} onSubmit={(t) => void sendPatient("", { tapped: t })} />
            ) : (
              <button type="button" className="mt-2 min-h-11 text-sm font-semibold text-accentText underline" onClick={() => setTapMode(true)}>Tap pictures instead</button>
            )}
          </div>

          <div className="mt-4 flex items-center justify-between gap-2">
            <Button variant="ghost" disabled={idx === 0} icon={<ChevronLeft size={18} aria-hidden="true" />} onClick={() => { setIdx(idx - 1); setReply(null); }}>Back</Button>
            {idx + 1 < deck.cards.length ? (
              <Button variant="ghost" onClick={() => { setIdx(idx + 1); setReply(null); setTapMode(false); void playCard(deck, idx + 1); }}>
                Skip <ChevronRight size={18} aria-hidden="true" />
              </Button>
            ) : (
              <Button variant="ghost" onClick={() => setPhase("slip")}>Finish <ChevronRight size={18} aria-hidden="true" /></Button>
            )}
          </div>
        </section>
      )}

      {phase === "slip" && deck && record && (
        <section aria-labelledby="slip-h">
          <h2 id="slip-h" className="m-0 text-h2">4. Slip for the patient</h2>
          <div className="mt-3 rounded-lg border border-border bg-surface p-3" aria-label="Record for the chemist">
            <p className="label-xs m-0">For the chemist</p>
            {record.understood.length > 0 && (
              <p className="m-0 mt-1 flex items-start gap-1.5 text-normal"><Check size={18} className="mt-0.5 shrink-0" aria-hidden="true" /> Understood: {record.understood.join(", ")}</p>
            )}
            {record.needsHelp.map((n) => (
              <p key={n.name} className="m-0 mt-1 flex items-start gap-1.5 text-watch"><TriangleAlert size={18} className="mt-0.5 shrink-0" aria-hidden="true" /> Needs help on {n.name}: {n.on.join(", ")}</p>
            ))}
            {record.needsHelp.length === 0 && <p className="m-0 mt-1 text-sm text-muted">Every medicine was said back correctly.</p>}
          </div>
          <div className="mt-3">
            <Slip cards={deck.cards} lang={lang} intro={deck.intro} />
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button size="lg" icon={<Printer size={18} aria-hidden="true" />} onClick={() => window.print()}>Print slip</Button>
            <Button size="lg" variant="secondary" onClick={reset}>Next patient</Button>
          </div>
          <Button className="mt-2 w-full" variant="ghost" onClick={() => { setPhase("explain"); setIdx(0); }}>Go over the medicines again</Button>
        </section>
      )}
    </div>
  );
}
