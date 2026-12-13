import { Check, ChevronDown, Megaphone, PackageX, Save, Store, Tag, Users, X } from "lucide-react";
import { useCallback, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/States";
import { useToast } from "../components/ui/Toast";
import { VoiceBar, type VoiceTurn } from "../components/VoiceBar";
import { useAuth } from "../lib/AuthContext";
import { cx, fmtTime } from "../lib/format";
import { toApiError, useAsync, useDocumentTitle } from "../lib/hooks";
import { isNo, isYes } from "../lib/speech";
import type { FieldMention, FieldNote, Lang } from "../types";

const EXAMPLES: Record<Lang, string[]> = {
  hi: ["Kohinoor Medical gaya. Dolo 650 aur ORS khatam, customers Electral maang rahe the. Agency wale 10% scheme de rahe hain"],
  mr: ["रोहित मेडिकल स्टोर्स मध्ये डोलो 650 संपले, ग्राहक ORS मागत आहेत"],
  en: ["Gupta Medical: ran out of Calpol 650 and Sporlac, customers asking for zinc tablets"],
};

const SAVED: Record<Lang, (n: number) => string> = {
  hi: (n) => `Save ho gaya. ${n} ${n === 1 ? "cheez" : "cheezein"} stock radar mein jud ${n === 1 ? "gayi" : "gayin"}.`,
  mr: (n) => `सेव्ह झाले. ${n} वस्तू स्टॉक रडारमध्ये ${n === 1 ? "जोडली" : "जोडल्या"}.`,
  en: (n) => `Saved. ${n} item${n === 1 ? "" : "s"} added to the stock radar.`,
};
const DROPPED: Record<Lang, string> = {
  hi: "Theek hai, save nahi kiya.",
  mr: "ठीक आहे, सेव्ह केले नाही.",
  en: "OK, not saved.",
};
const WHICH_SHOP: Record<Lang, string> = {
  hi: "Kaunsi dukaan? Neeche se chuniye.",
  mr: "कोणते दुकान? खालून निवडा.",
  en: "Which shop? Pick it below.",
};

function MentionList({ items, icon, title, tone }: { items: FieldMention[]; icon: ReactNode; title: string; tone: string }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1">
      <p className={cx("m-0 flex items-center gap-1.5 text-sm font-semibold", tone)}>{icon}{title}</p>
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
        {items.map((m) => (
          <li key={m.sku_id} className="rounded-full border border-border bg-surface px-3 py-1 text-sm">
            {m.brand}
            {m.qty ? <span className="ml-1 tabular-nums text-muted">× {m.qty}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Phrases({ items, icon, title }: { items: string[]; icon: ReactNode; title: string }) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1">
      <p className="m-0 flex items-center gap-1.5 text-sm font-semibold">{icon}{title}</p>
      <ul className="m-0 list-disc space-y-0.5 pl-5 text-sm">
        {items.map((x) => <li key={x}>“{x}”</li>)}
      </ul>
    </div>
  );
}

export function NoteCard({ note }: { note: FieldNote }) {
  return (
    <div className="space-y-3">
      <MentionList items={note.ran_out} title="Ran out at the shop" tone="text-alert" icon={<PackageX size={16} aria-hidden="true" />} />
      <MentionList items={note.asked_for} title="Customers asked for" tone="text-watch" icon={<Users size={16} aria-hidden="true" />} />
      <Phrases items={note.competitor} title="Competitor" icon={<Megaphone size={16} aria-hidden="true" />} />
      <Phrases items={note.schemes} title="Scheme or offer" icon={<Tag size={16} aria-hidden="true" />} />
      <MentionList items={note.other_items} title="Also mentioned" tone="text-muted" icon={<Check size={16} aria-hidden="true" />} />
    </div>
  );
}

/**
 * The salesman's screen: a 30-second voice note after a shop visit becomes the shop, what ran out, what customers
 * asked for, and any competitor or scheme. Saved only on a yes; ran-out and asked-for items join the stock radar.
 */
export function FieldNotes() {
  useDocumentTitle("Visit notes");
  const { user } = useAuth();
  const toast = useToast();
  const [lang, setLang] = useState<Lang>("hi");
  const [draft, setDraftState] = useState<FieldNote | null>(null);
  const draftRef = useRef<FieldNote | null>(null);
  const [saving, setSaving] = useState(false);
  const recent = useAsync((s) => api.fieldNotes(s), []);

  const setDraft = (n: FieldNote | null): void => {
    draftRef.current = n;
    setDraftState(n);
  };

  const save = useCallback(async (): Promise<number | null> => {
    const d = draftRef.current;
    if (!d || !d.chemist_id) return null;
    setSaving(true);
    try {
      const out = await api.fieldSave({ text: d.text, lang, chemist_id: d.chemist_id, salesman: user?.name ?? "Salesman" });
      setDraft(null);
      recent.reload();
      toast.show("success", `Saved for ${out.note.shop?.shop_name ?? "the shop"}.`);
      return out.stockouts_added;
    } catch (err) {
      toast.show("error", `Could not save. ${toApiError(err).message}`);
      return null;
    } finally {
      setSaving(false);
    }
  }, [lang, recent, toast, user]);

  const handle = useCallback(
    async (said: string): Promise<VoiceTurn> => {
      const d = draftRef.current;
      if (d && isYes(said) && !isNo(said)) {
        if (!d.chemist_id) return { heard: said, reply: WHICH_SHOP[lang], replyLang: lang, ok: false };
        const n = await save();
        return n === null
          ? { heard: said, reply: "Could not save.", replyLang: "en", ok: false }
          : { heard: said, reply: SAVED[lang](n), replyLang: lang, ok: true };
      }
      if (d && isNo(said) && said.trim().split(/\s+/).length <= 3) {
        setDraft(null);
        return { heard: said, reply: DROPPED[lang], replyLang: lang, ok: true };
      }
      const note = await api.fieldRead({ text: said, lang });
      setDraft(note);
      const found = note.ran_out.length + note.asked_for.length + note.competitor.length + note.schemes.length > 0;
      const reply = !note.shop && note.shop_candidates.length && found ? `${WHICH_SHOP[lang]} ${note.summary}` : note.summary;
      return { heard: said, reply, replyLang: lang, ok: found, listenNext: found && !!note.shop };
    },
    [lang, save],
  );

  const pickShop = async (chemistId: string): Promise<void> => {
    const d = draftRef.current;
    if (!d) return;
    try {
      setDraft(await api.fieldRead({ text: d.text, lang, chemist_id: chemistId }));
    } catch (err) {
      toast.show("error", toApiError(err).message);
    }
  };

  const found = draft && draft.ran_out.length + draft.asked_for.length + draft.competitor.length + draft.schemes.length > 0;

  return (
    <div className="mx-auto max-w-3xl space-y-3 px-4 py-4 md:px-6 lg:max-w-6xl">
      <header className="space-y-1">
        <h1 className="text-h2">
          Visit notes <span lang="hi" className="text-muted">/ दुकान की बात</span>
        </h1>
        <p className="m-0 text-muted">
          After a shop visit, say what you heard. What ran out and what customers asked for goes straight to the{" "}
          <Link to="/distributor/radar" className="font-semibold text-accentText underline">stock radar</Link>.
        </p>
      </header>

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
      <VoiceBar
        title="Speak your visit note"
        hint="Name the shop, what ran out, what customers asked for, any competitor or scheme. Saved only when you say yes."
        examples={EXAMPLES[lang]}
        lang={lang}
        onLangChange={setLang}
        onUtterance={handle}
        disabled={saving}
        labels={{ thinking: { en: "Reading your note", hi: "समझ रहे हैं" }, confirm: { en: "Say haan to save", hi: "हाँ बोलिए, तो सेव होगा" } }}
      />

      <div className="min-w-0 space-y-3">
      {draft && (
        <section aria-label="Visit note to save" className="card space-y-3" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="m-0 flex items-center gap-2 font-semibold">
              <Store size={18} aria-hidden="true" />
              {draft.shop ? (
                <>
                  {draft.shop.shop_name} <span className="font-normal text-muted">{draft.shop.area}</span>
                </>
              ) : (
                <span className="text-watch">Which shop?</span>
              )}
            </p>
            <span className="text-xs text-muted">Read by rules, from your words only</span>
          </div>
          {!draft.shop && (
            <div className="flex flex-wrap gap-2" role="group" aria-label="Pick the shop">
              {draft.shop_candidates.length === 0 && <p className="m-0 text-sm text-muted">No shop name heard. Say it again with the shop's name.</p>}
              {draft.shop_candidates.map((c) => (
                <button key={c.chemist_id} type="button" onClick={() => void pickShop(c.chemist_id)}
                  className="min-h-11 rounded-full border border-border bg-surface px-4 text-sm font-semibold hover:bg-sunken">
                  {c.shop_name} <span className="font-normal text-muted">{c.area}</span>
                </button>
              ))}
            </div>
          )}
          {found ? <NoteCard note={draft} /> : <p className="m-0 text-sm text-muted">No medicine, competitor or scheme heard in that note.</p>}
          <div className="flex gap-2">
            <Button onClick={() => void save()} disabled={saving || !draft.chemist_id || !found} icon={<Save size={16} aria-hidden="true" />}>
              Save note
            </Button>
            <Button variant="ghost" onClick={() => setDraft(null)} icon={<X size={16} aria-hidden="true" />}>
              Discard
            </Button>
          </div>
        </section>
      )}

      <section aria-labelledby="recent-h" className="space-y-2">
        <h2 id="recent-h" className="flex items-center gap-2 text-h3">
          Recent visit notes
          {recent.data && recent.data.length > 0 && <span className="mono rounded-full bg-sunken px-2 text-sm font-normal">{recent.data.length}</span>}
        </h2>
        {recent.data && recent.data.length === 0 && (
          <EmptyState icon={Store} title="No visit notes yet" body="Notes you save appear here and on the stock radar." />
        )}
        {/* Newest first. The latest note is open unless a new reading is waiting above; older ones are one line each. */}
        <ul className="m-0 max-h-[32rem] list-none space-y-2 overflow-y-auto p-0 lg:max-h-[calc(100dvh-13rem)]">
          {(recent.data ?? []).map((r, i) => (
            <li key={r.note_id}>
              <details open={i === 0 && !draft} className="group rounded-lg border border-border bg-surface">
                <summary className="flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-1.5 text-sm [&::-webkit-details-marker]:hidden">
                  <span className="font-semibold">{r.note.shop?.shop_name ?? "Shop"}</span>
                  {r.note.ran_out.length > 0 && (
                    <span className="inline-flex items-center gap-1 text-alert">
                      <PackageX size={14} aria-hidden="true" />
                      <span className="mono">{r.note.ran_out.length}</span> ran out
                    </span>
                  )}
                  {r.note.asked_for.length > 0 && (
                    <span className="inline-flex items-center gap-1 text-watch">
                      <Users size={14} aria-hidden="true" />
                      <span className="mono">{r.note.asked_for.length}</span> asked for
                    </span>
                  )}
                  <span className="ml-auto text-muted">{r.salesman} · {fmtTime(r.at)}</span>
                  <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted group-open:rotate-180" />
                </summary>
                <div className="space-y-2 border-t border-border px-4 py-3">
                  <p className="m-0 text-sm text-muted">“{r.note.text}”</p>
                  <NoteCard note={r.note} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      </section>
      </div>
      </div>
    </div>
  );
}
