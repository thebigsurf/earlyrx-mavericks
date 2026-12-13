import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { cx } from "../../lib/format";

type Tone = "alert" | "watch" | "normal" | "accent" | "muted";

const FILL: Record<Tone, string> = {
  alert: "bg-alert",
  watch: "bg-watch",
  normal: "bg-normal",
  accent: "bg-accent",
  muted: "bg-borderStrong",
};

const INK: Record<Tone, string> = {
  alert: "text-alert",
  watch: "text-watch",
  normal: "text-normal",
  accent: "text-accentText",
  muted: "text-text",
};

/** A small horizontal bar for a number the page already shows as text beside it. Decorative: the text carries the value. */
export function Bar({ value, max, tone = "accent", className }: { value: number; max: number; tone?: Tone; className?: string }) {
  const share = max > 0 && Number.isFinite(value) ? Math.max(0, Math.min(1, value / max)) : 0;
  return (
    <span aria-hidden="true" className={cx("block h-1.5 overflow-hidden rounded-full bg-sunken", className)}>
      <span className={cx("block h-full rounded-full", FILL[tone])} style={{ width: `${Math.max(share * 100, value > 0 ? 4 : 0)}%` }} />
    </span>
  );
}

/** One bar split into shares of a total, e.g. matched / to check / not found. Decorative. */
export function SplitBar({ parts, className }: { parts: Array<{ value: number; className: string }>; className?: string }) {
  const total = parts.reduce((n, p) => n + Math.max(0, p.value), 0);
  if (total <= 0) return null;
  return (
    <span aria-hidden="true" className={cx("flex h-1.5 gap-0.5 overflow-hidden rounded-full", className)}>
      {parts.map((p, i) => (p.value > 0 ? <span key={i} className={cx("block h-full", p.className)} style={{ width: `${(p.value / total) * 100}%` }} /> : null))}
    </span>
  );
}

/** A headline number with its label; `sub` is one short line under it. */
export function StatTile({ label, value, sub, tone = "muted", children }: { label: string; value: ReactNode; sub?: ReactNode; tone?: Tone; children?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-lg border border-border bg-surface px-3 py-2">
      <p className="label-xs m-0 leading-tight">{label}</p>
      <p className={cx("mono m-0 text-2xl font-semibold leading-tight", INK[tone])}>{value}</p>
      {sub && <p className="m-0 text-xs leading-snug text-muted">{sub}</p>}
      {children}
    </div>
  );
}

const CLAMP = { 2: "line-clamp-2", 3: "line-clamp-3", 4: "line-clamp-4" } as const;

/** Long text held to a few lines, with a button to show all of it. The button only appears when something is cut off. */
export function ClampText({ children, lines = 2, lang, moreLabel = "Show full message", lessLabel = "Show less", className }: {
  children: ReactNode;
  lines?: 2 | 3 | 4;
  lang?: string;
  moreLabel?: string;
  lessLabel?: string;
  className?: string;
}) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [cut, setCut] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || open) return;
    const measure = (): void => setCut(el.scrollHeight > el.clientHeight + 1);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [open, children]);

  return (
    <div className="min-w-0">
      <div ref={ref} id={id} lang={lang} className={cx(className, !open && CLAMP[lines])}>
        {children}
      </div>
      {(cut || open) && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className="inline-flex min-h-10 items-center text-sm font-semibold text-accentText underline"
        >
          {open ? lessLabel : moreLabel}
        </button>
      )}
    </div>
  );
}
