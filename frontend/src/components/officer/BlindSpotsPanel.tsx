import { EyeOff } from "lucide-react";
import { useState } from "react";
import type { BlindSpot, BlindSpots } from "../../types";
import { Capped, StatTile } from "./Layout";

function Group({ title, items, hint }: { title: string; items: BlindSpot[]; hint: string }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1.5">
      <p className="m-0 text-sm font-semibold">{title} <span className="font-normal text-muted">· {hint}</span></p>
      <Capped
        className="m-0 grid list-none gap-1.5 p-0 text-sm sm:grid-cols-2"
        items={items.map((s) => (
          <li key={`${s.kind}-${s.id}`} className="rounded-md border border-border bg-bg px-2.5 py-1.5">
            <span className="block">
              {s.name} <span className="text-muted">{s.kind === "no_asha" ? s.pin : `${s.area} (${s.pin})`}</span>
            </span>
            <span className="block text-xs text-muted">{s.why}</span>
          </li>
        ))}
      />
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
          <dl aria-label="Blind spots by kind" className="m-0 grid grid-cols-2 gap-2 md:grid-cols-4">
            <StatTile label="Regular shops gone quiet" value={spots.silent_chemists.length} />
            <StatTile label="ASHAs without a recent report" value={spots.silent_ashas.length} />
            <StatTile label="No ASHA here" value={spots.no_asha.length} />
            <StatTile label="Shops we cannot see" value={spots.not_customers.length} />
          </dl>
          <div className="grid items-start gap-x-6 gap-y-3 lg:grid-cols-2">
            <Group title="Regular shops gone quiet" hint="ask the salesman to call" items={spots.silent_chemists} />
            <Group title="ASHAs without a recent report" hint="check in with them" items={spots.silent_ashas} />
            <Group title="No ASHA here" hint="nobody can check on the ground; left off the ASHA visit list" items={spots.no_asha} />
          </div>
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
