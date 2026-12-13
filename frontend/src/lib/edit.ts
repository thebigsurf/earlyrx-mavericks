/**
 * Spoken changes to an order that is waiting for "haan": "Crocin hatao", "Crocin mat bhejo", "Dolo bees karo",
 * "Dolo das nahi bees". A change names an item, so "nahi" or "abhi mat bhejo" alone is still a plain no to sending.
 */
export const EDITING =
  /(\bhatao\b|\bhata\s+d(o|ena)\b|\bmat\s+(bhej\w*|do|dena)\b|\bnahi?n?\s+chahiye\b|\bcancel\b|\bremove\b|\bnikal(o|\s+do)\b|\bre?h(e|a)ne\s+do\b|\bnako\b|\bkar(o|do|\s+do|\s+dena|de)\b|\bnahi\b|\bmat\b|हटाओ|हटा\s+दो|मत|नहीं\s+चाहिए|नहीं|करो|कर\s+दो|नको|काढा|नाही)/iu;

/** Words that carry no item: the no, the change, politeness and the order itself. */
const NOT_AN_ITEM = new Set([
  "nahi", "nahin", "nai", "na", "no", "mat", "nako", "naka", "hatao", "hata", "cancel", "remove", "nikalo", "nikal",
  "rehne", "rahne", "chahiye", "bhejo", "bhejna", "bhejiye", "bhej", "karo", "kar", "kardo", "karde", "do", "dena",
  "de", "ruko", "wait", "abhi", "baad", "mein", "me", "order", "sab", "sabhi", "pura", "poora", "kuch", "bhi", "ji",
  "haan", "bhaiya", "bhai", "sir", "please", "ye", "yeh", "woh", "wo", "isko", "usko", "ko", "it", "the", "all",
  "नहीं", "नही", "मत", "हटाओ", "हटा", "चाहिए", "भेजो", "भेजना", "करो", "कर", "दो", "अभी", "बाद", "सब", "नको", "नाही",
  "काढा", "पाठवू", "पाठवा", "जी", "भैया",
]);

/** A change to the waiting order rather than a yes or a no: an edit word and at least one word that names an item. */
export function wantsEdit(said: string): boolean {
  if (NO_ITEM.test(said)) return true;
  if (!EDITING.test(said)) return false;
  const words = said.toLowerCase().split(/[\s,.!?।]+/u).filter(Boolean);
  return words.some((w) => !NOT_AN_ITEM.has(w) && !/^\d+$/.test(w) && w.length >= 2);
}

/** "no Dolo", "not the Dolo": English for taking one item off. A bare "no" is still a no to sending. */
const NO_ITEM = /^\s*(?:no|not|without)\s+(?:the\s+)?(?=\S)(?!(?:no|not|wait|thanks?|thank|please|sorry|way|now|yet|today|it|that|this|sure|need|problem|send|order|more|one)\b)(.+?)[\s.!]*$/iu;

/** "Crocin nahi" or "Crocin mat": a trailing no after a name takes that item off, like "Crocin hatao". */
export function editText(said: string): string {
  const english = NO_ITEM.exec(said);
  if (english) return `${english[1]} hatao`;
  return said.trim().replace(/\s+(nahi|nahin|mat|नहीं|मत|नको|नाही)[\s.!।]*$/iu, " hatao");
}

/** "pichli baar wala": asks for the last order again, a fresh order rather than a change to this one. */
const REPEAT = /(\bpich+l[aie]\b|\blast\s+(time|order)\b|\bprevious\b|\brepeat\b|\bdobara\b|\bmagchya\b|पिछली|पिछला|पिछले|लास्ट|मागच्या)/iu;
const LEADING_YES = /^\s*(haan|han|haa|ha|ho|yes|ok|okay|theek\s+hai|thik\s+hai|हाँ|हां|हो|ठीक\s+है)\b[\s,]*(bhej\s+do|bhejo|bhej\s+dena|send\s+it)?[\s,]*(lekin|but|par|magar|bas|पण|लेकिन|पर|मगर)?[\s,]*/iu;

/** "pichli baar wala, bas Dolo mat bhejna": a new order from the last one, even with a "mat" in it. */
export function isRepeatOrder(said: string): boolean {
  return REPEAT.test(said);
}

/** A follow-up while the order waits that is neither a yes, a no nor an edit word: more items, or a new count. */
export function isFollowUp(said: string): boolean {
  return !REPEAT.test(said);
}

/**
 * The words to add to the waiting order for a follow-up: "haan bhej do but ORS tees" is a change to ORS, "Pan 40 das"
 * adds Pan 40. A count for an item already on the order replaces its count ("karo" marks the change); a new item is
 * added. "Crocin bhi" adds Crocin.
 */
export function followUpText(said: string): string {
  const rest = said.replace(LEADING_YES, "").trim();
  return /\b(bhi|bhee|भी|पण)\s*[.!?।]*$/iu.test(rest) ? rest : `${rest} karo`;
}
