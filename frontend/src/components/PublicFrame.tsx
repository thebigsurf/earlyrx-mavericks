import { ArrowLeft } from "lucide-react";
import { Link, Outlet } from "react-router-dom";
import { useAuth } from "../lib/AuthContext";
import { Shell } from "./Shell";
import { Logo } from "./ui/Pulse";

/** Pages anyone may read (About, a wrong link) get the app's shell when signed in and a plain header when not, so a
 * visitor from the landing page is never bounced to the sign-in page for reading about the product. */
export function PublicOrShell() {
  const { user } = useAuth();
  if (user) return <Shell />;
  return (
    <div className="min-h-dvh bg-bg">
      <div className="bg-shell text-shellFg">
        <header className="mx-auto flex h-16 max-w-[1180px] items-center justify-between gap-3 px-4 md:px-6">
          <Link to="/" aria-label="EarlyRx home" className="rounded-md">
            <Logo onDark />
          </Link>
          <nav aria-label="Site" className="flex items-center gap-1">
            <Link to="/" className="inline-flex min-h-11 items-center gap-1 rounded-md px-3 text-[0.9375rem] text-shellMuted hover:text-shellFg">
              <ArrowLeft size={16} aria-hidden="true" /> Home
            </Link>
            <Link to="/login" className="inline-flex min-h-11 items-center rounded-md border border-white/30 px-3 text-[0.9375rem] font-semibold text-shellFg hover:bg-white/10">
              Try the demo
            </Link>
          </nav>
        </header>
      </div>
      <main id="main">
        <Outlet />
      </main>
    </div>
  );
}
