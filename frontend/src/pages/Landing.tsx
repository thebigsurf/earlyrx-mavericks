import { Activity, ArrowRight, Check, ClipboardCheck, Keyboard, MessageCircle, Mic, Moon, ShieldCheck, Sun, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { CountUp, Reveal, useSlipScene } from "../components/landing/Motion";
import { Logo } from "../components/ui/Pulse";
import { DEMO_PASSWORD, workspaceOfPath } from "../lib/auth";
import { useAuth } from "../lib/AuthContext";
import { useDocumentTitle } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import { QrToPhone } from "../components/QrToPhone";
import { ResetDemoButton } from "../components/ResetDemoButton";

const CHEMIST = "chemist@unitymedical.demo";
const CLERK = "clerk@saikrupa.demo";
const OFFICER = "officer@wardhealth.demo";

const SLIP = [
  { said: "Dolo 650 das patta", brand: "Dolo 650", qty: "10", unit: "strip" },
  { said: "ORS paanch", brand: "ORS Sachet (WHO formula)", qty: "5", unit: "sachet" },
  { said: "Crocin ek box", brand: "Crocin Advance", qty: "1", unit: "box", asked: true },
];

// The spoken line of the hero slip, typed in word by word.
const SPOKEN = SLIP.map((l) => l.said).join(", ").split(" ");

// How it goes today, before EarlyRx: the problem as three steps.
const TODAY = [
  {
    icon: MessageCircle,
    title: "Orders go by photo or voice note",
    body: "A neighbourhood chemist sends orders to their distributor on WhatsApp through the day: a photo of a handwritten list or a voice note.",
  },
  {
    icon: Keyboard,
    title: "A clerk retypes each one",
    body: "Line by line into the billing software, while the phone keeps ringing.",
  },
  {
    icon: Activity,
    title: "The signal goes unread",
    body: "When a street starts buying ORS, zinc and loperamide, people there are getting sick, often before anyone visits a clinic.",
  },
];

const STEPS = [
  {
    icon: Mic,
    who: "Chemist",
    hi: "केमिस्ट",
    title: "Chemist speaks",
    body: "In Hindi, Marathi or Hinglish, like a voice note. EarlyRx reads the order out and sends it only on “haan”.",
    note: "When a line is unclear (Crocin: Advance, 650 or DS?) EarlyRx asks back by voice.",
    path: "/chemist",
    email: CHEMIST,
    cta: "Order as a chemist",
  },
  {
    icon: ClipboardCheck,
    who: "Distributor clerk",
    hi: "वितरक",
    title: "Clerk checks hands-free",
    body: "The order arrives matched to the catalogue. Every change shows on screen and can be undone.",
    note: "While packing, the clerk says “line 2 ko 10 karo” or “approve karo”.",
    path: "/distributor/inbox",
    email: CLERK,
    cta: "Review as the clerk",
  },
  {
    icon: Users,
    who: "Health officer",
    hi: "स्वास्थ्य अधिकारी",
    title: "Officer sees the signal",
    body: "Thousands of orders, read together by pin code, show a rise in ORS and diarrhoea medicine days before clinics fill.",
    note: "The officer approves a drafted ASHA visit list; nothing goes out without that yes.",
    path: "/officer",
    email: OFFICER,
    cta: "Open the officer's alerts",
  },
];

// The chemist's back office. A quoted line is a voice command the demo shop understands; the others are one tap.
const BACK_OFFICE: { what: string; said?: string; does: string }[] = [
  { what: "Reorder", does: "Drafts the week's order from what the shop actually sold, with outbreak items marked." },
  { what: "Same-salt swap", said: "“Badal do”", does: "When the distributor is out, offers the same salt and strength it has in stock. Never for insulin, TB or narrow-margin drugs." },
  { what: "Refill reminders", said: "“Sharma ji ne le liya”", does: "Keeps the BP and diabetes regulars, shows who is due, and drafts the reminder. Names stay in the shop." },
  { what: "Expiry returns", does: "Finds the batches that will expire unsold and drafts the claim before the return window closes." },
  { what: "Udhaar book", said: "“Rao ji ka 240 udhaar likh do”", does: "Who owes what and since when, against what the shop owes its distributors." },
];

// From backend/tests/eval_offline.py (and --noise) and the test counts on the finale build. Update with the build.
const MEASURED: [string, string, string][] = [
  ["55 / 55", "Order lines read right", "10 sample orders in Hindi, Marathi and English"],
  ["0", "Wrong lines shown as certain", "in those orders, and with filler words added"],
  ["275 / 275", "Right with noise added", "the same orders with greetings, asides and filler"],
  ["1,400+", "Checks on every build", "1,200+ on the server, 250+ in the app"],
];

const SOURCES = [
  ["IDSP weekly outbreak reports, Maharashtra 2009–2022", "1,195 reports, via the EpiClim dataset on Zenodo", "CC BY 4.0"],
  ["A–Z Indian Medicine Dataset", "72 of our 160 catalogue brands matched to a real listing", "MIT"],
  ["India Post pincode directory", "Every demo pin code checked against its post offices", "GODL"],
  ["Open-Meteo weather and air quality", "Last 30 days for each pin code, as context, not cause", "CC BY 4.0"],
];

// What every alert shows, and the 7-1-7 response clock it is timed against.
const WORKING = [
  "Orders against the normal range for that pin code",
  "A CDC-style EWMA check that agrees or doesn't",
  "How many shops moved",
  "Whether the season makes it likely, from 14 years of real outbreak reports",
];
const SEVEN_ONE_SEVEN: [string, string][] = [
  ["7", "Detect within 7 days"],
  ["1", "Notify within 1"],
  ["7", "Respond within 7"],
];

const PRESS = "transition-transform duration-150 active:scale-[0.98]";

/** A section heading with a short accent rule that draws in when the heading scrolls into view. */
function SectionHeading({ id, className, children }: { id: string; className?: string; children: ReactNode }) {
  return (
    <Reveal className={className}>
      <h2 id={id} className="m-0 text-h1">
        {children}
      </h2>
      <span aria-hidden="true" className="lm-draw mt-4 block h-1 w-16 rounded-full bg-accent" />
    </Reveal>
  );
}

/** The judges' front door: the problem, the product in one slip, the outbreak story, and a seat in each workspace. */
export function Landing() {
  useDocumentTitle("Speak the order, catch the outbreak");
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();
  // The hero slip plays itself: words, then lines, then the tag, the read-back, the stamp. See useSlipScene.
  const { step, final } = useSlipScene(SPOKEN.length, SLIP.length);
  const heard = SPOKEN.length;

  const seat = (email: string, path: string): void => {
    const ws = workspaceOfPath(path);
    if (user && (!ws || user.workspaces.includes(ws))) {
      navigate(path);
      return;
    }
    // Signed out, or signed in as someone who can't open this workspace: take the seat the button names.
    if (signIn(email, DEMO_PASSWORD)) navigate(path);
    else navigate("/login");
  };

  return (
    <div className="min-h-dvh bg-bg">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2">
        Skip to content
      </a>

      <div className="relative overflow-hidden bg-shell text-shellFg">
        <div className="lm-glow" aria-hidden="true" />
        <header className="relative mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 md:px-6">
          <Logo onDark />
          <nav aria-label="Site" className="flex items-center gap-1">
            <a href="#how" className="hidden min-h-11 items-center rounded-md px-3 text-[0.9375rem] text-shellMuted hover:text-shellFg sm:inline-flex">
              How it works
            </a>
            <a href="#evidence" className="hidden min-h-11 items-center rounded-md px-3 text-[0.9375rem] text-shellMuted hover:text-shellFg sm:inline-flex">
              Evidence
            </a>
            <Link to="/about" className="hidden min-h-11 items-center rounded-md px-3 text-[0.9375rem] text-shellMuted hover:text-shellFg md:inline-flex">
              About
            </Link>
            <button
              type="button"
              onClick={toggle}
              aria-label="Switch theme"
              aria-pressed={theme === "dark"}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-shellMuted hover:bg-shellActive hover:text-shellFg"
            >
              {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
            </button>
            <Link
              to={user ? user.home : "/login"}
              className="inline-flex min-h-11 items-center rounded-md border border-shellMuted/50 px-3 text-[0.9375rem] font-semibold hover:bg-shellActive"
            >
              {user ? "Open my workspace" : "Sign in"}
            </Link>
          </nav>
        </header>

        <section className="relative mx-auto grid max-w-6xl items-center gap-10 px-4 pb-14 pt-8 md:px-6 md:pb-20 md:pt-12 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
          <div>
            <h1 className="m-0 font-display text-[2.75rem] font-semibold leading-[0.95] tracking-[-0.01em] sm:text-display">
              Speak the order.
              <br />
              <span className="text-[#C9BDFB]">Catch the outbreak.</span>
            </h1>
            <p lang="hi" className="m-0 mt-3 text-xl text-shellMuted">
              बोलकर ऑर्डर, बीमारी की जल्दी पहचान
            </p>
            <p className="m-0 mt-6 max-w-[52ch] text-lg leading-relaxed">
              Chemists already order medicine from their distributor on WhatsApp, with a photo of a handwritten list or a voice note, and someone retypes
              every one. EarlyRx turns each one into a checked order, then reads the orders together, pin code by pin code, as an early sign of illness.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => seat(CHEMIST, "/chemist")}
                className={`inline-flex min-h-12 items-center gap-2 rounded-md bg-shellFg px-5 text-base font-semibold text-shell shadow-2 hover:brightness-95 ${PRESS}`}
              >
                <Mic size={18} aria-hidden="true" /> Try it as a chemist
              </button>
              <button
                type="button"
                onClick={() => seat(OFFICER, "/officer")}
                className={`inline-flex min-h-12 items-center gap-2 rounded-md border border-shellMuted/60 px-5 text-base font-semibold hover:bg-shellActive ${PRESS}`}
              >
                See an outbreak alert <ArrowRight size={18} aria-hidden="true" />
              </button>
            </div>
            <p className="m-0 mt-4 text-sm text-shellMuted">No sign-up. Each button opens a demo workspace with simulated orders.</p>
            <QrToPhone className="mt-6" />
          </div>

          <figure className="m-0" aria-label="An order slip as EarlyRx reads it">
            <div className="relative rotate-[-1.2deg] rounded-lg bg-surface text-text shadow-3">
              <span
                aria-hidden="true"
                data-on={step <= heard}
                className="lm-pill absolute -top-5 left-5 inline-flex items-center gap-2 rounded-full bg-alert px-3 py-1.5 text-[0.8125rem] font-semibold text-onAlert shadow-2"
              >
                <Mic size={14} />
                <span className="lm-bars">
                  <span />
                  <span />
                  <span />
                  <span />
                  <span />
                </span>
                Listening
              </span>
              <div className="flex items-baseline justify-between border-b border-dashed border-borderStrong px-5 py-3">
                <span className="font-display text-xl font-semibold">Order slip</span>
                <span className="label-xs text-muted">Unity Medical · 400022</span>
              </div>
              <p className="m-0 px-5 pt-3 text-sm italic text-muted" lang="hi">
                “
                {SPOKEN.map((w, i) => (
                  <span key={i} className="lm-word" data-on={step > i}>
                    {w}
                    {i < SPOKEN.length - 1 ? " " : ""}
                  </span>
                ))}
                ”
              </p>
              <ol className="m-0 list-none divide-y divide-border px-5 pb-2 pt-1">
                {SLIP.map((l, i) => (
                  <li key={l.said} data-on={step > heard + i} className="lm-line grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-baseline gap-3 py-2">
                    <span className="mono text-muted">{i + 1}</span>
                    <span className="min-w-0">
                      <span className="font-semibold">{l.brand}</span>
                      {l.asked && (
                        <span data-on={step > heard + SLIP.length} className="lm-tag label-xs ml-2 text-normal">
                          you confirmed
                        </span>
                      )}
                    </span>
                    <span className="mono text-lg">
                      {l.qty}
                      <span className="ml-1 text-sm font-medium text-muted">{l.unit}</span>
                    </span>
                  </li>
                ))}
              </ol>
              <p className="relative m-0 overflow-hidden rounded-b-lg border-t border-border px-5 py-3 text-sm text-muted">
                <span aria-hidden="true" data-on={step === final - 1} className="lm-hl absolute inset-0 bg-accentSoft" />
                <span className="relative">
                  Read back in Hindi. Sent on <span className="font-semibold text-text">“haan”</span>.
                </span>
              </p>
              <span data-on={step >= final} className="lm-stamp pointer-events-none absolute -bottom-5 right-3 sm:right-8" aria-hidden="true">
                <span className="stamp text-normal">
                  <span className="text-2xl">Approved</span>
                  <span lang="hi" className="text-sm">पास</span>
                </span>
              </span>
            </div>
            <figcaption className="mt-4 text-sm text-shellMuted">The exact line from our demo script. It passes a test on every build.</figcaption>
          </figure>
        </section>
      </div>

      <main id="main">
        <section aria-labelledby="problem-h" className="mx-auto max-w-6xl px-4 py-14 md:px-6 md:py-20">
          <SectionHeading id="problem-h" className="max-w-2xl">
            The signal is already there. Nobody reads it.
          </SectionHeading>
          <Reveal as="ol" stagger className="m-0 mt-10 grid list-none gap-4 p-0 md:grid-cols-3 md:gap-6">
            {TODAY.map((t, i) => (
              <li key={t.title} className="relative">
                <div className="lm-lift h-full rounded-lg border border-border bg-surface p-5">
                  <span className="flex h-11 w-11 items-center justify-center rounded-md bg-accentSoft text-accentText" aria-hidden="true">
                    <t.icon size={20} strokeWidth={1.75} />
                  </span>
                  <h3 className="m-0 mt-4 text-h3">{t.title}</h3>
                  <p className="m-0 mt-2 text-[1.0625rem] leading-relaxed text-muted">{t.body}</p>
                </div>
                {i < TODAY.length - 1 && (
                  <span
                    aria-hidden="true"
                    className="lm-draw absolute -right-6 top-[2.625rem] hidden h-0.5 w-6 bg-accent md:block"
                    style={{ transitionDelay: `${350 + i * 250}ms` }}
                  />
                )}
              </li>
            ))}
          </Reveal>
          <Reveal className="mt-6">
            <div className="grid gap-x-8 gap-y-4 rounded-lg border border-border bg-surface p-5 md:grid-cols-[auto_minmax(0,1fr)] md:items-center md:p-6">
              <p className="m-0">
                <span className="label-xs block">About</span>
                <span className="mono block text-num-lg text-accentText">
                  <CountUp value="7 days" />
                </span>
                <span className="label-xs block">ahead</span>
              </p>
              <div>
                <p className="m-0 text-lg leading-relaxed">
                  In Dhaka, pharmacy ORS demand ran about <strong>7 days ahead</strong> of hospital diarrhoea admissions (Azman et al. 2015, PLoS NTD; one
                  city, one season).
                </p>
                <p className="m-0 mt-2 text-muted">EarlyRx does the retyping, so the distributor wants it. The signal comes free.</p>
              </div>
            </div>
          </Reveal>
        </section>

        <section id="how" aria-labelledby="how-h" className="border-y border-border bg-surface">
          <div className="mx-auto max-w-6xl px-4 py-14 md:px-6 md:py-20">
            <SectionHeading id="how-h" className="max-w-2xl">
              One voice note, three people, nothing sent without a yes.
            </SectionHeading>
            <Reveal as="ol" stagger className="m-0 mt-10 grid list-none gap-8 p-0 md:grid-cols-3 md:gap-6">
              {STEPS.map((s, i) => (
                <li key={s.who} className="flex flex-col">
                  <div className="flex items-center gap-3">
                    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border-[3px] border-double border-accent text-accentText" aria-hidden="true">
                      <s.icon size={20} strokeWidth={1.75} />
                    </span>
                    <span className="shrink-0">
                      <span className="label-xs block text-muted">
                        {i + 1} · {s.who}
                      </span>
                      <span lang="hi" className="block text-sm text-muted">
                        {s.hi}
                      </span>
                    </span>
                    {i < STEPS.length - 1 && (
                      <span
                        aria-hidden="true"
                        className="lm-draw -mr-5 hidden h-0.5 flex-1 bg-accent md:block"
                        style={{ transitionDelay: `${350 + i * 300}ms` }}
                      />
                    )}
                  </div>
                  <div className="lm-lift mt-4 flex flex-1 flex-col rounded-lg border border-border bg-bg p-5">
                    <h3 className="m-0 text-h2">{s.title}</h3>
                    <p className="m-0 mt-2 text-[1.0625rem] leading-relaxed text-muted">{s.body}</p>
                    <p className="m-0 mt-3 flex-1 border-l-2 border-accent pl-3 text-[0.9375rem] leading-relaxed">{s.note}</p>
                    <button
                      type="button"
                      onClick={() => seat(s.email, s.path)}
                      className="mt-4 inline-flex min-h-11 items-center gap-2 self-start rounded-md text-[0.9375rem] font-semibold text-accentText hover:underline"
                    >
                      {s.cta} <ArrowRight size={16} aria-hidden="true" />
                    </button>
                  </div>
                </li>
              ))}
            </Reveal>
          </div>
        </section>

        <section aria-labelledby="bo-h" className="mx-auto max-w-6xl px-4 py-14 md:px-6 md:py-20">
          <div className="grid gap-10 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
            <div>
              <SectionHeading id="bo-h">The rest of the counter, by voice too.</SectionHeading>
              <p className="m-0 mt-5 text-lg leading-relaxed text-muted">
                A chemist won&apos;t open an app for the outbreak signal. They will for the jobs that eat the evening. Most are said the way they are said at the
                counter, and every one waits for the chemist&apos;s yes.
              </p>
              <button
                type="button"
                onClick={() => seat(CHEMIST, "/chemist")}
                className="mt-6 inline-flex min-h-11 items-center gap-2 rounded-md text-[0.9375rem] font-semibold text-accentText hover:underline"
              >
                Open the chemist&apos;s back office <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
            <Reveal as="dl" stagger className="m-0 divide-y divide-border border-y border-border">
              {BACK_OFFICE.map((b) => (
                <div key={b.what} className="grid gap-1 py-4 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-6">
                  <dt className="font-display text-h3 font-semibold">{b.what}</dt>
                  <dd className="m-0">
                    {b.said ? (
                      <span lang="hi" className="block text-[1.0625rem] italic text-accentText">
                        {b.said}
                      </span>
                    ) : (
                      <span className="block text-[1.0625rem] text-accentText">One tap, after a look</span>
                    )}
                    <span className="mt-1 block text-[0.9375rem] leading-relaxed text-muted">{b.does}</span>
                  </dd>
                </div>
              ))}
            </Reveal>
          </div>
        </section>

        <section id="evidence" aria-labelledby="ev-h" className="mx-auto max-w-6xl px-4 py-14 md:px-6 md:py-20">
          <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div>
              <SectionHeading id="ev-h">An alert you can check, not just believe.</SectionHeading>
              <p className="m-0 mt-5 text-lg leading-relaxed">Each alert shows its working:</p>
              <Reveal as="ul" stagger className="m-0 mt-3 list-none space-y-2 p-0 text-[1.0625rem]">
                {WORKING.map((w) => (
                  <li key={w} className="flex gap-3">
                    <Check size={18} aria-hidden="true" className="mt-1 shrink-0 text-normal" />
                    <span>{w}</span>
                  </li>
                ))}
              </Reveal>
              <p className="m-0 mt-6 text-lg leading-relaxed">
                It is timed the way public health teams measure response, <strong>7-1-7</strong>:
              </p>
              <Reveal as="ol" stagger className="m-0 mt-3 grid list-none grid-cols-3 gap-3 p-0">
                {SEVEN_ONE_SEVEN.map(([n, label]) => (
                  <li key={label} className="rounded-lg border border-border bg-surface px-3 py-3">
                    <span className="mono block text-h1 text-accentText" aria-hidden="true">
                      {n}
                    </span>
                    <span className="mt-1 block text-sm text-muted">{label}</span>
                  </li>
                ))}
              </Reveal>
              <p className="m-0 mt-4 text-lg leading-relaxed">And it says where it can&apos;t see, such as pin codes with no ASHA on the roster.</p>
            </div>
            <Reveal>
            <div className="lm-lift relative rounded-lg border border-border bg-surface p-5 md:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="m-0 font-display text-h2 font-semibold leading-tight">Diarrhoea and vomiting rising in Sion / Chunabhatti</p>
                </div>
                <span className="stamp text-alert" aria-hidden="true">
                  <span className="text-xl">Alert</span>
                  <span lang="hi" className="text-xs">चेतावनी</span>
                </span>
              </div>
              <dl className="m-0 mt-5 grid grid-cols-3 divide-x divide-border border-y border-border py-3">
                <div className="pr-3">
                  <dt className="label-xs text-muted">Last 3 days vs normal</dt>
                  <dd className="mono m-0 text-h2 text-alert">
                    <CountUp value="6.6x" />
                  </dd>
                </div>
                <div className="px-3">
                  <dt className="label-xs text-muted">First rise to alert</dt>
                  <dd className="mono m-0 text-h2">
                    <CountUp value="5 days" />
                  </dd>
                </div>
                <div className="pl-3">
                  <dt className="label-xs text-muted">ASHA visits</dt>
                  <dd className="mono m-0 text-h2">
                    <CountUp value="6 drafted" />
                  </dd>
                </div>
              </dl>
              <p className="m-0 mt-4 text-sm text-muted">
                Simulated orders. November had 28 of 529 real diarrhoea outbreak reports in Maharashtra, 2009–2022, so a rise now is out of season and more worth checking.
              </p>
              <button
                type="button"
                onClick={() => seat(OFFICER, "/officer")}
                className={`mt-5 inline-flex min-h-11 items-center gap-2 rounded-md bg-accent px-4 font-semibold text-accentFg hover:brightness-110 ${PRESS}`}
              >
                Open the alert <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
            </Reveal>
          </div>

          <div className="mt-14 rounded-lg border border-border bg-surface p-5 md:p-6" aria-labelledby="measured-h">
            <h3 id="measured-h" className="m-0 text-h2">What we measured</h3>
            <p className="m-0 mt-2 max-w-[70ch] text-[1.0625rem]">
              The order reader has one rule: a wrong line must never look certain. A line it is unsure of is held for a person. These are the numbers
              from the tests that run on every build, with no AI call.
            </p>
            <Reveal as="dl" stagger className="m-0 mt-5 grid gap-y-4 border-y border-border py-4 sm:grid-cols-2 sm:divide-x sm:divide-border lg:grid-cols-4">
              {MEASURED.map(([value, label, note]) => (
                <div key={label} className="sm:px-4 sm:first:pl-0">
                  <dt className="label-xs text-muted">{label}</dt>
                  <dd className="mono m-0 text-h2">
                    <CountUp value={value} />
                  </dd>
                  <dd className="m-0 text-sm text-muted">{note}</dd>
                </div>
              ))}
            </Reveal>
            <p className="m-0 mt-4 max-w-[80ch] text-sm text-muted">
              <strong className="text-text">Where it broke.</strong> On the finale day we wrote about 450 new sentences to break the reader. They found 60
              lines it read wrong and showed as certain: a strength read as a count, &ldquo;saadhe teen&rdquo; read as 3, a price read as a quantity. Those causes are fixed and
              85 of the sentences now run as tests. <strong className="text-text">Not measured yet:</strong> real microphones in a busy shop.
            </p>
          </div>

          <div className="mt-14 grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div>
              <h3 className="m-0 flex items-center gap-2 text-h2">
                <ShieldCheck size={24} aria-hidden="true" className="text-normal" /> Built to be trusted
              </h3>
              <Reveal as="ul" stagger className="m-0 mt-4 list-none space-y-3 p-0 text-[1.0625rem]">
                <li>Rules first; Gemini only when a line is hard, and its answer is locked to items in the catalogue.</li>
                <li>Nothing is sent, approved or forwarded without a person saying yes, and every yes is logged.</li>
                <li>Real open data is labelled real. Simulated orders are labelled simulated, on every screen.</li>
              </Reveal>
            </div>
            <div>
              <h3 className="m-0 text-h2">Real data inside</h3>
              <Reveal as="ul" stagger className="m-0 mt-4 list-none divide-y divide-border border-y border-border p-0">
                {SOURCES.map(([name, use, licence]) => (
                  <li key={name} className="grid grid-cols-[minmax(0,1fr)_auto] gap-3 py-3">
                    <span>
                      <span className="block font-semibold">{name}</span>
                      <span className="block text-sm text-muted">{use}</span>
                    </span>
                    <span className="badge self-start text-accentText">{licence}</span>
                  </li>
                ))}
              </Reveal>
            </div>
          </div>
        </section>

        <section aria-labelledby="cta-h" className="bg-shell text-shellFg">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-6 px-4 py-12 md:px-6">
            <div>
              <h2 id="cta-h" className="m-0 font-display text-h1 font-semibold">Say an order. Watch it land.</h2>
              <p className="m-0 mt-2 text-shellMuted">Works best in Chrome with a microphone. You can always type instead.</p>
            </div>
            <button
              type="button"
              onClick={() => seat(CHEMIST, "/chemist")}
              className={`inline-flex min-h-12 items-center gap-2 rounded-md bg-shellFg px-5 text-base font-semibold text-shell hover:brightness-95 ${PRESS}`}
            >
              <Mic size={18} aria-hidden="true" /> Try it as a chemist
            </button>
          </div>
        </section>
      </main>

      <footer className="mx-auto max-w-6xl px-4 py-8 text-sm text-muted md:px-6">
        EarlyRx · Real pin codes, brands and outbreak history. Simulated orders. ·{" "}
        <Link to="/login" className="font-semibold text-accentText">
          All demo accounts
        </Link>
        {" · "}
        <Link to="/privacy" className="font-semibold text-accentText">
          Privacy and terms
        </Link>
        {" · "}
        <Link to="/patient" className="font-semibold text-accentText">
          For patients
        </Link>
        {" · "}
        <Link to="/alerts" className="font-semibold text-accentText">
          Health alerts near me
        </Link>
        {" · "}
        <ResetDemoButton />
        <p className="m-0 mt-2">Not medical advice: EarlyRx takes orders, keeps books and reads back what is on a prescription; the doctor and the pharmacist decide.</p>
      </footer>
    </div>
  );
}
