import { EyeOff } from "lucide-react";
import { useState } from "react";
import type { BlindSpot, BlindSpots } from "../../types";

function Group({ title, items, hint }: { title: string; items: BlindSpot[]; hint: string }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1">
      <p className="m-0 text-sm font-semibold">{title} <span className="font-normal text-muted">· {hint}</span></p>
      <ul className="m-0 list-none space-y-1 p-0 text-sm">
        {items.map((s) => (
          <li key={`${s.kind}-${s.id}`} className="flex flex-wrap justify-between gap-x-3">
            <span>
              {s.name} <span className="text-muted">{s.kind === "no_asha" ? s.pin : `${s.area} (${s.pin})`}</span>
            </span>
            <span className="text-muted">{s.why}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Who in the alerting pin codes has gone quiet, so the officer knows where the picture is incomplete. */
export function BlindSpotsPanel({ spots }: { spots: BlindSpots }) {
  const [showInvisible, setShowInvisible] = useState(false);
  const any = spots.silent_chemists.length + spots.silent_ashas.length + spots.no_asha.length + spots.not_customers.length > 0;
  return (
    <section aria-labelledby="blind-h" className="card space-y-3">
      <div className="space-y-1">
        <h2 id="blind-h" className="flex items-center gap-2 text-h3">
          <EyeOff size={18} aria-hidden="true" /> Blind spots
        </h2>
        <p className="m-0 text-sm">{spots.summary}</p>
      </div>
      {any && (
        <>
          <Group title="Regular shops gone quiet" hint="ask the salesman to call" items={spots.silent_chemists} />
          <Group title="ASHAs without a recent report" hint="check in with them" items={spots.silent_ashas} />
          <Group title="No ASHA here" hint="nobody can check on the ground" items={spots.no_asha} />
          {spots.not_customers.length > 0 && (
            <div className="space-y-1">
              <button type="button" onClick={() => setShowInvisible((v) => !v)} aria-expanded={showInvisible}
                className="min-h-11 text-sm font-semibold text-accentText underline">
                {showInvisible ? "Hide" : "Show"} {spots.not_customers.length} shop{spots.not_customers.length === 1 ? "" : "s"} we cannot see
              </button>
              {showInvisible && <Group title="Shops we cannot see" hint="no orders in 28 days" items={spots.not_customers} />}
            </div>
          )}
        </>
      )}
      <p className="m-0 text-xs text-muted">From the shop order log and ASHA reports up to {spots.as_of}. Simulated for the demo.</p>
    </section>
  );
}
