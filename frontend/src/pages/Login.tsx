import { ArrowRight, Moon, Sun } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Button } from "../components/ui/Button";
import { Logo } from "../components/ui/Pulse";
import { ACCOUNTS, DEMO_PASSWORD, initials, safeNext } from "../lib/auth";
import { useAuth } from "../lib/AuthContext";
import { useDocumentTitle } from "../lib/hooks";
import { useTheme } from "../lib/theme";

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

  // "Switch seat" in the account menu opens /login?switch=1: the picker shows even while signed in, and picking a
  // seat replaces the current one (signIn overwrites the session), so changing role needs no sign-out first.
  const switching = params.get("switch") === "1";
  if (user && !switching) return <Navigate to={next ?? user.home} replace />;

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

  const seat = (a: (typeof ACCOUNTS)[number]): void => {
    const u = signIn(a.email, a.password);
    if (u) navigate(next ?? u.home, { replace: true });
  };

  return (
    <div className="min-h-dvh bg-bg md:grid md:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
      <aside className="flex flex-col bg-shell px-5 py-5 text-shellFg md:min-h-dvh md:px-10 md:py-8">
        <div className="flex items-center justify-between">
          <Logo onDark />
          <button
            type="button"
            onClick={toggle}
            aria-label="Switch theme"
            aria-pressed={theme === "dark"}
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-shellMuted hover:bg-shellActive hover:text-shellFg"
          >
            {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
          </button>
        </div>
        <div className="hidden flex-1 flex-col justify-center md:flex">
          <p className="m-0 font-display text-display font-semibold leading-[0.95]">
            Speak the order.
            <br />
            <span className="text-[#C9BDFB]">Catch the outbreak.</span>
          </p>
          <p lang="hi" className="m-0 mt-4 text-xl text-shellMuted">बोलकर ऑर्डर, बीमारी की जल्दी पहचान</p>
        </div>
        <p className="m-0 mt-2 text-sm text-shellMuted md:mt-0">
          A sandbox: simulated orders, demo sign-in. <Link to="/" className="font-semibold text-shellFg underline underline-offset-4">What is EarlyRx?</Link>
        </p>
      </aside>

      <main id="main" className="mx-auto w-full max-w-2xl px-4 py-8 md:px-10 md:py-12">
        <section aria-labelledby="demo-h">
          <h1 id="demo-h" className="m-0 text-h1">Pick a seat</h1>
          <p className="m-0 mt-1 text-muted">
            Each one opens that person&apos;s workspace. No password needed for the demo.
            {user && switching && (
              <>
                {" "}You are in {user.name}&apos;s seat now. <Link to={user.home} className="font-semibold text-accentText">Stay there</Link>
              </>
            )}
          </p>
          <ul className="m-0 mt-5 grid list-none gap-2 p-0 sm:grid-cols-2">
            {ACCOUNTS.map((a) => (
              <li key={a.email}>
                <button
                  type="button"
                  onClick={() => seat(a)}
                  aria-label={`Sign in as ${a.name}, ${a.roleLabel}`}
                  className="group flex h-full min-h-[4.5rem] w-full items-center gap-3 rounded-lg border border-border bg-surface px-4 py-3 text-left transition-colors hover:border-accent hover:bg-accentSoft"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border-[3px] border-double border-accent font-display text-sm font-semibold text-accentText" aria-hidden="true">
                    {initials(a.name)}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-semibold">{a.name}</span>
                    <span className="block text-sm leading-snug text-muted">{a.roleLabel}</span>
                  </span>
                  <ArrowRight size={18} className="shrink-0 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-accentText" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </section>

        <details className="evidence-fold mt-8" open={Boolean(error) || undefined}>
          <summary>Sign in with email<span>for the same demo accounts, password {DEMO_PASSWORD}</span></summary>
          <form onSubmit={submit} noValidate className="space-y-4 pt-2">
            {error && (
              <p role="alert" className="panel-error m-0 text-sm">
                {error}
              </p>
            )}
            <label className="block text-sm font-medium">
              Email
              <input
                className="input mt-1"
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
            <label className="block text-sm font-medium">
              Password
              <input
                className="input mt-1"
                type="password"
                name="password"
                autoComplete="current-password"
                value={password}
                aria-invalid={error ? true : undefined}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <Button type="submit" className="w-full sm:w-auto">
              Sign in
            </Button>
          </form>
        </details>
        <p className="mt-8 text-sm text-muted">
          <Link to="/privacy" className="font-semibold text-accentText">Privacy and terms</Link>
        </p>
      </main>
    </div>
  );
}
