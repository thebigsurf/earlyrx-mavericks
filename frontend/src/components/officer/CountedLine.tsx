import { Plus } from "lucide-react";
import { api } from "../../api";
import { cx } from "../../lib/format";
import { countedText, type Counted } from "../../lib/counted";
import { useAsync, usePolling } from "../../lib/hooks";

const SHOWN = 3;

/** The lines live orders added to an alert. Renders nothing when there are none. */
export function CountedLines({ counted, className }: { counted: Counted | null; className?: string }) {
  const lines = counted?.lines ?? [];
  if (lines.length === 0) return null;
  const more = lines.length - SHOWN;
  return (
    <ul aria-label="Added by live orders" className={cx("m-0 flex list-none flex-wrap gap-2 p-0", className)}>
      {lines.slice(0, SHOWN).map((ln) => (
        <li
          key={`${ln.pin}-${ln.sku_id}`}
          className="inline-flex items-center gap-1.5 rounded-md border border-accent bg-accentSoft px-2 py-1 text-sm font-semibold text-accentText"
        >
          <Plus size={14} aria-hidden="true" />
          {countedText(ln)}
        </li>
      ))}
      {more > 0 && <li className="self-center text-sm text-muted">and {more} more</li>}
    </ul>
  );
}

/**
 * Fetches what live orders added to this alert. `refreshKey` changes whenever the alert's numbers change, so the
 * line updates in the same poll as the card; its own 20 s poll covers the rest.
 */
export function LiveCounted({ alertId, refreshKey, className }: { alertId: string; refreshKey: string; className?: string }) {
  const q = useAsync((signal) => api.counted(alertId, signal), [alertId, refreshKey]);
  usePolling(q.reload, 20000);
  return <CountedLines counted={q.data} className={className} />;
}
