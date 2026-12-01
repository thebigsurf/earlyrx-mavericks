import { Check, Moon, Sun } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ACCOUNTS, DEMO_PASSWORD, safeNext, type DemoUser, type RoleId } from "../lib/auth";
import { useAuth } from "../lib/AuthContext";
import { useDocumentTitle } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import "./login.css";

/** The four roles of the first-run "Who are you?" register, in mockup order. Each signs in as its demo account. */
const ROLES: { roleId: RoleId; title: string; hindi: string; does: string }[] = [
  { roleId: "chemist", title: "Chemist", hindi: "केमिस्ट", does: "Speak your stock order to the distributor." },
  { roleId: "clerk", title: "Distributor clerk", hindi: "डिस्ट्रीब्यूटर क्लर्क", does: "Approve incoming orders by voice." },
  { roleId: "officer", title: "Health officer", hindi: "स्वास्थ्य अधिकारी", does: "See the ward signal; approve ASHA visit lists." },
  { roleId: "asha", title: "ASHA worker", hindi: "आशा कार्यकर्ता", does: "Report your visits back by voice." },
];

const PRIMARY = new Set<RoleId>(ROLES.map((r) => r.roleId));

export function Login() {
  useDocumentTitle("Sign in");
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const { theme, toggle } = useTheme();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (user) return <Navigate to={next ?? user.home} replace />;

  const submit = (e: FormEvent): void => {
    e.preventDefault();
    const u = signIn(email, password);
    if (!u) {
      setError("That email and password don't match. Check them, or pick a seat above.");
      return;
    }
    setError(null);
    navigate(next ?? u.home, { replace: true });
  };

  const seat = (a: DemoUser): void => {
    const u = signIn(a.email, a.password);
    if (u) navigate(next ?? u.home, { replace: true });
  };

  const others = ACCOUNTS.filter((a) => !PRIMARY.has(a.roleId));

  return (
    <div className="reg">
      <header className="reg-cover">
        <div className="reg-cover-in">
          <Link to="/" className="reg-brand">
            EarlyRx
          </Link>
          <button
            type="button"
            onClick={toggle}
            aria-label="Switch theme"
            aria-pressed={theme === "dark"}
            className="reg-theme"
          >
            {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
          </button>
        </div>
      </header>

      <main id="main" className="reg-page">
        <section aria-labelledby="demo-h">
          <h1 id="demo-h">Who are you?</h1>
          <p lang="hi" className="reg-sub reg-deva">आप कौन हैं?</p>
          <p className="reg-lede">
            Pick a seat. Each one opens that person&apos;s workspace. This is a demo sign-in: no password needed, and the
            orders are simulated.
          </p>
          <ul className="reg-entries">
            {ROLES.map((r, i) => {
              const a = ACCOUNTS.find((x) => x.roleId === r.roleId);
              if (!a) return null;
              return (
                <li key={a.email}>
                  <button
                    type="button"
                    onClick={() => seat(a)}
                    aria-label={`Sign in as ${a.name}, ${a.roleLabel}`}
                    className="reg-entry"
                  >
                    <span className="reg-no" aria-hidden="true">
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <span className="reg-what">
                      <b>{r.title}</b>
                      <span lang="hi" className="reg-deva">
                        {r.hindi}
                      </span>
                      <span className="reg-who">
                        {r.does} <em>Signs in as {a.name}.</em>
                      </span>
                    </span>
                    <span className="reg-box" aria-hidden="true">
                      <Check size={20} strokeWidth={3} />
                    </span>
                    <span className="reg-stamp" aria-hidden="true">
                      Open
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        {others.length > 0 && (
          <section className="reg-others" aria-labelledby="others-h">
            <h2 id="others-h">Other seats</h2>
            <ul>
              {others.map((a) => (
                <li key={a.email}>
                  <button type="button" onClick={() => seat(a)} aria-label={`Sign in as ${a.name}, ${a.roleLabel}`} className="reg-tab">
                    {a.name}
                    <small>{a.roleLabel}</small>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <details className="reg-fold" open={Boolean(error) || undefined}>
          <summary>
            Sign in with email
            <span>
              for the same demo accounts, password <code>{DEMO_PASSWORD}</code>
            </span>
          </summary>
          <form onSubmit={submit} noValidate className="reg-form">
            {error && (
              <p role="alert" className="reg-error">
                {error}
              </p>
            )}
            <label>
              Email
              <input
                type="email"
                name="email"
                autoComplete="username"
                inputMode="email"
                value={email}
                aria-invalid={error ? true : undefined}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="clerk@saikrupa.demo"
              />
            </label>
            <label>
              Password
              <input
                type="password"
                name="password"
                autoComplete="current-password"
                value={password}
                aria-invalid={error ? true : undefined}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button type="submit" className="reg-submit">
              Sign in
            </button>
          </form>
        </details>

        <p className="reg-foot">
          A sandbox: simulated orders, demo sign-in. <Link to="/">What is EarlyRx?</Link>
        </p>
      </main>
    </div>
  );
}
