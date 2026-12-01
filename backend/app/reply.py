"""What the chemist's short spoken reply means, after the order is read back.

"haan" sends, "nahi" holds, "galat hai" asks what to change, "samajh nahi aaya" repeats the read-back, and
"ORS paanch nahi, das" or "Dolo 500 nahi 650" changes one line and keeps the rest. Silence, an empty transcript or
filler ("umm") is never an answer: it is "none" and the question is asked again. A reply that says both yes and no is
also "none". Rules only, so it works with no key and no network.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from .catalogue import Catalogue, normalise
from .models import OrderLine
from .order_reader import FILLERS, UNIT_WORDS, _known_strengths, _tokens
from .readback import count_words, read_back
from .spoken import to_latin, words_to_digits
from .talkback import confirmed_line, spoken_name

Lang = Literal["hi", "mr", "en"]
Intent = Literal["yes", "no", "wrong", "repeat", "change", "none"]


class ReplyRequest(BaseModel):
    text: str = Field(default="", max_length=300)
    lines: list[OrderLine] = Field(default_factory=list, max_length=60)
    lang: Lang = "hi"


class ReplyResult(BaseModel):
    intent: Intent
    # For "change": which line (0-based) and the line as changed. The rest of the order is untouched.
    line_index: int | None = None
    line: OrderLine | None = None
    reply: str = ""
    reply_lang: str = "hi"


_E = r"(?![\wऀ-ॿ])"  # word end that also works after Devanagari
_S = r"(?<![\wऀ-ॿ])"
_HUSH = re.compile(rf"^(?:{_S}(?:um+|uh+|hm+|er+|erm|aa+|ah+|oh+|acha|accha|achha)\b[\s.,!?]*)*$", re.I)
_REPEAT = re.compile(r"\b(samajh\s*nahi\s*aaya|samajh\s*nahin\s*aaya|samjha\s*nahi|samjhe\s*nahi|samjh\s*nahi|"
                     r"phir\s*se|fir\s*se|dobara|dubara|kya\s*bola|kya\s*kaha|repeat|again|once\s*more|pardon|"
                     r"punha|samajle\s*nahi)\b|"
                     rf"{_S}(समझ\s*नहीं\s*आया|फिर\s*से|दोबारा|क्या\s*बोला|पुन्हा|समजले\s*नाही|परत\s*सांगा){_E}", re.I)
# A bare "kya?" or "what?" asks to hear it again.
_WHAT = re.compile(r"\s*(what|kya|kyaa|huh|sorry|क्या|काय)\s*[?.!]*\s*", re.I)
_WRONG = re.compile(r"\b(galat|galat\s*hai|wrong|sahi\s*nahi|theek\s*nahi|chukiche|chuk)\b|"
                    rf"{_S}(गलत|सही\s*नहीं|ठीक\s*नहीं|चुकीचे|चूक){_E}", re.I)
_NO = re.compile(r"\b(nahi|nahin|nai|no|nope|mat\s*bhejo|mat\s*bhejna|ruko|ruk\s*jao|cancel|nako|nahi\s*bhejna|"
                 r"abhi\s*nahi|wait)\b|"
                 rf"{_S}(नहीं|नही|मत\s*भेजो|रुको|नको|नाही|थांबा){_E}", re.I)
_YES = re.compile(r"\b(haan|haa|han|ha|hanji|haanji|ji\s*haan|ho|hoy|yes|yeah|yep|ok|okay|theek\s*hai|thik\s*hai|"
                  r"sahi\s*hai|bhej\s*do|bhejo|bhej\s*dijiye|send|send\s*it|kar\s*do|pakka|barobar|pathva|chalega)\b|"
                  rf"{_S}(हाँ|हां|हा|हो|हाँजी|ठीक\s*है|सही\s*है|भेज\s*दो|भेजो|पाठवा|बरोबर|चलेगा){_E}", re.I)
_HOLD = re.compile(r"\b(mat|nahi|nahin|na)\s+bhej\w*|bhej\w*\s+(mat|nahi|nahin)\b|मत\s*भेज\S*|नको\s*पाठवू", re.I)
# "X nahi Y": the second part replaces the first ("ORS paanch nahi, das", "Dolo 500 nahi 650").
_INSTEAD = re.compile(r"^(?P<old>.+?)\s*[,.]?\s*\b(?:nahi|nahin|nai|not|no|na)\b\s*[,.]?\s*(?:balki\s+)?(?P<new>.+)$|"
                      r"^(?P<old2>.+?)\s*[,.]?\s*(?:नहीं|नही|नाही)\s*[,.]?\s*(?P<new2>.+)$", re.I)

_SAY = {
    "none": {"hi": "Kuch sunai nahi diya. Haan ya nahi boliye.", "mr": "काही ऐकू आले नाही. हो किंवा नाही सांगा.",
             "en": "I didn't hear an answer. Please say yes or no."},
    "unclear": {"hi": "Samajh nahi aaya. Haan ya nahi boliye.", "mr": "समजले नाही. हो किंवा नाही सांगा.",
                "en": "Sorry, I didn't get that. Please say yes or no."},
    "both": {"hi": "Haan ya nahi, ek boliye.", "mr": "हो की नाही, एक सांगा.", "en": "Please say just yes or no."},
    "yes": {"hi": "Theek hai, bhej rahe hain.", "mr": "ठीक आहे, पाठवत आहोत.", "en": "OK, sending it."},
    "no": {"hi": "Theek hai, abhi nahi bheja. Kya badalna hai?", "mr": "ठीक आहे, अजून पाठवले नाही. काय बदलायचे?",
           "en": "OK, not sent. What should I change?"},
    "wrong": {"hi": "Kya badalna hai? Jaise boliye: “ORS paanch nahi, das”.",
              "mr": "काय बदलायचे? असे सांगा: “ORS पाच नाही, दहा”.",
              "en": "What should I change? Say it like: “ORS five, not ten”."},
    "which": {"hi": "Kaunsi dawai badalni hai? Naam ke saath boliye.", "mr": "कोणते औषध बदलायचे? नावासह सांगा.",
              "en": "Which medicine should I change? Say its name too."},
    "changed": {"hi": "Badal diya: {what}. Bhej doon?", "mr": "बदलले: {what}. पाठवू का?",
                "en": "Changed: {what}. Shall I send it?"},
    "unknown": {"hi": "“{word}” samajh nahi aaya. Phir se boliye.", "mr": "“{word}” समजले नाही. पुन्हा सांगा.",
                "en": "I didn't get “{word}”. Please say it again."},
}


def _say(key: str, lang: str, **kw: str) -> str:
    return _SAY[key].get(lang, _SAY[key]["en"]).format(**kw)


def _fmt(n: float) -> str:
    return str(int(n)) if n == int(n) else f"{n:g}"


def _words(catalogue: Catalogue, text: str) -> list[str]:
    return _tokens(text, _known_strengths(catalogue))


def _numbers(words: list[str]) -> list[float]:
    return [float(w) for w in words if re.fullmatch(r"\d+(?:\.\d+)?", w)]


def _names(words: list[str]) -> list[str]:
    return [w for w in words if not re.fullmatch(r"[\d.,;|]+", w) and w not in FILLERS and w not in UNIT_WORDS
            and len(w) > 1]


def _find_line(catalogue: Catalogue, lines: list[OrderLine], names: list[str]) -> int | None:
    """The line whose medicine the words name ("ors", "crocin"), or the only line when no name was said."""
    if not names:
        return 0 if len(lines) == 1 else None
    said = " ".join(names)
    best, best_score = None, 0.0
    for i, line in enumerate(lines):
        label = line.brand or line.raw_text
        if line.sku_id and catalogue.get(line.sku_id) is not None:
            label = spoken_name(catalogue, line.sku_id)
        candidates = [normalise(to_latin(label)), normalise(to_latin(line.raw_text))]
        score = max(fuzz.partial_ratio(said, c) if c else 0 for c in candidates)
        first = max((fuzz.ratio(names[0], c.split()[0]) for c in candidates if c), default=0)
        score = max(score, first)
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= 80 else None


def _strength_swap(catalogue: Catalogue, line: OrderLine, number: int) -> str | None:
    """ "Dolo 500 nahi 650": the item of the same brand family with that strength, if exactly one exists."""
    sku = catalogue.get(line.sku_id) if line.sku_id else None
    if sku is None:
        return None
    family = normalise(sku.brand).split()[:1]
    same = [s for s in catalogue.skus.values() if normalise(s.brand).split()[:1] == family
            and str(number) in re.findall(r"\d+", f"{s.brand} {s.strength}") and s.molecule == sku.molecule]
    return same[0].sku_id if len(same) == 1 else None


def _change(catalogue: Catalogue, req: ReplyRequest, old: str, new: str) -> ReplyResult | None:
    """Apply "X nahi Y" to one line. None when it is not a change (the caller then reads it as a plain no)."""
    lang = req.lang
    old_w, new_w = _words(catalogue, old), _words(catalogue, new)
    new_nums, old_nums = _numbers(new_w), _numbers(old_w)
    new_names = _names(new_w)
    if not new_nums and not new_names:
        return None
    index = _find_line(catalogue, req.lines, _names(old_w) or new_names)
    if index is None:
        return ReplyResult(intent="change", reply=_say("which", lang), reply_lang=lang)
    line = req.lines[index]
    if new_nums and not new_names:
        value = new_nums[0]
        swap = _strength_swap(catalogue, line, int(value)) if value >= 50 and value == int(value) else None
        if swap and (not old_nums or old_nums[0] >= 50):
            changed = confirmed_line(catalogue, line, swap, f"{old} nahi {new}".strip())
            what = spoken_name(catalogue, swap)
        elif value != int(value) or not 0 < value <= 999:
            return ReplyResult(intent="change", reply=_say("unknown", lang, word=new.strip()[:40]), reply_lang=lang)
        else:
            changed = line.model_copy(update={"qty": int(value), "qty_said": None})
            name = spoken_name(catalogue, line.sku_id) if line.sku_id and catalogue.get(line.sku_id) else line.raw_text
            what = f"{name}, {count_words(int(value), line.unit, lang)}"
        return ReplyResult(intent="change", line_index=index, line=changed,
                           reply=_say("changed", lang, what=what), reply_lang=lang)
    # A new name: it must clearly name one catalogue item, or we ask again rather than guess.
    latin = " ".join(new_names + [_fmt(n) for n in new_nums if n >= 50])  # "Crocin 650" keeps its strength
    ranked = catalogue.rank(latin, limit=2)
    if not ranked or not catalogue._names_a_brand(latin, ranked[0]) or (
            len(ranked) > 1 and not ranked[0].exact and ranked[0].score - ranked[1].score < 0.05):
        return ReplyResult(intent="change", reply=_say("unknown", lang, word=new.strip()[:40]), reply_lang=lang)
    changed = confirmed_line(catalogue, line, ranked[0].sku_id, f"{old} nahi {new}".strip())
    counts = [n for n in new_nums if n < 50]
    if counts and counts[0] == int(counts[0]) and counts[0] > 0:
        changed = changed.model_copy(update={"qty": int(counts[0])})
    what = spoken_name(catalogue, ranked[0].sku_id)
    return ReplyResult(intent="change", line_index=index, line=changed,
                       reply=_say("changed", lang, what=what), reply_lang=lang)


def understand(catalogue: Catalogue, req: ReplyRequest) -> ReplyResult:
    lang = req.lang
    text = (req.text or "").strip()
    if not text or _HUSH.fullmatch(text) or not re.search(r"[\wऀ-ॿ]", text):
        return ReplyResult(intent="none", reply=_say("none", lang), reply_lang=lang)
    if _REPEAT.search(text) or _WHAT.fullmatch(text):
        return ReplyResult(intent="repeat", reply=read_back(req.lines, lang, catalogue), reply_lang=lang)
    m = _INSTEAD.match(text)
    if m and req.lines:
        old = _WRONG.sub(" ", m.group("old") or m.group("old2") or "")
        new = m.group("new") or m.group("new2") or ""
        if not _YES.fullmatch(new.strip(" .!?")) and not _NO.fullmatch(new.strip(" .!?")):
            result = _change(catalogue, req, old, new)
            if result is not None:
                return result
    if _WRONG.search(text):
        return ReplyResult(intent="wrong", reply=_say("wrong", lang), reply_lang=lang)
    no = bool(_NO.search(text))
    # "mat bhejo" holds the order: its "bhejo" is not a yes.
    yes = bool(_YES.search(_HOLD.sub(" ", text)))
    if yes and no:
        return ReplyResult(intent="none", reply=_say("both", lang), reply_lang=lang)
    if no:
        return ReplyResult(intent="no", reply=_say("no", lang), reply_lang=lang)
    if yes and re.search(r"\d", words_to_digits(to_latin(text))):
        # "Dolo 650 ka do patta aur kar do": a count or a strength means a change, so its "kar do" is not a yes.
        return ReplyResult(intent="none", reply=_say("unclear", lang), reply_lang=lang)
    if yes:
        return ReplyResult(intent="yes", reply=_say("yes", lang), reply_lang=lang)
    return ReplyResult(intent="none", reply=_say("unclear", lang), reply_lang=lang)
