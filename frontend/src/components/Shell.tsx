import { ChevronDown, Inbox, Info, Keyboard, LogOut, Map as MapIcon, Mic, Moon, MoreHorizontal, NotebookPen, PackageCheck, Radar, ScrollText, Store, Sun, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { initials, WORKSPACE_LABEL, workspaceOfPath, type DemoUser } from "../lib/auth";
import { useAuth, useUser } from "../lib/AuthContext";
import { cx } from "../lib/format";
import { useTheme } from "../lib/theme";
import { AuditLog } from "./AuditLog";
import { Logo } from "./ui/Pulse";
import { Modal } from "./ui/Modal";
import { AskEarlyRx } from "./AskEarlyRx";
import { DataSourceBadge } from "./DataSourceBadge";

type Role = "chemist" | "distributor" | "officer" | "asha" | "none";

function roleOf(path: string): Role {
  if (path.startsWith("/chemist")) return "chemist";
  if (path.startsWith("/distributor")) return "distributor";
  if (path.startsWith("/officer")) return "officer";
  if (path.startsWith("/asha")) return "asha";
  return "none";
}

const ROLES = [
  { to: "/chemist", role: "chemist", en: "Order", hi: "ऑर्डर", short: "Order", icon: Store },
  { to: "/distributor/inbox", role: "distributor", en: "Inbox", hi: "इनबॉक्स", short: "Inbox", icon: PackageCheck },
  { to: "/officer", role: "officer", en: "Health signal", hi: "स्वास्थ्य संकेत", short: "Health signal", icon: MapIcon },
  { to: "/asha", role: "asha", en: "ASHA report", hi: "आशा रिपोर्ट", short: "ASHA report", icon: Mic },
] as const;

interface NavItem {
  to: string;
  en: string;
  hi?: string;
  icon: LucideIcon;
  match: (pathname: string, audit: boolean) => boolean;
  /** Parked off the main path: listed under "More". */
  more?: boolean;
}

function sectionItems(role: Role, pathname: string): NavItem[] {
  const auditTo = `${pathname}?view=audit`;
  const audit: NavItem = { to: auditTo, en: "Audit log", hi: "ऑडिट", icon: ScrollText, match: (_p, a) => a };
  if (role === "distributor") {
    return [
      { to: "/distributor/inbox", en: "Inbox", hi: "इनबॉक्स", icon: Inbox, match: (p, a) => (p === "/distributor/inbox" || p === "/distributor") && !a },
      { to: "/distributor/radar", en: "Stock radar", hi: "स्टॉक रडार", icon: Radar, match: (p) => p === "/distributor/radar", more: true },
      { to: "/distributor/field", en: "Visit notes", hi: "दुकान की बात", icon: NotebookPen, match: (p) => p === "/distributor/field", more: true },
      { ...audit, more: true },
    ];
  }
  if (role === "chemist") {
    return [
      { to: "/chemist", en: "Order", hi: "ऑर्डर", icon: Store, match: (p, a) => p === "/chemist" && !a },
      { to: "/chemist/counter", en: "Explain to patient", hi: "दवा समझो", icon: Mic, match: (p) => p === "/chemist/counter" },
    ];
  }
  if (role === "officer") {
    return [
      { to: "/officer", en: "Alerts and map", hi: "चेतावनी", icon: MapIcon, match: (p, a) => p.startsWith("/officer") && !a },
      audit,
    ];
  }
  return [];
}

/** Section links. In the desktop rail they stack; on a phone they scroll across under the top bar. */
function SectionNav({ items, layout }: { items: NavItem[]; layout: "rail" | "strip" }) {
  const { pathname, search } = useLocation();
  const audit = new URLSearchParams(search).get("view") === "audit";
  const parked = items.filter((it) => it.more);
  const inMore = parked.some((it) => it.match(pathname, audit));
  const [moreOpen, setMoreOpen] = useState(inMore);
  useEffect(() => {
    if (inMore) setMoreOpen(true);
  }, [inMore]);
  // Phone strip: keep the current section in view instead of cut off at the edge.
  const listRef = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (layout !== "strip") return;
    const list = listRef.current;
    const cur = list?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!list || !cur) return;
    const l = list.getBoundingClientRect();
    const c = cur.getBoundingClientRect();
    if (c.left < l.left + 12 || c.right > l.right - 12) list.scrollLeft += c.left - l.left - (l.width - c.width) / 2;
  }, [layout, pathname, audit, moreOpen]);
  if (items.length === 0) return null;
  const shown = items.filter((it) => !it.more || moreOpen);
  const moreButton = parked.length > 0 && (
    <li className={cx("order-2", layout === "strip" && "shrink-0")}>
      <button
        type="button"
        aria-expanded={moreOpen}
        onClick={() => setMoreOpen((o) => !o)}
        className={cx(
          "flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-[0.9375rem] text-shellMuted transition-colors duration-150 hover:bg-shellActive/60 hover:text-shellFg",
          layout === "strip" && "min-h-10 gap-2 px-3 text-sm",
        )}
      >
        <MoreHorizontal size={18} strokeWidth={1.75} aria-hidden="true" className="shrink-0" />
        <span className="font-medium">{moreOpen ? "Less" : "More"}</span>
        <ChevronDown size={16} aria-hidden="true" className={cx("ml-auto transition-transform motion-reduce:transition-none", moreOpen && "rotate-180")} />
      </button>
    </li>
  );
  return (
    <ul ref={listRef} className={cx("m-0 flex list-none p-0", layout === "rail" ? "flex-col gap-0.5" : "gap-1 overflow-x-auto px-3 pb-2")}>
      {shown.map((it) => {
        const current = it.match(pathname, audit);
        const Icon = it.icon;
        return (
          <li key={it.en} className={cx(it.more ? "order-3" : "order-1", layout === "strip" && "shrink-0")}>
            <Link
              to={it.to}
              aria-current={current ? "page" : undefined}
              className={cx(
                "flex min-h-11 items-center gap-3 rounded-md px-3 text-[0.9375rem] transition-colors duration-150",
                current ? "bg-shellActive text-shellFg" : "text-shellMuted hover:bg-shellActive/60 hover:text-shellFg",
                layout === "strip" && "min-h-10 gap-2 px-3 text-sm",
              )}
            >
              <Icon size={18} strokeWidth={1.75} aria-hidden="true" className="shrink-0" />
              {layout === "rail" ? (
                // One 24px line. A Hindi label that does not fit beside the English wraps to a second line, which is clipped, so the row never breaks.
                <span className="flex h-6 min-w-0 flex-1 flex-wrap items-center justify-between gap-x-3 overflow-hidden">
                  <span className="h-6 whitespace-nowrap font-medium leading-6">{it.en}</span>
                  {it.hi && (
                    <span lang="hi" className="h-6 whitespace-nowrap text-sm leading-6">
                      {it.hi}
                    </span>
                  )}
                </span>
              ) : (
                <span className="font-medium">{it.en}</span>
              )}
            </Link>
          </li>
        );
      })}
      {moreButton}
    </ul>
  );
}

function KeyboardHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  const rows: Array<[string, string]> = [
    ["Tab / Shift+Tab", "Move between controls"],
    ["Arrow Down / Arrow Up", "Next or previous message in the inbox list"],
    ["Enter", "Open the focused message, or jump to its first line that needs a check"],
    ["Escape", "Close a menu, dialog or photo zoom"],
    ["Space or Enter on the round button", "Start or stop a recording"],
    ["?", "Open this help"],
  ];
  return (
    <Modal open={open} onClose={onClose} title="Keyboard help">
      <dl className="space-y-2 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="grid grid-cols-[auto_1fr] gap-4">
            <dt className="mono rounded bg-sunken px-2 py-0.5 text-xs">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 text-sm text-muted">There is no one-key shortcut that approves anything. Approving always needs a click or Enter on the Approve button.</p>
    </Modal>
  );
}

function UserMenu({ user, onHelp, placement }: { user: DemoUser; onHelp: () => void; placement: "up" | "down" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent): void => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const item = "flex min-h-11 w-full items-center gap-2 rounded-md px-3 text-left text-sm hover:bg-sunken";
  return (
    <div ref={ref} className={cx("relative", placement === "up" && "min-w-0 flex-1")}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu, ${user.name}`}
        onClick={() => setOpen((o) => !o)}
        className={cx("inline-flex min-h-11 items-center gap-2 rounded-md px-1.5 text-left hover:bg-shellActive", placement === "up" && "w-full")}
      >
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-shellFg text-xs font-semibold text-shell" aria-hidden="true">
          {initials(user.name)}
        </span>
        {placement === "up" && (
          <span className="min-w-0 leading-tight">
            <span className="block truncate text-sm font-medium text-shellFg">{user.name}</span>
            <span className="block truncate text-xs text-shellMuted">{user.roleLabel}</span>
          </span>
        )}
      </button>
      {open && (
        <div role="menu" aria-label="Account" className={cx("absolute z-50 w-64 rounded-lg border border-border bg-surface p-2 text-text shadow-3", placement === "up" ? "bottom-14 left-0" : "right-0 top-12")}>
          <div className="border-b border-border px-3 pb-2 pt-1">
            <p className="m-0 font-semibold">{user.name}</p>
            <p className="m-0 text-sm text-muted">{user.roleLabel}</p>
            <p className="m-0 text-xs text-muted">{user.org}</p>
          </div>
          <div className="pt-1">
            <Link to="/about" role="menuitem" className={item}>
              <Info size={18} strokeWidth={1.75} aria-hidden="true" /> About EarlyRx
            </Link>
            <button type="button" role="menuitem" className={cx(item, "hidden md:flex")} onClick={() => { setOpen(false); onHelp(); }}>
              <Keyboard size={18} strokeWidth={1.75} aria-hidden="true" /> Keyboard shortcuts
            </button>
            <button
              type="button"
              role="menuitem"
              className={item}
              onClick={() => {
                setOpen(false);
                signOut();
                navigate("/login", { replace: true });
              }}
            >
              <LogOut size={18} strokeWidth={1.75} aria-hidden="true" /> Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Shell() {
  const { pathname } = useLocation();
  const user = useUser();
  const role = roleOf(pathname);
  const ws = workspaceOfPath(pathname);
  const isFounder = user.roleId === "founder";
  const [params, setParams] = useSearchParams();
  const { theme, toggle } = useTheme();
  const [help, setHelp] = useState(false);
  const auditOpen = params.get("view") === "audit";
  const isAsha = role === "asha";
  const tabs = isFounder && !isAsha;
  const fab = ws === "officer";
  const items = sectionItems(role, pathname);
  const wsLabel = ws ? WORKSPACE_LABEL[ws] : "EarlyRx";

  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      const t = e.target as HTMLElement | null;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
      if (e.key === "?" && !typing) setHelp(true);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    window.scrollTo(0, 0);
    document.getElementById("main")?.focus({ preventScroll: true });
  }, [pathname]);

  const closeAudit = (): void => {
    const next = new URLSearchParams(params);
    next.delete("view");
    setParams(next, { replace: true });
  };

  const themeButton = (
    <button
      type="button"
      onClick={toggle}
      aria-label="Switch theme"
      aria-pressed={theme === "dark"}
      className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-shellMuted hover:bg-shellActive hover:text-shellFg"
    >
      {theme === "dark" ? <Sun size={20} strokeWidth={1.75} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.75} aria-hidden="true" />}
    </button>
  );

  return (
    <div
      className={cx(
        "min-h-dvh md:grid md:grid-cols-[232px_minmax(0,1fr)] md:[--shell-h:0px] xl:grid-cols-[256px_minmax(0,1fr)]",
        items.length > 0 ? "[--shell-h:104px]" : "[--shell-h:56px]",
      )}
    >
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[3000] focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-accentFg"
      >
        Skip to main content
      </a>

      {/* Desktop: the khaki file-cover rail */}
      <div className="hidden bg-shell md:block">
      <aside className="sticky top-0 flex h-dvh flex-col bg-shell text-shellFg" aria-label="EarlyRx">
        <div className="px-4 pb-4 pt-5">
          <Logo onDark to="/app" />
          {!isFounder && <p className="m-0 mt-3 truncate text-sm text-shellMuted">{user.org}</p>}
        </div>
        {isFounder && (
          <nav aria-label="Workspaces" className="px-2">
            <p className="label-xs m-0 px-3 pb-1 !text-shellMuted">Menu</p>
            <ul className="m-0 grid list-none grid-cols-1 gap-0.5 rounded-lg border border-shellFg/15 bg-shellActive p-1">
              {ROLES.map((r) => {
                const current = role === r.role;
                const Icon = r.icon;
                return (
                  <li key={r.role}>
                    <NavLink
                      to={r.to}
                      aria-current={current ? "page" : undefined}
                      className={cx(
                        "flex min-h-10 items-center gap-2 rounded-md px-3 text-sm transition-colors duration-150",
                        current ? "bg-shellFg text-shell shadow-1" : "text-shellFg/85 hover:bg-shell hover:text-shellFg",
                      )}
                    >
                      <Icon size={16} strokeWidth={1.75} aria-hidden="true" className="shrink-0" />
                      <span className="truncate font-medium">{r.short}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </nav>
        )}
        <nav aria-label="Section" className="mt-5 flex-1 overflow-y-auto px-2">
          {items.length > 0 && <p className="label-xs m-0 px-3 pb-1 !text-shellMuted">{wsLabel}</p>}
          <SectionNav items={items} layout="rail" />
        </nav>
        <div className="space-y-3 border-t border-shellFg/15 p-3">
          {(ws === "distributor" || ws === "officer") && (
            <AskEarlyRx
              variant="rail"
              role={ws === "officer" ? "officer" : user.roleId === "clerk" ? "clerk" : isFounder ? "founder" : "owner"}
            />
          )}
          <DataSourceBadge hindi={isAsha} onDark />
          <div className="flex min-w-0 items-center gap-1">
            <UserMenu user={user} onHelp={() => setHelp(true)} placement="up" />
            {themeButton}
          </div>
        </div>
      </aside>
      </div>

      {/* Phone: khaki top bar, then section strip */}
      <header className="sticky top-0 z-40 bg-shell text-shellFg md:hidden">
        <div className="flex h-14 items-center gap-2 px-3">
          <Logo onDark compact to="/app" />
          {ws && <span className="truncate text-sm text-shellMuted">{wsLabel}</span>}
          <div className="ml-auto flex items-center gap-1">
            <DataSourceBadge hindi={isAsha} onDark compact />
            {themeButton}
            <UserMenu user={user} onHelp={() => setHelp(true)} placement="down" />
          </div>
        </div>
        {items.length > 0 && (
          <nav aria-label="Section (mobile)">
            <SectionNav items={items} layout="strip" />
          </nav>
        )}
      </header>

      <div className="min-w-0">
        <main
          id="main"
          tabIndex={-1}
          style={{ "--bottom-chrome": tabs ? "4.5rem" : "0px" } as CSSProperties}
          className={cx("outline-none md:pb-0 md:[--bottom-chrome:0px]", fab ? (tabs ? "pb-36" : "pb-24") : tabs && "pb-20")}
        >
          <Outlet />
        </main>
      </div>

      {ws === "officer" && (
        <div className="md:hidden">
          <AskEarlyRx
            role={ws === "officer" ? "officer" : user.roleId === "clerk" ? "clerk" : isFounder ? "founder" : "owner"}
            raised={isFounder}
          />
        </div>
      )}

      {isFounder && !isAsha && (
        <nav aria-label="Choose your workspace (mobile)" className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-surface pb-[env(safe-area-inset-bottom)] md:hidden">
          <ul className="m-0 grid h-16 list-none grid-cols-4 p-0">
            {ROLES.map((r) => {
              const Icon = r.icon;
              const current = role === r.role;
              return (
                <li key={r.role} className="contents">
                  <NavLink
                    to={r.to}
                    aria-current={current ? "page" : undefined}
                    className={cx(
                      "flex flex-col items-center justify-center gap-0.5 text-center text-[0.75rem] font-medium leading-tight",
                      current ? "text-accentText" : "text-muted",
                    )}
                  >
                    <span className={cx("flex h-7 w-12 items-center justify-center rounded-full transition-colors duration-150", current && "bg-accentSoft")}>
                      <Icon size={20} strokeWidth={1.75} aria-hidden="true" />
                    </span>
                    {r.short}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </nav>
      )}

      <Modal open={auditOpen} onClose={closeAudit} title="Audit log" variant="drawer">
        <p lang="hi" className="-mt-3 mb-3 text-muted">ऑडिट लॉग</p>
        <AuditLog />
      </Modal>
      <KeyboardHelp open={help} onClose={() => setHelp(false)} />
    </div>
  );
}
