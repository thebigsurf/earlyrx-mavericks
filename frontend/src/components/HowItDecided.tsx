import { Route } from "lucide-react";
import { cx } from "../lib/format";
import type { OrderLine } from "../types";

const DOT: Record<string, string> = { matched: "bg-confHigh", uncertain: "bg-confUnc", unknown: "bg-confUnk" };

/** The reader in plain words, never a raw code like "offline-rules". */
export function readerName(model: string | undefined): string {
  if (!model || model === "offline-rules") return "EarlyRx's own rules (no AI call)";
  if (model === "repeat-last-order") return "your last order";
  if (model.startsWith("offline")) return "a pre-recorded demo reading";
  return model;
}

/** What a line is called in the panel: the matched product, else the words that were heard. */
export function lineName(l: OrderLine): string {
  return l.brand ?? `“${l.raw_text}”`;
}

/**
 * "How EarlyRx decided": the steps the backend actually took for this order (reader, catalogue check, guards and
 * fallbacks), then each line's match, runner-up and confidence sum. Closed by default so the clerk's screen stays calm.
 */
export function HowItDecided({ decided, lines, className }: { decided?: string[]; lines: OrderLine[]; className?: string }) {
  const traced = lines.filter((l) => l.how && l.how.length > 0);
  if (!decided?.length && traced.length === 0) return null;
  return (
    <details className={cx("group rounded-lg border border-border bg-surface", className)} data-testid="how-it-decided">
      <summary className="flex min-h-11 cursor-pointer items-center gap-2 px-4 text-sm font-semibold">
        <Route size={16} aria-hidden="true" />
        How EarlyRx decided this order
      </summary>
      <div className="space-y-4 border-t border-border p-4">
        {decided && decided.length > 0 && (
          <ol className="m-0 list-decimal space-y-1 pl-5 text-sm">
            {decided.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        )}
        {traced.length > 0 && (
          <ul className="m-0 list-none space-y-3 p-0">
            {traced.map((l, i) => (
              <li key={`${l.raw_text}-${i}`} className="space-y-1">
                <p className="m-0 flex items-center gap-2 text-sm font-semibold">
                  <span className={cx("inline-block size-2.5 shrink-0 rounded-full", DOT[l.status] ?? "bg-muted")} aria-hidden="true" />
                  {lineName(l)}
                  <span className="mono text-xs font-normal text-muted">{Math.round(l.confidence * 100)}%</span>
                  <span className="sr-only">{l.status === "matched" ? "green" : l.status === "uncertain" ? "to check" : "not in the catalogue"}</span>
                </p>
                <ul className="m-0 list-disc space-y-0.5 pl-9 text-sm text-muted">
                  {l.how!.map((h) => (
                    <li key={h}>{h}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}
