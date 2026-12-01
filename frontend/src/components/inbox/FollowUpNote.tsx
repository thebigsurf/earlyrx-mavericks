import { PhoneCall } from "lucide-react";
import { fmtTime } from "../../lib/format";
import { lineChangeText, noteChanges, type ChangedLine, type FollowUpNote as Note } from "../../lib/followup";

/**
 * On the clerk's order: what the chemist changed after sending (before billing, merged into the lines with a marker),
 * or, on a small order made after billing, which billed order it belongs to.
 */
export function FollowUpNote({ note, removed }: { note: Note | null | undefined; removed?: { brand?: string | null; raw_text?: string }[] }) {
  const changes = noteChanges(note);
  if (!note || (changes.length === 0 && !removed?.length)) return null;
  return (
    <div className="rounded-lg border-2 border-watch bg-watchBg px-4 py-3 text-watch" role="note" data-testid="followup-note">
      <p className="m-0 flex items-center gap-2 font-semibold">
        <PhoneCall size={16} aria-hidden="true" />
        {note.after_billing ? (
          <>Added after billing{note.order_sent_at ? `, to the order sent at ${fmtTime(note.order_sent_at)}` : ""}. Approve it like any order.</>
        ) : (
          <>Changed by the chemist after sending. Lines marked below.</>
        )}
      </p>
      <ul className="m-0 mt-1 list-disc space-y-0.5 pl-5 text-text">
        {changes.map((c, i) => (
          <li key={`${c}-${i}`}>{c}</li>
        ))}
      </ul>
      {removed && removed.length > 0 && (
        <p className="m-0 mt-1 text-sm text-text">Taken off the order: {removed.map((r) => r.brand || r.raw_text).join(", ")}.</p>
      )}
    </div>
  );
}

/** The marker on one line the chemist added or changed after sending. */
export function FollowUpLineTag({ line }: { line: ChangedLine | null | undefined }) {
  const text = lineChangeText(line);
  if (!text) return null;
  return (
    <p className="m-0 mt-1 inline-flex items-center gap-1 rounded-sm bg-watchBg px-1.5 text-xs font-semibold text-watch" data-testid="followup-line">
      <PhoneCall size={12} aria-hidden="true" /> {text}
    </p>
  );
}
