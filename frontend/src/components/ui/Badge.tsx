import {
  BadgeCheck,
  Check,
  CheckCircle2,
  CircleHelp,
  Eye,
  OctagonX,
  Pencil,
  TriangleAlert,
  UserCheck,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { cx } from "../../lib/format";
import type { AlertStatus, Level, LineStatus, MessageStatus } from "../../types";

interface BadgeProps {
  className: string;
  icon?: LucideIcon;
  children: ReactNode;
  size?: number;
  lang?: string;
}

export function Badge({ className, icon: Icon, children, size = 14, lang }: BadgeProps) {
  return (
    <span className={cx("badge", className)} lang={lang}>
      {Icon && <Icon size={size} strokeWidth={1.75} aria-hidden="true" />}
      {children}
    </span>
  );
}

const LEVEL: Record<Level, { cls: string; icon: LucideIcon; en: string; hi: string }> = {
  normal: { cls: "text-normal", icon: CheckCircle2, en: "Normal", hi: "सामान्य" },
  watch: { cls: "text-watch", icon: Eye, en: "Watch", hi: "निगरानी" },
  alert: { cls: "text-alert", icon: TriangleAlert, en: "Alert", hi: "चेतावनी" },
};

export function levelWord(level: Level): string {
  return LEVEL[level].en;
}

export function LevelBadge({ level, showHindi = false }: { level: Level; showHindi?: boolean }) {
  const m = LEVEL[level];
  return (
    <Badge className={m.cls} icon={m.icon}>
      {m.en}
      {showHindi && (
        <span lang="hi" className="normal-case font-medium">
          {m.hi}
        </span>
      )}
    </Badge>
  );
}

const LINE: Record<LineStatus, { cls: string; icon: LucideIcon; en: string; hi: string }> = {
  matched: { cls: "text-confHigh", icon: Check, en: "Matched", hi: "मिलान" },
  uncertain: { cls: "text-confUnc", icon: CircleHelp, en: "Check this", hi: "जाँचें" },
  unknown: { cls: "text-confUnk", icon: OctagonX, en: "Not found", hi: "नहीं मिला" },
};

export function LineStatusBadge({ status, confirmed = false }: { status: LineStatus; confirmed?: boolean }) {
  const m = LINE[status];
  if (confirmed) {
    return (
      <Badge className="text-confHigh" icon={UserCheck}>
        Matched, clerk confirmed
      </Badge>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5">
      <Badge className={m.cls} icon={m.icon}>
        {m.en}
      </Badge>
      <span lang="hi" className="text-sm text-muted">
        {m.hi}
      </span>
    </span>
  );
}

export function MessageStatusPill({ status, hasFlags }: { status: MessageStatus; hasFlags?: boolean }) {
  if (status === "approved") {
    return (
      <Badge className="text-normal" icon={BadgeCheck}>
        Approved
      </Badge>
    );
  }
  if (status === "parsed") {
    return hasFlags ? (
      <Badge className="text-watch" icon={CircleHelp}>
        Check
      </Badge>
    ) : (
      <Badge className="text-normal" icon={Check}>
        Parsed
      </Badge>
    );
  }
  return <Badge className="text-accentText">New</Badge>;
}

const ALERT_STATUS: Record<AlertStatus, string> = {
  open: "text-text",
  confirmed: "text-normal",
  dismissed: "text-muted",
};

export function AlertStatusChip({ status }: { status: AlertStatus }) {
  const label = status === "open" ? "Open" : status === "confirmed" ? "Confirmed" : "Dismissed";
  return (
    <Badge className={ALERT_STATUS[status]} icon={status === "confirmed" ? BadgeCheck : undefined}>
      {label}
    </Badge>
  );
}

export function EditedTag() {
  return (
    <Badge className="text-muted" icon={Pencil}>
      Edited
    </Badge>
  );
}

export function GroupChip({ label, labelHi, color }: { label: string; labelHi?: string; color?: string }) {
  return (
    <span className="inline-flex max-w-full flex-wrap items-center gap-x-1.5 rounded-md bg-sunken px-2 py-0.5 text-sm text-text">
      <span
        aria-hidden="true"
        className="inline-block h-2.5 w-2.5 shrink-0 rounded-full border border-borderStrong"
        style={{ background: color || "var(--muted)" }}
      />
      <span className="whitespace-nowrap">{label}</span>
      {labelHi && (
        <span lang="hi" className="whitespace-nowrap text-muted">
          {labelHi}
        </span>
      )}
    </span>
  );
}

export function PinChip({ pin }: { pin: string }) {
  return <span className="mono rounded-[4px] bg-sunken px-1.5 pt-0.5 text-[0.9375rem] text-text">{pin}</span>;
}
