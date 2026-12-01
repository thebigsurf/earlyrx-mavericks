/** Dawa Samjho for the patient: add your prescription, ask about it by voice, and set reminders. Public, no sign-in. */
import { Moon, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button, buttonClass } from "../components/ui/Button";
import { useDocumentTitle } from "../lib/hooks";
import { parseRx, type RxLine } from "../lib/counterApi";
import type { PatientLang } from "../lib/counterFlow";
import {
  buildDoses,
  buildIcs,
  DEFAULT_TIMES,
  type DoseSlot,
  loadTaken,
  msUntil,
  saveTaken,
  scheduleText,
  slotLabel,
  takenKey,
  whatsappLink,
} from "../lib/reminders";
import { isYes, speak, useListen } from "../lib/speech";
import { useTheme } from "../lib/theme";
import "./public.css";

const SAMPLES = [
  {
    img: "/samples/rx_01.jpg",
    label: { hi: "बुख़ार का पर्चा", mr: "तापाचे प्रिस्क्रिप्शन", en: "Fever prescription" },
    text: "Augmentin 625 subah shaam khane ke baad paanch din\nDolo 650 bukhar ho to, din mein teen baar tak",
  },
  {
    img: "/samples/rx_02.jpg",
    label: { hi: "एसिडिटी का पर्चा", mr: "ॲसिडिटीचे प्रिस्क्रिप्शन", en: "Acidity prescription" },
    text: "Pan 40 subah khali pet saat din\nMontair LC raat ko sone se pehle das din",
  },
];
/** Sample questions stay in Roman script: the server matches romanised keywords. */
const CHIPS: Record<PatientLang, string[]> = {
  hi: ["Augmentin kab leni hai?", "Khane se pehle ya baad?", "Kitne din leni hai?", "Dolo kitni baar le sakta hoon?"],
  mr: ["Augmentin kadhi ghyaychi?", "Jevanapurvi ki jevananantar?", "Kiti divas ghyaychi?", "Dolo kiti vela gheu shakto?"],
  en: ["When do I take Augmentin?", "Before or after food?", "How many days do I take it?", "How many times can I take Dolo?"],
};
const LANGS: { id: PatientLang; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "mr", label: "मराठी" },
  { id: "en", label: "English" },
];

const T = {
  title: { hi: "दवा समझो", mr: "दवा समझो", en: "Dawa Samjho" },
  tagline: {
    hi: "अपनी दवाइयाँ ख़ुद समझें। बोलकर पूछें। रिमाइंडर पाएँ।",
    mr: "तुमची औषधे स्वतः समजून घ्या. बोलून विचारा. आठवण मिळवा.",
    en: "Understand your own medicines. Ask by voice. Get reminders.",
  },
  add: { hi: "1. अपना पर्चा जोड़ें", mr: "1. तुमचे प्रिस्क्रिप्शन जोडा", en: "1. Add your prescription" },
  photo: { hi: "फ़ोटो लें या चुनें", mr: "फोटो काढा किंवा निवडा", en: "Take or choose a photo" },
  photoNeedsKey: {
    hi: "अपनी फ़ोटो पढ़ने के लिए इस सर्वर पर AI key चाहिए। नीचे लाइनें लिखें या बोलें, या नमूना आज़माएँ।",
    mr: "तुमचा फोटो वाचण्यासाठी या सर्व्हरवर AI key लागते. खाली ओळी लिहा किंवा बोला, किंवा नमुना वापरून पहा.",
    en: "Reading your own photo needs the AI key on this server. Type or speak the lines below, or try a sample.",
  },
  sample: { hi: "या नमूने का पर्चा चुनें:", mr: "किंवा नमुना प्रिस्क्रिप्शन निवडा:", en: "Or use a sample prescription photo:" },
  yourRx: { hi: "आपका पर्चा", mr: "तुमचे प्रिस्क्रिप्शन", en: "Your prescription" },
  typeLines: {
    hi: "या दवा की लाइनें बोलें या लिखें, हर लाइन अलग",
    mr: "किंवा औषधाच्या ओळी बोला किंवा लिहा, प्रत्येक ओळ वेगळी",
    en: "Or speak or type the lines, one per line",
  },
  read: { hi: "पढ़ें", mr: "वाचा", en: "Read it" },
  speak: { hi: "बोलें", mr: "बोला", en: "Speak" },
  stop: { hi: "रोकें", mr: "थांबा", en: "Stop" },
  weRead: { hi: "हमने यह पढ़ा:", mr: "आम्ही हे वाचले:", en: "We read:" },
  confirmed: {
    hi: "पक्का हो गया। अब सवाल पूछें या रिमाइंडर लगाएँ।",
    mr: "पक्के झाले. आता प्रश्न विचारा किंवा आठवण लावा.",
    en: "Confirmed. Now ask, or set reminders.",
  },
  yes: { hi: "हाँ, सही है", mr: "हो, बरोबर आहे", en: "Yes, that's right" },
  change: { hi: "नहीं, बदलें", mr: "नाही, बदला", en: "No, change it" },
  askTitle: { hi: "2. अपनी दवाइयों के बारे में पूछें", mr: "2. तुमच्या औषधांबद्दल विचारा", en: "2. Ask about your medicines" },
  askNote: {
    hi: "जवाब सिर्फ़ आपके पर्चे से आते हैं।",
    mr: "उत्तरे फक्त तुमच्या प्रिस्क्रिप्शनमधूनच येतात.",
    en: "Answers come only from your prescription.",
  },
  yourQ: { hi: "अपना सवाल लिखें", mr: "तुमचा प्रश्न लिहा", en: "Type your question" },
  ask: { hi: "पूछें", mr: "विचारा", en: "Ask" },
  again: { hi: "फिर से सुनें", mr: "पुन्हा ऐका", en: "Hear again" },
  remTitle: { hi: "3. रिमाइंडर", mr: "3. औषधाची आठवण", en: "3. Reminders" },
  took: { hi: "ले ली", mr: "घेतली", en: "Took it" },
  done: { hi: "हो गया", mr: "झाले", en: "Done" },
  calendar: { hi: "मेरे फ़ोन के कैलेंडर में जोड़ें", mr: "माझ्या फोनच्या कॅलेंडरमध्ये जोडा", en: "Add to my phone calendar" },
  remindOn: { hi: "रिमाइंडर चालू (यह पेज खुला रखें)", mr: "आठवण चालू (हे पान उघडे ठेवा)", en: "Reminders on (keep this page open)" },
  remindHere: { hi: "यहीं याद दिलाएँ", mr: "इथेच आठवण करून द्या", en: "Remind me here" },
  whatsapp: { hi: "परिवार को WhatsApp पर भेजें", mr: "कुटुंबाला WhatsApp वर पाठवा", en: "Send to family on WhatsApp" },
  noNotify: {
    hi: "यह ब्राउज़र रिमाइंडर नहीं दिखा सकता। कैलेंडर वाला बटन इस्तेमाल करें।",
    mr: "हा ब्राउझर आठवण दाखवू शकत नाही. कॅलेंडरचे बटण वापरा.",
    en: "This browser cannot show reminders. Use the calendar button instead.",
  },
  blocked: {
    hi: "रिमाइंडर की अनुमति बंद है। कैलेंडर वाला बटन इस्तेमाल करें।",
    mr: "आठवणीची परवानगी बंद आहे. कॅलेंडरचे बटण वापरा.",
    en: "Reminders are blocked. Use the calendar button instead.",
  },
  offline: {
    hi: "सर्वर से जुड़ नहीं पाए। इंटरनेट देखकर फिर से कोशिश करें।",
    mr: "सर्व्हरशी जोडता आले नाही. इंटरनेट तपासून पुन्हा प्रयत्न करा.",
    en: "We could not reach the server. Check the connection and try again.",
  },
  failed: { hi: "यह नहीं हो पाया। फिर से कोशिश करें।", mr: "हे झाले नाही. पुन्हा प्रयत्न करा.", en: "That did not work. Please try again." },
} satisfies Record<string, Record<PatientLang, string>>;

interface AskResult {
  kind: string;
  answer: string;
}

async function askApi(lines: RxLine[], question: string, lang: PatientLang): Promise<AskResult> {
  let res: Response;
  try {
    res = await fetch("/api/patient/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lines, question, lang }),
    });
  } catch {
    throw new Error(T.offline[lang]);
  }
  if (!res.ok) throw new Error(T.failed[lang]);
  return (await res.json()) as AskResult;
}

function describe(line: RxLine): string {
  const bits = [line.name];
  if (line.slots.length) bits.push(line.slots.join(", "));
  if (line.as_needed) bits.push("when needed");
  if (line.food) bits.push(`${line.food} food`);
  if (line.days) bits.push(`${line.days} days`);
  if (line.ongoing) bits.push("ongoing");
  return bits.join(" · ");
}

export function Patient() {
  useDocumentTitle("Dawa Samjho");
  const { theme, toggle } = useTheme();
  const [lang, setLang] = useState<PatientLang>("hi");
  const [text, setText] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const [lines, setLines] = useState<RxLine[] | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AskResult | null>(null);
  const [times, setTimes] = useState<Record<DoseSlot, string>>(DEFAULT_TIMES);
  const [taken, setTaken] = useState<Record<string, boolean>>(() => loadTaken());
  const [remindOn, setRemindOn] = useState(false);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);

  const readLines = async (t: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await parseRx(t);
      setLines(res.lines);
      setConfirmed(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const onAsk = async (q: string) => {
    if (!lines) return;
    setQuestion(q);
    try {
      const r = await askApi(lines, q, lang);
      setAnswer(r);
      void speak(r.answer, lang);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const rxMic = useListen(lang, (t) => {
    if (lines && !confirmed && isYes(t)) setConfirmed(true);
    else {
      setText(t);
      void readLines(t);
    }
  });
  const askMic = useListen(lang, (t) => void onAsk(t));

  const doses = confirmed && lines ? buildDoses(lines, times) : [];

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const remindHere = async () => {
    if (!("Notification" in window)) {
      setError(T.noNotify[lang]);
      return;
    }
    const perm = await Notification.requestPermission();
    if (perm !== "granted") {
      setError(T.blocked[lang]);
      return;
    }
    timers.current.forEach(clearTimeout);
    timers.current = doses.map((d) =>
      setTimeout(() => new Notification(`${slotLabel(d.slot, lang)}: ${d.medicines.join(", ")}`), msUntil(d.time)),
    );
    setRemindOn(true);
  };

  const downloadIcs = () => {
    const blob = new Blob([buildIcs(doses)], { type: "text/calendar" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "medicine-reminders.ics";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const toggleTaken = (slot: DoseSlot) => {
    const key = takenKey(slot);
    const next = { ...taken, [key]: !taken[key] };
    setTaken(next);
    saveTaken(next);
  };

  const card = "pub-card";
  return (
    <div className="pub text-base">
      <header className="pub-cover">
        <div className="pub-cover-in">
          <Link to="/" className="pub-brand">EarlyRx</Link>
          <div className="pub-tools">
            <div className="pub-lang" role="group" aria-label="Language">
              {LANGS.map((l) => (
                <button key={l.id} type="button" onClick={() => setLang(l.id)} aria-pressed={lang === l.id}>
                  {l.label}
                </button>
              ))}
            </div>
            <button type="button" onClick={toggle} aria-label="Switch theme" aria-pressed={theme === "dark"} className="pub-theme">
              {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
            </button>
          </div>
        </div>
      </header>
      <main id="main" className="pub-page">
        <h1>{T.title[lang]}</h1>
        <p className="pub-lede">{T.tagline[lang]}</p>
        {error && <p role="alert" className="mt-3 rounded-md border border-watch bg-watchBg p-2">{error}</p>}

        <section className={card} aria-labelledby="add">
          <h2 id="add" className="text-lg font-semibold">{T.add[lang]}</h2>
          <label className={buttonClass("secondary", "md", "mt-3 w-full cursor-pointer")}>
            {T.photo[lang]}
            <input
              type="file"
              accept="image/*"
              capture="environment"
              className="sr-only"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) setPhoto(URL.createObjectURL(f));
                setError(T.photoNeedsKey[lang]);
              }}
            />
          </label>
          <p className="mt-3 text-sm text-muted">{T.sample[lang]}</p>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {SAMPLES.map((s) => (
              <button
                key={s.img}
                type="button"
                onClick={() => {
                  setPhoto(s.img);
                  setText(s.text);
                  void readLines(s.text);
                }}
                className="pub-thumb"
              >
                <img src={s.img} alt="" />
                <span>{s.label[lang]}</span>
              </button>
            ))}
          </div>
          {photo && <img src={photo} alt={T.yourRx[lang]} className="pub-photo mt-3 max-h-56 w-full rounded-md object-contain" />}
          <label htmlFor="rxtext" className="mt-3 block text-sm font-semibold">{T.typeLines[lang]}</label>
          <textarea
            id="rxtext"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={3}
            className="mt-1 w-full rounded-md border border-borderStrong bg-surface p-2"
            placeholder="Augmentin 625 subah shaam khane ke baad paanch din"
          />
          <div className="mt-2 flex gap-2">
            <Button onClick={() => void readLines(text)} loading={busy} disabled={!text.trim()}>{T.read[lang]}</Button>
            {rxMic.supported && (
              <Button variant="secondary" onClick={rxMic.listening ? rxMic.stop : rxMic.start}>
                {rxMic.listening ? T.stop[lang] : T.speak[lang]}
              </Button>
            )}
          </div>
          {lines && (
            <div className="mt-4">
              <h3 className="font-semibold">{T.weRead[lang]}</h3>
              <ul className="mt-1 list-disc pl-5">
                {lines.map((l, i) => (
                  <li key={i}>{describe(l)}</li>
                ))}
              </ul>
              {confirmed ? (
                <p className="mt-2 font-semibold text-normal">{T.confirmed[lang]}</p>
              ) : (
                <div className="mt-2 flex gap-2">
                  <Button onClick={() => setConfirmed(true)}>{T.yes[lang]}</Button>
                  <Button variant="ghost" onClick={() => setLines(null)}>{T.change[lang]}</Button>
                </div>
              )}
            </div>
          )}
        </section>

        {confirmed && lines && (
          <section className={card} aria-labelledby="ask">
            <h2 id="ask" className="text-lg font-semibold">{T.askTitle[lang]}</h2>
            <p className="text-sm text-muted">{T.askNote[lang]}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {CHIPS[lang].map((c) => (
                <button key={c} type="button" onClick={() => void onAsk(c)} className="min-h-11 rounded-md border border-borderStrong bg-surface px-3 text-sm font-semibold hover:border-accent">
                  {c}
                </button>
              ))}
            </div>
            <form
              className="mt-3 flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (question.trim()) void onAsk(question);
              }}
            >
              <label htmlFor="q" className="sr-only">{T.yourQ[lang]}</label>
              <input id="q" value={question} onChange={(e) => setQuestion(e.target.value)} className="min-h-11 flex-1 rounded-md border border-borderStrong bg-surface px-2" placeholder={T.yourQ[lang]} />
              <Button type="submit">{T.ask[lang]}</Button>
              {askMic.supported && (
                <Button variant="secondary" onClick={askMic.listening ? askMic.stop : askMic.start}>
                  {askMic.listening ? T.stop[lang] : T.speak[lang]}
                </Button>
              )}
            </form>
            {answer && (
              <div aria-live="polite" className={`mt-3 rounded-md border p-3 ${answer.kind === "emergency" ? "border-alert text-alert" : "border-border bg-sunken"}`}>
                <p className="text-lg">{answer.answer}</p>
                <button type="button" className="mt-1 text-sm font-semibold text-accentText" onClick={() => void speak(answer.answer, lang)}>{T.again[lang]}</button>
              </div>
            )}
          </section>
        )}

        {confirmed && doses.length > 0 && (
          <section className={card} aria-labelledby="rem">
            <h2 id="rem" className="text-lg font-semibold">{T.remTitle[lang]}</h2>
            <ol className="mt-2 space-y-2">
              {doses.map((d) => {
                const done = taken[takenKey(d.slot)];
                return (
                  <li key={d.slot} className="flex items-center gap-2 rounded-md border border-border p-2">
                    <input
                      type="time"
                      aria-label={`${d.slot} time`}
                      value={times[d.slot]}
                      onChange={(e) => setTimes({ ...times, [d.slot]: e.target.value })}
                      className="min-h-11 rounded-md border border-borderStrong bg-surface px-1"
                    />
                    <div className="flex-1 text-sm">
                      <div className="font-semibold">{slotLabel(d.slot, lang)}</div>
                      <div>{d.medicines.join(", ")}</div>
                    </div>
                    <Button size="sm" variant={done ? "secondary" : "primary"} onClick={() => toggleTaken(d.slot)}>
                      {done ? T.done[lang] : T.took[lang]}
                    </Button>
                  </li>
                );
              })}
            </ol>
            <div className="mt-3 grid gap-2">
              <Button onClick={downloadIcs}>{T.calendar[lang]}</Button>
              <Button variant="secondary" onClick={() => void remindHere()}>{remindOn ? T.remindOn[lang] : T.remindHere[lang]}</Button>
              <a className={buttonClass("secondary", "md", "w-full")} href={whatsappLink(scheduleText(doses, lang))} target="_blank" rel="noreferrer">
                {T.whatsapp[lang]}
              </a>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
