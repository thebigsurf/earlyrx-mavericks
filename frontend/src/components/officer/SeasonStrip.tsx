import type { SeasonContext } from "../../types";

const MONTHS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/**
 * Twelve bars: how many outbreaks of this kind Maharashtra reported in each calendar month in the real IDSP record.
 * The alert's own month is highlighted, so an officer sees at once whether this rise is in season or out of it.
 */
export function SeasonStrip({ season, label }: { season: SeasonContext; label: string }) {
  const top = Math.max(1, ...season.by_month);
  const now = season.by_month[season.month - 1] ?? 0;
  const share = season.total ? Math.round((now / season.total) * 100) : 0;
  return (
    <section aria-labelledby="season-h" className="card space-y-3">
      <div className="space-y-1">
        <h2 id="season-h" className="text-h3">Is this the season for it?</h2>
        <p className="m-0 text-sm text-muted">
          {season.total} real {label.toLowerCase()} outbreak reports to IDSP in Maharashtra, {season.years}, by month.{" "}
          {MONTH_NAMES[season.month - 1]} had {now} ({share}%), so a rise now is {season.busy ? "in season" : "out of season and more worth checking"}.
        </p>
      </div>
      <div className="flex h-24 items-end gap-1" aria-hidden="true">
        {season.by_month.map((n, i) => (
          <div key={i} className="flex h-full flex-1 flex-col items-center justify-end gap-1">
            <div
              className={`w-full rounded-sm ${i === season.month - 1 ? "bg-accent" : "bg-border"}`}
              style={{ height: `${Math.max(4, (n / top) * 100)}%` }}
            />
            <span className={`text-xs ${i === season.month - 1 ? "font-semibold" : "text-muted"}`}>{MONTHS[i]}</span>
          </div>
        ))}
      </div>
      {/* A table ignores the 1px clip of sr-only and would stretch the page, so the wrapper carries it. */}
      <div className="sr-only">
        <table>
          <caption>Outbreak reports by month</caption>
          <tbody>
            {season.by_month.map((n, i) => (
              <tr key={i}><th scope="row">{MONTH_NAMES[i]}</th><td>{n}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="m-0 text-xs text-muted">Source: {season.source}. Real public data; the order counts above are simulated.</p>
    </section>
  );
}
