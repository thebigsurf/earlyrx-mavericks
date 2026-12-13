/**
 * One microphone for the whole counter: what the chemist says into the order box may belong to another tool.
 * "udhaar dikhao" opens the udhaar book; "Rao ji ka 120 rupaye udhaar likh do" is written there, not read as an order.
 * Conservative on purpose: an order that only mentions credit ("Dolo 650 das patta udhaar pe bhej do") stays an order.
 */
import type { Lang } from "../types";

export type Tool = "ledger" | "refill" | "expiry" | "reorder";
export interface Route {
  tool: Tool;
  /** true: hand the words to that tool's own box; false: only open it. */
  handoff: boolean;
}

const WORDS: Record<Tool, RegExp> = {
  ledger: /(udhaa?r|udhar|khaata|khata|उधार|खाता|उधारी)/iu,
  refill: /(refill|रिफिल|yaad dila|याद दिला)/iu,
  expiry: /(expiry|expire|एक्सपायरी|एक्स्पायरी)/iu,
  reorder: /(re-?order|रीऑर्डर|kya mangana|kya mangwana|क्या मंगाना)/iu,
};
const SHOW = /^(?:[\p{L}\p{M}-]+\s+){0,2}?(?:ka|ki|ke|का|की|के|चा|ची)?\s*(dikhao|dikha do|kholo|khol do|batao|bata do|dikhaiye|show|open|दिखाओ|दिखा दो|खोलो|बताओ|दाखव|उघड)?\s*$/iu;
const ORDER_WORDS = /\b(pe|par|bhej|bhejo|patta|patte|strip|strips|box|dabba|bottle|sachet)\b|पे|पर|भेज|पत्ता|पत्ते/iu;
const MONEY = /(\d|rupay|rupee|rs\.?\b|₹|likh|likho|diye|de diye|jama|chuka|रुपय|रुपए|लिख|दिए|जमा)/iu;
const PAID = /\bne\s+\d+\s*(rupaye|rupees|rs\.?)?\s*(de\s*)?diye\b|ने\s+\d+\s*(रुपये)?\s*(दे\s*)?दिए/iu;

export function routeSaid(said: string): Route | null {
  const s = said.trim();
  if (!s) return null;
  const words = s.split(/\s+/).length;
  for (const tool of Object.keys(WORDS) as Tool[]) {
    const m = WORDS[tool].exec(s);
    if (!m) continue;
    const rest = s.replace(m[0], "").trim();
    if (words <= 5 && SHOW.test(rest)) return { tool, handoff: false };
  }
  if (PAID.test(s) && !ORDER_WORDS.test(s)) return { tool: "ledger", handoff: true };
  if (WORDS.ledger.test(s) && MONEY.test(s) && !ORDER_WORDS.test(s)) return { tool: "ledger", handoff: true };
  return null;
}

/** Greetings, mic checks and "what can you do": the whole utterance is made of these and nothing else. */
const HELP_LATIN =
  /\b(?:hello+|helo|hallo|hi+|hey|namaste|namaskar|suno|suniye|ok|okay|mic|check|testing|test|can you hear me|are you there|sun rahe ho|sunai de raha hai|help|madad|what can you do|what do you do|how (?:does this|do i|to) (?:work|use)(?: it| this)?|kya kya kar sakte ho|kya kar sakte ho|kya karte ho|kaise use kare|kya bolu|kya bolna hai|kay karu shakta|kasa vaparu|one|two|three|please|ji)\b/giu;
const HELP_DEVA = /(?:नमस्ते|नमस्कार|हेलो|हैलो|हलो|सुनो|सुनिए|मदद|हेल्प|क्या क्या कर सकते हो|क्या कर सकते हो|कैसे इस्तेमाल करें|क्या बोलूं|काय करू शकता|कसे वापरू|मदत)/gu;

export function isHelp(said: string): boolean {
  const s = said.trim().replace(/\s+/g, " ");
  if (!s) return false;
  const rest = s.replace(HELP_LATIN, " ").replace(HELP_DEVA, " ");
  return rest !== s && !/[\p{L}\p{N}]/u.test(rest);
}

const HELP: Record<Lang, string> = {
  hi: "Dawa ka naam aur ginti boliye, jaise 'Dolo 650 das patta, ORS paanch'. Bhejne se pehle main padh ke sunaunga. 'Udhaar dikhao' ya 'refill dikhao' bhi bol sakte hain.",
  mr: "औषधाचे नाव आणि किती हवे ते सांगा, जसे 'डोलो 650 दहा पट्ट्या, ORS पाच'. पाठवण्यापूर्वी मी वाचून दाखवेन. 'उधारी दाखव' किंवा 'रिफिल दाखव' असेही म्हणू शकता.",
  en: "Say the medicine and how many, like 'Dolo 650, ten strips, ORS five'. I read it back before anything is sent. You can also say 'show udhaar' or 'show refill'.",
};

export function helpReply(lang: Lang): string {
  return HELP[lang];
}

const OPENED: Record<Lang, Record<Tool, string>> = {
  hi: { ledger: "Udhaar khata khol diya.", refill: "Refill wali list khol di.", expiry: "Expiry wali list khol di.", reorder: "Reorder ki list khol di." },
  mr: { ledger: "उधारी वही उघडली.", refill: "रिफिलची यादी उघडली.", expiry: "एक्सपायरीची यादी उघडली.", reorder: "रीऑर्डरची यादी उघडली." },
  en: { ledger: "Opened the udhaar book.", refill: "Opened the refill list.", expiry: "Opened the expiry list.", reorder: "Opened the reorder list." },
};
const HANDED: Record<Lang, string> = {
  hi: "Ye udhaar khate mein likh raha hoon.",
  mr: "हे उधारी वहीत लिहितो.",
  en: "Writing that in the udhaar book.",
};

export function routeReply(lang: Lang, r: Route): string {
  return r.handoff ? HANDED[lang] : OPENED[lang][r.tool];
}

/** The DOM ids the chemist page gives each tool: its heading, and its say box where it has one. */
export const TOOL_IDS: Record<Tool, { heading: string; say?: string }> = {
  ledger: { heading: "ledger-h", say: "ledger-say" },
  refill: { heading: "refill-h", say: "refill-say" },
  expiry: { heading: "expiry-h" },
  reorder: { heading: "reorder-h" },
};

export const SAY_EVENT = "earlyrx:say";
export interface SayDetail {
  id: string;
  text: string;
}

/** Each tool sits behind a back-office tab on the chemist page; opening a tool opens its tab. */
export const TOOL_TAB: Record<Tool, "reorder" | "refills" | "expiry" | "udhaar"> = {
  ledger: "udhaar",
  refill: "refills",
  expiry: "expiry",
  reorder: "reorder",
};
export const TOOL_EVENT = "earlyrx:tool";
export interface ToolDetail {
  tool: Tool;
}

/** Open a tool on the page, and hand it the words when asked. */
export function goToTool(r: Route, said: string): void {
  const ids = TOOL_IDS[r.tool];
  // The page shows the tool's tab first; a hidden panel can't be scrolled to, and its read-back would wait unseen.
  window.dispatchEvent(new CustomEvent<ToolDetail>(TOOL_EVENT, { detail: { tool: r.tool } }));
  const handed = r.handoff && ids.say ? ids.say : null;
  if (handed) window.dispatchEvent(new CustomEvent<SayDetail>(SAY_EVENT, { detail: { id: handed, text: said } }));
  window.setTimeout(() => {
    // Handed words are read back in the say box, so that is what must be on screen; otherwise the top of the tool.
    document.getElementById(handed ?? ids.heading)?.scrollIntoView({ behavior: "smooth", block: handed ? "center" : "start" });
    if (ids.say && !handed) document.getElementById(ids.say)?.focus({ preventScroll: true });
  }, 60);
}

let asks = 0;
let waitingSay: { id: string; at: number } | null = null;
let orderAskedAt = 0;

/** A say box that has read a line back and waits for yes or no says so here (and takes it back when it stops waiting). */
export function setAwaitingSay(id: string, waiting: boolean): void {
  if (waiting) waitingSay = { id, at: ++asks };
  else if (waitingSay?.id === id) waitingSay = null;
}

/** The order box says when it has read an order back, so a later "haan" is known to be for the order. */
export function orderAsked(): void {
  orderAskedAt = ++asks;
}

/**
 * The say box that the next yes or no said into the order mic belongs to, if any. With no order open it is any box
 * that waits; with an order open too, the yes answers whichever asked last.
 */
export function awaitingSay(orderOpen = false): string | null {
  if (!waitingSay) return null;
  return !orderOpen || waitingSay.at > orderAskedAt ? waitingSay.id : null;
}

/** Pass the chemist's yes or no on to the say box that asked. */
export function answerSay(id: string, said: string): void {
  window.dispatchEvent(new CustomEvent<SayDetail>(SAY_EVENT, { detail: { id, text: said } }));
}
