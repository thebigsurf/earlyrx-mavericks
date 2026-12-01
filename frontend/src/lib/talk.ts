/**
 * What the chemist means when an order is already on screen: repeat the question, undo, start over, remove a line,
 * a plain "no", or a correction ("ORS paanch nahi, das"). Pure functions so the talk-back rules are tested without
 * a browser or a server.
 */
import type { OrderLine } from "../types";
import { NO_WORDS, YES_FILLER, YES_WORDS } from "./speech";

/** Lower case, punctuation gone, single spaces. Works for Devanagari too (no \b, which is ASCII-only in JS). */
export function norm(text: string): string {
  return text
    .toLowerCase()
    .replace(/[‘’'"“”]/g, "")
    .replace(/[,.!?।|;:]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const words = (text: string): string[] => norm(text).split(" ").filter(Boolean);

/** "Samajh nahi aaya", "phir se", "dobara": say the question again, slower. Never counts as a wrong answer. */
const REPEAT = /(samajh nahi|samajh nahin|samjh nahi|samjha nahi|samjhe nahi|samajh na|phir se|fir se|phirse|firse|dobara|kya bola|kya kaha|repeat|say again|once more|समझ नहीं|समझा नहीं|फिर से|दोबारा|क्या बोला|समजलं नाही|समजले नाही|कळलं नाही|पुन्हा)/u;
export const isRepeat = (text: string): boolean => REPEAT.test(norm(text));

/** "Galat hai", "wapas", "undo": take back the last change. Only when that is all that was said. */
const UNDO = /^(galat|galat hai|ye galat hai|wapas|wapas lo|wapas karo|undo|pichla hatao|गलत|गलत है|वापस|वापस लो|चुकीचं|चुकीचे|चूक)$/u;
export const isUndo = (text: string): boolean => UNDO.test(norm(text));

/** "Cancel", "naya order": clear the waiting order. */
const RESET = /(^cancel( karo| kar do| order)?$|naya order|nayaa order|new order|start again|नया ऑर्डर|नवीन ऑर्डर|कैंसल|कॅन्सल|रद्द करा)/u;
export const isReset = (text: string): boolean => RESET.test(norm(text));

/** "Crocin hata do", "Crocin nahi chahiye", "क्रोसिन काढा": the medicine to take off the order, or null. */
const REMOVE = /\s*(hata do|hata dijiye|hata dena|hatao|hata|nikalo|nikal do|nahi chahiye|nahin chahiye|mat bhejo|remove|delete|हटा दो|हटाओ|हटा|निकालो|नहीं चाहिए|काढून टाका|काढा|नको)\s*/gu;
export function removeTarget(text: string): string | null {
  const t = norm(text);
  if (!new RegExp(REMOVE.source, "u").test(t)) return null;
  const rest = t.replace(REMOVE, " ").replace(/\b(line|wala|wali|ko|bhi)\b/g, " ").replace(/\s+/g, " ").trim();
  return rest || null;
}

const NO_SPLIT = /\s(?:nahi|nahin|nai|not|नहीं|नही|नाही)\s/u;
const QTY_WORDS = new Set([
  "ek", "do", "teen", "char", "chaar", "paanch", "panch", "chhe", "che", "saat", "aath", "nau", "das", "barah", "bees",
  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twenty",
  "patta", "patte", "patti", "strip", "strips", "box", "boxes", "dabba", "dabbe", "dibba", "botal", "bottle", "bottles",
  "packet", "packets", "sachet", "sachets", "tube", "piece", "pieces", "wala", "wale",
  "एक", "दो", "तीन", "चार", "पांच", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "बीस", "दोन", "पाच", "सहा", "दहा",
  "पत्ता", "पत्ते", "पट्टी", "पट्ट्या", "डब्बा", "डबा", "बॉक्स", "बोतल", "बाटली", "पैकेट",
]);

/**
 * "ORS paanch nahi, das" -> "ORS das". The words before the last "nahi" lose their old quantity, the words after it
 * are the new one. Null when there is no "nahi" in the middle of a sentence.
 */
export function correctionText(text: string): string | null {
  const t = ` ${norm(text)} `;
  if (!NO_SPLIT.test(t)) return null;
  const parts = t.split(NO_SPLIT);
  const after = parts[parts.length - 1].trim();
  if (!after) return null;
  const before = parts.slice(0, -1).join(" ").trim().split(" ").filter(Boolean);
  while (before.length && (QTY_WORDS.has(before[before.length - 1]) || /^\d+$/.test(before[before.length - 1]))) before.pop();
  const out = `${before.join(" ")} ${after}`.trim();
  return out || null;
}

const FILLER_NO = new Set(["bhejna", "bhejo", "bhej", "chahiye", "abhi", "baad", "mein", "order", "please", "rehne", "dijiye", "रहने", "अभी"]);

/** A plain "no" with nothing else in it ("nahi", "abhi nahi", "nahi bhejna"). "ORS nahi das" is not plain. */
export function isPlainNo(text: string): boolean {
  const w = words(text);
  if (!w.length || !w.some((x) => NO_WORDS.has(x))) return false;
  return w.every((x) => NO_WORDS.has(x) || YES_WORDS.has(x) || YES_FILLER.has(x) || FILLER_NO.has(x));
}

const sameLine = (a: OrderLine, b: OrderLine): boolean =>
  (!!a.sku_id && a.sku_id === b.sku_id) || norm(a.raw_text) === norm(b.raw_text);

export interface Merge {
  lines: OrderLine[];
  /** Lines whose quantity was changed, as they are now. */
  changed: OrderLine[];
  /** Indexes (in the merged order) of lines that were added. */
  added: number[];
}

/**
 * Fold a new utterance into the waiting order: the same medicine gets the new quantity (keeping what the chemist
 * already confirmed for it), a new medicine is added at the end.
 */
/** "Dolo 650 ka do patta aur kar do", "do patta extra": the count is added to what is there, not put in its place. */
export function saysMore(said: string): boolean {
  const t = said.toLowerCase();
  return /\b(aur|or)\s+(kar|karo|kardo|de|dedo|do|dena|daal|daalo|badha|badhao|jod|jodo)\b/.test(t) || /\b(extra|zyada|jaasta|more)\b/.test(t) || /आणखी|और भी/.test(said);
}

export function mergeLines(old: OrderLine[], incoming: OrderLine[], add = false): Merge {
  const lines = [...old];
  const changed: OrderLine[] = [];
  const added: number[] = [];
  for (const n of incoming) {
    const i = lines.findIndex((o) => sameLine(o, n));
    if (i >= 0) {
      const qty = add && lines[i].qty ? lines[i].qty + n.qty : n.qty;
      lines[i] = { ...lines[i], qty, unit: n.unit ?? lines[i].unit };
      changed.push(lines[i]);
    } else {
      lines.push(n);
      added.push(lines.length - 1);
    }
  }
  return { lines, changed, added };
}

/** Index of the line a spoken name points at ("crocin" -> the Crocin line), or -1. */
export function findLine(lines: OrderLine[], name: string): number {
  const n = norm(name);
  if (!n) return -1;
  return lines.findIndex((l) => {
    const raw = norm(l.raw_text);
    const brand = norm(l.brand ?? "");
    const first = brand.split(" ")[0];
    return (raw && (n.includes(raw) || raw.includes(n))) || (brand && (n.includes(brand) || brand.includes(n))) || (first.length > 2 && n.split(" ").includes(first));
  });
}

const caps = (w: string): string => (/^[a-z]{2,4}$/.test(w) && !/[aeiou]/.test(w.slice(1)) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1));

/** The order as plain text the server reads the same way again: "Dolo 650 10 strips, ORS 10 sachets". */
export function linesText(lines: OrderLine[]): string {
  return lines.map((l) => `${l.raw_text.split(" ").map(caps).join(" ")} ${l.qty} ${unitLabel(l.qty, l.unit)}`.trim()).join(", ");
}

/** "10 strips", "1 box": unit words for the slip, never the raw code. */
const UNIT_EN: Record<string, [string, string]> = {
  strip: ["strip", "strips"],
  box: ["box", "boxes"],
  bottle: ["bottle", "bottles"],
  sachet: ["sachet", "sachets"],
  tube: ["tube", "tubes"],
  vial: ["vial", "vials"],
};
export function unitLabel(qty: number, unit: string | null | undefined): string {
  if (!unit) return "";
  const u = UNIT_EN[unit];
  if (!u) return unit;
  return qty === 1 ? u[0] : u[1];
}

const ORDINALS: string[][] = [
  ["1", "ek", "pehla", "pehle", "pahla", "pehli", "first", "one", "एक", "पहला", "पहली", "पहिला", "पहिली"],
  ["2", "do", "doosra", "dusra", "doosri", "dusri", "second", "two", "दो", "दूसरा", "दूसरी", "दुसरा", "दुसरी", "दोन"],
  ["3", "teen", "teesra", "tisra", "teesri", "third", "three", "तीन", "तीसरा", "तीसरी", "तिसरा", "तिसरी"],
];
/** "1", "pehla wala", "दूसरा": which offered option a number points at (0-based), or -1. Only short answers count. */
export function optionByNumber(text: string, count: number): number {
  const w = words(text).filter((x) => !["wala", "wali", "wale", "number", "no", "option", "वाला", "वाली", "नंबर"].includes(x));
  if (w.length !== 1) return -1;
  const i = ORDINALS.findIndex((set) => set.includes(w[0]));
  return i >= 0 && i < count ? i : -1;
}

/** "Marathi mein bolo", "मराठीत बोला", "English please": the language to switch to, or null. */
export function langSwitch(text: string): "hi" | "mr" | "en" | null {
  const t = norm(text);
  if (t.split(" ").length > 5) return null;
  if (/(marathi|मराठी|मराठीत)/u.test(t) && /(mein|me|bolo|boliye|please|बोला|बोलो|में|मध्ये|मे)/u.test(t)) return "mr";
  if (/(english|इंग्लिश|अंग्रेजी|angrezi)/u.test(t) && /(mein|me|bolo|boliye|please|in|बोलो|बोला|में|मध्ये)/u.test(t)) return "en";
  if (/(hindi|हिंदी|हिन्दी)/u.test(t) && /(mein|me|bolo|boliye|please|in|बोलो|बोला|में|मध्ये)/u.test(t)) return "hi";
  return null;
}

/** "Dheere", "ek ek karke", "slowly": read the order again, slower. */
const SLOW = /(dheere|dhire|aaste|ek ek karke|ek ek kar ke|slowly|slow|धीरे|एक एक करके|हळू|सावकाश)/u;
export const isSlow = (text: string): boolean => SLOW.test(norm(text)) && norm(text).split(" ").length <= 5;
