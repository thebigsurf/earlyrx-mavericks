import { useState } from "react";
import { Megaphone } from "lucide-react";
import { fetchPublicPreview, publishAlert, type PublicAlert } from "../../lib/publicAlerts";
import { AlertCard } from "../../pages/PublicAlerts";

/** "Publish to the public": only for a confirmed alert. Shows exactly what people will see on /alerts. */
export function PublishPublic({ alertId, status, officer }: { alertId: string; status: string; officer: string }) {
  const [preview, setPreview] = useState<PublicAlert | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  if (status !== "confirmed") return null;

  const open = async () => {
    setMsg("");
    try {
      setPreview(await fetchPublicPreview(alertId));
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not load the preview.");
    }
  };
  const publish = async () => {
    setBusy(true);
    try {
      setPreview(await publishAlert(alertId, officer));
      setMsg("Published. People can now see and hear this advisory on the Health alerts page.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not publish.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="m-0 text-lg font-semibold">Public advisory</h2>
      <p className="m-0 mt-1 text-muted">Nothing reaches the public until you publish it.</p>
      {!preview ? (
        <button type="button" onClick={open} className="mt-3 inline-flex min-h-11 items-center gap-1.5 rounded-md border border-borderStrong px-3 font-semibold">
          <Megaphone size={18} aria-hidden="true" /> Publish to the public
        </button>
      ) : (
        <div className="mt-3 space-y-3">
          <p className="m-0 text-sm font-semibold">What the public will see:</p>
          <AlertCard alert={preview} lang="en" />
          {!preview.published && (
            <button type="button" disabled={busy} onClick={publish} className="inline-flex min-h-11 items-center gap-1.5 rounded-md bg-accent px-4 font-semibold text-accentFg">
              <Megaphone size={18} aria-hidden="true" /> {busy ? "Publishing…" : "Publish now"}
            </button>
          )}
        </div>
      )}
      {msg && <p role="status" className="m-0 mt-3">{msg}</p>}
    </section>
  );
}
