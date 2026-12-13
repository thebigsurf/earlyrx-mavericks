import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api";
import { isActive, lineFromCatalogue, needsCheck, type EditableLine } from "../../lib/order";
import { readBackText, yesNo } from "../../lib/speech";
import type { CatalogueItem, Lang } from "../../types";
import { VoiceBar, type VoiceTurn } from "../VoiceBar";

interface Props {
  lines: EditableLine[];
  catalogue: CatalogueItem[];
  defaultLang: string;
  pending: number;
  /** False when something else blocks approval; `blockReason` says what. */
  canApprove: boolean;
  blockReason: string;
  onUpdateLine: (key: string, fn: (l: EditableLine) => EditableLine) => void;
  onAddLine: (item: CatalogueItem, qty: number) => void;
  onApprove: () => void;
}

type Undo = { key: string; before: EditableLine } | { added: true };

const asLang = (x: string): Lang => (x === "mr" || x === "en" ? x : "hi");

const PENDING_REPLY: Record<Lang, (n: number) => string> = {
  hi: (n) => `Pehle ${n} line check kijiye, phir approve hoga.`,
  mr: (n) => `आधी ${n} ${n === 1 ? "ओळ" : "ओळी"} तपासा, मग मंजूर होईल.`,
  en: (n) => `${n} line${n === 1 ? "" : "s"} still need checking before I can approve.`,
};
const APPROVING_REPLY: Record<Lang, string> = {
  hi: "Order approve kar raha hoon.",
  mr: "ऑर्डर मंजूर करत आहे.",
  en: "Approving the order.",
};
const NOT_APPROVED: Record<Lang, string> = {
  hi: "Theek hai, approve nahi kiya.",
  mr: "ठीक आहे, मंजूर केले नाही.",
  en: "OK, not approved.",
};
const CANT_CONFIRM: Record<Lang, string> = {
  hi: "Is line mein koi dawai nahi chuni gayi. Pehle naam boliye.",
  mr: "या ओळीत औषध निवडलेले नाही. आधी नाव सांगा.",
  en: "That line has no medicine picked yet. Say the name first.",
};
const NOTHING_TO_UNDO: Record<Lang, string> = {
  hi: "Wapas lene ke liye kuch nahi hai.",
  mr: "परत घेण्यासारखे काही नाही.",
  en: "Nothing to undo.",
};

/**
 * Hands-free review: the clerk speaks edits instead of clicking. Each command changes one line, is shown on screen
 * and read back, and can be undone by voice. Approval by voice only happens when every line is already checked.
 */
/** The review desk's words for the mic's states: it changes lines and approves, it does not "send". */
const REVIEW_LABELS = {
  thinking: { en: "Making the change", hi: "बदल रहे हैं" },
  confirm: { en: "Say haan to approve", hi: "हाँ बोलिए, तो मंज़ूर होगा" },
};

export function HandsFreeReview({ lines, catalogue, defaultLang, pending, canApprove, blockReason, onUpdateLine, onAddLine, onApprove }: Props) {
  const [lang, setLang] = useState<Lang>(asLang(defaultLang));
  const history = useRef<Undo[]>([]);
  const latest = useRef<EditableLine[] | null>(lines);
  useEffect(() => {
    latest.current = lines;
    return () => { latest.current = null; };
  }, [lines]);
  /** "Approve kar doon?" was asked; the next utterance answers it. */
  const awaitingApprove = useRef<EditableLine[] | null>(null);

  const handle = useCallback(
    async (text: string): Promise<VoiceTurn> => {
      const changed = { heard: text, reply: "The order changed. Review the current lines and try again.", replyLang: "en", ok: false };
      const asked = awaitingApprove.current;
      if (asked) {
        awaitingApprove.current = null;
        const yn = yesNo(text);
        if (yn === "yes") {
          if (asked !== lines || latest.current !== lines) return changed;
          if (!canApprove) return { heard: text, reply: blockReason || "Not ready to approve yet.", replyLang: "en", ok: false };
          onApprove();
          return { heard: text, reply: APPROVING_REPLY[lang], replyLang: lang, ok: true };
        }
        if (yn === "no") return { heard: text, reply: NOT_APPROVED[lang], replyLang: lang, ok: true };
        // Anything else is a new command; approval waits to be asked again.
      }
      const active = lines.filter(isActive);
      const cmd = await api.voiceCommand({
        text,
        lang,
        lines: active.map((l, i) => ({ index: i + 1, raw_text: l.line.raw_text, brand: l.line.brand, sku_id: l.line.sku_id, qty: l.line.qty })),
      });
      // A manual edit, re-read or switch to another message supersedes an outstanding voice command.
      if (latest.current !== lines) return changed;
      const target = cmd.line ? active[cmd.line - 1] : undefined;
      if (cmd.line != null && !target) return { heard: text, reply: "That line is missing. Check the line number.", replyLang: "en", ok: false };
      const ok = (reply = cmd.reply): VoiceTurn => ({ heard: cmd.heard || text, reply, replyLang: cmd.reply_lang, ok: true });
      const product = cmd.sku_id ? catalogue.find((c) => c.sku_id === cmd.sku_id) : undefined;

      switch (cmd.action) {
        case "set_qty":
          if (!target || !cmd.qty) break;
          history.current.push({ key: target.key, before: target });
          onUpdateLine(target.key, (l) => ({ ...l, line: { ...l.line, qty: cmd.qty ?? l.line.qty } }));
          return ok();
        case "set_product":
          if (!target || !product) break;
          history.current.push({ key: target.key, before: target });
          onUpdateLine(target.key, (l) => ({ ...l, line: lineFromCatalogue(product, cmd.qty ?? l.line.qty, l.line.raw_text), resolution: "changed" }));
          return ok();
        case "remove":
          if (!target) break;
          history.current.push({ key: target.key, before: target });
          onUpdateLine(target.key, (l) => ({ ...l, resolution: "removed" }));
          return ok();
        case "add":
          if (!product) break;
          history.current.push({ added: true });
          onAddLine(product, cmd.qty ?? 1);
          return ok();
        case "undo": {
          const last = history.current.pop();
          if (!last) return ok(NOTHING_TO_UNDO[lang]);
          if ("added" in last) {
            const added = [...latest.current].reverse().find((l) => l.ai === null && isActive(l));
            if (added) onUpdateLine(added.key, (l) => ({ ...l, resolution: "removed" }));
          } else {
            onUpdateLine(last.key, () => last.before);
          }
          return ok();
        }
        case "read_back":
          return ok(readBackText(active.map((l) => l.line), lang));
        case "confirm": {
          const targets = target ? [target] : active.filter(needsCheck);
          if (targets.some((l) => !l.line.sku_id)) return ok(CANT_CONFIRM[lang]);
          for (const l of targets) {
            history.current.push({ key: l.key, before: l });
            onUpdateLine(l.key, (x) => ({ ...x, resolution: "confirmed" }));
          }
          return ok();
        }
        case "approve":
          if (pending > 0) return ok(PENDING_REPLY[lang](pending));
          if (!canApprove) return { heard: cmd.heard || text, reply: blockReason || "Not ready to approve yet.", replyLang: "en", ok: false };
          // Approving sends the order on, so it waits for a spoken yes.
          awaitingApprove.current = lines;
          return { ...ok(), listenNext: true };
        default:
          break;
      }
      return { heard: cmd.heard || text, reply: cmd.reply, replyLang: cmd.reply_lang, ok: false };
    },
    [blockReason, canApprove, catalogue, lang, lines, onAddLine, onApprove, onUpdateLine, pending],
  );

  return (
    <VoiceBar
      title="Hands-free review"
      hint="Speak your edits. Every change shows on screen and can be undone by saying “undo”."
      examples={lang === "en" ? ["line 2, 10 strips", "line 3 is right", "add 5 ORS", "approve"]
        : lang === "mr" ? ["ओळ 2 ला 10 पट्ट्या करा", "ओळ 3 काढा", "मंजूर"]
        : ["line 2 ko 10 patta karo", "line 3 sahi hai", "aur 5 ORS jodo", "approve karo"]}
      lang={lang}
      onLangChange={setLang}
      onUtterance={handle}
      compact
      labels={REVIEW_LABELS}
    />
  );
}
