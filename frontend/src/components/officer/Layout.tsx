import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { cx } from "../../lib/format";

export interface TabDef<T extends string> {
  id: T;
  label: string;
  /** Short count shown after the label, e.g. "1/3". */
  badge?: string;
}

export const tabDomId = (base: string, id: string): string => `${base}-tab-${id}`;
export const panelDomId = (base: string, id: string): string => `${base}-panel-${id}`;

interface TabStripProps<T extends string> {
  base: string;
  label: string;
  tabs: Array<TabDef<T>>;
  active: T;
  onChange: (id: T) => void;
}

/** A tab strip with roving focus: Left/Right/Home/End move between tabs, Tab moves into the open panel. */
export function TabStrip<T extends string>({ base, label, tabs, active, onChange }: TabStripProps<T>) {
  const refs = useRef(new Map<string, HTMLButtonElement>());
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    const i = tabs.findIndex((t) => t.id === active);
    const n = tabs.length;
    const j = e.key === "ArrowRight" ? (i + 1) % n : e.key === "ArrowLeft" ? (i - 1 + n) % n : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : -1;
    if (j < 0) return;
    e.preventDefault();
    onChange(tabs[j].id);
    refs.current.get(tabs[j].id)?.focus();
  };
  return (
    <div role="tablist" aria-label={label} onKeyDown={onKeyDown} className="flex gap-1 overflow-x-auto rounded-lg bg-sunken p-1">
      {tabs.map((t) => {
        const on = t.id === active;
        return (
          <button
            key={t.id}
            ref={(el) => {
              if (el) refs.current.set(t.id, el);
              else refs.current.delete(t.id);
            }}
            type="button"
            role="tab"
            id={tabDomId(base, t.id)}
            aria-selected={on}
            aria-controls={panelDomId(base, t.id)}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(t.id)}
            className={cx(
              "inline-flex min-h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-md px-3 text-sm font-semibold",
              on ? "bg-surface text-text shadow-1" : "text-muted hover:text-text",
            )}
          >
            {t.label}
            {t.badge && <span className={cx("mono rounded px-1.5 text-xs", on ? "bg-accentSoft text-accentText" : "bg-surface text-text")}>{t.badge}</span>}
          </button>
        );
      })}
    </div>
  );
}

/**
 * One tab panel. It stays mounted and is hidden with the `hidden` attribute, so state inside it survives a tab switch.
 * Keep layout classes on the children: a display utility on this element would beat `hidden`.
 */
export function TabPanel({ base, id, active, children }: { base: string; id: string; active: boolean; children: ReactNode }) {
  return (
    <div role="tabpanel" id={panelDomId(base, id)} aria-labelledby={tabDomId(base, id)} hidden={!active} tabIndex={-1} className="outline-none">
      {children}
    </div>
  );
}

/**
 * A horizontal bar for one value on a 0..max scale, with an optional reference tick (for example 1x normal, or a target).
 * Decorative: the caller always prints the number next to it.
 */
export function MeterBar({ value, max, mark, tone = "bg-accent", className }: { value: number; max: number; mark?: number; tone?: string; className?: string }) {
  const pos = (v: number): string => `${Math.min(100, Math.max(0, (v / (max || 1)) * 100))}%`;
  return (
    <div aria-hidden="true" className={cx("relative h-2 rounded-full bg-border", className)}>
      <div className={cx("absolute inset-y-0 left-0 rounded-full", tone)} style={{ width: pos(value) }} />
      {mark !== undefined && <div className="absolute -inset-y-1 w-0.5 rounded-full bg-text" style={{ left: pos(mark) }} />}
    </div>
  );
}

interface StatTileProps {
  label: ReactNode;
  value: ReactNode;
  valueClass?: string;
  /** One short line under the value. */
  sub?: ReactNode;
  /** A bar or other small drawing between the value and the sub line. */
  children?: ReactNode;
}

/** One number with its label. Renders a dt/dd pair, so put the tiles inside a <dl>. */
export function StatTile({ label, value, valueClass, sub, children }: StatTileProps) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-sunken px-3 py-2">
      <dt className="label-xs">{label}</dt>
      <dd className={cx("mono m-0 text-h3 leading-none", valueClass)}>{value}</dd>
      {children}
      {sub && <dd className="m-0 text-xs text-muted">{sub}</dd>}
    </div>
  );
}

/** Shows the first `cap` children and a "Show all N" button for the rest. */
export function Capped({ items, cap = 6, className, as: As = "ul" }: { items: ReactNode[]; cap?: number; className?: string; as?: "ul" | "ol" }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, cap);
  return (
    <>
      <As className={className}>{shown}</As>
      {items.length > cap && (
        <button type="button" aria-expanded={all} onClick={() => setAll((v) => !v)} className="min-h-9 text-sm font-semibold text-accentText underline">
          {all ? "Show fewer" : `Show all ${items.length}`}
        </button>
      )}
    </>
  );
}
