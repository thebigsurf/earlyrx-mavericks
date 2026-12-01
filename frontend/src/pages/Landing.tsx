import { ArrowRight, Mic, Moon, Sun } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Logo } from "../components/ui/Pulse";
import { DEMO_PASSWORD, DEMO_SEAT_EMAIL, workspaceOfPath } from "../lib/auth";
import { writeStored } from "../lib/format";
import { useAuth } from "../lib/AuthContext";
import { useDocumentTitle } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import "./landing.css";

const CHEMIST = "chemist@unitymedical.demo";
const CLERK = "clerk@saikrupa.demo";
const OFFICER = "officer@wardhealth.demo";

const SLIP = [
  { said: "Dolo 650 das patta", brand: "Dolo 650", qty: "10", unit: "strip" },
  { said: "ORS paanch", brand: "ORS Sachet (WHO formula)", qty: "5", unit: "sachet" },
  { said: "Crocin ek box", brand: "Crocin Advance", qty: "1", unit: "box", asked: true },
];

type Step = {
  who: string;
  hi: string;
  title: string;
  body: string;
  voice?: string;
  deva?: boolean;
  stamp?: [string, string];
  cta?: { label: string; email: string; path: string };
};

const STEPS: Step[] = [
  {
    who: "Chemist",
    hi: "केमिस्ट",
    title: "Speaks the order",
    voice: "“Dolo 650 das patta, ORS paanch, Crocin ek box”",
    body: "In Hindi, Marathi or Hinglish, instead of writing a list and calling. Each item becomes a numbered line, matched to the distributor's catalogue.",
    cta: { label: "Order as a chemist", email: CHEMIST, path: "/chemist" },
  },
  {
    who: "EarlyRx",
    hi: "पूछता है",
    title: "Asks back",
    voice: "“Crocin Advance, Crocin 650 ya Crocin DS?”",
    body: "When a line is unclear, EarlyRx offers the matching options by voice. He says “advance wala”. Only an offered option is accepted.",
  },
  {
    who: "EarlyRx",
    hi: "पढ़कर सुनाता है",
    title: "Reads it back",
    body: "The whole order is read back in Hindi, line by line, before anything is sent.",
  },
  {
    who: "Chemist",
    hi: "हाँ",
    title: "Confirms",
    body: "Nothing is sent until he says “haan”. Then the order goes to the distributor.",
    stamp: ["Sent", "on “haan”"],
  },
  {
    who: "Distributor clerk",
    hi: "वितरक",
    title: "Checks it hands-free",
    voice: "“approve karo”",
    body: "The order arrives matched to the catalogue. While packing, the clerk says “line 2 ko 10 karo” or “approve karo”. Every change shows on screen and can be undone.",
    stamp: ["Approved", "by voice"],
    cta: { label: "Review as the clerk", email: CLERK, path: "/distributor/inbox" },
  },
];

const SOURCES = [
  ["IDSP weekly outbreak reports, Maharashtra 2009–2022", "1,195 reports, via the EpiClim dataset on Zenodo", "CC BY 4.0"],
  ["A–Z Indian Medicine Dataset", "72 of our 160 catalogue brands matched to a real listing", "MIT"],
  ["India Post pincode directory", "Every demo pin code checked against its post offices", "GODL"],
  ["Open-Meteo weather and air quality", "Last 30 days for each pin code, as context, not cause", "CC BY 4.0"],
];

/** SVG filter that roughens the edge of the violet rubber stamp. */
function InkFilter() {
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
      <filter id="reg-ink" x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={2} seed={7} result="n" />
        <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1.3 1.55" result="holes" />
        <feComposite in="SourceGraphic" in2="holes" operator="in" result="speck" />
        <feTurbulence type="turbulence" baseFrequency="0.05" numOctaves={2} seed={3} result="w" />
        <feDisplacementMap in="speck" in2="w" scale={2.6} />
      </filter>
    </svg>
  );
}

/** The judges' front door: the problem, the product in one slip, the outbreak story, and a seat in each workspace. */
export function Landing() {
  useDocumentTitle("Speak the order, catch the outbreak");
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();

  const seat = (email: string, path: string): void => {
    if (user) {
      const ws = workspaceOfPath(path);
      navigate(ws && user.workspaces.includes(ws) ? path : user.home);
      return;
    }
    if (signIn(email, DEMO_PASSWORD)) navigate(path);
    else navigate("/login");
  };

  /** One tap: the demo seat (all four screens, no password), Rakesh's shop and Sunita's ASHA area, then the order screen. */
  const startDemo = (path = "/chemist"): void => {
    writeStored("earlyrx.chemist", "CH020");
    writeStored("fs-asha", "ASHA01");
    if (signIn(DEMO_SEAT_EMAIL, DEMO_PASSWORD)) navigate(path);
    else navigate("/login");
  };

  return (
    <div className="reg">
      <InkFilter />
      <a href="#main" className="skip">
        Skip to content
      </a>

      <header className="band">
        <div className="wrap">
          <Logo />
          <nav aria-label="Site">
            <a href="#how" className="navlink">
              <span>How it works</span>
            </a>
            <a href="#evidence" className="navlink">
              <span>Evidence</span>
            </a>
            <Link to="/patient" className="navlink">
              <span>For patients</span>
            </Link>
            <Link to="/alerts" className="navlink">
              <span>Health alerts near me</span>
            </Link>
            <button type="button" onClick={toggle} aria-label="Switch theme" aria-pressed={theme === "dark"} className="iconbtn">
              {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
            </button>
            <Link to={user ? user.home : "/login"} className="signin">
              {user ? "Open my workspace" : "Sign in"}
            </Link>
          </nav>
        </div>
        {/* Phone: the header links above are hidden, so the two public pages get their own row. */}
        <nav aria-label="For the public" className="phonelinks">
          <Link to="/patient">For patients</Link>
          <Link to="/alerts">Health alerts near me</Link>
        </nav>
      </header>

      <section className="hero ruled">
        <div className="wrap hero-grid">
          <div>
            <h1>
              Every medicine order a chemist speaks is an <em>early sign of what&apos;s spreading.</em>
            </h1>
            <p lang="hi" className="hindi-sub">
              बोलकर ऑर्डर, बीमारी की जल्दी पहचान
            </p>
            <p className="lede">
              Chemists speak their stock order in Hindi, Marathi or Hinglish instead of sending a WhatsApp photo and phoning. Read together, pin code by pin
              code, those orders show illness rising in a locality before clinics report it, so the distributor stocks up for that area and the ward health
              office sends ASHA workers early.
            </p>
            <div className="ctas">
              <button type="button" onClick={() => startDemo("/chemist")} className="btn">
                <Mic size={20} aria-hidden="true" /> Try the order flow <small>(90 seconds)</small>
              </button>
              <button type="button" onClick={() => startDemo("/officer")} className="btn ghost">
                See the health signal <ArrowRight size={16} aria-hidden="true" />
              </button>
              <a href="#how" className="textlink">
                How it works
              </a>
            </div>
            <p className="note">No sign-up, no password, no key. Shops, people and orders are simulated.</p>
          </div>

          <figure className="bill" aria-label="An order slip as EarlyRx reads it">
            <div className="bill-top">
              <h2 className="slip-title">Order slip</h2>
              <div className="no">Unity Medical · 400022</div>
            </div>
            <p className="said" lang="hi">
              <span className="lbl">Spoken at the counter</span>“Dolo 650 das patta, ORS paanch, Crocin ek box”
            </p>
            <table className="lines">
              <thead>
                <tr>
                  <th className="r">#</th>
                  <th>Item (catalogue)</th>
                  <th className="r">Qty</th>
                  <th>Unit</th>
                </tr>
              </thead>
              <tbody>
                {SLIP.map((l, i) => (
                  <tr key={l.said}>
                    <td className="n">{i + 1}</td>
                    <td className="item">
                      {l.brand}
                      {l.asked && <span className="asked">you confirmed</span>}
                    </td>
                    <td className="q">{l.qty}</td>
                    <td className="u">{l.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="bill-foot">
              <p className="readback">
                Read back in Hindi. Sent on <span className="hand">“haan”</span>.
              </p>
              <span className="stamp" aria-hidden="true">
                <span className="big">Approved</span>
                <span lang="hi" className="sm deva">
                  पास
                </span>
              </span>
            </div>
            <figcaption className="caption" style={{ padding: "0 22px" }}>
              The exact line from our demo script. It passes a test on every build.
            </figcaption>
          </figure>
        </div>
      </section>

      <main id="main">
        <section id="evidence" aria-labelledby="ev-h" className="signal">
          <div className="wrap">
            <div className="poster">
              <div>
                <h2 id="ev-h" className="h2">
                  ORS and diarrhoea medicine up <span className="x">6.6×</span> in Sion, out of season.
                </h2>
                <p>
                  Each alert shows its working: orders against the normal range for that pin code, a CDC-style EWMA check that agrees or doesn&apos;t, how many shops
                  moved, and whether the season makes it likely, from 14 years of real outbreak reports.
                </p>
                <p>
                  It is timed the way public health teams measure response, <strong>7-1-7</strong>: detect within 7 days, notify within 1, respond within 7. And it
                  says where it can&apos;t see, such as pin codes with no ASHA on the roster.
                </p>
                <ol className="chain">
                  <li>The health officer approves a drafted ASHA visit list; nothing goes out without that yes.</li>
                  <li>
                    The ASHA reports back by voice: <span className="hand">“aaj 14 ghar gaye, 5 ghar mein dast”</span>
                  </li>
                </ol>
                <button type="button" onClick={() => seat(OFFICER, "/officer")} className="textlink">
                  Open the officer&apos;s alerts <ArrowRight size={16} aria-hidden="true" />
                </button>
              </div>
              <div className="figure">
                <p className="place">Diarrhoea and vomiting rising in Sion / Chunabhatti</p>
                <p className="q">ORS + diarrhoea medicine orders vs. the normal range for this pin code</p>
                <svg
                viewBox="0 0 560 350"
                className="chart"
                role="img"
                aria-label="Illustrative chart: the usual level shown as a short bar, Sion this week as a bar 6.6 times taller, outside the monsoon season band"
              >
                <g fontFamily="IBM Plex Mono, monospace" fontSize="12" className="lbl">
                  <text x="0" y="16">USUAL SEASON (MONSOON)</text>
                  <rect x="0" y="24" width="560" height="22" fill="none" strokeWidth="1.5" className="ink" />
                  <rect x="185" y="24" width="140" height="22" className="khaki" />
                  <text x="196" y="40" fontSize="11" className="khaki-ink sm">
                    JUN – SEP
                  </text>
                  <rect x="482" y="24" width="20" height="22" className="sig" />
                  <text x="502" y="62" textAnchor="end" fontSize="11" className="sig sm">
                    NOW ▲ OUT OF SEASON
                  </text>
                </g>
                <line x1="0" y1="300" x2="560" y2="300" strokeWidth="2.5" className="ink" />
                <rect x="40" y="267" width="150" height="33" strokeWidth="2" className="khaki ink" />
                <rect x="270" y="82" width="240" height="218" strokeWidth="2" className="sig ink" />
                <g strokeWidth="2" className="paper-line">
                  <line x1="270" y1="267" x2="510" y2="267" />
                  <line x1="270" y1="234" x2="510" y2="234" />
                  <line x1="270" y1="201" x2="510" y2="201" />
                  <line x1="270" y1="168" x2="510" y2="168" />
                  <line x1="270" y1="135" x2="510" y2="135" />
                  <line x1="270" y1="102" x2="510" y2="102" />
                </g>
                <text x="390" y="200" textAnchor="middle" fontFamily="Source Serif 4, serif" fontWeight="800" fontSize="64" className="paper">
                  6.6×
                </text>
                <g fontFamily="IBM Plex Mono, monospace" fontSize="12" className="lbl">
                  <text x="115" y="258" textAnchor="middle">
                    USUAL = 1×
                  </text>
                  <text x="115" y="320" textAnchor="middle">
                    Usual level
                  </text>
                  <text x="115" y="342" textAnchor="middle">
                    (illustrative)
                  </text>
                  <text x="390" y="320" textAnchor="middle" fontWeight="600">
                    Sion, this week
                  </text>
                </g>
              </svg>
                <p className="fine">Illustrative. Demo shops, orders and people are simulated; pin codes, brands and outbreak seasons are real open data.</p>
                <dl className="stats">
                  <div>
                    <dt>Orders vs normal</dt>
                    <dd className="alert">6.6x</dd>
                  </div>
                  <div>
                    <dt>Detected in</dt>
                    <dd>5 days</dd>
                  </div>
                  <div>
                    <dt>ASHA visits</dt>
                    <dd>6 drafted</dd>
                  </div>
                </dl>
                <p className="fine">
                  Simulated orders. November had 28 of 529 real diarrhoea outbreak reports in Maharashtra, 2009–2022, so a rise now is out of season and more worth
                  checking.
                </p>
                <button type="button" onClick={() => seat(OFFICER, "/officer")} className="btn">
                  Open the alert <ArrowRight size={16} aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="stock">
              <h3 className="h3">Stock up on these, and here is why.</h3>
              <p>
                The same orders tell the distributor what to keep in the van. For each pin code the stock radar lists the medicine groups rising against normal, with
                the reason, so the right medicines reach that area&apos;s chemists before the rush.
              </p>
              <button type="button" onClick={() => seat(CLERK, "/distributor/radar")} className="btn ghost">
                Open the stock radar <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </section>

        <div className="section-head" id="how">
          <div className="wrap">
            <h2 id="how-h">How an order goes through. Nothing is sent without a yes.</h2>
            <span lang="hi" className="deva">
              ऑर्डर कैसे जाता है
            </span>
          </div>
        </div>
        <section aria-labelledby="how-h" className="how">
          <div className="wrap">
            <ol className="steps">
              {STEPS.map((s, i) => (
                <li key={s.title}>
                  <div className="sn" aria-hidden="true">
                    {String(i + 1).padStart(2, "0")}
                  </div>
                  <h3>
                    {s.who}: {s.title.toLowerCase()}
                    <span lang="hi" className="who-hi">
                      {s.hi}
                    </span>
                  </h3>
                  <p className="body">
                    {s.voice && <span className="voice">{s.voice}</span>}
                    {s.body}
                  </p>
                  <div className="act">
                    {s.stamp && (
                      <span className={i % 2 ? "stamp r2" : "stamp"} aria-hidden="true">
                        <span className="big">{s.stamp[0]}</span>
                        <span className="sm">{s.stamp[1]}</span>
                      </span>
                    )}
                    {s.cta && (
                      <button type="button" onClick={() => seat(s.cta!.email, s.cta!.path)} className="textlink">
                        {s.cta.label} <ArrowRight size={16} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="problem-h" className="prose-sec">
          <div className="wrap two">
            <h2 id="problem-h" className="h2">
              The signal is already there. Nobody reads it.
            </h2>
            <div className="prose">
              <p>
                A neighbourhood chemist writes the day&apos;s order by hand and sends the distributor a WhatsApp photo of the list. Then come the calls: one more item to
                add, a strength to clear up, &ldquo;where is my order?&rdquo;. At the other end a clerk reads each photo and types it into the billing software, line by line,
                while the phone keeps ringing.
              </p>
              <p>
                Hidden in those orders is a public health signal. When a street starts buying ORS, zinc and loperamide, people there are getting sick, often before
                anyone visits a clinic. In a review of 27 studies, medicine sales rose before clinical reports in 4, with the best evidence for stomach and breathing
                illness (Pivette et al., BMC Infectious Diseases, 2014). So the signal is worth testing, not yet proven, and EarlyRx labels it that way.
              </p>
              <p className="muted">EarlyRx does the retyping, so the distributor wants it. The signal comes free.</p>
            </div>
          </div>
        </section>

        <section aria-labelledby="vision-h" className="vision">
          <div className="wrap two">
            <h2 id="vision-h" className="h2">
              Where this goes
            </h2>
            <div className="prose">
              <p>
                The goal, not a claim: with enough orders across many shops, a locality could spot an outbreak early enough to contain it, and keep the right
                medicines in stock where they are needed. That needs far more real data than this demo has.
              </p>
              <p className="muted">
                In a review of 27 studies, medicine sales rose before clinical reports in 4, mostly for stomach and breathing illness (BMC Infectious Diseases, 2014).
              </p>
            </div>
          </div>
        </section>

        <section aria-labelledby="trust-h" className="trust">
          <div className="wrap two">
            <div>
              <h3 id="trust-h" className="h3">
                Built to be trusted
              </h3>
              <ul className="ticks">
                <li>Rules first; Gemini only when a line is hard, and its answer is locked to items in the catalogue.</li>
                <li>Nothing is sent, approved or forwarded without a person saying yes, and every yes is logged.</li>
                <li>Real open data is labelled real. Simulated orders are labelled simulated, on every screen.</li>
              </ul>
            </div>
            <div>
              <h3 className="h3">Real data inside</h3>
              <ul className="sources">
                {SOURCES.map(([name, use, licence]) => (
                  <li key={name}>
                    <span>
                      <b>{name}</b>
                      <span className="use">{use}</span>
                    </span>
                    <span className="licence">{licence}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section aria-labelledby="cta-h" className="closing">
          <div className="wrap">
            <div>
              <h2 id="cta-h" className="h2">
                Say an order. Watch it land.
              </h2>
              <p>Works best in Chrome with a microphone. You can always type instead.</p>
            </div>
            <button type="button" onClick={() => seat(CHEMIST, "/chemist")} className="btn">
              <Mic size={18} aria-hidden="true" /> Try it as a chemist
            </button>
          </div>
        </section>
      </main>

      <footer className="foot">
        <div className="wrap">
          EarlyRx · Real pin codes, brands and outbreak history. Simulated orders. · <Link to="/login">All demo accounts</Link>
        </div>
      </footer>
    </div>
  );
}
