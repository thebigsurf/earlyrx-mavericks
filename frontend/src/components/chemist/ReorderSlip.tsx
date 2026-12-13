import { Minus, Plus, Send } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";
import { cx } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/hooks";
import { clampQty, dueLabel, promptedFor, toSendLines, typedQty } from "../../lib/reorder";
import type { ReorderLine } from "../../types";
import { Button, IconButton } from "../ui/Button";
import { useToast } from "../ui/Toast";

/**
 * The order EarlyRx expects this shop to need next, ready to send in one tap: items whose last delivery runs out in
 * the next few days at the shop's own rate, plus a capped extra where an alert covers the shop's pin code. The extra
 * is shown apart from the usual amount, and is left out of the outbreak signal if the chemist sends it.
 */
export function ReorderSlip({ chemistId, area, canOpenInbox = false }: { chemistId: string; area: string; canOpenInbox?: boolean }) {
  const toast = useToast();
  const navigate = useNavigate();
  const suggestion = useAsync((s) => api.reorder(chemistId, s), [chemistId]);
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<{ messageId: string; units: number; extra: number } | null>(null);

  const lines = useMemo(() => suggestion.data?.lines ?? [], [suggestion.data]);
  const toSend = useMemo(() => toSendLines(lines, qtys), [lines, qtys]);
  const units = toSend.reduce((n, l) => n + l.qty, 0);
  const extra = toSend.reduce((n, l) => n + l.boost_qty, 0);
  const rising = suggestion.data?.rising ?? [];

  const setQty = (sku: string, n: number): void => setQtys((cur) => ({ ...cur, [sku]: clampQty(n) }));

  const send = async (): Promise<void> => {
    if (!toSend.length || sending) return;
    setSending(true);
    try {
      const res = await api.sendReorder(chemistId, toSend);
      setSent({ messageId: res.message_id, units, extra });
      toast.show(
        "success",
        "Sent. It is in the distributor's inbox, already read.",
        canOpenInbox ? { label: "Open the inbox", onClick: () => navigate(`/distributor/inbox?msg=${encodeURIComponent(res.message_id)}`) } : undefined,
      );
    } catch (err) {
      toast.show("error", `Could not send. ${toApiError(err).message} Your quantities are kept; try again.`);
    } finally {
      setSending(false);
    }
  };

  const head = (
    <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
      <h2 id="reorder-h" className="m-0 text-h3">
        Due to reorder{" "}
        <span lang="hi" className="text-base font-medium text-muted">
          · फिर से मँगाना है
        </span>
      </h2>
      {lines.length > 0 && (
        <span className="label-xs shrink-0 text-muted">
          {lines.length} {lines.length === 1 ? "line" : "lines"}
        </span>
      )}
    </header>
  );

  if (suggestion.loading && !suggestion.data) {
    return (
      <section aria-labelledby="reorder-h" aria-busy="true" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <ul className="m-0 list-none divide-y divide-border p-0" aria-label="Working out what's due">
          {[0, 1, 2].map((i) => (
            <li key={i} className="grid grid-cols-[2rem_minmax(0,1fr)_6rem] gap-3 px-4 py-3">
              <span className="h-5 rounded bg-sunken" />
              <span className="space-y-2">
                <span className="block h-5 w-2/3 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
                <span className="block h-4 w-full animate-pulse rounded bg-sunken motion-reduce:animate-none" />
              </span>
              <span className="h-9 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
            </li>
          ))}
        </ul>
      </section>
    );
  }

  if (suggestion.error) {
    return (
      <section aria-labelledby="reorder-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <p className="m-0 text-sm text-muted" role="status">
            Couldn&apos;t work out what&apos;s due. Speaking an order still works.
          </p>
          <Button variant="secondary" size="sm" onClick={suggestion.reload}>
            Try again
          </Button>
        </div>
      </section>
    );
  }

  if (lines.length === 0) {
    return (
      <section aria-labelledby="reorder-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <p className="m-0 px-4 py-3 text-sm text-muted">
          Nothing runs out in the next three days, going by this shop&apos;s orders. <span lang="hi">अभी कुछ ख़त्म नहीं हो रहा।</span>
        </p>
      </section>
    );
  }

  return (
    <section aria-labelledby="reorder-h" className="relative overflow-hidden rounded-lg border border-border bg-surface">
      {head}

      {rising.length > 0 && (
        <p className="m-0 border-b border-border bg-alertBg px-4 py-2.5 text-sm text-text">
          <span className="font-semibold text-alert">
            {rising.join(", ")} is rising around {area}.
          </span>{" "}
          Extra marked <span className="badge text-alert">alert</span> is shown apart from your usual amount. If you send it, it isn&apos;t counted as
          new illness.
        </p>
      )}

      <ol className="m-0 list-none divide-y divide-border p-0">
        {lines.map((ln, i) => (
          <SlipLine key={ln.sku_id} n={i + 1} line={ln} qty={qtys[ln.sku_id] ?? ln.qty} locked={Boolean(sent) || sending} onQty={setQty} />
        ))}
      </ol>

      <div className={cx("space-y-3 border-t border-border px-4 py-3", sent && "min-h-[5.5rem] pr-36")}>
        {sent ? (
          <>
            <p className="m-0 text-sm text-muted" aria-live="polite">
              {sent.units} units in the distributor&apos;s inbox, already read.
              {sent.extra > 0 && ` ${sent.extra} of them were the alert extra, kept out of the illness count.`}
            </p>
            {canOpenInbox && (
              <Button variant="ghost" className="-ml-3" onClick={() => navigate(`/distributor/inbox?msg=${encodeURIComponent(sent.messageId)}`)}>
                Open the inbox
              </Button>
            )}
          </>
        ) : (
          <>
            <Button
              size="lg"
              variant="secondary"
              className="w-full sm:w-auto"
              icon={<Send size={18} strokeWidth={1.75} aria-hidden="true" />}
              loading={sending}
              disabled={!toSend.length}
              onClick={() => void send()}
            >
              Send this order <span lang="hi">· भेजें</span>
            </Button>
            <p className="m-0 text-xs text-muted">
              {toSend.length} {toSend.length === 1 ? "line" : "lines"}, {units} units. {suggestion.data?.note}
            </p>
          </>
        )}
      </div>

      {sent && (
        <span className="stamp stamp-press pointer-events-none absolute bottom-3 right-4 text-normal" aria-hidden="true">
          <span className="text-2xl">Sent</span>
          <span lang="hi" className="text-sm">
            भेज दिया
          </span>
        </span>
      )}
    </section>
  );
}

function SlipLine({
  n,
  line,
  qty,
  locked,
  onQty,
}: {
  n: number;
  line: ReorderLine;
  qty: number;
  locked: boolean;
  onQty: (sku: string, n: number) => void;
}) {
  const due = dueLabel(line);
  const extra = promptedFor(line, qty);
  const removed = qty === 0;
  // Most brands already carry their strength ("Norflox 400"); add it only where the brand has no figure.
  const name = /\d/.test(line.brand) || !line.strength ? line.brand : `${line.brand} ${line.strength}`;
  return (
    <li
      className={cx("grid grid-cols-[2rem_minmax(0,1fr)] gap-x-3 gap-y-2 px-4 py-3 sm:grid-cols-[2rem_minmax(0,1fr)_auto]", removed && "bg-sunken")}
    >
      <span className="mono pt-0.5 text-muted">{n}</span>
      <div className="min-w-0">
        <p className={cx("m-0 font-semibold", removed && "text-muted line-through")}>{name}</p>
        <p className="m-0 text-sm">
          <span className={cx("font-medium", line.base_qty === 0 ? "text-alert" : line.days_left < 0 ? "text-watch" : "text-text")}>{due.en}</span>
          <span lang="hi" className="text-muted">
            {" "}
            · {due.hi}
          </span>
        </p>
        <p className="m-0 mt-0.5 text-sm text-muted">{removed ? "Left out. It won't be sent." : line.reason}</p>
      </div>
      <div className="col-start-2 flex flex-wrap items-center gap-x-3 gap-y-1 sm:col-start-3 sm:flex-col sm:items-end">
        <div className="flex items-center gap-1" role="group" aria-label={`Quantity of ${name}`}>
          <IconButton
            label={`One less ${line.unit}`}
            disabled={locked || qty <= 0}
            onClick={() => onQty(line.sku_id, qty - 1)}
            className="border border-border"
          >
            <Minus size={16} aria-hidden="true" />
          </IconButton>
          <label className="flex flex-col items-center">
            <span className="sr-only">
              {name}, quantity in {line.unit}
            </span>
            <input
              className="input mono h-11 w-14 px-1 text-center text-lg"
              inputMode="numeric"
              pattern="[0-9]*"
              value={qty}
              disabled={locked}
              onChange={(e) => onQty(line.sku_id, typedQty(e.target.value))}
            />
          </label>
          <IconButton label={`One more ${line.unit}`} disabled={locked} onClick={() => onQty(line.sku_id, qty + 1)} className="border border-border">
            <Plus size={16} aria-hidden="true" />
          </IconButton>
          <span className="ml-1 text-sm font-medium text-muted sm:hidden">{line.unit}</span>
        </div>
        <p className="m-0 flex items-center gap-2 text-sm text-muted">
          <span className="hidden sm:inline">{line.unit}</span>
          {extra > 0 && (
            <span className="badge text-alert" title={line.boost_reason ?? undefined}>
              {line.base_qty > 0 ? `+${extra} alert` : "alert"}
              <span className="sr-only">: {line.boost_reason}</span>
            </span>
          )}
        </p>
      </div>
    </li>
  );
}
