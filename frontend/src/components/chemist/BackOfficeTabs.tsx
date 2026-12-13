import { useEffect, useRef } from "react";
import { cx } from "../../lib/format";

export type BackOfficeTab = "reorder" | "refills" | "expiry" | "udhaar" | "whatsapp";

export const BACK_OFFICE_TABS: { id: BackOfficeTab; label: string; hi: string }[] = [
  { id: "reorder", label: "Reorder", hi: "रीऑर्डर" },
  { id: "refills", label: "Refills", hi: "रिफ़िल" },
  { id: "expiry", label: "Expiry", hi: "एक्सपायरी" },
  { id: "udhaar", label: "Udhaar", hi: "उधार" },
  { id: "whatsapp", label: "WhatsApp", hi: "व्हाट्सऐप" },
];

export function isBackOfficeTab(v: string | null | undefined): v is BackOfficeTab {
  return BACK_OFFICE_TABS.some((t) => t.id === v);
}

/** One back-office job at a time, so the order stays in view. Arrow keys move between tabs, as a tab list should. */
export function BackOfficeTabs({ value, onChange }: { value: BackOfficeTab; onChange: (t: BackOfficeTab) => void }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (dir: 1 | -1): void => {
    const i = BACK_OFFICE_TABS.findIndex((t) => t.id === value);
    const next = BACK_OFFICE_TABS[(i + dir + BACK_OFFICE_TABS.length) % BACK_OFFICE_TABS.length].id;
    onChange(next);
    refs.current[next]?.focus();
  };
  useEffect(() => {
    refs.current[value]?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [value]);
  return (
    <div
      role="tablist"
      aria-label="Your back office"
      className="-mx-1 flex gap-1 overflow-x-auto rounded-lg border border-border bg-surface p-1"
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") {
          e.preventDefault();
          move(1);
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          move(-1);
        }
      }}
    >
      {BACK_OFFICE_TABS.map((t) => {
        const on = t.id === value;
        return (
          <button
            key={t.id}
            ref={(el) => {
              refs.current[t.id] = el;
            }}
            id={`bo-tab-${t.id}`}
            type="button"
            role="tab"
            aria-selected={on}
            aria-controls={`bo-panel-${t.id}`}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(t.id)}
            className={cx(
              "flex min-h-11 shrink-0 flex-col items-center justify-center rounded-md px-3 leading-tight transition-colors",
              on ? "bg-accent text-accentFg" : "text-muted hover:bg-sunken hover:text-text",
            )}
          >
            <span className="text-[0.9375rem] font-semibold">{t.label}</span>
            <span lang="hi" className={cx("text-xs", on ? "opacity-90" : "")}>
              {t.hi}
            </span>
          </button>
        );
      })}
    </div>
  );
}
