import { ChevronDown, ClipboardCopy, PackageX, Radar as RadarIcon, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { GroupChip, LevelBadge, PinChip } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState, ErrorPanel, Skeleton } from "../components/ui/States";
import { Sparkline } from "../components/ui/Sparkline";
import { useToast } from "../components/ui/Toast";
import { Bar, StatTile } from "../components/inbox/Layout";
import { cx, fmtDate, LEVEL_RANK, plural, ratioText } from "../lib/format";
import { coverText } from "../lib/extended";
import { toApiError, useAsync, useDocumentTitle, useMediaQuery } from "../lib/hooks";
import { useRefData } from "../lib/refdata";
import type { Cell, Level, RadarItem, Stockout } from "../types";

type Sort = "urgency" | "rise" | "area";

function levelOf(item: RadarItem): Level {
  return item.level ?? "alert";
}

function sortItems(items: RadarItem[], sort: Sort): RadarItem[] {
  const copy = [...items];
  if (sort === "area") return copy.sort((a, b) => a.area.localeCompare(b.area) || a.group.localeCompare(b.group));
  if (sort === "rise") return copy.sort((a, b) => b.ratio - a.ratio);
  return copy.sort((a, b) => LEVEL_RANK[levelOf(b)] - LEVEL_RANK[levelOf(a)] || b.ratio - a.ratio);
}

interface CardProps {
  item: RadarItem;
  rank: number;
  cell: Cell | undefined;
  /** Phone layout: the card can fold away its chart and stock list. */
  collapsible: boolean;
  open: boolean;
  onToggle: () => void;
}

/** The cover chip already says "0 days of cover", so the reason doesn't open with it again. */
function reasonText(reason: string, chipShown: boolean): string {
  if (!chipShown) return reason;
  const rest = reason.replace(/^[\d.]+ days? of cover,\s*/i, "");
  return rest === reason ? reason : rest.charAt(0).toUpperCase() + rest.slice(1);
}

function RadarCard({ item, rank, cell, collapsible, open, onToggle }: CardProps) {
  const { groupById, catalogue } = useRefData();
  const toast = useToast();
  const [all, setAll] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const group = groupById(item.group);
  const groupLabel = item.group_label || group?.label || item.group;
  const level = levelOf(item);
  const skus = all ? item.skus : item.skus.slice(0, 3);
  const unitOf = (id: string): string => catalogue.find((c) => c.sku_id === id)?.unit ?? "unit";
  const maxQty = Math.max(0, ...item.skus.map((s) => s.suggested_qty));

  const copy = async (): Promise<void> => {
    const chosen = picked.size > 0 ? item.skus.filter((s) => picked.has(s.sku_id)) : item.skus;
    const text = [
      `Reorder list: ${groupLabel} rising in ${item.area} (${item.pin}), ${ratioText(item.ratio)} normal`,
      ...chosen.map((s) => `- ${s.brand}: ${s.suggested_qty} ${unitOf(s.sku_id)}s`),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      toast.show("success", "Reorder list copied");
    } catch {
      toast.show("error", "Could not copy. Select the list and copy it by hand.");
    }
  };

  const label = cell
    ? `${groupLabel} orders in ${item.area} over the last 30 days: today ${Math.round(cell.today)} units, normal ${Math.round(cell.baseline)}.`
    : "";

  return (
    <article className="card flex flex-col gap-3" aria-labelledby={`radar-${item.pin}-${item.group}`}>
      <header className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="mono pt-1 text-sm text-muted" aria-label={`Rank ${rank}`}>{rank}</span>
          <div>
            <h2 id={`radar-${item.pin}-${item.group}`} className="text-h3">{item.area}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <PinChip pin={item.pin} />
              <GroupChip label={groupLabel} labelHi={group?.label_hi} color={group?.color_hint} />
            </div>
          </div>
        </div>
        <LevelBadge level={level} />
      </header>

      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <p className="m-0 flex items-baseline gap-2">
          <span className="mono text-num-lg">{ratioText(item.ratio)}</span>
          <span className="text-muted">normal</span>
        </p>
        <p className="m-0 text-sm text-muted">{plural(item.chemists_affected, "chemist")} ordering above normal</p>
      </div>

      {collapsible && (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={`radar-body-${item.pin}-${item.group}`}
          className="inline-flex min-h-11 w-full items-center justify-between gap-2 rounded-lg bg-sunken px-3 text-sm font-semibold"
        >
          {open ? "Hide chart and stock" : "Show chart and stock"}
          <ChevronDown size={16} aria-hidden="true" className={cx(open && "rotate-180")} />
        </button>
      )}

      <div id={`radar-body-${item.pin}-${item.group}`} hidden={collapsible && !open} className={cx(collapsible && !open ? "hidden" : "flex flex-col gap-3")}>
      {cell ? <Sparkline series={cell.series} level={level} label={label} /> : <p className="m-0 text-sm text-muted">No chart for this area yet.</p>}

      <div>
        <h3 className="label-xs mb-1">Suggested stock</h3>
        {item.skus.length === 0 ? (
          <p className="m-0 text-sm text-muted">No stock suggestion for this group yet.</p>
        ) : (
          <ul className="m-0 list-none space-y-1 p-0">
            {skus.map((s) => (
              <li key={s.sku_id} className="flex items-start gap-2">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center">
                <input
                  type="checkbox"
                  id={`pick-${item.pin}-${item.group}-${s.sku_id}`}
                  checked={picked.has(s.sku_id)}
                  onChange={(e) =>
                    setPicked((cur) => {
                      const next = new Set(cur);
                      if (e.target.checked) next.add(s.sku_id);
                      else next.delete(s.sku_id);
                      return next;
                    })
                  }
                  className="h-5 w-5 cursor-pointer accent-[var(--accent)]"
                />
                </span>
                <label htmlFor={`pick-${item.pin}-${item.group}-${s.sku_id}`} className="min-w-0 flex-1 cursor-pointer py-1.5">
                  <span className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <span className="flex flex-wrap items-center gap-x-2">
                      <span className="font-semibold">{s.brand}</span>
                      {coverText(s.days_of_cover) && (
                        <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${(s.days_of_cover ?? 1) <= 3 ? "bg-alertBg text-alert" : "bg-sunken text-text"}`}>
                          {coverText(s.days_of_cover)}
                        </span>
                      )}
                    </span>
                    <span className="mono shrink-0 text-sm">
                      +{s.suggested_qty} {unitOf(s.sku_id)}s
                    </span>
                  </span>
                  <Bar value={s.suggested_qty} max={maxQty} tone={level === "alert" ? "alert" : level === "watch" ? "watch" : "accent"} className="my-1" />
                  <span className="block text-sm text-muted">{reasonText(s.reason, Boolean(coverText(s.days_of_cover)))}</span>
                  <span className="sr-only">Add to my reorder list</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        {item.skus.length > 3 && (
          <Button variant="ghost" size="md" className="mt-1" onClick={() => setAll((v) => !v)} aria-expanded={all} icon={<ChevronDown size={14} aria-hidden="true" className={cx(all && "rotate-180")} />}>
            {all ? "Show fewer" : `Show all ${item.skus.length}`}
          </Button>
        )}
      </div>

      </div>

      <footer className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2">
        {item.alert_id ? (
          <Link to={`/distributor/alert/${encodeURIComponent(item.alert_id)}`} className="inline-flex min-h-11 max-w-full items-center font-semibold text-accentText underline">
            Why is this rising?
          </Link>
        ) : (
          <span className="text-sm text-muted">No alert for this area.</span>
        )}
        <Button variant="secondary" size="md" icon={<ClipboardCopy size={14} aria-hidden="true" />} onClick={() => void copy()} disabled={item.skus.length === 0}>
          Copy reorder list
        </Button>
      </footer>
    </article>
  );
}

function StockoutsPanel({ rows }: { rows: Stockout[] }) {
  const { groupLabel, areaOf } = useRefData();
  const [all, setAll] = useState(false);
  const sorted = [...rows].sort((a, b) => b.chemists - a.chemists || b.qty_wanted - a.qty_wanted);
  const shown = all ? sorted : sorted.slice(0, 5);
  const maxChemists = Math.max(0, ...sorted.map((r) => r.chemists));
  const maxWanted = Math.max(0, ...sorted.map((r) => r.qty_wanted));
  return (
    <section aria-labelledby="so-h" className="card min-w-0 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <PackageX size={20} strokeWidth={1.75} aria-hidden="true" className="text-alert" />
        <h2 id="so-h" className="text-h3">
          Asked for, not available <span className="font-normal text-muted">last 14 days</span>
        </h2>
        <span className="rounded-full bg-watchBg px-2 py-0.5 text-xs font-semibold text-watch">Simulated history</span>
      </div>
      <p className="m-0 text-sm text-muted">Chemists asked for these and the order could not be filled in full. Reorder these first.</p>
      <details className="group text-sm text-muted">
        <summary className="inline-flex min-h-10 cursor-pointer list-none items-center gap-1 font-semibold text-accentText [&::-webkit-details-marker]:hidden">
          What does cover mean?
          <ChevronDown size={14} aria-hidden="true" className="group-open:rotate-180" />
        </summary>
        <p className="m-0">Cover is days of stock left at today&apos;s pace.</p>
      </details>
      <div className={cx("overflow-x-auto", all && "max-h-[28rem] overflow-y-auto")} tabIndex={0} role="region" aria-label="Stock-outs table, scrolls sideways">
        <table className="w-full text-left text-sm sm:min-w-[38rem]">
          <caption className="sr-only">Medicines chemists asked for that were not available, last 14 days</caption>
          <thead>
            <tr className="text-muted">
              <th scope="col" className="py-1 pr-3 font-medium">Medicine</th>
              <th scope="col" className="hidden sm:table-cell px-3 py-1 font-medium">Group</th>
              <th scope="col" className="px-3 py-1 text-right font-medium">Chemists</th>
              <th scope="col" className="hidden sm:table-cell px-3 py-1 text-right font-medium">Units wanted</th>
              <th scope="col" className="px-3 py-1 text-right font-medium">Cover</th>
              <th scope="col" className="hidden sm:table-cell py-1 pl-3 font-medium">Pin codes</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.sku_id} className="border-t border-border">
                <th scope="row" className="py-2 pr-3 font-semibold">{r.brand}</th>
                <td className="hidden sm:table-cell px-3 py-2">{groupLabel(r.group)}</td>
                <td className="mono px-3 py-2 text-right">
                  {r.chemists}
                  <Bar value={r.chemists} max={maxChemists} tone="alert" className="ml-auto mt-1 w-16" />
                </td>
                <td className="hidden sm:table-cell mono px-3 py-2 text-right">
                  {r.qty_wanted}
                  <Bar value={r.qty_wanted} max={maxWanted} tone="watch" className="ml-auto mt-1 w-16" />
                </td>
                <td className="mono px-3 py-2 text-right">{r.days_of_cover === null || r.days_of_cover === undefined ? "n/a" : `${r.days_of_cover} d`}</td>
                <td className="hidden sm:table-cell py-2 pl-3">
                  {r.pins.slice(0, 3).map((p) => areaOf(String(p))).join(", ")}
                  {r.pins.length > 3 ? ` +${r.pins.length - 3}` : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sorted.length > 5 && (
        <Button variant="ghost" size="sm" onClick={() => setAll((v) => !v)} aria-expanded={all}>
          {all ? "Show fewer" : `Show all ${sorted.length}`}
        </Button>
      )}
    </section>
  );
}

export function Radar() {
  useDocumentTitle("Stock radar");
  const { groups } = useRefData();
  const radar = useAsync((s) => api.radar(s), []);
  const signal = useAsync((s) => api.signal(30, s), []);
  const health = useAsync((sig) => api.health(sig), []);
  const stockQ = useAsync((s) => api.stockouts(14, s), []);
  const stockouts = stockQ.data ?? [];
  const [sort, setSort] = useState<Sort>("urgency");
  const [filter, setFilter] = useState<Set<string>>(new Set());
  const phone = useMediaQuery("(max-width: 639px)");
  const desk = useMediaQuery("(min-width: 1024px)");
  const [openKey, setOpenKey] = useState<string | null>(null);

  const cells = useMemo(() => new Map((signal.data?.cells ?? []).map((c) => [`${c.pin}|${c.group}`, c])), [signal.data]);
  const items = useMemo(() => {
    const all = radar.data ?? [];
    const shown = filter.size === 0 ? all : all.filter((i) => filter.has(i.group));
    return sortItems(shown, sort);
  }, [radar.data, filter, sort]);

  const alertAreas = (radar.data ?? []).filter((i) => levelOf(i) === "alert").length;
  const watchAreas = (radar.data ?? []).filter((i) => levelOf(i) === "watch").length;
  const present = new Set((radar.data ?? []).map((i) => i.group));
  const suppressed = signal.data?.suppressed ?? [];
  const { areaOf, groupLabel } = useRefData();
  const keyOf = (i: RadarItem): string => `${i.pin}-${i.group}`;
  // Desk: a ranked list on the left, one area's chart and stock on the right. The first row shows until another is picked.
  const shownKey = items.some((i) => keyOf(i) === openKey) ? openKey : items[0] ? keyOf(items[0]) : null;
  const maxRatio = Math.max(0, ...(radar.data ?? []).map((i) => i.ratio));
  const top = [...(radar.data ?? [])].sort((a, b) => b.ratio - a.ratio)[0];

  const toggle = (id: string): void =>
    setFilter((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="mx-auto max-w-[1440px] space-y-3 px-4 py-4 md:px-6 xl:px-8">
      <header className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h1 className="text-h2">
          Stock radar <span lang="hi" className="text-muted">/ स्टॉक रडार</span>
        </h1>
        <p className="m-0 text-sm text-muted">Medicine groups rising in your area compared with normal. Simulated history for demo.</p>
      </header>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6" aria-live="polite">
        <StatTile label="Pin codes on alert" value={alertAreas} tone="alert" />
        <StatTile label="Pin codes on watch" value={watchAreas} tone="watch" />
        {top && (
          <StatTile label="Biggest rise" value={ratioText(top.ratio)} sub={`${top.area} · ${top.group_label || groupLabel(top.group)}`}>
            <span className="sr-only">times normal</span>
          </StatTile>
        )}
        {stockQ.data && <StatTile label="Asked for, not available" value={stockouts.length} sub="medicines, last 14 days" />}
        {signal.data && <StatTile label="Ignored single-shop spikes" value={suppressed.length} tone="normal" sub="no alert raised" />}
        {signal.data && (
          <StatTile
            label="Data as of"
            value={<span className="text-lg">{fmtDate(signal.data.as_of)}</span>}
            sub={health.data?.demo_day ? `demo day ${fmtDate(health.data.demo_day)}` : undefined}
          />
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label="Filter by medicine group" className="flex flex-wrap gap-2">
          {groups
            .filter((g) => present.has(g.id))
            .map((g) => (
              <button
                key={g.id}
                type="button"
                aria-pressed={filter.has(g.id)}
                onClick={() => toggle(g.id)}
                className={cx(
                  "min-h-11 rounded-full px-3 text-sm font-medium",
                  filter.has(g.id) ? "bg-accent text-accentFg" : "border border-borderStrong bg-surface hover:bg-sunken",
                )}
              >
                {g.label} <span lang="hi" className="opacity-80">{g.label_hi}</span>
              </button>
            ))}
        </div>
        <label className="flex items-center gap-2 text-sm font-medium">
          Sort by
          <select className="input w-auto" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="urgency">Urgency</option>
            <option value="rise">Biggest rise</option>
            <option value="area">Area name</option>
          </select>
        </label>
      </div>


      {radar.loading && !radar.data ? (
        <div aria-busy="true" className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-80 w-full" />
          ))}
        </div>
      ) : radar.error ? (
        <ErrorPanel error={toApiError(radar.error)} message="We could not load the stock radar." onRetry={radar.reload} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={RadarIcon}
          title={filter.size > 0 ? "Nothing rising in these groups" : "Nothing is rising right now"}
          body={filter.size > 0 ? "Clear the group filter to see every area." : "We check every time an order is approved."}
          action={filter.size > 0 ? <Button variant="secondary" onClick={() => setFilter(new Set())}>Clear filter</Button> : undefined}
        />
      ) : (
        <div className="grid gap-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)] lg:items-start">
          {desk && (
            <section aria-labelledby="rising-h" className="min-w-0 rounded-lg border border-border bg-surface">
              <h2 id="rising-h" className="label-xs m-0 flex items-center justify-between border-b border-border px-4 py-2">
                <span>Rising areas</span>
                <span className="mono">{items.length}</span>
              </h2>
              <ul className="m-0 max-h-[min(36rem,calc(100dvh-17rem))] min-h-[10rem] list-none overflow-y-auto p-0" aria-label="Rising areas, pick one to see its chart and stock">
                {items.map((item, i) => {
                  const key = keyOf(item);
                  const level = levelOf(item);
                  const selected = key === shownKey;
                  return (
                    <li key={key} className="border-b border-border last:border-b-0">
                      <button
                        type="button"
                        aria-current={selected ? "true" : undefined}
                        onClick={() => setOpenKey(key)}
                        className={cx(
                          "relative grid min-h-[3.5rem] w-full grid-cols-[1.5rem_minmax(0,1.3fr)_minmax(0,1fr)_auto] items-center gap-x-3 px-4 py-1.5 text-left hover:bg-sunken",
                          selected && "bg-accentSoft hover:bg-accentSoft",
                        )}
                      >
                        {selected && <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] bg-accent" />}
                        <span className="mono text-sm text-muted" aria-label={`Rank ${i + 1}`}>{i + 1}</span>
                        <span className="min-w-0">
                          <span className="block truncate font-semibold">{item.area}</span>
                          <span className="block truncate text-sm text-muted">
                            <span className="mono">{item.pin}</span> · {item.group_label || groupLabel(item.group)}
                          </span>
                        </span>
                        <span className="min-w-0">
                          <span className="flex items-baseline justify-between gap-2 text-sm">
                            <span><span className="mono text-base font-semibold">{ratioText(item.ratio)}</span> normal</span>
                            <span className="text-muted">{plural(item.chemists_affected, "chemist")}</span>
                          </span>
                          <Bar value={item.ratio} max={maxRatio} tone={level === "alert" ? "alert" : level === "watch" ? "watch" : "normal"} className="mt-1" />
                        </span>
                        <LevelBadge level={level} />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
          <ul className="m-0 grid min-w-0 list-none grid-cols-1 gap-3 p-0 sm:grid-cols-2 lg:grid-cols-1">
            {items.map((item, i) => {
              const key = keyOf(item);
              // On phones one card is open at a time; the first is open until another is chosen. On a desk only the picked area's card shows.
              const open = !phone || (openKey ?? (items[0] ? keyOf(items[0]) : "")) === key;
              return (
                <li key={key} className={cx(desk && key !== shownKey ? "hidden" : "flex")}>
                  <div className="w-full">
                    <RadarCard item={item} rank={i + 1} cell={cells.get(`${item.pin}|${item.group}`)}
                      collapsible={phone} open={open} onToggle={() => setOpenKey(open ? "" : key)} />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="grid gap-3">
      {stockouts.length > 0 && <StockoutsPanel rows={stockouts} />}

      {suppressed.length > 0 && (
        <details className="card group min-w-0 md:py-3">
          <summary className="flex min-h-11 cursor-pointer items-center gap-2 font-semibold">
            <ShieldCheck size={18} aria-hidden="true" className="text-normal" />
            Ignored: single-shop spikes ({suppressed.length})
            <ChevronDown size={16} aria-hidden="true" className="ml-auto group-open:rotate-180" />
          </summary>
          <p className="mt-2 text-sm text-muted">High volume from very few shops is not a wider rise, so EarlyRx did not raise an alert.</p>
          <ul className="m-0 mt-3 max-h-80 list-none space-y-2 overflow-y-auto p-0">
            {suppressed.map((s) => (
              <li key={`${s.pin}-${s.group}`} className="rounded-md bg-sunken p-3 text-sm">
                <p className="m-0 flex flex-wrap items-center gap-2 font-semibold">
                  {areaOf(s.pin)} <PinChip pin={s.pin} /> {groupLabel(s.group)} <LevelBadge level="normal" />
                </p>
                <p className="m-0 mt-1">{s.why || `${ratioText(s.ratio)} normal, but only ${Math.round(s.breadth * 100)}% of shops moved.`}</p>
                <p className="m-0 mt-1 text-muted">Not a wider rise, so no alert was raised.</p>
              </li>
            ))}
          </ul>
        </details>
      )}
      </div>
    </div>
  );
}
