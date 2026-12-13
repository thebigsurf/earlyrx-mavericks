import { CalendarClock, Check, PackageX } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "../../api";
import { dayMonth, expiryLabel, groupLots, lotKey, returnLots, returnValue, units, type ExpiryTone } from "../../lib/expiry";
import { cx } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/hooks";
import { rupees } from "../../lib/split";
import type { ExpiryLot, ReturnClaim } from "../../types";
import { Button } from "../ui/Button";
import { useToast } from "../ui/Toast";

const SHOWN = 5;
const TONE: Record<ExpiryTone, string> = { alert: "text-alert", watch: "text-watch", muted: "text-muted" };

/**
 * Stock on the shop's shelf that won't sell before it expires, worked out from what the usual distributor delivered
 * and the shop's own pace, with the return drafted while the distributor still takes it back. The checks that get
 * expiry claims rejected (a batch the distributor didn't supply, no claim value, outside the window, no photo) are done
 * before it goes. Where an illness is rising nearby, stock that will now sell is marked to keep, not to return.
 */
export function ExpirySlip({ chemistId }: { chemistId: string }) {
  const toast = useToast();
  const report = useAsync((s) => api.expiry(chemistId, s), [chemistId]);
  const lots = useMemo(() => report.data?.lots ?? [], [report.data]);
  const groups = useMemo(() => groupLots(lots), [lots]);
  const [unticked, setUnticked] = useState<Set<string>>(new Set());
  const [photos, setPhotos] = useState(false);
  const [all, setAll] = useState(false);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<ReturnClaim | null>(null);

  // Only batches on screen go in the return: a batch behind "Show more" is never sent unseen.
  const picked = useMemo(
    () => new Set((all ? groups.ret : groups.ret.slice(0, SHOWN)).map(lotKey).filter((k) => !unticked.has(k))),
    [groups.ret, unticked, all],
  );
  const toSend = returnLots(lots, picked);
  const value = returnValue(lots, picked);
  const home = report.data?.home ?? "your distributor";
  const later = [...groups.wait, ...groups.keep, ...groups.late];

  const toggle = (key: string): void =>
    setUnticked((cur) => {
      const next = new Set(cur);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const send = async (): Promise<void> => {
    if (!toSend.length || !photos || sending) return;
    setSending(true);
    try {
      const claim = await api.sendReturn(chemistId, toSend, photos);
      setSent(claim);
      toast.show("success", `Return sent to ${claim.distributor}: ${claim.lines.length} batches, ${rupees(claim.value_rs)}.`);
    } catch (err) {
      toast.show("error", `Could not send the return. ${toApiError(err).message}`);
    } finally {
      setSending(false);
    }
  };

  const head = (
    <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
      <h2 id="expiry-h" className="m-0 text-h3">
        Expiring on your shelf{" "}
        <span lang="hi" className="text-base font-medium text-muted">
          · एक्सपायरी
        </span>
      </h2>
      {lots.length > 0 && (
        <span className="label-xs shrink-0 text-muted">
          {lots.length} {lots.length === 1 ? "batch" : "batches"}
        </span>
      )}
    </header>
  );

  if (report.loading && !report.data) {
    return (
      <section aria-labelledby="expiry-h" aria-busy="true" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="space-y-2 px-4 py-3" aria-label="Checking batches on your shelf">
          <span className="block h-6 w-1/2 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
          <span className="block h-4 w-full animate-pulse rounded bg-sunken motion-reduce:animate-none" />
          <span className="block h-4 w-5/6 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
        </div>
      </section>
    );
  }

  if (report.error || !report.data) {
    return (
      <section aria-labelledby="expiry-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <p className="m-0 text-sm text-muted" role="status">
            Couldn&apos;t check the batches on your shelf.
          </p>
          <Button variant="secondary" size="sm" onClick={report.reload}>
            Try again
          </Button>
        </div>
      </section>
    );
  }

  if (!lots.length) {
    return (
      <section aria-labelledby="expiry-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <p className="m-0 px-4 py-3 text-sm text-muted">Nothing on your shelf from {home} looks set to expire unsold in the next three months.</p>
      </section>
    );
  }

  const shownRet = all ? groups.ret : groups.ret.slice(0, SHOWN);
  const hidden = groups.ret.length - shownRet.length;
  const locked = Boolean(sent) || sending;

  return (
    <section aria-labelledby="expiry-h" className="relative overflow-hidden rounded-lg border border-border bg-surface">
      {head}

      {groups.ret.length > 0 && (
        <>
          <div className="border-b border-border px-4 py-3">
            <p className="m-0 flex flex-wrap items-baseline gap-x-2 text-h3">
              <span className="mono">{rupees(report.data.returnable_rs)}</span>
              <span>can go back to {home} now.</span>
            </p>
            <p className="m-0 text-sm text-muted">
              {groups.ret.length} {groups.ret.length === 1 ? "batch" : "batches"} that won&apos;t sell before expiry, each traced to a {home}{" "}
              delivery. <span lang="hi">अभी वापसी हो सकती है।</span>
            </p>
          </div>

          <ul className="m-0 list-none divide-y divide-border p-0" aria-label="Batches to send back">
            {shownRet.map((lot) => (
              <ReturnRow key={lotKey(lot)} lot={lot} checked={picked.has(lotKey(lot))} disabled={locked} onToggle={() => toggle(lotKey(lot))} />
            ))}
          </ul>
          {hidden > 0 && !sent && (
            <div className="flex flex-wrap items-center gap-x-3 border-t border-border px-4 py-1.5">
              <Button variant="ghost" className="-ml-3" onClick={() => setAll(true)}>
                Show {hidden} more
              </Button>
              <span className="text-sm text-muted">Left out of this return until you look at them.</span>
            </div>
          )}
        </>
      )}

      {later.length > 0 && (
        <div className="border-t border-border bg-sunken px-4 py-3">
          <h3 className="label-xs m-0 mb-2 text-muted">Not to send yet</h3>
          <ul className="m-0 list-none space-y-2.5 p-0">
            {later.map((lot) => (
              <LaterRow key={lotKey(lot)} lot={lot} />
            ))}
          </ul>
        </div>
      )}

      {groups.ret.length > 0 && (
        <div className={cx("space-y-3 border-t border-border px-4 py-3", sent && "min-h-[6rem] pr-36")}>
          {sent ? (
            <p className="m-0 text-sm" aria-live="polite">
              Return <span className="mono">{sent.claim_id}</span> is with {sent.distributor}: {sent.lines.length}{" "}
              {sent.lines.length === 1 ? "batch" : "batches"}, <span className="mono font-semibold">{rupees(sent.value_rs)}</span> at your invoiced
              price. Keep the strips aside until it is collected.
              <span className="mt-1 block text-xs text-muted">{sent.note}</span>
            </p>
          ) : (
            <>
              <div>
                <h3 className="label-xs m-0 mb-1.5">Draft return to {home}</h3>
                <ul className="m-0 list-none space-y-1 p-0 text-sm">
                  {report.data.terms.checklist
                    .filter((c) => !/photo/i.test(c))
                    .map((c) => (
                      <li key={c} className="flex gap-2">
                        <Check size={16} strokeWidth={2} aria-hidden="true" className="mt-0.5 shrink-0 text-normal" />
                        <span>{c}</span>
                      </li>
                    ))}
                </ul>
                <label className="mt-1.5 flex min-h-11 cursor-pointer items-center gap-3 rounded-md border border-border bg-surface px-3 text-sm font-medium">
                  <input
                    type="checkbox"
                    className="h-5 w-5 shrink-0 accent-[var(--accent)]"
                    checked={photos}
                    disabled={locked}
                    onChange={(e) => setPhotos(e.target.checked)}
                  />
                  <span>
                    I&apos;ve photographed each batch number and expiry. <span lang="hi">फ़ोटो ले ली।</span>
                  </span>
                </label>
              </div>
              <Button
                size="lg"
                className="w-full sm:w-auto"
                icon={<PackageX size={18} strokeWidth={1.75} aria-hidden="true" />}
                loading={sending}
                disabled={!toSend.length || !photos}
                onClick={() => void send()}
              >
                Send return to {home} <span lang="hi">· वापस भेजें</span>
              </Button>
              <p className="m-0 text-xs text-muted">
                {toSend.length} {toSend.length === 1 ? "batch" : "batches"}, {rupees(value)}.{" "}
                {!photos && toSend.length > 0 && "Tick the photo check to send. "}
                {report.data.rejected}
              </p>
            </>
          )}
          <p className="m-0 text-xs text-muted">{report.data.note}</p>
        </div>
      )}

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

function name(lot: ExpiryLot): string {
  return /\d/.test(lot.brand) || !lot.strength ? lot.brand : `${lot.brand} ${lot.strength}`;
}

function ReturnRow({ lot, checked, disabled, onToggle }: { lot: ExpiryLot; checked: boolean; disabled: boolean; onToggle: () => void }) {
  const when = expiryLabel(lot);
  return (
    <li>
      <label className={cx("grid cursor-pointer grid-cols-[1.25rem_minmax(0,1fr)_auto] gap-x-3 px-4 py-3", !checked && "bg-sunken")}>
        <input
          type="checkbox"
          className="mt-1 h-5 w-5 accent-[var(--accent)]"
          checked={checked}
          disabled={disabled}
          onChange={onToggle}
          aria-label={`Send back ${name(lot)}, batch ${lot.batch_no}`}
        />
        <span className="min-w-0">
          <span className={cx("block font-semibold", !checked && "text-muted line-through")}>{name(lot)}</span>
          <span className="block text-sm">
            <span className="mono text-muted">{lot.batch_no}</span>
            <span className={cx("whitespace-nowrap font-medium", TONE[when.tone])}> · {when.en}</span>{" "}
            <span lang="hi" className="whitespace-nowrap text-muted">
              · {when.hi}
            </span>
          </span>
          <span className="mt-0.5 block text-sm text-muted">{checked ? lot.advice : "Left out of this return."}</span>
        </span>
        <span className="text-right">
          <span className="block whitespace-nowrap font-medium">{units(lot.at_risk, lot.unit)}</span>
          <span className="mono block text-sm text-muted">{rupees(lot.value_rs)}</span>
        </span>
      </label>
    </li>
  );
}

function LaterRow({ lot }: { lot: ExpiryLot }) {
  const when = expiryLabel(lot);
  const badge =
    lot.action === "keep" ? (
      <span className="badge text-alert">rising nearby</span>
    ) : lot.action === "wait" ? (
      <span className="badge text-watch">
        <CalendarClock size={12} aria-hidden="true" /> from {dayMonth(lot.return_opens)}
      </span>
    ) : (
      <span className="badge text-muted">window closed</span>
    );
  return (
    <li className="text-sm">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-semibold">{name(lot)}</span>
        <span className="mono text-muted">{lot.batch_no}</span>
        <span className={cx("font-medium", TONE[lot.action === "keep" ? "watch" : when.tone])}>{when.en}</span>
        {badge}
      </p>
      <p className="m-0 text-muted">
        {lot.action === "keep" ? `${units(lot.left, lot.unit)} on the shelf. ` : `${units(lot.at_risk, lot.unit)}, ${rupees(lot.value_rs)}. `}
        {lot.advice}
      </p>
    </li>
  );
}
