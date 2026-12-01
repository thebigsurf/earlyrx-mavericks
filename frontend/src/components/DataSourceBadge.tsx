import { Database, FlaskConical } from "lucide-react";
import { api } from "../api";
import { cx } from "../lib/format";
import { useAsync } from "../lib/hooks";

/**
 * Says what the screen runs on: real open data, real plus simulated, or simulated. Read from the data folder's
 * sources.json, so swapping in a real dataset changes this label without touching the UI.
 */
export function DataSourceBadge({ hindi, onDark, compact }: { hindi?: boolean; onDark?: boolean; compact?: boolean }) {
  const { data } = useAsync((s) => api.dataSources(s), []);
  const overall = data?.overall ?? "simulated";
  const label = data?.label ?? "Simulated data";
  const real = (data?.files ?? []).filter((f) => f.kind !== "simulated");
  const simulated = (data?.files ?? []).filter((f) => f.kind === "simulated");
  const title = [
    real.length ? `Real: ${real.map((f) => `${f.file}${f.source ? ` (${f.source}${f.license ? `, ${f.license}` : ""})` : ""}`).join("; ")}` : "",
    simulated.length ? `Simulated: ${simulated.map((f) => f.file).join(", ")}. No real patients or people.` : "",
  ].filter(Boolean).join(" ");
  const Icon = overall === "simulated" ? FlaskConical : Database;

  return (
    <div
      role="region"
      aria-label="Data source notice"
      title={title || "All data on this screen is simulated. No real patients or people."}
      className={cx(
        "inline-flex min-h-7 items-center gap-1.5 whitespace-nowrap rounded-md text-[0.8125rem] font-medium",
        onDark ? "text-shellMuted" : overall === "real" ? "border border-accent bg-accentSoft px-2.5 text-accentText" : "border border-watch bg-watchBg px-2.5 text-watch",
      )}
    >
      <Icon size={15} strokeWidth={1.75} aria-hidden="true" className="shrink-0" />
      {hindi && overall === "simulated" ? (
        <span lang="hi">डेमो डेटा</span>
      ) : (
        <span className={compact ? "sr-only" : undefined}>{label}</span>
      )}
    </div>
  );
}
