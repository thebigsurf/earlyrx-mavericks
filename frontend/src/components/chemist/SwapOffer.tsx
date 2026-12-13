import { ArrowRight, Repeat2 } from "lucide-react";
import { fractionOf, janAushadhiRows, paise } from "../../lib/swap";
import type { SaltLine, SwapLine, SwapPlan } from "../../types";
import { Button } from "../ui/Button";

/**
 * Same salt, offered beside the order. A swap is offered only when the usual distributor can't fill a line and has
 * another brand of exactly the same salt, strength and form; the chemist takes it by tap or by saying "badal do".
 * Under it, folded away, the Jan Aushadhi generic's price for each salt on the order, for the patient who asks for
 * something cheaper (sold only at Jan Aushadhi Kendras).
 */
export function SwapOffer({ plan, disabled, onSwap }: { plan: SwapPlan; disabled?: boolean; onSwap: (refs: number[]) => void }) {
  const ja = janAushadhiRows(plan.salts);
  if (!plan.swaps.length && !ja.length) return null;
  const n = plan.swaps.length;
  const home = plan.home || "Your distributor";
  const headline =
    n === 1 ? `${home} can't fill ${plan.swaps[0].brand}. The same salt is in stock.` : `${home} can't fill ${n} items. The same salt is in stock.`;

  const generics = ja.length > 0 && <JanAushadhiPrices rows={ja} />;

  if (!n) {
    return <div className="rounded-lg border border-border bg-surface">{generics}</div>;
  }

  return (
    <section aria-labelledby="swap-h" className="overflow-hidden rounded-lg border border-border bg-surface">
      <header className="border-b border-dashed border-borderStrong px-4 py-2.5">
        <h3 id="swap-h" className="m-0 flex items-start gap-2 text-h3">
          <Repeat2 size={20} strokeWidth={1.75} aria-hidden="true" className="mt-1 shrink-0 text-accentText" />
          {headline}
        </h3>
        <p className="m-0 text-sm text-muted">
          Swapping keeps it in one delivery. <span lang="hi">वही साल्ट, वही ताक़त।</span>
        </p>
      </header>

      <ul className="m-0 list-none divide-y divide-border p-0">
        {plan.swaps.map((s) => (
          <li key={s.ref} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-4 py-3">
            <div className="min-w-0">
              <p className="m-0 flex flex-wrap items-center gap-x-2 font-semibold">
                <span className="text-muted line-through decoration-1">{s.brand}</span>
                <ArrowRight size={16} aria-label="becomes" className="shrink-0 text-muted" />
                <span>
                  {s.to_brand} <span className="mono font-normal">{s.to_qty || s.qty}</span>{" "}
                  <span className="text-sm font-normal text-muted">{s.unit}</span>
                </span>
              </p>
              <p className="m-0 text-sm text-muted">{s.why}</p>
              <p className="m-0 text-sm">{priceChange(s)}</p>
            </div>
            <Button variant="secondary" disabled={disabled} onClick={() => onSwap([s.ref])} aria-label={`Swap ${s.brand} for ${s.to_brand}`}>
              Swap <span lang="hi">· बदलें</span>
            </Button>
          </li>
        ))}
      </ul>

      <div className="space-y-2 border-t border-border px-4 py-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {n > 1 && (
            <Button
              variant="secondary"
              disabled={disabled}
              onClick={() => onSwap(plan.swaps.map((s) => s.ref))}
              icon={<Repeat2 size={16} aria-hidden="true" />}
            >
              Swap all {n}
            </Button>
          )}
          <span className="text-sm text-muted">
            Or say <span lang="hi">“badal do”</span>.
          </span>
        </div>
      </div>
      {generics && <div className="border-t border-border">{generics}</div>}
      {plan.note && <p className="m-0 border-t border-border px-4 py-2 text-xs text-muted">{plan.note}</p>}
    </section>
  );
}

/** What the swap does to the bill, at the distributor's (simulated) price per pack. */
function priceChange(s: SwapLine): string {
  const packs = s.to_qty || s.qty;
  const after = s.to_price_rs * packs;
  if (s.from_price_rs == null) return `${paise(after)} for ${packs} at ${paise(s.to_price_rs)} a pack.`;
  const before = s.from_price_rs * s.qty;
  const diff = Math.round((after - before) * 100) / 100;
  if (Math.abs(diff) < 0.01) return `Same cost: ${paise(after)}.`;
  return `${paise(before)} becomes ${paise(after)} (${diff > 0 ? "+" : "−"}${paise(Math.abs(diff))}).`;
}

function JanAushadhiPrices({ rows }: { rows: SaltLine[] }) {
  return (
    <details className="group px-4 py-2.5">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 text-sm font-semibold marker:hidden">
        <span>
          Jan Aushadhi price for {rows.length} {rows.length === 1 ? "salt" : "salts"} on this order
          <span className="ml-2 font-normal text-muted">for a patient who asks for cheaper</span>
        </span>
        <span aria-hidden="true" className="text-muted transition-transform group-open:rotate-90 motion-reduce:transition-none">
          ›
        </span>
      </summary>
      <ul className="m-0 mt-1 list-none space-y-2 p-0 pb-1">
        {rows.map((r) => {
          const g = r.jan_aushadhi!;
          const less = fractionOf(r.brand_mrp_rs, g.per_pack_rs);
          return (
            <li key={r.sku_id} className="text-[0.9375rem]">
              <p className="m-0">
                <span className="font-semibold">{r.brand}</span>
                {r.brand_mrp_rs != null && <span className="text-muted"> · MRP {paise(r.brand_mrp_rs)}</span>}
                <span className="text-muted"> · {r.pack}</span>
              </p>
              <p className="m-0 text-sm">
                Jan Aushadhi <span className="mono font-semibold">{paise(g.per_pack_rs!)}</span> for the same {r.pack}
                {less && <span className="text-normal"> · {less}</span>}
              </p>
              <p className="m-0 text-xs text-muted">
                {g.name}, drug code {g.drug_code}
                {g.match === "near" && g.note ? `. Near match: ${g.note}.` : "."}
              </p>
            </li>
          );
        })}
      </ul>
      <p className="m-0 border-t border-border pt-2 text-xs text-muted">
        Sold only at Jan Aushadhi Kendras. Prices from a copy of the PMBJP product list dated April 2025 and the A-Z Indian Medicine Dataset; check the current MRP before you
        quote it.
      </p>
    </details>
  );
}
