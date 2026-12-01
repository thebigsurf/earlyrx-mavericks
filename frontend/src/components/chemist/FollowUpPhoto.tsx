import { Camera, CheckCheck, Image as ImageIcon } from "lucide-react";
import { useRef, useState } from "react";
import type { ChemistSendResult } from "../../types";
import { Button } from "../ui/Button";

interface Props {
  /** Sends the photo as this shop's order. */
  onSend: (file: Blob, fileName: string) => Promise<ChemistSendResult | null>;
  /** A bundled photo of a handwritten list (read offline with no key), so judges can try it. */
  sampleUrl: string | null;
  sampleName: string | null;
  busy: boolean;
  onOpenInbox: (messageId: string) => void;
}

/**
 * The photo of the handwritten list stays welcome: today's habit is a WhatsApp photo, so it sits next to the mic as
 * the second way to send. The same order flow takes it; the clerk sees the photo and what was read from it.
 */
export function FollowUpPhoto({ onSend, sampleUrl, sampleName, busy, onOpenInbox }: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [sent, setSent] = useState<{ id: string; url: string; warning?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);

  const send = async (blob: Blob, name: string): Promise<void> => {
    setWorking(true);
    setError(null);
    const url = URL.createObjectURL(blob);
    const result = await onSend(blob, name);
    setWorking(false);
    if (result) setSent({ id: result.message_id, url, warning: result.warning });
    else {
      URL.revokeObjectURL(url);
      setError("Could not send the photo. Try again.");
    }
  };

  const sendSample = async (): Promise<void> => {
    if (!sampleUrl) return;
    try {
      const res = await fetch(sampleUrl);
      if (!res.ok) throw new Error("missing");
      await send(await res.blob(), sampleName ?? "list.jpg");
    } catch {
      setError("Could not load the sample photo. Check the server is running.");
    }
  };

  return (
    <section aria-labelledby="photo-h" className="rounded-lg border border-border bg-surface/70 px-4 py-3" data-testid="photo-order">
      <h2 id="photo-h" className="m-0 flex items-center gap-2 font-display text-lg font-semibold leading-tight">
        <Camera size={18} aria-hidden="true" className="text-accentText" />
        Or send a photo of your list
      </h2>
      <p className="m-0 text-sm text-muted">
        <span lang="hi">पर्ची की फ़ोटो भी चलेगी।</span> {sampleUrl ? "The sample is a real handwritten list, read with no key." : ""}
      </p>
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        tabIndex={-1}
        aria-label="Choose a photo of your list"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void send(f, f.name);
        }}
      />
      <div className="mt-2 flex flex-col gap-2 sm:flex-row">
        <Button variant="secondary" className="w-full sm:w-auto" disabled={busy || working} onClick={() => fileRef.current?.click()} icon={<Camera size={16} aria-hidden="true" />}>
          Take or choose a photo
        </Button>
        {sampleUrl && (
          <Button variant="ghost" className="w-full sm:w-auto" disabled={busy || working} onClick={() => void sendSample()} icon={<ImageIcon size={16} aria-hidden="true" />}>
            Send a sample photo
          </Button>
        )}
      </div>
      {error && (
        <p className="m-0 mt-2 text-sm text-alert" role="alert">
          {error}
        </p>
      )}
      {sent && (
        <div className="mt-3 flex items-center gap-3" role="status">
          <img src={sent.url} alt="The photo you sent" className="h-14 w-14 rounded-md object-cover" />
          <p className="m-0 flex min-w-0 flex-1 items-center gap-1 text-sm">
            <CheckCheck size={16} aria-hidden="true" className="shrink-0 text-normal" />
            {sent.warning ? "Sent. The clerk can read the photo manually." : "Sent. The clerk sees the photo and what we read from it."}
          </p>
          <Button variant="ghost" size="sm" onClick={() => onOpenInbox(sent.id)}>
            See it
          </Button>
        </div>
      )}
      {sent?.warning && <p className="panel-warn m-0 mt-2 text-sm" role="status">{sent.warning}</p>}
    </section>
  );
}
