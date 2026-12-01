import { Lock } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ACCOUNTS, DEMO_PASSWORD, DEMO_SEAT_EMAIL, guardDecision, type Workspace } from "../lib/auth";
import { readStored, writeStored } from "../lib/format";
import { useAuth } from "../lib/AuthContext";
import { useDocumentTitle } from "../lib/hooks";
import { Button, ButtonLink } from "./ui/Button";
import { EmptyState } from "./ui/States";

/** A deep link opened with nobody signed in (a judge pasting /officer/alert/... from the README) enters the demo
 * seat, the same as the landing page's buttons. Falls back to /login only if that seat cannot be used.
 * Only a cold arrival is auto-seated: signing out mid-session goes to the role chooser instead. */
export function RequireAuth() {
  const { user, signIn } = useAuth();
  const loc = useLocation();
  const signedOut = guardDecision(user, null) === "login";
  const [failed, setFailed] = useState(false);
  const cold = useRef(signedOut);
  useEffect(() => {
    if (!signedOut || !cold.current) return;
    cold.current = false;
    if (!readStored("earlyrx.chemist")) writeStored("earlyrx.chemist", "CH020");
    if (!readStored("fs-asha")) writeStored("fs-asha", "ASHA01");
    if (!signIn(DEMO_SEAT_EMAIL, DEMO_PASSWORD)) setFailed(true);
  }, [signedOut, signIn]);
  if (signedOut && failed) {
    const next = loc.pathname + loc.search;
    return <Navigate to={next && next !== "/" ? `/login?next=${encodeURIComponent(next)}` : "/login"} replace />;
  }
  if (signedOut && !cold.current) return <Navigate to="/login" replace />;
  if (signedOut) return null;
  cold.current = false;
  return <Outlet />;
}

/** A role opening another role's screen (the chemist's "See it at the distributor", the officer's "Open the ASHA
 * screen") gets a one-tap switch to that seat, so the demo's hand-offs never dead-end. */
export function RequireWorkspace({ workspace }: { workspace: Workspace }) {
  const { user } = useAuth();
  const decision = guardDecision(user, workspace);
  if (decision === "login") return <Navigate to="/login" replace />;
  if (decision === "forbidden") return <ForbiddenWorkspace home={user?.home ?? "/"} workspace={workspace} />;
  return <Outlet />;
}

function ForbiddenWorkspace({ home, workspace }: { home: string; workspace: Workspace }) {
  useDocumentTitle("Switch seat");
  const { signIn } = useAuth();
  const seat = ACCOUNTS.find((a) => a.roleId !== "founder" && a.workspaces.includes(workspace));
  return (
    <div className="mx-auto max-w-xl px-4 py-12">
      <h1 className="sr-only">This screen belongs to another seat</h1>
      <EmptyState
        icon={Lock}
        title={seat ? `This is ${seat.name}'s screen` : "You don't have access to this workspace"}
        body={
          seat
            ? `It belongs to the ${seat.roleLabel.toLowerCase()} at ${seat.org}. Switch seats to see it as they do.`
            : "Your account is set up for a different workspace. Go back to your own home screen."
        }
        action={
          <div className="flex flex-wrap justify-center gap-3">
            {seat && (
              <Button onClick={() => signIn(seat.email, seat.password)}>Switch to {seat.name}</Button>
            )}
            <ButtonLink to={home} variant={seat ? "secondary" : undefined}>Go to my home</ButtonLink>
          </div>
        }
      />
    </div>
  );
}

/** "/app" sends each person to their own home screen. */
export function HomeRedirect() {
  const { user } = useAuth();
  return <Navigate to={user?.home ?? "/login"} replace />;
}
