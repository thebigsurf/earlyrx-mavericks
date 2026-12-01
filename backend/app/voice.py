"""Voice-first controls (Wispr Flow build, 29-30 Nov 2026).

Two jobs, both driven by a spoken sentence the browser has already turned into text (Web Speech API) or,
when the browser cannot, by a short recording that Gemini transcribes:

1. **Hands-free order review.** The clerk says "line 3 ko 10 patta karo", "teesri line hatao",
   "line 2 Dolo 650", "aur 5 ORS jodo" or "approve karo". `parse_command` turns that into one
   edit the UI applies. Nothing is applied silently: the UI shows the edit and reads back a confirmation.
2. **Ask EarlyRx.** The officer, owner or clerk asks "aaj ASHA ko kahan bhejna hai?" or "kya stock karun?".
   `answer_question` answers only from EarlyRx's own data (alerts, stock radar, inbox), in the asker's
   language, so the answer can be spoken back. It never invents a number.

Rules run first and are deterministic, so the demo works with no key. Gemini is used only for a command the
rules could not read, and only when a key is configured.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .catalogue import MIN_SUGGEST_UNNAMED, Catalogue, normalise
from .errors import BadRequest, UpstreamError
from .gemini import GeminiClient
from .spoken import AMBIGUOUS_NUMBER_WORDS as _AMBIGUOUS_NUMBER_WORDS
from .spoken import NUMBER_WORDS as _NUMBER_WORDS
from .spoken import ORDINALS as _ORDINALS
from .spoken import norm as _spoken_norm
from .spoken import to_latin
from .spoken import tokens as _tokens
from .talkback import spoken_name

Lang = Literal["hi", "mr", "en"]
Action = Literal["set_qty", "set_product", "remove", "add", "confirm", "approve", "undo", "read_back", "none"]

MAX_UTTERANCE = 500
MAX_QTY = 999

# ----------------------------------------------------------------------------- models


class VoiceLine(BaseModel):
    """One line of the order on screen, as the UI sees it (1-based index)."""

    index: int = Field(ge=1)
    raw_text: str = ""
    brand: str | None = None
    sku_id: str | None = None
    qty: int = 1


class VoiceCommandRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_UTTERANCE)
    lang: Lang = "hi"
    lines: list[VoiceLine] = Field(default_factory=list, max_length=200)


class VoiceCommand(BaseModel):
    action: Action
    line: int | None = Field(default=None, description="1-based line the command is about.")
    qty: int | None = Field(default=None, ge=1, le=MAX_QTY)
    sku_id: str | None = None
    brand: str | None = None
    heard: str = ""
    reply: str = ""
    reply_lang: Lang = "hi"
    confidence: float = Field(default=0.0, ge=0, le=1)
    source: Literal["rules", "gemini"] = "rules"


class PreviewRequest(BaseModel):
    """A chemist's spoken order, checked before it is sent. Nothing is saved."""

    chemist_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_UTTERANCE)
    lang: Lang = "hi"
    role: Literal["officer", "owner", "clerk", "chemist", "asha", "founder"] = "officer"


class AskLink(BaseModel):
    label: str
    href: str


class AskAnswer(BaseModel):
    intent: Literal["visits", "stock", "inbox", "pin", "help", "unknown"]  # unknown: a question EarlyRx can't answer
    answer: str
    answer_lang: Lang
    facts: list[str] = Field(default_factory=list)
    links: list[AskLink] = Field(default_factory=list)
    source: str = "EarlyRx data (simulated for demo)"


# ----------------------------------------------------------------------------- numbers and words

_LINE_WORDS = r"(?:line|lain|row|item|number|no|नंबर|लाइन|लाईन|ओळ|\bol(?:i|ila|it)?\b)"
_UNIT_WORDS = (r"(?:strips?|patta|patte|pattay|pata|boxe?s?|dabba|dibba|bottles?|botal|sachets?|tubes?|vials?|"
               r"pieces?|pcs|nos|पत्ते|पत्ता|डब्बा|डिब्बा|बोतल|पट्ट्या|बाटली)")

_APPROVE = re.compile(r"\b(approve|approved|confirm|final|bhej\s*do|bhejo|bhej\s*de|send\s*it|sab\s*theek|sahi\s*hai\s*sab|"
                      r"ok\s*kar\s*do|pass\s*karo|done)\b|मंजूर|भेज\s*दो|भेजो|पास\s*करो|सब\s*ठीक|पाठवा", re.I)
# "line 2 sahi hai", "confirm line 3", "sab sahi hai": the clerk accepts what was read.
_CONFIRM = re.compile(r"\b(sahi|sahee|theek|thik|correct|confirm|confirmed|ok|okay|right|barobar|pakka|pakki|pakke|nakki)\b|सही|ठीक|बरोबर|पक्का|पक्की|नक्की",
                      re.I)
_ALL = re.compile(r"\b(sab|sabhi|saari|saare|all|everything|poora|pura|sagle|saglya|sagli|sagale|sagalya|sagali)\b|सब|सभी|सगळे|सगळ्या|सगळी|सर्व", re.I)
# A negation turns the command around ("line 2 mat hatao", "approve mat karo"). "mat bhejo" is itself a remove.
_NEG = re.compile(r"\b(mat|nahi|nahin|nai|na|don'?t|do\s+not|not|never|nako)\b|मत|नहीं|नही|नको|नाही", re.I)
_NEG_EXEMPT = re.compile(r"\bmat\s*bhejo\b|\bnahi\s*chahiye\b|मत\s*भेजो|नहीं\s*चाहिए", re.I)
_INSTEAD_WORDS = {"nahi", "nahin", "no", "not", "नहीं", "नाही", "sorry", "matlab"}


def _is_number(word: str) -> bool:
    return word.isdigit() or word in _NUMBER_WORDS


def _take_back_number(text: str) -> str | None:
    """"5 karo nahi 6", "das nahi baarah": drop the number taken back and the "nahi". None if there is no such pair."""
    words = text.split()
    for i, w in enumerate(words):
        if w in _INSTEAD_WORDS and i + 1 < len(words) and _is_number(words[i + 1]):
            before = [j for j in range(i) if _is_number(words[j]) and not re.fullmatch(_LINE_WORDS, words[j - 1] if j else "")]
            if before:
                drop = {before[-1], i}
                return " ".join(x for k, x in enumerate(words) if k not in drop)
    return None
# Words that sound like answers, never medicine names; stripped before a product is matched.
_NOT_PRODUCT = re.compile(r"\b(haan|han|ha|yes|no|ok|okay|theek|thik|sahi|galat|check|dekho|dekh|ruko|wait|second|"
                          r"minute|ek|baar|pehli|abhi|hai|hain|aahe|line|lines|oli|ol)\b|हाँ|ठीक|सही|गलत|देखो|रुको|हैं|है|आहे|ओळी|ओळ", re.I)

_UNDO = re.compile(r"\b(undo|wapas|vapas|pichla\s*hatao|galti|go\s*back)\b|वापस|पिछला|गलती|परत", re.I)
_READ = re.compile(r"\b(read\s*(it\s*)?(back|out)|padh\s*ke\s*sunao|padho|sunao|repeat)\b|पढ़ो|पढ़कर|सुनाओ|वाचून", re.I)
_REMOVE = re.compile(r"\b(remove|delete|hatao|hata\s*do|hata\s*de|nikalo|nikal\s*do|cancel|kaato|kaat\s*do|mat\s*bhejo)\b|"
                     r"हटाओ|हटा\s*दो|निकालो|काटो|रद्द|काढा|काढून", re.I)
_ADD = re.compile(r"\b(add|jodo|jod\s*do|daalo|dalo|daal\s*do|aur\s+bhi|also|plus)\b|जोड़ो|जोड़\s*दो|डालो|और\s*भी|टाका|जोडा", re.I)
_QTY_HINT = re.compile(r"\b(quantity|qty|kitna|karo|kar\s*do|kardo|chahiye|bana\s*do|set)\b|करो|कर\s*दो|चाहिए|करा", re.I)

# Words that carry the command but not the product; removed before matching a product name.
_FILLER = re.compile(
    r"\b(line|lain|row|item|number|no|ko|ki|ka|ke|mein|me|main|wali|wala|waali|waala|karo|kar|do|de|dena|"
    r"please|plz|bhai|bhaiya|ji|change|badlo|badal|replace|with|to|the|a|quantity|qty|set|make|it|is|hai|"
    r"add|jodo|jod|daalo|dalo|daal|aur|bhi|also|plus|chahiye|ise|isko|usko|wo|woh)\b|"
    r"को|की|का|के|में|वाली|वाला|करो|कर|दो|बदलो|जोड़ो|डालो|और|भी|चाहिए|लाइन|लाईन|नंबर",
    re.I,
)


def _norm(text: str) -> str:
    return _spoken_norm(text)


# ----------------------------------------------------------------------------- replies

_REPLIES: dict[str, dict[str, str]] = {
    "set_qty": {"hi": "Line {line}: {qty} {unit} kar diya.", "en": "Line {line} set to {qty} {unit}.",
                "mr": "ओळ {line}: {qty} {unit} केले."},
    "set_product": {"hi": "Line {line} ab {brand} hai.", "en": "Line {line} is now {brand}.",
                    "mr": "ओळ {line} आता {brand} आहे."},
    "remove": {"hi": "Line {line} hata di.", "en": "Removed line {line}.", "mr": "ओळ {line} काढली."},
    "add": {"hi": "{qty} {brand} jod diya.", "en": "Added {qty} {brand}.", "mr": "{qty} {brand} जोडले."},
    "approve": {"hi": "Order approve kar doon? Haan ya nahi boliye.",
                "en": "Shall I approve the order? Say yes or no.",
                "mr": "ऑर्डर मंजूर करू का? हो किंवा नाही म्हणा."},
    "confirm": {"hi": "Line {line} pakki.", "en": "Line {line} confirmed.", "mr": "ओळ {line} नक्की."},
    "confirm_all": {"hi": "Sab line pakki.", "en": "All lines confirmed.", "mr": "सर्व ओळी नक्की."},
    "negated": {"hi": "Theek hai, kuch nahi badla.", "en": "OK, nothing changed.", "mr": "ठीक आहे, काही बदलले नाही."},
    "one_at_a_time": {"hi": "Ek baar mein ek badlaav boliye.", "en": "One change at a time, please.",
                      "mr": "एका वेळी एक बदल सांगा."},
    "too_many": {"hi": "{qty} bahut zyada hai. Phir se boliye.", "en": "{qty} is more than I'll set by voice. Say it again.",
                 "mr": "{qty} खूप जास्त आहे. पुन्हा सांगा."},
    "undo": {"hi": "Pichla badlaav wapas le liya.", "en": "Undid the last change.", "mr": "मागचा बदल परत घेतला."},
    "read_back": {"hi": "Order padh kar sunata hoon.", "en": "Reading the order back.", "mr": "ऑर्डर वाचून दाखवतो."},
    "none": {"hi": "Samajh nahi aaya. Boliye, jaise 'line 2 ko 10 patta karo' ya 'teesri line hatao'.",
             "en": "I didn't catch that. Try 'line 2, 10 strips' or 'remove line 3'.",
             "mr": "समजले नाही. उदाहरण: 'ओळ 2 ला 10 पट्ट्या करा'."},
    "no_line": {"hi": "Kaun si line? Line number boliye.", "en": "Which line? Say the line number.",
                "mr": "कोणती ओळ? ओळ क्रमांक सांगा."},
    "no_product": {"hi": "Yeh dawai catalogue mein pakki nahi mili. Picker se chuniye.",
                   "en": "I couldn't find that medicine in the catalogue for sure. Pick it from the list.",
                   "mr": "हे औषध कॅटलॉगमध्ये नक्की सापडले नाही."},
}


# Same words as the read-back in frontend/src/lib/speech.ts, so the clerk hears one name for each unit.
_UNIT_SAY: dict[str, dict[str, str]] = {
    "hi": {"strip": "patte", "box": "dabbe", "bottle": "botal", "sachet": "packet", "tube": "tube", "vial": "vial"},
    "mr": {"strip": "पट्ट्या", "box": "डबे", "bottle": "बाटल्या", "sachet": "पाकिटे", "tube": "ट्यूब", "vial": "वायल"},
    "en": {"strip": "strips", "box": "boxes", "bottle": "bottles", "sachet": "sachets", "tube": "tubes", "vial": "vials"},
}
_UNIT_SAY_ONE: dict[str, dict[str, str]] = {
    "hi": {"strip": "patta", "box": "dabba", "bottle": "botal", "sachet": "packet", "tube": "tube", "vial": "vial"},
    "mr": {"strip": "पट्टी", "box": "डबा", "bottle": "बाटली", "sachet": "पाकीट", "tube": "ट्यूब", "vial": "वायल"},
    "en": {"strip": "strip", "box": "box", "bottle": "bottle", "sachet": "sachet", "tube": "tube", "vial": "vial"},
}


def _unit_of(catalogue: Catalogue, lines: list[VoiceLine], line: int, lang: str, qty: int) -> str:
    """The spoken unit of an order line, or "" when it isn't known (better silent than wrong)."""
    ref = lines[line - 1] if 0 < line <= len(lines) else None
    sku = catalogue.get(ref.sku_id) if ref else None
    table = _UNIT_SAY_ONE if qty == 1 else _UNIT_SAY
    return table.get(lang, table["en"]).get(sku.unit if sku else "", "")


def _reply(key: str, lang: str, **kw: Any) -> str:
    table = _REPLIES[key]
    template = table.get(lang) or table["en"]
    kw.setdefault("unit", "")
    return " ".join(template.format(**kw).split()).replace(" .", ".")


# ----------------------------------------------------------------------------- command parsing


def _find_line_ref(text: str, n_lines: int) -> tuple[int | None, str]:
    """Return (1-based line, text with the line reference removed)."""
    lowered = text.lower()
    # "line 3", "3 number line", "line teen", "लाइन 3"
    m = re.search(rf"{_LINE_WORDS}\s*(?:no\.?|number|नंबर)?\s*(\d{{1,3}}|[a-zऀ-ॿ]+)\b", lowered)
    if m:
        word = m.group(1)
        value = int(word) if word.isdigit() else _NUMBER_WORDS.get(word)
        if value is not None and 1 <= value <= max(n_lines, 1) + 1:
            return value, (lowered[: m.start()] + " " + lowered[m.end():]).strip()
    m = re.search(rf"(\d{{1,3}})\s*(?:number|no\.?|नंबर)?\s*(?:wali|waali|वाली)?\s*{_LINE_WORDS}", lowered)
    if m and 1 <= int(m.group(1)) <= max(n_lines, 1) + 1:
        return int(m.group(1)), (lowered[: m.start()] + " " + lowered[m.end():]).strip()
    toks = _tokens(lowered)
    for i, token in enumerate(toks):
        if token in _ORDINALS:
            # "teesri line" is a line; "ek second" (one moment) and "pehli baar" (first time) are not.
            near = toks[max(i - 1, 0):i] + toks[i + 1:i + 2]
            if not any(re.fullmatch(_LINE_WORDS, w) for w in near):
                continue
            value = _ORDINALS[token]
            value = n_lines if value == -1 else value
            if value >= 1:
                return value, re.sub(rf"\b{re.escape(token)}\b|{re.escape(token)}", " ", lowered, count=1).strip()
    return None, lowered


def _find_qty(text: str) -> tuple[int | None, str]:
    """A quantity in what is left after the line reference: '10 patta', '10', 'das patte', 'qty 12'."""
    m = re.search(rf"(\d{{1,4}})\s*{_UNIT_WORDS}", text)
    if not m:
        m = re.search(r"(?:quantity|qty|kitna)\s*(\d{1,4})", text)
    if m:
        return int(m.group(1)), (text[: m.start()] + " " + text[m.end():]).strip()
    tokens = _tokens(text)
    for i, token in enumerate(tokens):
        if token in _NUMBER_WORDS:
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            if token in _AMBIGUOUS_NUMBER_WORDS and not re.fullmatch(_UNIT_WORDS, nxt):
                continue
            return _NUMBER_WORDS[token], re.sub(rf"(?<![\wऀ-ॿ]){re.escape(token)}(?![\wऀ-ॿ])", " ",
                                                text, count=1).strip()
    nums = re.findall(r"\b\d{1,4}\b", text)
    # A lone short number is a quantity; a 3-4 digit one next to a name is a strength ("dolo 650"), not a qty.
    for num in nums:
        if len(num) <= 2:
            return int(num), re.sub(rf"\b{num}\b", " ", text, count=1).strip()
    return None, text


def _product_words(text: str) -> str:
    text = re.sub(_FILLER, " ", text)
    text = re.sub(_APPROVE, " ", text)
    text = re.sub(_REMOVE, " ", text)
    text = re.sub(_ADD, " ", text)
    text = re.sub(_QTY_HINT, " ", text)
    text = re.sub(_UNIT_WORDS, " ", text)
    return re.sub(r"\s+", " ", text).strip(" .,-")


def _match_line_by_name(words: str, lines: list[VoiceLine]) -> int | None:
    """'Dolo hatao' names a line by its medicine instead of its number."""
    if not words:
        return None
    q = normalise(to_latin(words))
    best: tuple[float, int] | None = None
    for line in lines:
        for name in (line.brand, line.raw_text):
            if not name:
                continue
            n = normalise(to_latin(name))
            if not n:
                continue
            first = n.split()[0]
            score = 1.0 if q == n else 0.9 if (first and first in q.split()) else 0.0
            if score and (best is None or score > best[0]):
                best = (score, line.index)
    return best[1] if best else None


def _match_product(catalogue: Catalogue, words: str) -> tuple[str | None, str | None, float]:
    words = re.sub(r"\s+", " ", _NOT_PRODUCT.sub(" ", to_latin(words))).strip()
    if not words or len(words) < 2:
        return None, None, 0.0
    ranked = catalogue.rank(words, limit=3)
    # Only a word that really names a brand counts: "theek" must not become Uprise-D3, "galat" not Galvus Met.
    if not ranked or ranked[0].score < MIN_SUGGEST_UNNAMED or not catalogue._names_a_brand(words, ranked[0]):
        return None, None, ranked[0].score if ranked else 0.0
    top = ranked[0]
    if len(ranked) > 1 and ranked[1].score >= top.score - 0.02 and not top.exact:
        return None, None, top.score  # two products are equally likely: let the clerk pick
    return top.sku_id, spoken_name(catalogue, top.sku_id), top.score


def rule_command(text: str, lines: list[VoiceLine], catalogue: Catalogue, lang: Lang = "hi") -> VoiceCommand:
    """Deterministic reading of a spoken review command. Returns action 'none' when unsure."""
    heard = _norm(text)
    lowered = heard.lower()
    n = len(lines)

    if _UNDO.search(lowered):
        return VoiceCommand(action="undo", heard=heard, reply=_reply("undo", lang), reply_lang=lang, confidence=0.95)
    if _READ.search(lowered):
        return VoiceCommand(action="read_back", heard=heard, reply=_reply("read_back", lang), reply_lang=lang,
                            confidence=0.95)

    def none(key: str, **kw: Any) -> VoiceCommand:
        return VoiceCommand(action="none", heard=heard, reply=_reply(key, lang, **kw), reply_lang=lang)

    refs = re.findall(rf"{_LINE_WORDS}\s*(?:no\.?|number|नंबर)?\s*\w+", lowered)
    if len(refs) >= 2:
        return none("one_at_a_time")
    instead = _take_back_number(lowered)
    if instead is not None:
        lowered = instead  # "line 2 ko das nahi baarah karo": keep the second value, drop the one taken back
    negated = bool(_NEG.search(_NEG_EXEMPT.sub(" ", lowered))) and instead is None

    line, rest = _find_line_ref(lowered, n)
    is_remove = bool(_REMOVE.search(lowered))
    is_add = bool(_ADD.search(lowered)) and line is None
    if negated and (is_remove or _APPROVE.search(lowered) or _CONFIRM.search(lowered)):
        return none("negated")  # "line 2 mat hatao", "approve mat karo", "line 3 sahi nahi hai"

    said_rest = rest
    qty, rest = _find_qty(rest)
    words = _product_words(rest)
    # Take out confirm and "all" words before trimming postpositions, or "नक्की" loses its "की" and looks like a name.
    product_words = re.sub(r"\s+", " ", _NOT_PRODUCT.sub(" ", _product_words(_CONFIRM.sub(" ", _ALL.sub(" ", rest))))).strip()

    def leftover(r: str) -> tuple[int | None, str]:
        q, r = _find_qty(_APPROVE.sub(" ", r))
        return q, re.sub(r"\s+", " ", _NOT_PRODUCT.sub(" ", _product_words(_CONFIRM.sub(" ", _ALL.sub(" ", r))))).strip()

    if _APPROVE.search(lowered) and line is None and not is_remove and not is_add and leftover(said_rest) == (None, ""):
        return VoiceCommand(action="approve", heard=heard, reply=_reply("approve", lang), reply_lang=lang,
                            confidence=0.9)
    if _CONFIRM.search(lowered) and qty is None and not is_remove and not is_add and not product_words:
        if line is None and (_ALL.search(lowered) or n == 1):
            return VoiceCommand(action="confirm", heard=heard, reply=_reply("confirm_all", lang), reply_lang=lang,
                                confidence=0.9)
        if line is not None and line <= n:
            return VoiceCommand(action="confirm", line=line, heard=heard, reply=_reply("confirm", lang, line=line),
                                reply_lang=lang, confidence=0.9)
    if qty == 0 and line is not None and line <= n:
        is_remove = True  # "line 2 ko 0 karo" removes it
    if qty is not None and qty > MAX_QTY:
        return none("too_many", qty=qty)
    if qty == 0:
        qty = None

    if line is None and not is_add:
        line = _match_line_by_name(words, lines)
        if line is not None:
            words = ""  # the name picked the line; it is not a new product

    if is_remove:
        if line is None:
            return VoiceCommand(action="none", heard=heard, reply=_reply("no_line", lang), reply_lang=lang)
        return VoiceCommand(action="remove", line=line, heard=heard, reply=_reply("remove", lang, line=line),
                            reply_lang=lang, confidence=0.9)

    if is_add:
        sku_id, brand, score = _match_product(catalogue, words)
        if sku_id is None:
            return VoiceCommand(action="none", heard=heard, reply=_reply("no_product", lang), reply_lang=lang,
                                confidence=score)
        q = qty or 1
        return VoiceCommand(action="add", sku_id=sku_id, brand=brand, qty=q, heard=heard,
                            reply=_reply("add", lang, qty=q, brand=brand), reply_lang=lang, confidence=round(score, 2))

    if line is not None and line > n:
        return VoiceCommand(action="none", heard=heard, reply=_reply("no_line", lang), reply_lang=lang)

    if line is not None and words:
        sku_id, brand, score = _match_product(catalogue, words)
        if sku_id is not None:
            return VoiceCommand(action="set_product", line=line, sku_id=sku_id, brand=brand, qty=qty, heard=heard,
                                reply=_reply("set_product", lang, line=line, brand=brand), reply_lang=lang,
                                confidence=round(score, 2))
    if line is not None and qty is not None:
        unit = _unit_of(catalogue, lines, line, lang, qty)
        return VoiceCommand(action="set_qty", line=line, qty=qty, heard=heard,
                            reply=_reply("set_qty", lang, line=line, qty=qty, unit=unit), reply_lang=lang, confidence=0.9)
    if line is not None and words:
        return VoiceCommand(action="none", line=line, heard=heard, reply=_reply("no_product", lang), reply_lang=lang)
    if line is None and qty is not None and n == 1:
        return VoiceCommand(action="set_qty", line=1, qty=qty, heard=heard,
                            reply=_reply("set_qty", lang, line=1, qty=qty, unit=_unit_of(catalogue, lines, 1, lang, qty)),
                            reply_lang=lang, confidence=0.75)
    if line is None and (qty is not None or words):
        return VoiceCommand(action="none", heard=heard, reply=_reply("no_line", lang), reply_lang=lang)
    return VoiceCommand(action="none", heard=heard, reply=_reply("none", lang), reply_lang=lang)


COMMAND_SYSTEM = """You turn one spoken instruction from a medicine distributor's clerk into ONE edit of the order on
screen. The clerk speaks Hindi, Marathi, English or Hinglish. Actions: set_qty (change a line's quantity),
set_product (change a line's medicine; give the medicine name as brand, never a sku_id), remove (delete a line),
add (new line: brand and qty), approve, undo, read_back, none (unclear). `line` is the 1-based line number.
Never guess: if the line or the medicine is unclear, return none. Write `reply` as one short sentence confirming
the edit in the clerk's language."""


class _ModelCommand(BaseModel):
    action: Action
    line: int | None = None
    qty: int | None = None
    brand: str | None = Field(default=None, description="Medicine name as spoken, for set_product or add.")
    reply: str = ""


def parse_command(req: VoiceCommandRequest, catalogue: Catalogue, gemini: GeminiClient | None) -> VoiceCommand:
    """Rules first; Gemini only when the rules could not read it and a key is configured."""
    if not req.text.strip():
        raise BadRequest("Say a command first.")
    ruled = rule_command(req.text, req.lines, catalogue, req.lang)
    if ruled.action != "none" or gemini is None or gemini.offline:
        return ruled
    order = "\n".join(f"{line.index}. {line.brand or line.raw_text} x{line.qty}" for line in req.lines) or "(empty)"
    prompt = f"Order on screen:\n{order}\n\nThe clerk said: {req.text}"
    try:
        result = gemini.generate_structured(gemini.settings.model_fast, prompt, _ModelCommand, system=COMMAND_SYSTEM,
                                            thinking="minimal", job="voice_command", max_output_tokens=512)
        out = _ModelCommand.model_validate(result.json())
    except (UpstreamError, ValueError):
        return ruled
    cmd = VoiceCommand(action=out.action, line=out.line, qty=out.qty, heard=_norm(req.text),
                       reply=out.reply or _reply(out.action if out.action in _REPLIES else "none", req.lang,
                                                 line=out.line, qty=out.qty, brand=out.brand),
                       reply_lang=req.lang, confidence=0.7, source="gemini")
    if out.line is not None and not 1 <= out.line <= len(req.lines):
        return ruled
    if out.action in ("set_product", "add"):
        sku_id, brand, score = _match_product(catalogue, out.brand or "")
        if sku_id is None:  # Gemini named something the catalogue cannot confirm: never invent a product
            return VoiceCommand(action="none", heard=cmd.heard, reply=_reply("no_product", req.lang),
                                reply_lang=req.lang, source="gemini")
        cmd = cmd.model_copy(update={"sku_id": sku_id, "brand": brand, "confidence": round(min(0.85, score), 2)})
    if out.action == "add" and not cmd.qty:
        cmd = cmd.model_copy(update={"qty": 1})
    return cmd


# ----------------------------------------------------------------------------- transcription fallback

TRANSCRIBE_SYSTEM = """Transcribe this short voice instruction exactly as spoken. The speaker uses Hindi, Marathi,
English or a mix. Keep medicine names and numbers as said; write Hindi or Marathi in Devanagari or Latin script as
it was spoken. Do not translate, summarise or add anything."""


class Transcript(BaseModel):
    transcript: str = ""
    language: Lang = "hi"


def transcribe(gemini: GeminiClient, data: bytes, mime: str, filename: str) -> Transcript:
    """For browsers without the Web Speech API: Gemini turns a short recording into text."""
    from .gemini import Media  # local import keeps the module light for the rule-only tests

    if gemini.offline:
        raise BadRequest("Live transcription needs a Gemini key. Type the command instead, or use Chrome, which "
                         "transcribes in the browser.", code="offline")
    result = gemini.generate_structured(gemini.settings.model_fast, "Transcribe the attached recording.", Transcript,
                                        media=[Media(data=data, mime_type=mime, filename=filename)],
                                        system=TRANSCRIBE_SYSTEM, thinking="minimal", job="voice_transcribe",
                                        max_output_tokens=1024)
    try:
        return Transcript.model_validate(result.json())
    except ValueError as exc:
        raise UpstreamError("Gemini returned a transcript in an unexpected shape.") from exc


# ----------------------------------------------------------------------------- ask EarlyRx

_VISIT = re.compile(r"\b(asha|visit|bhej|bhejna|jaana|jana|kahan|kidhar|where|outbreak|alert|bimari|bukhar|dast|"
                    r"fever|diarrh\w*|ward|area|risk)\b|आशा|कहां|कहाँ|भेज|बीमारी|बुखार|दस्त|अलर्ट|कुठे|ताप", re.I)
_STOCK = re.compile(r"\b(stock|radar|mangwa\w*|order\s*karu\w*|kya\s*rakh\w*|kami|short|sell|bik\w*|demand)\b|"
                    r"स्टॉक|मंगवा|क्या\s*रख|माल|साठा", re.I)
_INBOX = re.compile(r"\b(inbox|pending|baaki|baki|kitne\s*order|orders?\s*(left|pending)|approve)\b|बाकी|कितने\s*ऑर्डर",
                    re.I)
_HELP = re.compile(r"\b(help|kya\s*kar\s*sakte|what\s*can\s*you)\b|मदद", re.I)
# A general "what now?" question: answered with the role's usual view. Anything else unknown gets the help text,
# so "what's the cricket score?" is not answered with ASHA visits.
_GENERAL = re.compile(r"\b(aaj|today|kya\s*karu\w*|kya\s*karna|what\s*(should|now|next)|priority|update|status|"
                      r"haal|kya\s*chal|kasa|sangaa?)\b|आज|क्या\s*करूं|क्या\s*करना|काय\s*करू|आज\s*काय|स्थिती", re.I)

_ROLE_DEFAULT = {"officer": "visits", "owner": "stock", "clerk": "inbox", "founder": "visits",
                 "chemist": "help", "asha": "visits"}


def _pct(x: float) -> int:
    return int(round(x * 100))


def _say(lang: str, hi: str, en: str, mr: str | None = None) -> str:
    return {"hi": hi, "en": en, "mr": mr or hi}.get(lang, en)


_HELP_TEXT = {
    "hi": "Aap pooch sakte hain: 'ASHA ko kahan bhejna hai?', 'kya stock karun?', 'kitne order baaki hain?', "
          "ya kisi pin code ka haal, jaise '400070 mein kya chal raha hai?'",
    "en": "You can ask: 'Where should ASHAs go today?', 'What should I stock up on?', 'How many orders are "
          "pending?', or about a pin code, like 'What's happening in 400070?'",
    "mr": "तुम्ही विचारू शकता: 'आशांना आज कुठे पाठवायचे?', 'कोणता माल वाढवू?', 'किती ऑर्डर बाकी आहेत?', "
          "किंवा एखाद्या पिन कोडबद्दल, जसे '400070 मध्ये काय चालू आहे?'",
}


def answer_question(req: AskRequest, *, alerts: list[Any], radar: list[Any], inbox: list[dict[str, Any]],
                    area_of: Any, known_pins: set[str] | None = None) -> AskAnswer:
    """Answer from EarlyRx's own data only, in Hindi, Marathi or English. `area_of(pin)` returns an area name;
    a pin code outside `known_pins` is said to be outside EarlyRx's area rather than reported as normal."""
    text = _norm(req.text)
    lang = req.lang
    pin_match = re.search(r"\b(\d{6})\b", text)

    if _HELP.search(text):
        intent = "help"
    elif pin_match:
        intent = "pin"
    elif _STOCK.search(text):
        intent = "stock"
    elif _INBOX.search(text):
        intent = "inbox"
    elif _VISIT.search(text):
        intent = "visits"
    else:
        intent = "unknown"

    if intent == "help" or (intent == "unknown" and req.role == "chemist"):
        return AskAnswer(intent="help", answer_lang=lang, answer=_HELP_TEXT.get(lang, _HELP_TEXT["en"]))

    if intent == "unknown":
        if not _GENERAL.search(text):
            return AskAnswer(intent="unknown", answer_lang=lang, answer=_say(
                lang,
                "Yeh EarlyRx ke data se nahi bata sakti. " + _HELP_TEXT["hi"],
                "I can only answer from EarlyRx's own data, and that question isn't one of them. " + _HELP_TEXT["en"],
                "हे EarlyRx च्या माहितीतून सांगता येत नाही. " + _HELP_TEXT["mr"]))
        intent = _ROLE_DEFAULT.get(req.role, "visits")

    open_alerts = [a for a in alerts if getattr(a, "status", "open") != "dismissed"]
    open_alerts.sort(key=lambda a: (getattr(a, "status", "") == "confirmed", a.confidence, a.ratio), reverse=True)

    if intent == "pin":
        pin = pin_match.group(1) if pin_match else ""
        if known_pins is not None and pin not in known_pins:
            n = len(known_pins)
            return AskAnswer(intent="pin", answer_lang=lang, answer=_say(
                lang, f"{pin} EarlyRx ke ilaake mein nahi hai. Hum Mumbai ke {n} pin code dekhte hain.",
                f"{pin} is outside the area EarlyRx covers. It watches {n} pin codes in Mumbai, so it can't say "
                "anything about that one.",
                f"{pin} हा पिन कोड EarlyRx च्या क्षेत्रात नाही. आम्ही मुंबईतील {n} पिन कोड पाहतो."))
        area = area_of(pin) or pin
        mine = [a for a in open_alerts if pin in a.pins]
        stock = [r for r in radar if r.pin == pin]
        facts = [f"{a.group_label or a.group}: {a.ratio:.1f}x normal, confidence {_pct(a.confidence)}%" for a in mine]
        facts += [f"Stock up: {', '.join(s.brand for s in r.skus[:3])}" for r in stock[:2]]
        if not mine and not stock:
            return AskAnswer(intent="pin", answer_lang=lang, answer=_say(
                lang, f"{area} ({pin}) mein abhi koi alert nahi hai. Orders normal hain.",
                f"No alert in {area} ({pin}) right now. Orders look normal.",
                f"{area} ({pin}) मध्ये सध्या कोणताही अलर्ट नाही. ऑर्डर नेहमीसारख्या आहेत."))
        lead = mine[0] if mine else None
        answer = _say(
            lang,
            (f"{area} ({pin}) mein {lead.group_label or lead.group} ki dawaiyan normal se {lead.ratio:.1f} guna "
             f"bik rahi hain. Confidence {_pct(lead.confidence)} pratishat." if lead else
             f"{area} ({pin}) mein kuch dawaiyon ki maang badh rahi hai."),
            (f"In {area} ({pin}), {lead.group_label or lead.group} medicines are selling {lead.ratio:.1f}x normal. "
             f"Confidence {_pct(lead.confidence)}%." if lead else f"Demand for some medicines is rising in {area} ({pin})."),
            (f"{area} ({pin}) मध्ये {lead.group_label or lead.group} औषधांची विक्री नेहमीपेक्षा {lead.ratio:.1f} पट आहे. "
             f"खात्री {_pct(lead.confidence)} टक्के." if lead else f"{area} ({pin}) मध्ये काही औषधांची मागणी वाढत आहे."))
        links = [AskLink(label="Open alert", href=f"/officer/alert/{lead.alert_id}")] if lead else []
        return AskAnswer(intent="pin", answer=answer, answer_lang=lang, facts=facts, links=links)

    if intent == "visits":
        if not open_alerts:
            return AskAnswer(intent="visits", answer_lang=lang, answer=_say(
                lang, "Aaj koi khula alert nahi hai. ASHA ki routine visits chalti rahein.",
                "No open alerts today. ASHAs can keep their routine visits.",
                "आज कोणताही उघडा अलर्ट नाही. आशांच्या नेहमीच्या भेटी चालू ठेवा."))
        top = open_alerts[:3]
        parts_hi, parts_en, parts_mr, facts, links = [], [], [], [], []
        for a in top:
            areas = ", ".join(dict.fromkeys(area_of(p) or p for p in a.pins[:2]))
            parts_hi.append(f"{areas} ({a.group_label or a.group}, {a.ratio:.1f} guna)")
            parts_en.append(f"{areas} ({a.group_label or a.group}, {a.ratio:.1f}x)")
            parts_mr.append(f"{areas} ({a.group_label or a.group}, {a.ratio:.1f} पट)")
            facts.append(f"{areas}: {a.group_label or a.group} {a.ratio:.1f}x normal, confidence "
                         f"{_pct(a.confidence)}%, {a.asha_reports} ASHA report(s), {a.status}")
            links.append(AskLink(label=f"Open {areas}", href=f"/officer/alert/{a.alert_id}"))
        first = top[0]
        answer = _say(
            lang,
            f"Sabse pehle {parts_hi[0]} bhejiye. " + (f"Phir {', '.join(parts_hi[1:])}. " if len(parts_hi) > 1 else "")
            + ("Yeh confirm ho chuka hai." if first.status == "confirmed"
               else "Yeh shuruaati sanket hai, ASHA visit se pakka hoga."),
            f"Send ASHAs to {parts_en[0]} first. " + (f"Then {', '.join(parts_en[1:])}. " if len(parts_en) > 1 else "")
            + ("That one is confirmed." if first.status == "confirmed"
               else "It's an early signal; an ASHA visit will confirm it."),
            f"आधी {parts_mr[0]} येथे पाठवा. " + (f"मग {', '.join(parts_mr[1:])}. " if len(parts_mr) > 1 else "")
            + ("हा अलर्ट निश्चित झाला आहे." if first.status == "confirmed"
               else "हा सुरुवातीचा संकेत आहे, आशा भेटीने खात्री होईल."))
        return AskAnswer(intent="visits", answer=answer, answer_lang=lang, facts=facts, links=links)

    if intent == "stock":
        if not radar:
            return AskAnswer(intent="stock", answer_lang=lang, answer=_say(
                lang, "Abhi kisi dawai ki maang normal se zyada nahi hai.", "Nothing is selling above normal right now.",
                "सध्या कोणत्याही औषधाची मागणी नेहमीपेक्षा जास्त नाही."))
        top = sorted(radar, key=lambda r: r.ratio, reverse=True)[:3]
        facts = [f"{r.area} ({r.pin}): {r.group_label or r.group} {r.ratio:.1f}x, "
                 + ", ".join(f"{s.brand} +{s.suggested_qty}" for s in r.skus[:3]) for r in top]
        r0 = top[0]
        skus = ", ".join(s.brand for s in r0.skus[:3]) or (r0.group_label or r0.group)
        answer = _say(
            lang,
            f"{r0.area} ke liye {skus} zyada mangwaiye. Wahan {r0.group_label or r0.group} ki maang normal se "
            f"{r0.ratio:.1f} guna hai, {r0.chemists_affected} chemist zyada order kar rahe hain.",
            f"Stock up on {skus} for {r0.area}. {r0.group_label or r0.group} demand there is {r0.ratio:.1f}x normal, "
            f"across {r0.chemists_affected} chemists.",
            f"{r0.area} साठी {skus} जास्त मागवा. तिथे {r0.group_label or r0.group} ची मागणी नेहमीपेक्षा "
            f"{r0.ratio:.1f} पट आहे, {r0.chemists_affected} केमिस्ट जास्त ऑर्डर करत आहेत.")
        return AskAnswer(intent="stock", answer=answer, answer_lang=lang, facts=facts,
                         links=[AskLink(label="Open stock radar", href="/distributor/radar")])

    # inbox
    pending = [m for m in inbox if m.get("status") != "approved"]
    new = [m for m in pending if m.get("status") == "new"]
    answer = _say(
        lang,
        f"{len(pending)} order baaki hain, jinmein {len(new)} abhi padhe nahi gaye." if pending
        else "Saare order approve ho chuke hain.",
        f"{len(pending)} orders are waiting, {len(new)} not read yet." if pending else "All orders are approved.",
        f"{len(pending)} ऑर्डर बाकी आहेत, त्यापैकी {len(new)} अजून वाचल्या नाहीत." if pending
        else "सर्व ऑर्डर मंजूर झाल्या आहेत.")
    facts = [f"{(m.get('chemist') or {}).get('shop_name') or m.get('chemist_id')}: {m.get('type')}, {m.get('status')}"
             for m in pending[:5]]
    return AskAnswer(intent="inbox", answer=answer, answer_lang=lang, facts=facts,
                     links=[AskLink(label="Open inbox", href="/distributor/inbox")])
