import { Ban, Check, MessageCircleQuestion, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { confidenceWord, cx, pct } from "../../lib/format";
import {
  clerkQuantity,
  isEdited,
  productChanged,
  qtyChanged,
  needsCheck,
  uncertaintyReason,
  lineFromCatalogue,
  type EditableLine,
} from "../../lib/order";
import { useMediaQuery } from "../../lib/hooks";
import type { CatalogueItem } from "../../types";
import { EditedTag, LineStatusBadge } from "../ui/Badge";
import { FollowUpLineTag } from "./FollowUpNote";
import { Button } from "../ui/Button";
import { ProductPicker } from "./ProductPicker";

interface Handlers {
  catalogue: CatalogueItem[];
  readOnly: boolean;
  onUpdate: (key: string, fn: (l: EditableLine) => EditableLine) => void;
}

function toneClass(row: EditableLine): string {
  if (!needsCheck(row)) return "";
  return row.ai?.status === "unknown"
    ? "bg-confUnkBg/70"
    : "bg-confUncBg/70";
}

/** True when the text in the quantity box already stands for this quantity (an empty or invalid box stands for 0). */
export function qtyTextShows(text: string, qty: number): boolean {
  const n = Math.floor(Number(text));
  return (Number.isFinite(n) && n > 0 ? n : 0) === qty;
}

function QtyInput({ row, readOnly, onUpdate, compact = false }: { row: EditableLine; compact?: boolean } & Pick<Handlers, "readOnly" | "onUpdate">) {
  const [text, setText] = useState(String(row.line.qty));
  // A quantity changed elsewhere ("line 2 ko 10 karo", undo) must show here; what is being typed is left alone.
  const qty = row.line.qty;
  useEffect(() => {
    setText((t) => (qtyTextShows(t, qty) ? t : String(qty)));
  }, [qty]);
  const invalid = row.line.qty < 1;
  const id = `qty-${row.key}`;
  const changed = qtyChanged(row);

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <label htmlFor={id} className="sr-only">
          Quantity for {row.line.raw_text}
        </label>
        <input
          id={id}
          type="number"
          inputMode="numeric"
          min={1}
          max={10000}
          value={clerkQuantity(text) === row.line.qty ? text : String(row.line.qty)}
          disabled={readOnly}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-err` : undefined}
          onChange={(e) => {
            setText(e.target.value);
            const qty = clerkQuantity(e.target.value);
            onUpdate(row.key, (l) => ({ ...l, line: { ...l.line, qty } }));
          }}
          className={cx("input mono text-right text-lg disabled:opacity-80", compact ? "w-[3.75rem] px-1.5" : "w-20")}
        />
        {compact ? (
          <span className="flex min-w-[2.25rem] flex-col leading-tight">
            {row.line.unit && <span className="text-sm text-muted">{row.line.unit}</span>}
            {changed && row.ai && (
              <span className="mono text-xs text-muted">
                <span className="sr-only">edited by you, </span>was {row.ai.qty}
              </span>
            )}
          </span>
        ) : (
          row.line.unit && <span className="text-sm text-muted">{row.line.unit}</span>
        )}
      </div>
      {invalid && (
        <p id={`${id}-err`} className="text-sm text-alert">
          Enter a whole number from 1 to 10,000
        </p>
      )}
      {!compact && changed && row.ai && (
        <p className="mono text-xs text-muted">
          <span className="sr-only">edited by you, </span>was {row.ai.qty}
        </p>
      )}
    </div>
  );
}

function ConfidenceCell({ row }: { row: EditableLine }) {
  if (!row.ai) return <span className="text-sm text-muted">Added by you</span>;
  const c = row.ai.confidence;
  const word = confidenceWord(c);
  const color = c >= 0.75 ? "bg-confHigh" : c >= 0.45 ? "bg-confUnc" : "bg-confUnk";
  return (
    <div className="flex items-center gap-2" title={`AI confidence: ${pct(c)}, ${word.toLowerCase()}`}>
      <div
        role="meter"
        aria-label="AI confidence for this line"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(c * 100)}
        aria-valuetext={`${Math.round(c * 100)} percent, ${word.toLowerCase()}`}
        className="h-1.5 w-10 overflow-hidden rounded-full bg-sunken"
      >
        <div className={cx("h-2 rounded-full", color)} style={{ width: `${c * 100}%` }} />
      </div>
      <span className="mono text-sm text-muted">{pct(c)}</span>
    </div>
  );
}

function StatusCell({ row }: { row: EditableLine }) {
  if (needsCheck(row) && row.ai) return <LineStatusBadge status={row.ai.status} />;
  if (row.ai === null || row.resolution === "confirmed" || row.resolution === "changed") return <LineStatusBadge status="matched" confirmed />;
  return <LineStatusBadge status="matched" />;
}

function ProductCell({
  row,
  picking,
  setPicking,
  catalogue,
  readOnly,
  onUpdate,
}: { row: EditableLine; picking: boolean; setPicking: (b: boolean) => void } & Handlers) {
  const l = row.line;
  const flagged = needsCheck(row);
  const hasSku = Boolean(l.sku_id);
  const item = catalogue.find((c) => c.sku_id === l.sku_id);

  const apply = (picked: CatalogueItem): void => {
    onUpdate(row.key, (cur) => ({
      ...cur,
      line: { ...lineFromCatalogue(picked, cur.line.qty, cur.line.raw_text), alternatives: cur.line.alternatives },
      resolution: cur.ai && cur.ai.sku_id === picked.sku_id && cur.ai.status !== "unknown" ? "confirmed" : "changed",
    }));
    setPicking(false);
  };

  return (
    <div className="space-y-1.5">
      {hasSku ? (
        <div>
          <p className="m-0 font-semibold" data-first-control>
            {l.brand} {l.strength} {l.form}
          </p>
          <p className="m-0 text-sm text-muted">
            {item?.pack ? `${item.pack}` : ""}
            {item?.pack && l.molecule ? " · " : ""}
            {l.molecule}
          </p>
        </div>
      ) : (
        <p className="m-0 font-semibold text-confUnk">No match in your catalogue</p>
      )}
      {flagged && <p className="m-0 text-sm text-text">{uncertaintyReason(l)}</p>}
      {!flagged && l.learned && l.reason && <p className="m-0 text-sm text-muted">{l.reason}</p>}
      {productChanged(row) && (
        <p className="m-0 flex flex-wrap items-center gap-2 text-sm">
          <EditedTag />
          <span className="text-muted line-through">
            AI read: {row.ai?.brand ? `${row.ai.brand} ${row.ai.strength ?? ""}`.trim() : "nothing found"}
          </span>
        </p>
      )}
      {!readOnly && (
        <div className="relative">
          {picking ? (
            <ProductPicker
              catalogue={catalogue}
              alternatives={l.alternatives}
              onPick={apply}
              onClose={() => setPicking(false)}
              onMarkNotAvailable={() => {
                onUpdate(row.key, (cur) => ({ ...cur, resolution: "not_available" }));
                setPicking(false);
              }}
            />
          ) : (
            <Button
              variant={hasSku ? "secondary" : "primary"}
              size="sm"
              icon={<Pencil size={14} aria-hidden="true" />}
              onClick={() => setPicking(true)}
              aria-label={`${hasSku ? "Change product" : "Pick product"} for ${l.raw_text}`}
              data-first-control={hasSku ? undefined : true}
            >
              {hasSku ? "Change" : "Pick product"}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function ActionsCell({ row, readOnly, onUpdate }: { row: EditableLine } & Pick<Handlers, "readOnly" | "onUpdate">) {
  if (readOnly) return null;
  const canConfirm = needsCheck(row) && row.ai?.status === "uncertain" && Boolean(row.line.sku_id);
  const label = row.line.raw_text;
  return (
    <div className="flex flex-wrap justify-end gap-1.5 lg:flex-col lg:items-end">
      {canConfirm && (
        <Button
          variant="primary"
          size="sm"
          icon={<Check size={14} aria-hidden="true" />}
          aria-label={`Confirm match for ${label}`}
          onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "confirmed" }))}
        >
          Confirm
        </Button>
      )}
      <Button
        variant="secondary"
        size="sm"
        icon={<Ban size={14} aria-hidden="true" />}
        aria-label={`Mark not available: ${label}`}
        onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "not_available" }))}
      >
        Not available
      </Button>
      <Button
        variant="ghost"
        size="sm"
        icon={<Trash2 size={14} aria-hidden="true" />}
        aria-label={`Remove line: ${label}`}
        onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "removed" }))}
      >
        Remove
      </Button>
    </div>
  );
}

/** Wide rows: what was matched and what they said on two lines, with any doubt spelled out underneath. */
function CompactProduct({
  row,
  lang,
  picking,
  setPicking,
  catalogue,
  readOnly,
  onUpdate,
}: { row: EditableLine; lang: string; picking: boolean; setPicking: (b: boolean) => void } & Handlers) {
  const l = row.line;
  const flagged = needsCheck(row);
  const hasSku = Boolean(l.sku_id);
  const item = catalogue.find((c) => c.sku_id === l.sku_id);
  const answer = row.ai?.chemist_answer;
  const packLine = [item?.pack, l.molecule].filter(Boolean).join(" · ");

  const apply = (picked: CatalogueItem): void => {
    onUpdate(row.key, (cur) => ({
      ...cur,
      line: { ...lineFromCatalogue(picked, cur.line.qty, cur.line.raw_text), alternatives: cur.line.alternatives },
      resolution: cur.ai && cur.ai.sku_id === picked.sku_id && cur.ai.status !== "unknown" ? "confirmed" : "changed",
    }));
    setPicking(false);
  };

  return (
    <div className="space-y-0.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        {hasSku ? (
          <p className="m-0 font-semibold leading-5" data-first-control>
            {l.brand} {l.strength} {l.form}
          </p>
        ) : (
          <p className="m-0 font-semibold leading-5 text-confUnk">No match in your catalogue</p>
        )}
        <StatusCell row={row} />
        <AddedTag row={row} />
      </div>
      <div className="flex flex-wrap items-center gap-x-2 text-sm leading-5 text-muted">
        <span lang={lang} className="font-medium italic before:content-['“'] after:content-['”']">{l.raw_text}</span>
        {hasSku && packLine && <span>{packLine}</span>}
        <ConfidenceCell row={row} />
      </div>
      {answer && (
        <p className="m-0 flex items-start gap-1 text-xs text-accentText" data-testid="chemist-confirmed">
          <MessageCircleQuestion size={14} aria-hidden="true" className="mt-px shrink-0" />
          <span>
            Chemist confirmed by voice: <span lang={lang}>“{answer}”</span>
          </span>
        </p>
      )}
      <FollowUpLineTag line={row.ai} />
      {flagged && <p className="m-0 text-sm text-text">{uncertaintyReason(l)}</p>}
      {!flagged && l.learned && l.reason && <p className="m-0 text-sm text-muted">{l.reason}</p>}
      {productChanged(row) && (
        <p className="m-0 flex flex-wrap items-center gap-2 text-sm">
          <EditedTag />
          <span className="text-muted line-through">
            AI read: {row.ai?.brand ? `${row.ai.brand} ${row.ai.strength ?? ""}`.trim() : "nothing found"}
          </span>
        </p>
      )}
      {!readOnly && picking && (
        <div className="relative pt-1">
          <ProductPicker
            catalogue={catalogue}
            alternatives={l.alternatives}
            onPick={apply}
            onClose={() => setPicking(false)}
            onMarkNotAvailable={() => {
              onUpdate(row.key, (cur) => ({ ...cur, resolution: "not_available" }));
              setPicking(false);
            }}
          />
        </div>
      )}
    </div>
  );
}

const SEG = "inline-flex min-h-10 min-w-10 items-center justify-center gap-1.5 px-2 text-[0.8125rem] font-semibold first:rounded-l-md last:rounded-r-md min-[1440px]:px-2.5 min-[1440px]:text-sm";
const SEG_PLAIN = "text-text hover:bg-sunken hover:text-accentText";
const SEG_PRIMARY = "bg-accent text-accentFg hover:brightness-[1.15]";

/** Wide rows: every action for the line as one joined group, so the row stays one band tall. */
function CompactActions({
  row,
  readOnly,
  onUpdate,
  picking,
  onPick,
}: { row: EditableLine; picking: boolean; onPick: () => void } & Pick<Handlers, "readOnly" | "onUpdate">) {
  if (readOnly) return null;
  const hasSku = Boolean(row.line.sku_id);
  const canConfirm = needsCheck(row) && row.ai?.status === "uncertain" && hasSku;
  const label = row.line.raw_text;
  return (
    <div role="group" aria-label={`Actions for ${label}`} className="inline-flex divide-x divide-borderStrong rounded-md border border-borderStrong bg-surface">
      {canConfirm && (
        <button type="button" className={cx(SEG, SEG_PRIMARY)} aria-label={`Confirm match for ${label}`} onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "confirmed" }))}>
          <Check size={14} aria-hidden="true" />
          Confirm
        </button>
      )}
      {!picking && (
        <button
          type="button"
          className={cx(SEG, hasSku ? SEG_PLAIN : SEG_PRIMARY)}
          aria-label={`${hasSku ? "Change product" : "Pick product"} for ${label}`}
          data-first-control={hasSku ? undefined : true}
          onClick={onPick}
        >
          <Pencil size={14} aria-hidden="true" className="hidden min-[1440px]:block" />
          {hasSku ? "Change" : "Pick product"}
        </button>
      )}
      {/* Below 1440 px the pane is too narrow for three worded buttons: these two show their icon, the name stays for screen readers. */}
      <button type="button" className={cx(SEG, SEG_PLAIN)} title="Not available" aria-label={`Mark not available: ${label}`} onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "not_available" }))}>
        <Ban size={16} aria-hidden="true" />
        <span className="sr-only min-[1440px]:not-sr-only">Not available</span>
      </button>
      <button type="button" className={cx(SEG, SEG_PLAIN)} title="Remove" aria-label={`Remove line: ${label}`} onClick={() => onUpdate(row.key, (l) => ({ ...l, resolution: "removed" }))}>
        <Trash2 size={16} aria-hidden="true" />
        <span className="sr-only min-[1440px]:not-sr-only">Remove</span>
      </button>
    </div>
  );
}

function AddedTag({ row }: { row: EditableLine }) {
  return isEdited(row) && row.ai === null ? <EditedTag /> : null;
}

function RawText({ row, lang }: { row: EditableLine; lang: string }) {
  const answer = row.ai?.chemist_answer;
  return (
    <>
      <p lang={lang} className="m-0 font-medium italic text-muted before:content-['“'] after:content-['”']">
        {row.line.raw_text}
      </p>
      {answer && (
        <p className="m-0 mt-1 flex items-start gap-1 text-xs text-accentText" data-testid="chemist-confirmed">
          <MessageCircleQuestion size={14} aria-hidden="true" className="mt-px shrink-0" />
          <span>
            Chemist confirmed by voice: <span lang={lang}>“{answer}”</span>
          </span>
        </p>
      )}
      <FollowUpLineTag line={row.ai} />
    </>
  );
}

interface OrderLinesProps extends Handlers {
  lines: EditableLine[];
  lang: string;
}

export function OrderLines({ lines, lang, ...handlers }: OrderLinesProps) {
  // One-band rows need about 640 px of pane; below that the stacked cards read better than a squeezed table.
  const wide = useMediaQuery("(min-width: 1280px)");
  const [picking, setPicking] = useState<string | null>(null);
  const visible = lines.filter((l) => l.resolution !== "removed" && l.resolution !== "not_available");

  if (visible.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-borderStrong p-6 text-center text-muted">
        No lines on this order right now.
      </p>
    );
  }

  const productProps = (row: EditableLine) => ({
    row,
    picking: picking === row.key,
    setPicking: (b: boolean) => setPicking(b ? row.key : null),
    ...handlers,
  });

   if (!wide) {
    return (
      <ul className="m-0 list-none space-y-3 p-0" aria-label="Order lines">
        {visible.map((row, i) => (
          <li
            key={row.key}
            data-line-status={needsCheck(row) ? row.ai?.status : "ok"}
            className={cx("space-y-3 rounded-lg border border-border bg-surface p-4", toneClass(row))}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2">
                <LineNo n={i + 1} />
                <StatusCell row={row} />
              </span>
              <ConfidenceCell row={row} />
            </div>
            <RawText row={row} lang={lang} />
            <AddedTag row={row} />
            <ProductCell {...productProps(row)} />
            <QtyInput row={row} readOnly={handlers.readOnly} onUpdate={handlers.onUpdate} />
            <ActionsCell row={row} readOnly={handlers.readOnly} onUpdate={handlers.onUpdate} />
          </li>
        ))}
      </ul>
    );
  }

  // A register: one ruled row per line. Text sits on two lines at the left; the quantity and the actions share one band at the right.
  const cols = "grid-cols-[2rem_minmax(0,1fr)_auto_auto]";
  return (
    <div role="table" aria-label="Order lines read from the message" className="rounded-lg border border-border bg-surface">
      <div role="rowgroup">
        <div role="row" className={cx("grid items-center gap-x-2 border-b border-border px-3 py-1", cols)}>
          <span role="columnheader" className="label-xs">#</span>
          <span role="columnheader" className="label-xs">Matched product · they said</span>
          <span role="columnheader" className="label-xs">Qty</span>
          <span role="columnheader" className="label-xs"><span className="sr-only">Actions</span></span>
        </div>
      </div>
      <div role="rowgroup">
        {visible.map((row, i) => (
          <div
            role="row"
            key={row.key}
            data-line-status={needsCheck(row) ? row.ai?.status : "ok"}
            className={cx("grid items-center gap-x-2 border-b border-border px-3 py-2 last:border-b-0", cols, toneClass(row))}
          >
            <span role="cell"><LineNo n={i + 1} /></span>
            <span role="rowheader" className="min-w-0 text-left font-normal">
              <CompactProduct {...productProps(row)} lang={lang} />
            </span>
            <span role="cell">
              <QtyInput row={row} readOnly={handlers.readOnly} onUpdate={handlers.onUpdate} compact />
            </span>
            <span role="cell" className="flex justify-end">
              <CompactActions row={row} readOnly={handlers.readOnly} onUpdate={handlers.onUpdate} picking={picking === row.key} onPick={() => setPicking(row.key)} />
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** The number a clerk says out loud ("line 3"): counts only lines still in the order. */
function LineNo({ n }: { n: number }) {
  return (
    <span className="inline-flex h-8 min-w-8 items-center justify-center rounded-full border-[1.5px] border-borderStrong font-display text-lg font-semibold leading-none tabular-nums text-text" aria-label={`Line ${n}`}>
      {n}
    </span>
  );
}

export function AddLine({ catalogue, onAdd }: { catalogue: CatalogueItem[]; onAdd: (item: CatalogueItem) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      {open ? (
        <ProductPicker
          catalogue={catalogue}
          label="Search the catalogue to add a line"
          onPick={(item) => {
            onAdd(item);
            setOpen(false);
          }}
          onClose={() => setOpen(false)}
        />
      ) : (
        <Button variant="secondary" size="sm" icon={<Plus size={14} aria-hidden="true" />} onClick={() => setOpen(true)}>
          Add a line
        </Button>
      )}
    </div>
  );
}
