"""Offline reader for spoken orders, built for live speech rather than typed lists.

Speech recognition gives one run-on sentence with fillers, number words, self-corrections and no reliable commas:
"bhaiya Dolo 650 das patta, nahi nahi bees patta, aur ORS ke paanch packet, Crocin mat bhejo". This reader finds the
catalogue products in that stream first, then hangs quantities, units and corrections on them:

1. Normalise: Devanagari to Latin, number words to digits, "chhe sau pachas" / "six fifty" to 650 when 650 is a
   strength the catalogue sells.
2. Tag each word: a product span (a clear catalogue match over 1 to 4 words), a number, a unit, a separator, a
   correction ("nahi nahi", "sorry", "matlab"), a cancel ("mat bhejo", "hatao"), not-available ("nahi aaya",
   "khatam"), or filler.
3. Attach: a number goes back to the product just named if it has no quantity yet, otherwise forward to the next one
   ("Dolo 650 das patta" and "10 strips of Dolo 650" both work). After a correction, a number replaces the last
   quantity and a product replaces the last product.

It only says which words name a product. Choosing the exact catalogue item stays with `Catalogue.validate_line`, so
an ambiguous "dolo" is still flagged for a question rather than guessed.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .catalogue import Catalogue, normalise
from .models import ModelOrderLine, ModelOrderOut
from .spoken import _UNIT_AFTER, NUMBER_WORDS, to_latin, words_to_digits

SPAN_FLOOR = 0.86
MAX_SPAN = 4
MAX_QTY = 999

UNIT_WORDS: dict[str, str] = {
    "strip": "strip", "strips": "strip", "patta": "strip", "patte": "strip", "pattay": "strip", "pata": "strip",
    "patti": "strip", "pattya": "strip", "pattyaa": "strip", "pattiya": "strip",
    "box": "box", "boxes": "box", "dabba": "box", "dabbe": "box", "dibba": "box", "dibbe": "box", "daba": "box",
    "dabe": "box", "carton": "box",
    "bottle": "bottle", "bottles": "bottle", "botal": "bottle", "batli": "bottle", "baatli": "bottle",
    "batlya": "bottle", "batalya": "bottle", "shishi": "bottle",
    "sachet": "sachet", "sachets": "sachet", "packet": "sachet", "packets": "sachet", "paket": "sachet",
    "pakit": "sachet", "pakite": "sachet", "pouch": "sachet", "paiket": "sachet", "pekat": "sachet",
    "paikit": "sachet", "batali": "bottle", "baatali": "bottle",
    "tube": "tube", "tubes": "tube", "vial": "vial", "vials": "vial",
    "tablet": "strip", "tablets": "strip", "goli": "strip", "goliyan": "strip",
    # Devanagari unit words as the phonetic reader spells them (बॉक्स, डब्बा, पट्टी, बाटली, पैकेट)
    "boks": "box", "baks": "box", "boksa": "box", "dabbaa": "box", "dibbaa": "box", "patti": "strip",
    "pattiyan": "strip", "pattee": "strip", "baatli": "bottle", "botala": "bottle", "botalen": "bottle",
    "paiketa": "sachet", "pakita": "sachet",
}
# Indian part-number words. "dedh dabba" is 1.5 boxes, "sava do" 2.25, "paune teen" 2.75, "saadhe teen" 3.5.
_WHOLE_FRACTIONS = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5, "dhaee": 2.5, "dhaayi": 2.5}
_FRACTION_MODS = {"sava": 0.25, "sawa": 0.25, "paune": -0.25, "pone": -0.25, "paone": -0.25,
                  "saadhe": 0.5, "sadhe": 0.5, "saade": 0.5, "sade": 0.5}
_DOZEN = frozenset({"darjan", "darjen", "darzan", "dozen", "dozens", "darjanbhar"})
# Words that never carry meaning in an order: greetings, politeness, hesitation, "send", "I need".
FILLERS = frozenset(["um", "umm", "uh", "uhh", "hmm", "hm", "er", "erm", "acha", "accha", "achha", "haan", "han", "ha", "ok", "okay", "theek", "thik", "bhaiya", "bhai", "bhaiyya", "ji", "sir", "madam", "please", "pls", "plz", "send", "bhej", "bhejo", "bhejna", "bhejiye", "bhejdo", "bhejdena", "dena", "de", "dijiye", "do", "dedo", "dedena", "dijie", "chahiye", "chaiye", "chahie", "mujhe", "hame", "hamein", "humko", "mere", "mera", "meri", "liye", "i", "we", "need", "want", "order", "give", "us", "me", "also", "bhi", "ke", "ka", "ki", "ko", "of", "the", "a", "an", "some", "more", "aur", "and", "plus", "phir", "then", "next", "fir", "uske", "baad", "baad", "mein", "se", "wala", "wali", "wale", "vala", "vali", "vale", "yeh", "ye", "woh", "wo", "is", "hai", "hain", "tha", "the", "thi", "abhi", "aaj", "kal", "jaldi", "jaldi", "urgent", "zaroor", "zarur", "jo", "bolo", "bolta", "bol", "raha", "likho", "likh", "lo", "note", "karo", "karo", "kar", "dijiye", "dedijiye", "bas", "itna", "hi", "itne", "sab", "total", "in", "all", "for", "shop", "dukaan", "dukan", "medical", "store", "mg", "ml", "gm", "bhar"])
_SEPARATORS = frozenset({",", ".", ";", "|", "aur", "and", "plus", "phir", "then", "next", "fir"})
# A self-correction: what follows replaces what was just said.
_CORRECTION = re.compile(r"^(nahi nahi|nahin nahin|nai nai|no no|sorry|matlab|i mean|mean|galti|galat|actually|"
                         r"wait|ruko|nahi balki|balki|correction|scratch that|na na)$")
_CORRECTION_FIRST = frozenset({"nahi", "nahin", "nai", "no", "sorry", "matlab", "i", "galti", "galat", "actually",
                               "wait", "ruko", "balki", "correction", "scratch", "na"})
# The chemist takes a line back.
_CANCEL = re.compile(r"^(mat bhejo|mat bhejna|mat do|mat dena|hatao|hata do|hata dena|cancel|nikalo|nikal do|"
                     r"rehne do|rahne do|nahi chahiye|nahin chahiye|nako|don't send|dont send|remove|skip)$")
# Something didn't come or ran out (reported to the distributor, not ordered).
_UNAVAILABLE = re.compile(r"^(nahi aaya|nahi aya|nahin aaya|nahi mila|nahi aa raha|khatam|khatam hai|khatam ho gaya|"
                          r"short|short hai|nahi hai|out of stock|not available|nahi tha)$")


@dataclass
class _Line:
    words: list[str]
    start: int
    qty: int | None = None
    unit: str | None = None
    unavailable: bool = False
    cancelled: bool = False
    corrected: bool = False
    qty_said: float | None = None
    qty_refused: int | None = None  # a count said with a unit but too large to order ("20000 patta")


@dataclass
class _State:
    lines: list[_Line] = field(default_factory=list)
    pending_qty: int | None = None
    pending_unit: str | None = None
    pending_said: float | None = None
    correcting: bool = False
    unplaced: list[str] = field(default_factory=list)


_MARATHI = re.compile(r"(पट्ट्या|आहे|नाही|पाठव|दहा|पाच|दोन|हवे|हवेत|मध्ये)")
_HINGLISH = re.compile(r"\b(patta|patte|patti|bhej|bhejo|chahiye|aur|nahi|ke|ek|teen|char|chaar|das|paanch|bees|dabba|"
                       r"dabbe|botal|bhaiya|wala|wali|dedh|dhai|darjan|sava|paune|saadhe|chhe|saat|aath|nau)\b",
                       re.IGNORECASE)


def _language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "mr" if _MARATHI.search(text) else "hi"
    return "hi" if _HINGLISH.search(text) else "en"


def _known_strengths(catalogue: Catalogue) -> set[int]:
    nums: set[int] = set()
    for sku in catalogue.skus.values():
        for n in re.findall(r"\d+", f"{sku.brand} {sku.strength}"):
            nums.add(int(n))
    return nums


_TENS = {"ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}


def _compose_numbers(words: list[str], strengths: set[int]) -> list[str]:
    """Join spoken compound numbers: "6 100 50" (chhe sau pachas) -> 650, "saadhe 6 100" -> 650,
    "six fifty" -> 650 when 650 is a strength on sale, "dedh 100" -> 150."""
    out: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        half = w in {"saadhe", "sadhe", "saade", "sade"}
        j = i + 1 if half else i
        if j < len(words) and words[j].isdigit() and int(words[j]) < 10 and j + 1 < len(words) and words[j + 1] == "100":
            value = int(words[j]) * 100 + (50 if half else 0)
            k = j + 2
            if not half and k < len(words) and words[k].isdigit() and int(words[k]) < 100:
                tail = value + int(words[k])
                # "paanch sau 10 patta" is 500 then 10 strips; "chhe sau pachas" is 650.
                if tail in strengths or value not in strengths:
                    value = tail
                    k += 1
            out.append(str(value))
            i = k
            continue
        if w in {"dedh", "derh"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("150")
            i += 2
            continue
        if w in {"dhai", "dhaai", "adhai"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("250")
            i += 2
            continue
        # English "six fifty", "six twenty five": only when it makes a strength the catalogue sells.
        if w.isdigit() and int(w) < 10 and i + 1 < len(words):
            nxt = words[i + 1]
            tens = int(nxt) if nxt.isdigit() and int(nxt) % 10 == 0 and 10 <= int(nxt) <= 90 else None
            if tens is not None:
                value = int(w) * 100 + tens
                skip = 2
                if i + 2 < len(words) and words[i + 2].isdigit() and int(words[i + 2]) < 10:
                    value += int(words[i + 2])
                    skip = 3
                if value in strengths:
                    out.append(str(value))
                    i += skip
                    continue
        out.append(w)
        i += 1
    return out


_MULTIPLIERS = {"sau", "hundred", "सौ", "शंभर"}


def _spoken_counts_apart(text: str) -> str:
    """'zinc bees patta' -> 'zinc , bees patta'. A number said as a word right before a unit is a count, so it must not
    be read as the strength of the product named just before it (Zinc Dispersible is 20 mg, but "bees patta" is 20
    strips). Only the count is set apart: in "Dolo saadhe chhe sau das patta" the 650 stays with Dolo and "das patta" is
    the count; "teen sau patta" stays whole. Digits are left alone: "Zinc 20 patta" keeps its old reading."""
    words = re.findall(r"\S+", text)
    out: list[str] = []
    k = 0
    while k < len(words):
        j = k
        while j < len(words) and words[j].lower().strip(",.") in NUMBER_WORDS:
            j += 1
        if j > k and j < len(words) and _UNIT_AFTER.match(words[j].strip(",.")):
            start = j - 1  # the count: the last number word, or the whole run when it ends in "sau"
            if words[start].lower() in _MULTIPLIERS:
                start = k
            before = out + words[k:start]
            if before and not before[-1].endswith(","):
                out.extend(words[k:start])
                # "Calpol 500 sava do patta": the part word belongs with the count, after the comma.
                mod = out.pop() if out and out[-1].lower() in _FRACTION_MODS else None
                out.append(",")
                if mod:
                    out.append(mod)
                out.extend(words[start:j])
                k = j
                continue
        out.extend(words[k:max(j, k + 1)])
        k = max(j, k + 1)
    return " ".join(out)


def _fmt(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"


def _idioms(words: list[str]) -> list[str]:
    """Part numbers and dozens: "dedh" -> 1.5, "sava do" -> 2.25, "paune teen" -> 2.75, "saadhe teen" -> 3.5,
    "ek darjan" -> 12, "dhai darjan" -> 30, "darjan" alone -> 12. Runs after compound strengths are joined, so
    "saadhe chhe sau" (650) is already one number here."""
    out: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in _FRACTION_MODS and (nxt.isdigit() or nxt == "do") and 0 < (int(nxt) if nxt.isdigit() else 2) < 100:
            out.append(_fmt((int(nxt) if nxt.isdigit() else 2) + _FRACTION_MODS[w]))
            i += 2
            continue
        if w in _WHOLE_FRACTIONS:
            out.append(_fmt(_WHOLE_FRACTIONS[w]))
            i += 1
            continue
        if w in _DOZEN:
            prev = out[-1] if out else ""
            if re.fullmatch(r"\d+(?:\.\d+)?", prev) and float(prev) < 100:
                out[-1] = _fmt(float(prev) * 12)
            elif prev == "do":
                out[-1] = "24"
            else:
                out.append("12")
            i += 1
            continue
        out.append(w)
        i += 1
    return out


def _tokens(text: str, strengths: set[int]) -> list[str]:
    text = _spoken_counts_apart(text)
    # Number words first (Devanagari "दहा" is a number; its Latin "daha" is less certain), then the Latin pass.
    latin = words_to_digits(to_latin(words_to_digits(text))).lower()
    latin = re.sub(r"(\d)\s*(mg|ml|gm|g)\b", r"\1", latin)  # "650mg" -> "650"
    latin = re.sub(r"[^\w\s,.;|+'-]", " ", latin)
    raw = re.findall(r"[a-z0-9']+(?:-[a-z0-9]+)*|[,.;|]", latin)
    raw = [str(_TENS[t]) if t in _TENS else t for t in raw]
    return _idioms(_compose_numbers(raw, strengths))


def _phrase_at(words: list[str], i: int, pattern: re.Pattern[str]) -> int:
    """Length (in words) of the longest phrase at i that matches `pattern`, or 0."""
    for n in (4, 3, 2, 1):
        if i + n <= len(words) and pattern.match(" ".join(words[i:i + n])):
            return n
    return 0


def _span_at(catalogue: Catalogue, words: list[str], i: int) -> tuple[int, float]:
    """The best product span starting at i: (length in words, score), or (0, 0)."""
    if words[i].isdigit() or words[i] in FILLERS or words[i] in _SEPARATORS or words[i] in UNIT_WORDS:
        return 0, 0.0
    best = (0, 0.0)
    for n in range(1, MAX_SPAN + 1):
        window = words[i:i + n]
        if len(window) < n or any(w in _SEPARATORS for w in window) or (n > 1 and window[-1] in UNIT_WORDS):
            break
        if n > 1 and window[-1] in FILLERS and not window[-1].isdigit():
            break
        query = " ".join(window)
        ranked = catalogue.rank(query, limit=1)
        if not ranked:
            continue
        top = ranked[0]
        if top.score < SPAN_FLOOR or not catalogue._names_a_brand(query, top):
            continue
        # A longer window must not be worse; numbers inside it must belong to the product ("dolo 650", not "dolo 650 10").
        if window[-1].isdigit():
            sku = catalogue.skus[top.sku_id]
            if window[-1] not in re.findall(r"\d+", f"{sku.brand} {sku.strength}"):
                break
        if top.score >= best[1] - 0.01:
            best = (n, top.score)
    return best


def _cancel_earlier(catalogue: Catalogue, earlier: list[_Line], words: list[str]) -> None:
    said = catalogue.rank(" ".join(words), limit=1)
    for ln in reversed(earlier):
        if ln.cancelled:
            continue
        ranked = catalogue.rank(" ".join(ln.words), limit=1)
        same_word = ln.words[0] == words[0]
        same_sku = bool(said and ranked and said[0].sku_id == ranked[0].sku_id)
        if same_word or same_sku:
            ln.cancelled = True
            return


def _put_qty(state: _State, qty: int, unit: str | None, next_is_product: bool, said: float | None = None) -> None:
    last = state.lines[-1] if state.lines else None
    if state.correcting and last is not None:
        last.qty, last.unit, last.corrected, last.qty_said = qty, unit or last.unit, True, said
        state.correcting = False
        return
    if last is not None and last.qty is None and not last.cancelled and not last.unavailable:
        last.qty, last.unit, last.qty_said = qty, unit, said
        return
    if next_is_product or last is None or last.qty is not None:
        state.pending_qty, state.pending_unit, state.pending_said = qty, unit, said
        return
    state.unplaced.append(_fmt(said) if said is not None else str(qty))


def read_spoken_order(text: str, catalogue: Catalogue) -> ModelOrderOut:
    """Read a spoken or typed order into model-style lines, offline and without guessing products."""
    words = _tokens(text, _known_strengths(catalogue))
    state = _State()
    i = 0
    loose: list[str] = []

    def flush_loose() -> None:
        if loose:
            state.unplaced.append(" ".join(loose))
            loose.clear()

    while i < len(words):
        w = words[i]
        n = _phrase_at(words, i, _CANCEL)
        if n:
            flush_loose()
            if state.lines:
                last = state.lines[-1]
                last.cancelled = True
                if last.qty is None:
                    # "..., Crocin 650 paanch patta, Crocin mat bhejo": a bare re-mention takes back the earlier line.
                    _cancel_earlier(catalogue, state.lines[:-1], last.words)
            i += n
            continue
        n = _phrase_at(words, i, _UNAVAILABLE)
        if n:
            flush_loose()
            if state.lines and state.lines[-1].qty is None:
                state.lines[-1].unavailable = True
            i += n
            continue
        if (w in {"nahi", "nahin", "nai", "na"} and i > 0 and i + 1 < len(words) and words[i + 1].isdigit()
                and (words[i - 1].isdigit() or words[i - 1] in UNIT_WORDS)
                and state.lines and state.lines[-1].qty is not None and state.pending_qty is None):
            # "ORS paanch nahi das": a single "nahi" between two counts corrects the count just said.
            flush_loose()
            state.correcting = True
            i += 1
            continue
        n = _phrase_at(words, i, _CORRECTION) if w in _CORRECTION_FIRST else 0
        if n:
            flush_loose()
            state.correcting = bool(state.lines)
            i += n
            continue
        if w in _SEPARATORS:
            flush_loose()
            i += 1
            continue
        fraction = re.fullmatch(r"\d+\.\d+", w) is not None
        if w.isdigit() or fraction:
            flush_loose()
            said = float(w) if fraction else None
            # Only whole packs go out: a part count is rounded up for now and asked back before sending.
            qty = max(1, math.ceil(float(w))) if fraction else int(w)
            unit = None
            j = i + 1
            if j < len(words) and words[j] in UNIT_WORDS:
                unit = UNIT_WORDS[words[j]]
                j += 1
            if j < len(words) and words[j] in {"of", "ke", "ka", "ki"}:
                j += 1
            if 0 < qty <= MAX_QTY:
                nxt = j < len(words) and _span_at(catalogue, words, j)[0] > 0
                _put_qty(state, qty, unit, bool(nxt), said)
            elif qty > MAX_QTY and unit is not None and state.lines and state.lines[-1].qty is None:
                state.lines[-1].qty_refused = qty  # the line then says the count is out of range, not "not stated"
            i = j
            continue
        if w in UNIT_WORDS:
            if state.lines and state.lines[-1].unit is None:
                state.lines[-1].unit = UNIT_WORDS[w]
            i += 1
            continue
        length, _score = _span_at(catalogue, words, i)
        if length:
            flush_loose()
            span = words[i:i + length]
            line = _Line(words=span, start=i, qty=state.pending_qty, unit=state.pending_unit,
                         qty_said=state.pending_said)
            state.pending_qty = state.pending_unit = state.pending_said = None
            if state.correcting and state.lines:
                # "Dolo 500 nahi nahi Dolo 650": the new product replaces the last one and keeps its quantity.
                old = state.lines.pop()
                if line.qty is None:
                    line.qty, line.qty_said = old.qty, old.qty_said
                line.unit = line.unit or old.unit
                line.corrected = True
            state.correcting = False
            state.lines.append(line)
            i += length
            continue
        if w in FILLERS or len(w) < 2:
            i += 1
            continue
        loose.append(w)
        i += 1
    flush_loose()
    if state.pending_qty is not None:
        state.unplaced.append(str(state.pending_qty))

    lines: list[ModelOrderLine] = []
    unavailable: list[str] = []
    struck: list[str] = []
    for ln in state.lines:
        raw = " ".join(ln.words)
        if ln.cancelled:
            struck.append(raw)
            continue
        if ln.unavailable:
            unavailable.append(raw)
            continue
        ml = ModelOrderLine(raw_text=raw, raw_text_latin=raw, qty=ln.qty, unit=ln.unit, confidence=0.7)
        ml._qty_said = ln.qty_said
        ml._qty_refused = ln.qty_refused
        lines.append(ml)
    # A chemist who says the same line twice ("Dolo 650 das patta ... haan Dolo 650 das patta") means it once.
    # Different quantities stay as separate lines for the clerk to see, rather than being added up or dropped.
    kept: list[ModelOrderLine] = []
    seen: set[tuple[str, int | None, str | None]] = set()
    for ml in lines:
        key = (normalise(ml.raw_text), ml.qty, ml.unit)
        if key not in seen:
            seen.add(key)
            kept.append(ml)
    return ModelOrderOut(
        language=_language(text), transcript=text, lines=kept, not_available=unavailable,
        unplaced=state.unplaced, struck_out=struck,
        notes="",
    )
