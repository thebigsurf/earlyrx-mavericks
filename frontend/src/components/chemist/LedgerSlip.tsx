import { Bell, Volume2 } from "lucide-react";
import { useState } from "react";
import { api } from "../../api";
import { cx } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/hooks";
import { coverShare, groupCustomers, lastEntry, sinceLabel } from "../../lib/ledger";
import { canSpeak, speak } from "../../lib/speech";
import { rupees } from "../../lib/split";
import type { Lang, LedgerCustomer } from "../../types";
import { Button } from "../ui/Button";
import { useToast } from "../ui/Toast";
import { SayBox, type Heard } from "./SayBox";

const EXAMPLES: [string, string] = ["Rao ji ka 240 udhaar likh do", "Kulkarni aunty ne 500 de diye"];

/**
 * The udhaar book, kept by voice instead of in a notebook: who owes the shop what and since when, a polite settle-up
 * note in the customer's language for anyone a month or more behind, and what customers owe set against what the shop
 * owes its distributors. Names stay in the shop's book; no name or amount reaches the distributor or the signal.
 */
export function LedgerSlip({ chemistId, lang }: { chemistId: string; lang: Lang }) {
  const toast = useToast();
  const book = useAsync((s) => api.ledger(chemistId, s), [chemistId]);
  const [busy, setBusy] = useState<string | null>(null);
  const [all, setAll] = useState(false);

  // Anything that writes is read back first ("check"); the shop's yes sends the same words again to save them.
  const say = async (line: string, confirmed = false): Promise<Heard | null> => {
    try {
      const res = await api.ledgerVoice(chemistId, line, !confirmed);
      book.setData(res.report);
      return { reply: res.reply, ok: res.action !== "unclear", confirm: res.action === "check" };
    } catch (err) {
      toast.show("error", `Couldn't update the udhaar book. ${toApiError(err).message}`);
      return null;
    }
  };

  const remind = async (c: LedgerCustomer): Promise<void> => {
    if (busy) return;
    setBusy(c.customer_id);
    try {
      book.setData(await api.ledgerRemind(chemistId, c.customer_id));
      toast.show("success", `Settle-up note for ${c.label} marked as sent.`);
    } catch (err) {
      toast.show("error", `Couldn't update ${c.label}. ${toApiError(err).message}`);
    } finally {
      setBusy(null);
    }
  };

  const customers = book.data?.customers ?? [];
  const groups = groupCustomers(customers);
  const owing = groups.overdue.length + groups.open.length;

  const head = (
    <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
      <h2 id="ledger-h" className="m-0 text-h3">
        Udhaar book{" "}
        <span lang="hi" className="text-base font-medium text-muted">
          · उधार खाता
        </span>
      </h2>
      {owing > 0 && (
        <span className="label-xs shrink-0 text-muted">
          {owing} {owing === 1 ? "customer owes" : "customers owe"}
        </span>
      )}
    </header>
  );

  if (book.loading && !book.data) {
    return (
      <section aria-labelledby="ledger-h" aria-busy="true" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="space-y-2 px-4 py-3" aria-label="Opening the udhaar book">
          <span className="block h-6 w-1/2 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
          <span className="block h-4 w-full animate-pulse rounded bg-sunken motion-reduce:animate-none" />
        </div>
      </section>
    );
  }

  if (book.error || !book.data) {
    return (
      <section aria-labelledby="ledger-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <p className="m-0 text-sm text-muted" role="status">
            Couldn&apos;t open the udhaar book.
          </p>
          <Button variant="secondary" size="sm" onClick={book.reload}>
            Try again
          </Button>
        </div>
      </section>
    );
  }

  const d = book.data;
  const share = coverShare(d.overdue_rs, d.owed_by_you_rs);

  return (
    <section aria-labelledby="ledger-h" className="overflow-hidden rounded-lg border border-border bg-surface">
      {head}

      <dl className="m-0 grid grid-cols-3 divide-x divide-border border-b border-border">
        <Figure label="Customers owe you" value={rupees(d.owed_to_you_rs)} />
        <Figure label="A month or more" value={rupees(d.overdue_rs)} tone={d.overdue_rs > 0 ? "text-alert" : undefined} />
        <Figure label="You owe distributors" value={rupees(d.owed_by_you_rs)} tone="text-muted" />
      </dl>
      {share !== null && (
        <p className="m-0 border-b border-border px-4 py-2.5 text-sm">
          Collecting the {rupees(d.overdue_rs)} that is a month or more old would pay {share}% of what you owe{" "}
          {d.distributors.length === 1 ? d.distributors[0].name : "your distributors"}.
        </p>
      )}

      {groups.overdue.length > 0 && (
        <ul className="m-0 list-none divide-y divide-border p-0" aria-label="A month or more behind">
          {groups.overdue.map((c) => (
            <OverdueRow key={c.customer_id} c={c} today={d.today} busy={busy} onRemind={() => void remind(c)} />
          ))}
        </ul>
      )}

      <SayBox
        id="ledger-say"
        lang={lang}
        action="the udhaar book"
        examples={EXAMPLES}
        onSay={say}
        label={
          <>
            Tell the book <span lang="hi">· बोलकर लिखिए</span>
          </>
        }
      />

      {groups.open.length > 0 && (
        <div className="border-t border-border px-4 py-3">
          <h3 className="label-xs m-0 mb-2 text-muted">Running</h3>
          <ul className="m-0 list-none space-y-2 p-0 text-sm">
            {groups.open.map((c) => (
              <BriefRow key={c.customer_id} c={c} />
            ))}
          </ul>
        </div>
      )}

      {groups.settled.length > 0 && (
        <div className="border-t border-border px-4 py-2">
          {all ? (
            <ul className="m-0 list-none space-y-2 py-1 text-sm" aria-label="Paid off">
              {groups.settled.map((c) => (
                <BriefRow key={c.customer_id} c={c} />
              ))}
            </ul>
          ) : (
            <Button variant="ghost" className="-ml-3" onClick={() => setAll(true)}>
              Show {groups.settled.length} paid off
            </Button>
          )}
        </div>
      )}

      {d.note && <p className="m-0 border-t border-border px-4 py-2 text-xs text-muted">{d.note}</p>}
    </section>
  );
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0 px-3 py-3 sm:px-4">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={cx("mono m-0 text-lg font-semibold sm:text-h3", tone)}>{value}</dd>
    </div>
  );
}

function OverdueRow({ c, today, busy, onRemind }: { c: LedgerCustomer; today: string; busy: string | null; onRemind: () => void }) {
  const reminded = c.reminded_on === today;
  return (
    <li className="space-y-2 px-4 py-3">
      <div className="flex items-baseline justify-between gap-3">
        <p className="m-0 min-w-0">
          <span className="font-semibold">{c.label}</span>
          <span className="block text-sm text-muted">
            {sinceLabel(c)}
            {c.last_paid ? "" : ", nothing paid back yet"}
          </span>
        </p>
        <span className="mono shrink-0 text-lg font-semibold text-alert">{rupees(c.balance_rs)}</span>
      </div>
      {c.message && (
        <blockquote lang={c.lang} className="m-0 rounded-md border-l-2 border-accent bg-sunken px-3 py-2 text-sm">
          {c.message}
        </blockquote>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        {canSpeak() && c.message && (
          <Button
            variant="secondary"
            size="sm"
            icon={<Volume2 size={16} strokeWidth={1.75} aria-hidden="true" />}
            onClick={() => void speak(c.message, c.lang)}
            aria-label={`Play the settle-up note for ${c.label}`}
            title="Play voice note"
          />
        )}
        {reminded ? (
          <span className="badge text-normal">
            <Bell size={12} aria-hidden="true" /> Reminded today
          </span>
        ) : (
          <Button
            variant="secondary"
            size="sm"
            loading={busy === c.customer_id}
            disabled={Boolean(busy)}
            onClick={onRemind}
            icon={<Bell size={16} strokeWidth={1.75} aria-hidden="true" />}
          >
            Reminded
          </Button>
        )}
      </div>
    </li>
  );
}

function BriefRow({ c }: { c: LedgerCustomer }) {
  return (
    <li className="flex items-baseline justify-between gap-3">
      <span className="min-w-0">
        <span className="font-medium">{c.label}</span>
        <span className="block text-muted">{lastEntry(c, rupees)}</span>
      </span>
      <span className={cx("mono shrink-0", c.status === "settled" ? "text-muted" : "font-medium")}>
        {c.status === "settled" ? "Settled" : rupees(c.balance_rs)}
      </span>
    </li>
  );
}
