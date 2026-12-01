import { Link } from "react-router-dom";
import { cx } from "../../lib/format";

/** The one brand motif: a thin line with a single ECG blip. */
export function PulseLine({ className, width = 64 }: { className?: string; width?: number }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 64 24"
      width={width}
      height={(width / 64) * 24}
      className={cx("text-accent", className)}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M0 12 H18 L22 4 L27 20 L31 12 H64" />
    </svg>
  );
}

/** The mark: a round inked stamp with Rx in it. */
export function StampMark({ size = 30, className }: { size?: number; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 32 32" width={size} height={size} className={className}>
      <circle cx="16" cy="16" r="15" fill="currentColor" />
      <circle cx="16" cy="16" r="11.5" fill="none" stroke="var(--mark-ink, #fff)" strokeWidth="1.5" />
      <text x="16" y="21.6" textAnchor="middle" fontFamily="Khand, sans-serif" fontWeight="600" fontSize="15" fill="var(--mark-ink, #fff)">
        Rx
      </text>
    </svg>
  );
}

export function Logo({ tagline = false, onDark = false, compact = false, to = "/" }: { tagline?: boolean; onDark?: boolean; compact?: boolean; to?: string }) {
  return (
    <Link to={to} aria-label={to === "/" ? "EarlyRx home" : "My workspace home"} className="inline-flex shrink-0 items-center gap-2 rounded-md">
      <StampMark
        size={compact ? 28 : 32}
        className={onDark ? "text-shellFg [--mark-ink:var(--shell)]" : "text-accent [--mark-ink:var(--accent-fg)]"}
      />
      <span className="flex flex-col leading-none">
        <span className={cx("font-display font-semibold tracking-[0.01em]", compact ? "text-[1.375rem]" : "text-[1.625rem]", onDark ? "text-shellFg" : "text-text")}>
          Early<span className={onDark ? "text-shellMuted" : "text-accentText"}>Rx</span>
        </span>
        {tagline && (
          <span lang="hi" className="mt-1 text-sm text-muted">
            बीमारी की जल्दी पहचान
          </span>
        )}
      </span>
    </Link>
  );
}
