import { forwardRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import { cx, daysSince, fmtShortDate, plural } from "../../lib/format";
import { useRefData } from "../../lib/refdata";
import type { Alert } from "../../types";
import { AlertStatusChip, LevelBadge, PinChip } from "../ui/Badge";
import { buttonClass } from "../ui/Button";
import { ConfidenceMeter } from "../ui/ConfidenceMeter";
import { LiveCounted } from "./CountedLine";
import { MeterBar } from "./Layout";

export function alertTitle(alert: Alert, groupLabel: (id: string) => string, areaOf: (pin: string) => string): string {
  const label = alert.group_label || groupLabel(alert.group);
  return `${label}: ${alert.pins.map(areaOf).join(", ")}`;
}

interface Props {
  alert: Alert;
  selected: boolean;
  asOf?: string;
  /** Top of the ratio bar's scale. Pass the same value to every card in a list so their bars compare. */
  ratioMax?: number;
  onHover: (alertId: string | null) => void;
}

export const AlertCard = forwardRef<HTMLLIElement, Props>(function AlertCard({ alert, selected, asOf, ratioMax, onHover }, ref) {
  const { groupLabel, areaOf } = useRefData();
  const navigate = useNavigate();
  const href = `/officer/alert/${encodeURIComponent(alert.alert_id)}`;
  const days = daysSince(alert.started, asOf);

  return (
    <li
      ref={ref}
      onMouseEnter={() => onHover(alert.alert_id)}
      onMouseLeave={() => onHover(null)}
      onFocusCapture={() => onHover(alert.alert_id)}
      onBlurCapture={() => onHover(null)}
      onClick={(e) => {
        if (!(e.target as HTMLElement).closest("a,button")) navigate(href);
      }}
      className={cx("card-link cursor-pointer space-y-2 md:p-4", selected && "border-accent shadow-2 ring-2 ring-accent")}
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="min-w-0 text-h3">{alertTitle(alert, groupLabel, areaOf)}</h3>
        <LevelBadge level={alert.level} />
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {alert.pins.map((p) => (
          <PinChip key={p} pin={p} />
        ))}
        <AlertStatusChip status={alert.status} />
        <Link to={href} className={buttonClass("secondary", "sm", "ml-auto")} aria-label={`Open alert: ${alertTitle(alert, groupLabel, areaOf)}`}>
          Open alert
        </Link>
      </div>
      <div className="flex items-center gap-3 text-sm">
        <span className="shrink-0">
          <span className="mono text-lg font-semibold">{alert.ratio.toFixed(1)}x</span> normal, last 3 days.
        </span>
        {/* The tick is 1x normal; the fill is today's orders on the same scale. */}
        <MeterBar
          value={alert.ratio}
          max={ratioMax ?? Math.max(3, Math.ceil(alert.ratio))}
          mark={1}
          tone={alert.level === "alert" ? "bg-alert" : "bg-watch"}
          className="min-w-0 flex-1"
        />
      </div>
      <LiveCounted alertId={alert.alert_id} refreshKey={`${alert.ratio}|${alert.breadth}|${alert.confidence}`} />
      <p className="m-0 text-sm text-muted">
        About {Math.round(alert.breadth * 100)}% of chemists in these pin codes are ordering above normal. Orders above normal since {fmtShortDate(alert.started)} (
        {plural(days, "day")}).
      </p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <ConfidenceMeter value={alert.confidence} label={`Confidence for ${alertTitle(alert, groupLabel, areaOf)}`} width="w-[120px]" />
        <span className="text-sm text-muted">ASHA reports: <span className="mono">{alert.asha_reports}</span></span>
      </div>
    </li>
  );
});
