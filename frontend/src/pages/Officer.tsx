import { CheckCircle2, Info, List, ListOrdered, Map as MapIcon, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { AlertCard } from "../components/officer/AlertCard";
import AlertMap from "../components/officer/AlertMap";
import { Badge } from "../components/ui/Badge";
import { EmptyState, ErrorPanel, Skeleton } from "../components/ui/States";
import { cx, fmtDate, LEVEL_RANK } from "../lib/format";
import { toApiError, useAsync, useDocumentTitle, useMediaQuery, usePolling } from "../lib/hooks";
import { useRefData } from "../lib/refdata";
import type { Alert, AlertStatus, AshaVisit } from "../types";

const HINT_KEY = "earlyrx.confirmHintDismissed";

function hintDismissed(): boolean {
  try {
    return window.sessionStorage.getItem(HINT_KEY) === "1";
  } catch {
    return false;
  }
}

type StatusFilter = AlertStatus | "all" | "active";

const FILTERS: Array<[StatusFilter, string]> = [
  ["active", "Needs action"],
  ["open", "Open"],
  ["confirmed", "Confirmed"],
  ["dismissed", "Dismissed"],
  ["all", "All"],
];

function VisitNext() {
  const { ashas, areaOf } = useRefData();
  const visits = useAsync(
    async (signal) => {
      const settled = await Promise.allSettled(ashas.map((a) => api.ashaVisits(a.asha_id, signal)));
      const merged = new Map<string, AshaVisit>();
      for (const r of settled) {
        if (r.status !== "fulfilled") continue;
        for (const v of r.value) if (!merged.has(v.locality_id)) merged.set(v.locality_id, v);
      }
      return [...merged.values()].sort((a, b) => (b.approved_at ?? "").localeCompare(a.approved_at ?? "") || a.priority - b.priority);
    },
    [ashas.length],
  );
  usePolling(visits.reload, 20000);

  if (visits.data && visits.data.length === 0 && !visits.error) {
    return (
      <p className="m-0 flex items-center gap-2 text-sm text-muted">
        <ListOrdered size={16} aria-hidden="true" className="shrink-0" />
        No ASHA visit list approved yet. Open an alert below and approve its drafted list.
      </p>
    );
  }

  return (
    <section aria-labelledby="visit-next-h" className="card shrink-0 space-y-2 md:py-4">
      <h2 id="visit-next-h" className="flex items-center gap-2 text-h3">
        <ListOrdered size={18} aria-hidden="true" /> Visit next <span lang="hi" className="font-normal text-muted">/ अगली जगह</span>
      </h2>
      {visits.loading && !visits.data ? (
        <Skeleton className="h-16 w-full" />
      ) : visits.error ? (
        <p className="m-0 text-sm text-muted">We could not load the visit list. It will retry on its own.</p>
      ) : (visits.data ?? []).length === 0 ? (
        <p className="m-0 text-sm text-muted">No visit list yet. Open an alert and approve one.</p>
      ) : (
        <ol tabIndex={0} aria-labelledby="visit-next-h" className="m-0 max-h-44 list-none space-y-2 overflow-y-auto p-0 pr-1">
          {(visits.data ?? []).slice(0, 8).map((v, i) => (
            <li key={v.locality_id} className="flex items-start gap-3 text-sm">
              <span className="mono flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accentSoft text-accentText" aria-hidden="true">
                {i + 1}
              </span>
              <span className="min-w-0 flex-1">
                <span className="font-semibold">{v.name}</span>{" "}
                <span className="text-muted">
                  {v.pin ? areaOf(v.pin) : ""} · {v.landmark}
                </span>
                {v.reason && <span className="block text-muted">{v.reason}</span>}
              </span>
              {v.reported ? <Badge className="bg-normalBg text-normal">Reported</Badge> : <Badge className="border border-borderStrong text-text">Waiting</Badge>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function Officer() {
  useDocumentTitle("Map and alerts");
  const { pincodes, groups, chemists } = useRefData();
  const signal = useAsync((s) => api.signal(30, s), []);
  const alerts = useAsync((s) => api.alerts(s), []);
  const lg = useMediaQuery("(min-width: 1024px)");
  const [view, setView] = useState<"list" | "map">("list");
  const [filter, setFilter] = useState<StatusFilter>("active");
  const [group, setGroup] = useState("all");
  const [selectedPin, setSelectedPin] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [pulsePins, setPulsePins] = useState<Set<string>>(new Set());
  const prev = useRef(new Map<string, number>());
  const cardRefs = useRef(new Map<string, HTMLLIElement>());

  usePolling(alerts.reload, 20000);

  // One subtle pulse on the circles of any alert whose confidence just changed.
  useEffect(() => {
    if (!alerts.data) return;
    const changed = new Set<string>();
    for (const a of alerts.data) {
      const before = prev.current.get(a.alert_id);
      if (before !== undefined && Math.abs(before - a.confidence) > 0.001) a.pins.forEach((p) => changed.add(p));
      prev.current.set(a.alert_id, a.confidence);
    }
    if (changed.size === 0) return;
    setPulsePins(changed);
    const id = window.setTimeout(() => setPulsePins(new Set()), 900);
    return () => window.clearTimeout(id);
  }, [alerts.data]);

  const shown = useMemo<Alert[]>(() => {
    const all = alerts.data ?? [];
    return all
      .filter((a) => filter === "all" || (filter === "active" ? a.status !== "dismissed" : a.status === filter))
      // A confirmed alert is the one to act on first, so it leads rather than leaving the list.
      .sort(
        (a, b) =>
          Number(b.status === "confirmed") - Number(a.status === "confirmed") ||
          LEVEL_RANK[b.level] - LEVEL_RANK[a.level] ||
          b.confidence - a.confidence,
      );
  }, [alerts.data, filter]);

  // One scale for every card's ratio bar, so a 6x alert draws longer than a 3x one.
  const ratioMax = Math.max(3, ...shown.map((a) => Math.ceil(a.ratio)));

  const selectedAlertId = useMemo(() => {
    if (hovered) return hovered;
    if (!selectedPin) return null;
    const cands = shown.filter((a) => a.pins.includes(selectedPin));
    return (group === "all" ? cands[0] : cands.find((a) => a.group === group) ?? cands[0])?.alert_id ?? null;
  }, [hovered, selectedPin, shown, group]);

  const highlightPin = useMemo(() => {
    const a = (alerts.data ?? []).find((x) => x.alert_id === selectedAlertId);
    return a?.pins[0] ?? selectedPin;
  }, [alerts.data, selectedAlertId, selectedPin]);

  const onSelectPin = (pin: string): void => {
    setSelectedPin(pin);
    const target = shown.find((a) => a.pins.includes(pin));
    if (target) cardRefs.current.get(target.alert_id)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    if (!lg) setView("list");
  };

  const openCount = (alerts.data ?? []).filter((a) => a.status === "open").length;
  const confirmedCount = (alerts.data ?? []).filter((a) => a.status === "confirmed").length;
  const [hintGone, setHintGone] = useState(hintDismissed);
  const showHint = !hintGone && alerts.data !== undefined && confirmedCount === 0;
  const dismissHint = (): void => {
    setHintGone(true);
    try {
      window.sessionStorage.setItem(HINT_KEY, "1");
    } catch {
      /* the hint just comes back next visit */
    }
  };
  const showMap = lg || view === "map";
  const showList = lg || view === "list";

  return (
    <div className="mx-auto flex max-w-[1440px] flex-col gap-3 px-4 py-4 md:px-6 lg:h-[calc(100dvh-var(--shell-h))] lg:min-h-[600px] xl:px-8">
      <h1 className="sr-only">Map and alerts</h1>
      {showHint && (
        <p role="note" className="m-0 flex items-start gap-2 rounded-lg border border-border bg-sunken px-3 py-1 text-sm">
          <Info size={16} aria-hidden="true" className="mt-3 shrink-0 text-muted" />
          <span className="flex-1 py-2">Two ASHA voice reports from different ASHAs confirm an alert. Try it as sunita@asha.demo.</span>
          <button type="button" onClick={dismissHint} aria-label="Dismiss this hint" className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full hover:bg-surface">
            <X size={16} aria-hidden="true" />
          </button>
        </p>
      )}
      <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <div>
          <h2 className="m-0 text-h2">Illness signals from chemist orders</h2>
          <p className="m-0 text-sm text-muted">Demo data frozen at {signal.data ? fmtDate(signal.data.as_of) : "…"}</p>
        </div>
        <dl className="m-0 flex flex-wrap gap-2 text-sm">
          {(
            [
              [alerts.data ? String(openCount) : "…", "open", openCount > 0 ? "text-alert" : "text-text"],
              [alerts.data ? String(confirmedCount) : "…", "confirmed by ASHAs", "text-text"],
              [String(chemists.length), "chemists on the map", "text-text"],
            ] as const
          ).map(([n, label, tone]) => (
            <div key={label} className="flex items-baseline gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5">
              <dd className={cx("mono m-0 text-h3 leading-none", tone)}>{n}</dd>
              <dt className="text-muted">{label}</dt>
            </div>
          ))}
        </dl>
      </header>

      {!lg && (
        <div role="radiogroup" aria-label="Show list or map" className="inline-flex self-start rounded-lg bg-sunken p-1">
          {([["list", "List", List], ["map", "Map", MapIcon]] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={view === id}
              onClick={() => setView(id)}
              className={cx("inline-flex min-h-11 items-center gap-1.5 rounded-md px-4 text-sm font-medium", view === id ? "bg-surface shadow-1" : "text-muted")}
            >
              <Icon size={16} aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      )}

      <div className="grid gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:grid-rows-[minmax(0,1fr)]">
        {showMap && (
          <div className="h-[45dvh] min-h-[320px] lg:h-full lg:min-h-0">
            {pincodes.length === 0 && signal.loading ? (
              <Skeleton className="h-full w-full" />
            ) : (
              <AlertMap
                className="h-full"
                pincodes={pincodes}
                cells={signal.data?.cells ?? []}
                group={group}
                groups={groups}
                selectedPin={highlightPin ?? null}
                pulsePins={pulsePins}
                onSelectPin={onSelectPin}
                onGroupChange={setGroup}
              />
            )}
          </div>
        )}

        {showList && (
          <div className="flex min-h-0 flex-col gap-3 lg:h-full">
            <VisitNext />
            <section aria-labelledby="alerts-h" className="flex min-h-0 flex-1 flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="alerts-h" className="text-h3">
                  Alerts <span lang="hi" className="font-normal text-muted">/ चेतावनियाँ</span>{" "}
                  <span className="mono text-sm text-muted">({shown.length})</span>
                </h2>
                <div role="radiogroup" aria-label="Filter alerts" className="flex flex-wrap gap-1.5">
                  {FILTERS.map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      role="radio"
                      aria-checked={filter === id}
                      onClick={() => setFilter(id)}
                      className={cx(
                        "min-h-11 rounded-full px-3 text-sm font-medium lg:min-h-9 lg:px-2.5",
                        filter === id ? "bg-accent text-accentFg" : "border border-borderStrong bg-surface hover:bg-sunken",
                      )}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {alerts.loading && !alerts.data ? (
                <div aria-busy="true" className="space-y-3 lg:min-h-0 lg:flex-1 lg:overflow-hidden">
                  {[0, 1, 2].map((i) => (
                    <Skeleton key={i} className="h-32 w-full" />
                  ))}
                </div>
              ) : alerts.error && !alerts.data ? (
                <ErrorPanel error={toApiError(alerts.error)} message="We could not load the alerts." onRetry={alerts.reload} />
              ) : shown.length === 0 ? (
                <EmptyState
                  icon={CheckCircle2}
                  title={filter === "open" || filter === "active" ? "No alerts" : "Nothing in this filter"}
                  body={filter === "open" || filter === "active" ? "All areas look normal today." : "Try another filter."}
                />
              ) : (
                <ul className="m-0 list-none space-y-2 p-0 lg:min-h-60 lg:flex-1 lg:overflow-y-auto lg:p-1">
                  {shown.map((a) => (
                    <AlertCard
                      key={a.alert_id}
                      ref={(el) => {
                        if (el) cardRefs.current.set(a.alert_id, el);
                        else cardRefs.current.delete(a.alert_id);
                      }}
                      alert={a}
                      selected={selectedAlertId === a.alert_id}
                      asOf={signal.data?.as_of}
                      ratioMax={ratioMax}
                      onHover={(id) => {
                        setHovered(id);
                        if (id) setSelectedPin(null);
                      }}
                    />
                  ))}
                </ul>
              )}
              {signal.data && (
                <p className="m-0 text-xs text-muted">{signal.data.note ?? "Simulated history for demo."}</p>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
