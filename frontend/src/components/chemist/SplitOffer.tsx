import { Split } from "lucide-react";
import { rupees } from "../../lib/split";
import type { SplitPlan } from "../../types";
import { Button } from "../ui/Button";

/**
 * The order split across the chemist's distributors, offered beside "Send to distributor": which part goes where and
 * why (out of stock at the usual one, cheaper, over the credit room). Sending it is the chemist's choice, by tap or by
 * saying "baant do".
 */
export function SplitOffer({ plan, disabled, onSend }: { plan: SplitPlan; disabled?: boolean; onSend: () => void }) {
  const home = plan.parts.find((p) => !p.simulated);
  const homeName = home?.short_name ?? "your usual distributor";
  // The usual distributor has none of it: the whole order goes to one other distributor.
  const moveAll = !home && plan.parts.length === 1 ? plan.parts[0] : null;
  const short = plan.lines_moved_for_stock;
  const overCredit = plan.parts.some((p) => p.over_credit);
  const unfilled = plan.unfilled.length;
  const headline = moveAll
    ? unfilled
      ? `Your usual distributor can't fill this. ${moveAll.short_name} has part of it. Send that there?`
      : `Your usual distributor can't fill this. ${moveAll.short_name} has it all. Send it there?`
    : short > 0
      ? `${homeName} is short of ${short} ${short === 1 ? "item" : "items"}. Split the order?`
      : `Split it and save ${rupees(plan.saving_rs)}?`;

  return (
    <section aria-labelledby="split-h" className="overflow-hidden rounded-lg border border-border bg-surface">
      <header className="border-b border-dashed border-borderStrong px-4 py-2.5">
        <h3 id="split-h" className="m-0 flex items-start gap-2 text-h3">
          <Split size={20} strokeWidth={1.75} aria-hidden="true" className="mt-1 shrink-0 text-accentText" />
          {headline}
        </h3>
        <p className="m-0 text-sm text-muted">
          {short > 0 && plan.saving_rs >= 1 ? `It also saves ${rupees(plan.saving_rs)}. ` : ""}
          {moveAll ? `It goes to ${moveAll.short_name}, within your credit with it.` : "Each part goes to one of your distributors, within your credit with it."}
        </p>
      </header>

      <ul className="m-0 list-none divide-y divide-border p-0">
        {plan.parts.map((part) => {
          const moved = part.lines.filter((l) => l.why);
          const rest = part.lines.filter((l) => !l.why);
          return (
            <li key={part.distributor_id} className="px-4 py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <p className="m-0 font-semibold">
                  {part.name}
                  {part.simulated && <span className="badge ml-2 align-middle text-muted">simulated</span>}
                </p>
                <span className="mono text-lg">{rupees(part.total_rs)}</span>
              </div>
              <p className="m-0 text-sm text-muted">
                {part.lines.length} {part.lines.length === 1 ? "line" : "lines"} · delivers {part.delivers}
              </p>
              {rest.length > 0 && <p className="m-0 mt-1 text-[0.9375rem]">{rest.map((l) => `${l.brand} ${l.qty}`).join(", ")}</p>}
              {moved.length > 0 && (
                <ul className="m-0 mt-1 list-none space-y-0.5 p-0 text-[0.9375rem]">
                  {moved.map((l) => (
                    <li key={l.sku_id}>
                      <span className="font-medium">
                        {l.brand} {l.qty}
                      </span>{" "}
                      <span className="text-sm text-muted">· {l.why}</span>
                    </li>
                  ))}
                </ul>
              )}
              {part.over_credit && <p className="m-0 mt-1 text-sm font-medium text-watch">This part is over your credit room here.</p>}
            </li>
          );
        })}
        {plan.unfilled.length > 0 && (
          <li className="bg-watchBg px-4 py-3 text-sm text-watch">
            Nobody has {plan.unfilled.map((u) => `${u.brand} ${u.qty}`).join(", ")} in stock. It goes to {homeName} to source.
          </li>
        )}
      </ul>

      <div className="space-y-2 border-t border-border px-4 py-3">
        {overCredit ? (
          <p className="m-0 text-sm font-medium text-watch">
            Can't send this split: it goes over your credit room at{" "}
            {plan.parts
              .filter((p) => p.over_credit)
              .map((p) => p.short_name)
              .join(", ")}
            . Clear some dues or take lines off first.
          </p>
        ) : (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Button variant="secondary" onClick={onSend} disabled={disabled} icon={<Split size={16} aria-hidden="true" />}>
              {moveAll ? (
                <>
                  Send to {moveAll.short_name} <span lang="hi">· वहाँ भेजें</span>
                </>
              ) : (
                <>
                  Send split <span lang="hi">· बाँट कर भेजें</span>
                </>
              )}
            </Button>
            <span className="text-sm text-muted">
              Or say <span lang="hi">“baant do”</span>.
            </span>
          </div>
        )}
        <p className="m-0 text-xs text-muted">{plan.note}</p>
      </div>
    </section>
  );
}
