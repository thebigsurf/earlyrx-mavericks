import { Check, Clock, X } from "lucide-react";
import { cx } from "../../lib/format";
import type { TimeStep, Timeliness } from "../../types";

const STATUS: Record<TimeStep["status"], { word: string; tone: string; border?: string }> = {
  met: { word: "On target", tone: "text-normal", border: "border-border" },
  missed: { word: "Over target", tone: "text-alert", border: "border-alert" },
  running: { word: "In progress", tone: "text-text", border: "border-accent" },
  late: { word: "Over target, still open", tone: "text-alert", border: "border-alert" },
  waiting: { word: "Not started", tone: "text-muted", border: "border-border" },
};

export function days(n: number | null): string {
  if (n === null) return "–";
  if (n < 1) return n === 0 ? "same day" : `${Math.round(n * 24)} h`;
  return `${n % 1 === 0 ? n : n.toFixed(1)} day${n === 1 ? "" : "s"}`;
}

function Icon({ status }: { status: TimeStep["status"] }) {
  if (status === "met") return <Check size={14} aria-hidden="true" />;
  if (status === "missed" || status === "late") return <X size={14} aria-hidden="true" />;
  return <Clock size={14} aria-hidden="true" />;
}

/**
 * The 7-1-7 target (detect within 7 days of emergence, notify within 1 day, start the response within 7), the
 * yardstick WHO and many national programmes use. Each leg shows its time against the target.
 */
export function TimelinessStrip({ timeliness }: { timeliness: Timeliness }) {
  return (
    <section aria-labelledby="t717-h" className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="t717-h" className="m-0 text-h3">7-1-7 timeliness</h2>
        <p className="m-0 text-sm text-muted">Target: detect in 7 days, notify in 1, respond in 7.</p>
      </div>
      <ol className="m-0 grid list-none rounded-lg border border-border bg-surface p-0 md:grid-cols-3 md:divide-x md:divide-border [&>li+li]:border-t [&>li+li]:border-border md:[&>li+li]:border-t-0">
        {timeliness.steps.map((s) => {
          const st = STATUS[s.status];
          return (
            <li key={s.key} className="flex items-baseline justify-between gap-3 px-4 py-2.5 text-sm" title={`From ${s.start} to ${s.end}`}>
              <span>
                <span className="font-semibold">{s.label}</span>{" "}
                <span className="mono text-base">{s.status === "waiting" ? "–" : days(s.days)}</span>
                <span className="text-muted"> / {s.target_days}</span>
              </span>
              <span className={cx("inline-flex items-center gap-1 font-semibold", st.tone)}>
                <Icon status={s.status} />
                {st.word}
              </span>
            </li>
          );
        })}
      </ol>
      <p className="m-0 text-xs text-muted">Detection is counted on the order data&apos;s dates; notify and respond on the clock.</p>
    </section>
  );
}
