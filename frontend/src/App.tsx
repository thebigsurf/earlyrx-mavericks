import { Component, lazy, Suspense, useEffect, type ReactNode } from "react";
import { Route, Routes, useParams } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Skeleton } from "./components/ui/States";
import { ToastProvider } from "./components/ui/Toast";
import { HomeRedirect, RequireAuth, RequireWorkspace } from "./components/Guards";
import { PublicOrShell } from "./components/PublicFrame";
import { AuthProvider } from "./lib/AuthContext";
import { RefDataProvider } from "./lib/refdata";
import { About } from "./pages/About";
import { Landing } from "./pages/Landing";
import { Login } from "./pages/Login";
import { NotFoundPage } from "./pages/NotFoundPage";
import { Privacy } from "./pages/Privacy";

// Leaflet is heavy, so the officer screens load only when someone opens them.
const PAGES = {
  officer: () => import("./pages/Officer"),
  alert: () => import("./pages/AlertDetail"),
  chemist: () => import("./pages/Chemist"),
  inbox: () => import("./pages/Inbox"),
  radar: () => import("./pages/Radar"),
  field: () => import("./pages/FieldNotes"),
  asha: () => import("./pages/Asha"),
  counter: () => import("./pages/Counter"),
  patient: () => import("./pages/Patient"),
  publicAlerts: () => import("./pages/PublicAlerts"),
};
const Officer = lazy(() => PAGES.officer().then((m) => ({ default: m.Officer })));
const AlertDetail = lazy(() => PAGES.alert().then((m) => ({ default: m.AlertDetail })));
const Chemist = lazy(() => PAGES.chemist().then((m) => ({ default: m.Chemist })));
const Inbox = lazy(() => PAGES.inbox().then((m) => ({ default: m.Inbox })));
const Radar = lazy(() => PAGES.radar().then((m) => ({ default: m.Radar })));
const FieldNotes = lazy(() => PAGES.field().then((m) => ({ default: m.FieldNotes })));
const AshaFlow = lazy(() => PAGES.asha().then((m) => ({ default: m.AshaFlow })));
const Counter = lazy(() => PAGES.counter().then((m) => ({ default: m.Counter })));
const Patient = lazy(() => PAGES.patient().then((m) => ({ default: m.Patient })));
const PublicAlerts = lazy(() => PAGES.publicAlerts().then((m) => ({ default: m.PublicAlerts })));

/** Fetch every workspace page once the first screen is up, so a page opens even after the network has dropped. */
function usePagesWarm(): void {
  useEffect(() => {
    const id = window.setTimeout(() => {
      for (const load of Object.values(PAGES)) void load().catch(() => undefined);
    }, 1500);
    return () => window.clearTimeout(id);
  }, []);
}

/** One alert's page keeps nothing from another's: its explanation, approvals and data all start again. */
function AlertPage() {
  const { id } = useParams();
  return <AlertDetail key={id} />;
}

/** A page whose code could not be fetched (the network dropped) says so and offers a reload, not a blank screen. */
class PageBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }
  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="mx-auto max-w-xl space-y-3 px-4 py-12 text-text">
        <h1 className="m-0 text-h2">This page could not open</h1>
        <p className="m-0 text-muted">The network dropped while it was loading. Nothing you sent or saved is lost.</p>
        <button type="button" onClick={() => window.location.reload()} className="min-h-11 rounded-md bg-accent px-4 font-semibold text-accentFg">
          Reload
        </button>
        {/* A crash that happens on every load of this URL would make Reload a dead end; this always leaves it. */}
        <a href="/" className="ml-4 inline-flex min-h-11 items-center font-semibold text-accentText underline">
          Back to the start
        </a>
      </div>
    );
  }
}

function PageFallback() {
  return (
    <div aria-busy="true" className="mx-auto max-w-[1440px] space-y-4 p-6">
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

export function App() {
  usePagesWarm();
  return (
    <AuthProvider>
      <RefDataProvider>
        <ToastProvider>
          <PageBoundary>
          <Suspense fallback={<PageFallback />}>
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/login" element={<Login />} />
              <Route path="/privacy" element={<Privacy />} />
              <Route path="/patient" element={<Patient />} />
              <Route path="/alerts" element={<PublicAlerts />} />
              <Route element={<RequireAuth />}>
                <Route element={<Shell />}>
                  <Route path="/app" element={<HomeRedirect />} />
                  <Route element={<RequireWorkspace workspace="chemist" />}>
                    <Route path="/chemist" element={<Chemist />} />
                    <Route path="/chemist/counter" element={<Counter />} />
                  </Route>
                  <Route element={<RequireWorkspace workspace="distributor" />}>
                    <Route path="/distributor" element={<Inbox />} />
                    <Route path="/distributor/inbox" element={<Inbox />} />
                    <Route path="/distributor/radar" element={<Radar />} />
                    <Route path="/distributor/field" element={<FieldNotes />} />
                    <Route path="/distributor/alert/:id" element={<AlertPage />} />
                  </Route>
                  <Route element={<RequireWorkspace workspace="officer" />}>
                    <Route path="/officer" element={<Officer />} />
                    <Route path="/officer/alert/:id" element={<AlertPage />} />
                  </Route>
                  <Route element={<RequireWorkspace workspace="asha" />}>
                    <Route path="/asha" element={<AshaFlow />} />
                  </Route>
                </Route>
              </Route>
              <Route element={<PublicOrShell />}>
                <Route path="/about" element={<About />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Routes>
          </Suspense>
          </PageBoundary>
        </ToastProvider>
      </RefDataProvider>
    </AuthProvider>
  );
}
