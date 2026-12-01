import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Mic, Moon, Phone, Share2, Square, Sun, Volume2 } from "lucide-react";
import { useDocumentTitle } from "../lib/hooks";
import { speak, stopSpeaking, useListen } from "../lib/speech";
import {
  fetchPublicAlerts,
  matchAlerts,
  SAMPLE_PINS,
  spokenAdvisory,
  whatsappLink,
  type AdvisoryLang,
  type PublicAlert,
} from "../lib/publicAlerts";
import { useTheme } from "../lib/theme";
import "./public.css";

const LANGS: { id: AdvisoryLang; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "mr", label: "मराठी" },
  { id: "en", label: "English" },
];

const T = {
  title: { hi: "क्या मेरे आसपास कुछ फैल रहा है?", mr: "माझ्या जवळ काही पसरत आहे का?", en: "Is anything spreading near me?" },
  ask: { hi: "अपना पिन कोड या इलाक़े का नाम लिखें या बोलें", mr: "तुमचा पिन कोड किंवा भागाचे नाव लिहा किंवा बोला", en: "Type or say your pin code or area name" },
  check: { hi: "देखें", mr: "पहा", en: "Check" },
  speak: { hi: "बोलें", mr: "बोला", en: "Speak" },
  stop: { hi: "रोकें", mr: "थांबा", en: "Stop" },
  listen: { hi: "सुनें", mr: "ऐका", en: "Listen" },
  share: { hi: "WhatsApp पर भेजें", mr: "WhatsApp वर पाठवा", en: "Share on WhatsApp" },
  none: { hi: "आपके इलाक़े के लिए कोई सूचना नहीं है।", mr: "तुमच्या भागासाठी कोणतीही सूचना नाही.", en: "No alerts for your area." },
  noneMore: {
    hi: "हाथ धोते रहें और साफ़ पानी पिएँ। तबीयत ख़राब हो तो 104 पर फ़ोन करें।",
    mr: "हात धुवत राहा आणि स्वच्छ पाणी प्या. बरे वाटत नसेल तर 104 वर फोन करा.",
    en: "Keep washing hands and drinking safe water. If you feel unwell, call 104.",
  },
  what: { hi: "क्या करें", mr: "काय करावे", en: "What to do" },
  try: { hi: "उदाहरण:", mr: "उदाहरण:", en: "Try:" },
  sample: { hi: "नमूना", mr: "नमुना", en: "Sample" },
  only: {
    hi: "यहाँ सिर्फ़ वही सूचनाएँ दिखती हैं जिन्हें स्वास्थ्य अधिकारी ने पक्का करके जारी किया है।",
    mr: "इथे फक्त आरोग्य अधिकाऱ्यांनी खात्री करून जाहीर केलेल्या सूचना दिसतात.",
    en: "Only alerts a health officer has confirmed and published appear here.",
  },
} as const;

export function AlertCard({ alert, lang, onListen, speaking }: {
  alert: PublicAlert;
  lang: AdvisoryLang;
  onListen?: () => void;
  speaking?: boolean;
}) {
  return (
    <article className="pub-card">
      {alert.sample && (
        <p className="m-0 mb-2 inline-block rounded-md border border-watch bg-watchBg px-2 py-0.5 text-sm font-semibold">
          {T.sample[lang]}: {alert.sample_note[lang]}
        </p>
      )}
      <h2 className="m-0 text-xl font-semibold leading-snug">{alert.headline[lang]}</h2>
      <p className="m-0 mt-1 text-base text-muted">{alert.areas.join(", ")} · {alert.pins.join(", ")}</p>
      <h3 className="m-0 mt-4 text-lg font-semibold">{T.what[lang]}</h3>
      <ul className="m-0 mt-2 space-y-2 pl-5 text-lg leading-relaxed">
        {alert.advice[lang].map((line) => <li key={line}>{line}</li>)}
      </ul>
      <p className="m-0 mt-3 text-lg">{alert.go_to[lang]}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {alert.helplines.map((h) => (
          <a key={h.number} href={`tel:${h.number}`} className="inline-flex min-h-11 items-center gap-1.5 rounded-md border border-borderStrong px-3 text-base font-semibold">
            <Phone size={18} aria-hidden="true" /> {h.number} · {h.label[lang]}
          </a>
        ))}
      </div>
      {onListen && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={onListen} className="inline-flex min-h-11 items-center gap-1.5 rounded-md bg-accent px-4 text-base font-semibold text-accentFg">
            {speaking ? <Square size={18} aria-hidden="true" /> : <Volume2 size={18} aria-hidden="true" />}
            {speaking ? T.stop[lang] : T.listen[lang]}
          </button>
          <a href={whatsappLink(alert, lang)} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1.5 rounded-md border border-borderStrong px-4 text-base font-semibold">
            <Share2 size={18} aria-hidden="true" /> {T.share[lang]}
          </a>
        </div>
      )}
    </article>
  );
}

export function PublicAlerts() {
  useDocumentTitle("Health alerts");
  const { theme, toggle } = useTheme();
  const [lang, setLang] = useState<AdvisoryLang>("hi");
  const [alerts, setAlerts] = useState<PublicAlert[]>([]);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState("");
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);

  useEffect(() => {
    fetchPublicAlerts().then(setAlerts).catch(() => setError("We could not load alerts. Please try again."));
    return () => stopSpeaking();
  }, []);

  const mic = useListen(lang, (text) => {
    setQuery(text);
    setAsked(text);
  });
  const found = matchAlerts(alerts, asked);

  const listen = (a: PublicAlert) => {
    if (speakingKey === a.key) {
      stopSpeaking();
      setSpeakingKey(null);
      return;
    }
    setSpeakingKey(a.key);
    void speak(spokenAdvisory(a, lang), lang, 0.95).finally(() => setSpeakingKey((k) => (k === a.key ? null : k)));
  };

  return (
    <div className="pub text-base">
      <header className="pub-cover">
        <div className="pub-cover-in">
          <Link to="/" className="pub-brand">EarlyRx</Link>
          <div className="pub-tools">
            <div role="group" aria-label="Language" className="pub-lang">
              {LANGS.map((l) => (
                <button key={l.id} type="button" aria-pressed={lang === l.id} onClick={() => setLang(l.id)}>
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
        <p className="pub-lede">{T.only[lang]}</p>

        <form className="pub-card"
          onSubmit={(e) => { e.preventDefault(); setAsked(query); }}>
          <label htmlFor="pa-q" className="block text-lg font-semibold">{T.ask[lang]}</label>
          <div className="mt-2 flex gap-2">
            <input id="pa-q" value={query} onChange={(e) => setQuery(e.target.value)} inputMode="search" autoComplete="postal-code"
              placeholder="400022 / Sion" className="min-h-12 w-full min-w-0 rounded-md border border-borderStrong bg-surface px-3 text-lg" />
            <button type="submit" className="min-h-12 rounded-md bg-accent px-4 text-lg font-semibold text-accentFg">{T.check[lang]}</button>
          </div>
          {mic.supported && (
            <button type="button" onClick={() => (mic.listening ? mic.stop() : mic.start())}
              className="mt-3 inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-md border border-borderStrong text-lg font-semibold">
              <Mic size={20} aria-hidden="true" /> {mic.listening ? `${T.stop[lang]}… ${mic.interim}` : T.speak[lang]}
            </button>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted">{T.try[lang]}</span>
            {SAMPLE_PINS.map((p) => (
              <button key={p} type="button" onClick={() => { setQuery(p); setAsked(p); }}
                className="min-h-11 rounded-md border border-borderStrong bg-surface px-3 font-semibold">{p}</button>
            ))}
          </div>
        </form>

        {error && <p role="alert" className="mt-4 rounded-md border border-watch bg-watchBg p-3">{error}</p>}

        <section aria-live="polite" className="mt-4 space-y-4">
          {asked && found.length === 0 && !error && (
            <div className="pub-card">
              <p className="m-0 text-xl font-semibold">{T.none[lang]}</p>
              <p className="m-0 mt-1 text-lg text-muted">{T.noneMore[lang]}</p>
            </div>
          )}
          {found.map((a) => (
            <AlertCard key={a.key} alert={a} lang={lang} onListen={() => listen(a)} speaking={speakingKey === a.key} />
          ))}
        </section>
      </main>
    </div>
  );
}
