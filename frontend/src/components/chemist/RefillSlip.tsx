import { Bell, Check, PackagePlus, Volume2 } from "lucide-react";
import { useCallback, useState } from "react";
import { api } from "../../api";
import { cx } from "../../lib/format";
import { toApiError, useAsync } from "../../lib/hooks";
import { dueLabel, every, groupPatients, remindedToday, stockTotals, units, type RefillTone } from "../../lib/refill";
import { canSpeak, speak } from "../../lib/speech";
import type { Lang, RefillAction, RefillPatient, RefillReport, RefillStockResult } from "../../types";
import { Button } from "../ui/Button";
import { useToast } from "../ui/Toast";
import { SayBox, type Heard } from "./SayBox";

const TONE: Record<RefillTone, string> = { alert: "text-alert", watch: "text-watch", normal: "text-normal", muted: "text-muted" };
const EXAMPLES: [string, string] = ["Sharma ji ne le liya", "Mehta aunty, Glycomet 500, do patta har mahine"];

/**
 * The shop's regular BP and diabetes patients, kept by voice. Who has run out or is about to, a reminder drafted in the
 * patient's own language (to play as a voice note or send as text), and the stock this week's refills need. Units for
 * patients who had stopped coming are marked as prompted, so a reminder never reads as an outbreak in the signal.
 * Patient names stay in the shop's register: the distributor, the audit log and the signal only see medicines and counts.
 */
export function RefillSlip({ chemistId, lang }: { chemistId: string; lang: Lang }) {
  const toast = useToast();
  const report = useAsync((s) => api.refills(chemistId, s), [chemistId]);
  const [busy, setBusy] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const [stockSent, setStockSent] = useState<RefillStockResult | null>(null);

  const apply = useCallback((r: RefillReport) => report.setData(r), [report]);

  // Anything that writes is read back first ("check"); the shop's yes sends the same words again to save them.
  const say = async (line: string, confirmed = false): Promise<Heard | null> => {
    try {
      const res = await api.refillVoice(chemistId, line, !confirmed);
      apply(res.report);
      return { reply: res.reply, ok: res.action !== "unclear", confirm: res.action === "check" };
    } catch (err) {
      toast.show("error", `Couldn't update the register. ${toApiError(err).message}`);
      return null;
    }
  };

  const act = async (p: RefillPatient, action: RefillAction): Promise<void> => {
    if (busy) return;
    setBusy(`${p.patient_id}:${action}`);
    try {
      apply(await api.refillAct(chemistId, p.patient_id, action));
      if (action === "remind") toast.show("success", `Marked ${p.label} as reminded. In this demo nothing is really sent.`);
      if (action === "stop")
        toast.show("success", `${p.label} won't get reminders any more.`, { label: "Undo", onClick: () => void act(p, "resume") });
      if (action === "resume") toast.show("success", `Reminders for ${p.label} are back on.`);
    } catch (err) {
      toast.show("error", `Couldn't update ${p.label}. ${toApiError(err).message}`);
    } finally {
      setBusy(null);
    }
  };

  const orderStock = async (): Promise<void> => {
    if (busy) return;
    setBusy("stock");
    try {
      const res = await api.sendRefillStock(chemistId);
      setStockSent(res);
      toast.show("success", "Refill stock order sent to your distributor.");
    } catch (err) {
      toast.show("error", `Couldn't send the stock order. ${toApiError(err).message}`);
    } finally {
      setBusy(null);
    }
  };

  const patients = report.data?.patients ?? [];
  const groups = groupPatients(patients);
  const lapsed = groups.now.filter((p) => p.status === "lapsed").length;
  const today = report.data?.today ?? "";
  const stock = report.data?.stock ?? [];
  const totals = stockTotals(stock);

  const head = (
    <header className="flex items-baseline justify-between gap-3 border-b border-dashed border-borderStrong px-4 py-2.5">
      <h2 id="refill-h" className="m-0 text-h3">
        Refills due{" "}
        <span lang="hi" className="text-base font-medium text-muted">
          · रिफ़िल
        </span>
      </h2>
      {patients.length > 0 && (
        <span className="label-xs shrink-0 text-muted">
          {patients.length} regular {patients.length === 1 ? "patient" : "patients"}
        </span>
      )}
    </header>
  );

  if (report.loading && !report.data) {
    return (
      <section aria-labelledby="refill-h" aria-busy="true" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="space-y-2 px-4 py-3" aria-label="Checking who is due a refill">
          <span className="block h-6 w-1/2 animate-pulse rounded bg-sunken motion-reduce:animate-none" />
          <span className="block h-4 w-full animate-pulse rounded bg-sunken motion-reduce:animate-none" />
        </div>
      </section>
    );
  }

  if (report.error || !report.data) {
    return (
      <section aria-labelledby="refill-h" className="overflow-hidden rounded-lg border border-border bg-surface">
        {head}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <p className="m-0 text-sm text-muted" role="status">
            Couldn&apos;t load your refill register.
          </p>
          <Button variant="secondary" size="sm" onClick={report.reload}>
            Try again
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section aria-labelledby="refill-h" className="overflow-hidden rounded-lg border border-border bg-surface">
      {head}

      <div className="border-b border-border px-4 py-3">
        <p className="m-0 text-h3">
          {groups.now.length === 0
            ? "Nobody has run out today."
            : `${groups.now.length} ${groups.now.length === 1 ? "patient needs" : "patients need"} their medicine now.`}
        </p>
        <p className="m-0 text-sm text-muted">
          {lapsed > 0 && `${lapsed} ran out and haven't come back; a reminder is often all it takes. `}
          {groups.soon.length > 0 && `${groups.soon.length} more run out this week.`}
          {lapsed === 0 && groups.soon.length === 0 && "Reminders are drafted in each patient's language."}
        </p>
      </div>

      {groups.now.length > 0 && (
        <ul className="m-0 list-none divide-y divide-border p-0" aria-label="Patients who need their medicine now">
          {groups.now.map((p) => (
            <NowRow key={p.patient_id} p={p} today={today} busy={busy} onAct={(a) => void act(p, a)} />
          ))}
        </ul>
      )}

      {groups.soon.length > 0 && (
        <div className="border-t border-border px-4 py-3">
          <h3 className="label-xs m-0 mb-2 text-muted">This week</h3>
          <ul className="m-0 list-none space-y-1.5 p-0 text-sm">
            {groups.soon.map((p) => (
              <BriefRow key={p.patient_id} p={p} />
            ))}
          </ul>
        </div>
      )}

      <SayBox
        id="refill-say"
        lang={lang}
        action="the register"
        examples={EXAMPLES}
        onSay={say}
        label={
          <>
            Tell the register <span lang="hi">· बोलकर बताइए</span>
          </>
        }
      />

      {stock.length > 0 && (
        <div className="space-y-2 border-t border-border px-4 py-3">
          <h3 className="label-xs m-0 text-muted">Stock for this week&apos;s refills</h3>
          <p className="m-0 text-sm">
            {stock.map((s, i) => (
              <span key={s.sku_id}>
                {i > 0 && ", "}
                <span className="whitespace-nowrap">
                  <span className="font-medium">{s.brand}</span> × {units(s.qty, s.unit)}
                </span>
              </span>
            ))}
            .
          </p>
          {stockSent ? (
            <p className="m-0 text-sm" aria-live="polite">
              <Check size={16} strokeWidth={2} aria-hidden="true" className="mr-1 inline text-normal" />
              Sent to your distributor.
              {stockSent.prompted_units > 0 &&
                ` ${stockSent.prompted_units} ${stockSent.prompted_units === 1 ? "unit is" : "units are"} for patients who had stopped coming, so the outbreak watch won't count them as new illness.`}
            </p>
          ) : report.data?.stock_ordered_on ? (
            <p className="m-0 text-sm">
              <Check size={16} strokeWidth={2} aria-hidden="true" className="mr-1 inline text-normal" />
              Already ordered today.
            </p>
          ) : (
            <>
              <Button
                className="w-full sm:w-auto"
                icon={<PackagePlus size={18} strokeWidth={1.75} aria-hidden="true" />}
                loading={busy === "stock"}
                disabled={Boolean(busy)}
                onClick={() => void orderStock()}
              >
                Order refill stock ({stock.length} {stock.length === 1 ? "item" : "items"})
              </Button>
              {totals.lapsed > 0 && (
                <p className="m-0 text-xs text-muted">
                  {totals.lapsed} of these are for patients who stopped coming. They go in as reminder-led, not as demand, so the outbreak watch
                  doesn&apos;t mistake them for new illness.
                </p>
              )}
            </>
          )}
        </div>
      )}

      {groups.rest.length > 0 && (
        <div className="border-t border-border px-4 py-2">
          {all ? (
            <ul className="m-0 list-none space-y-1.5 py-1 text-sm" aria-label="Everyone else on the register">
              {groups.rest.map((p) => (
                <BriefRow key={p.patient_id} p={p} busy={busy} onResume={() => void act(p, "resume")} />
              ))}
            </ul>
          ) : (
            <Button variant="ghost" className="-ml-3" onClick={() => setAll(true)}>
              Show the other {groups.rest.length} on the register
            </Button>
          )}
        </div>
      )}

      {report.data.note && <p className="m-0 border-t border-border px-4 py-2 text-xs text-muted">{report.data.note}</p>}
    </section>
  );
}

function NowRow({ p, today, busy, onAct }: { p: RefillPatient; today: string; busy: string | null; onAct: (a: RefillAction) => void }) {
  const when = dueLabel(p);
  const reminded = remindedToday(p, today);
  const pending = (a: RefillAction): boolean => busy === `${p.patient_id}:${a}`;
  return (
    <li className="space-y-2 px-4 py-3">
      <div className="flex items-baseline justify-between gap-3">
        <p className="m-0 min-w-0">
          <span className="font-semibold">{p.label}</span>{" "}
          <span className="block text-sm text-muted">
            {p.brand}, {units(p.qty, p.unit)} {every(p.every_days)}
          </span>
        </p>
        <span className={cx("shrink-0 text-right text-sm font-medium", TONE[when.tone])}>
          {when.en}
          <span lang="hi" className="block text-xs font-normal text-muted">
            {when.hi}
          </span>
        </span>
      </div>
      <blockquote lang={p.lang} className="m-0 rounded-md border-l-2 border-accent bg-sunken px-3 py-2 text-sm">
        {p.message}
      </blockquote>
      <div className="flex flex-wrap items-center gap-1.5">
        {canSpeak() && (
          <Button
            variant="secondary"
            size="sm"
            icon={<Volume2 size={16} strokeWidth={1.75} aria-hidden="true" />}
            onClick={() => void speak(p.message, p.lang)}
            aria-label={`Play the reminder for ${p.label}`}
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
            loading={pending("remind")}
            disabled={Boolean(busy)}
            onClick={() => onAct("remind")}
            icon={<Bell size={16} strokeWidth={1.75} aria-hidden="true" />}
          >
            Mark reminded
          </Button>
        )}
        <Button
          variant="secondary"
          size="sm"
          loading={pending("bought")}
          disabled={Boolean(busy)}
          onClick={() => onAct("bought")}
          icon={<Check size={16} strokeWidth={2} aria-hidden="true" />}
        >
          Mark bought
        </Button>
        <Button variant="ghost" size="sm" loading={pending("stop")} disabled={Boolean(busy)} onClick={() => onAct("stop")}>
          Stop reminders
          <span className="sr-only"> for {p.label}</span>
        </Button>
      </div>
    </li>
  );
}

function BriefRow({ p, busy, onResume }: { p: RefillPatient; busy?: string | null; onResume?: () => void }) {
  const when = dueLabel(p);
  return (
    <li className="flex items-center justify-between gap-3">
      <span className="min-w-0">
        <span className="font-medium">{p.label}</span> <span className="text-muted">{p.brand}</span>
      </span>
      {p.status === "stopped" && onResume ? (
        <Button variant="ghost" size="sm" loading={busy === `${p.patient_id}:resume`} disabled={Boolean(busy)} onClick={onResume}>
          Restart reminders
          <span className="sr-only"> for {p.label}</span>
        </Button>
      ) : (
        <span className={cx("shrink-0", TONE[when.tone])}>{when.en}</span>
      )}
    </li>
  );
}
