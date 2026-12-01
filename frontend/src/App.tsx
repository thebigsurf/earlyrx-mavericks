import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Skeleton } from "./components/ui/States";
import { ToastProvider } from "./components/ui/Toast";
import { HomeRedirect, RequireAuth, RequireWorkspace } from "./components/Guards";
import { AuthProvider } from "./lib/AuthContext";
import { RefDataProvider } from "./lib/refdata";
import { About } from "./pages/About";
import { Landing } from "./pages/Landing";
import { Login } from "./pages/Login";
import { NotFoundPage } from "./pages/NotFoundPage";

// Leaflet is heavy, so the officer screens load only when someone opens them.
const Officer = lazy(() => import("./pages/Officer").then((m) => ({ default: m.Officer })));
const AlertDetail = lazy(() => import("./pages/AlertDetail").then((m) => ({ default: m.AlertDetail })));
const Chemist = lazy(() => import("./pages/Chemist").then((m) => ({ default: m.Chemist })));
const Patient = lazy(() => import("./pages/Patient").then((m) => ({ default: m.Patient })));
const PublicAlerts = lazy(() => import("./pages/PublicAlerts").then((m) => ({ default: m.PublicAlerts })));
const Counter = lazy(() => import("./pages/Counter").then((m) => ({ default: m.Counter })));
const Inbox = lazy(() => import("./pages/Inbox").then((m) => ({ default: m.Inbox })));
const Radar = lazy(() => import("./pages/Radar").then((m) => ({ default: m.Radar })));
const FieldNotes = lazy(() => import("./pages/FieldNotes").then((m) => ({ default: m.FieldNotes })));
const AshaFlow = lazy(() => import("./pages/Asha").then((m) => ({ default: m.AshaFlow })));

function PageFallback() {
  return (
    <div aria-busy="true" className="mx-auto max-w-[1440px] space-y-4 p-6">
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <RefDataProvider>
        <ToastProvider>
          <Suspense fallback={<PageFallback />}>
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/login" element={<Login />} />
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
                  </Route>
                  <Route element={<RequireWorkspace workspace="officer" />}>
                    <Route path="/officer" element={<Officer />} />
                    <Route path="/officer/alert/:id" element={<AlertDetail />} />
                  </Route>
                  <Route element={<RequireWorkspace workspace="asha" />}>
                    <Route path="/asha" element={<AshaFlow />} />
                  </Route>
                  <Route path="/about" element={<About />} />
                  <Route path="*" element={<NotFoundPage />} />
                </Route>
              </Route>
            </Routes>
          </Suspense>
        </ToastProvider>
      </RefDataProvider>
    </AuthProvider>
  );
}
