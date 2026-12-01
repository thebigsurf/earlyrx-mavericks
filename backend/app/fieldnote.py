"""Salesman visit notes: a 30-second voice note from the field becomes structured demand.

A distributor's salesman walks into a shop and hears things nobody writes down: "Dolo 650 khatam ho gaya",
"customers ORS maang rahe the", "Cipla wale 10% scheme de rahe hain". EarlyRx turns the note into the shop it was
about, what ran out, what customers asked for, and any competitor or scheme mention. Ran-out and asked-for items feed
the same stock-out list the radar reads, so unmet demand from the field shows up next to the orders.

Rules only, so it works offline: catalogue items are found by sliding a small window over the words and keeping
clear catalogue matches; nothing outside the catalogue is ever recorded as an item.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from .catalogue import Catalogue, normalise
from .spoken import to_latin, words_to_digits
from .talkback import spoken_name

Lang = Literal["hi", "mr", "en"]
MAX_NOTE = 1500
MATCH_FLOOR = 0.86

_OUT = re.compile(r"\b(khatam|khtm|khatm|out\s*of\s*stock|stock\s*(nahi|nahin|out|khatam)|nahi\s*(hai|tha|thi|the|mila|"
                  r"mil\s*raha|aaya|aa\s*raha)|nahin\s*(hai|tha|mila)|ran\s*out|finished|short|over\s*ho|"
                  r"sampla|sample\s*nahi|sampal)\b|ख़त्म|खत्म|नहीं\s*(है|था|मिला)|संपले|संपला|नाही", re.I)
_ASKED = re.compile(r"\b(maang|mang|maag|poochh|puchh|pooch|puch|demand|asking|asked|chahiye\s*th[aei]|chahte|mangte|"
                    r"log\s*le\s*rahe|customer\w*\s*(aa|aate|bol))\w*|मांग|माँग|पूछ|मागत|मागणी", re.I)
_COMPETITOR = re.compile(r"\b(competitor|competition|dusr[ae]\s*(distributor|supplier|agency|wale)|doosr[ae]\s*"
                         r"(distributor|supplier|agency|wale)|other\s*(distributor|supplier)|agency\s*wale|"
                         r"[a-z]+\s*agency|[a-z]+\s*distributors?)\b|दूसरे\s*डिस्ट्रीब्यूटर|दुसरा", re.I)
_SCHEME = re.compile(r"\b(scheme|skeem|offer|discount|free|bonus|margin|1\s*\+\s*1|\d+\s*\+\s*\d+|\d+\s*(%|percent|"
                     r"pratishat))|स्कीम|ऑफर|डिस्काउंट|फ्री", re.I)
_CLAUSE = re.compile(r"[.;!?\n।]+|,\s*(?=\S)|\s(?:lekin|magar|but|then|phir|aur\s+phir)\s", re.I)
_SHOP_GENERIC = frozenset({"medical", "medicals", "medico", "stores", "store", "general", "chemist", "chemists",
                           "pharmacy", "drug", "house", "and", "the", "shree", "shri", "sri", "new", "&"})
_UNITS = r"(?:strips?|patta|patte|pattay|boxe?s?|dabba|dabbe|bottles?|botal|sachets?|packets?|tubes?|vials?|pcs|piece)"


class FieldNoteRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_NOTE)
    lang: Lang = "hi"
    chemist_id: str | None = Field(default=None, max_length=20)  # the salesman picked the shop on screen


class Mention(BaseModel):
    sku_id: str
    brand: str
    group: str
    qty: int | None = None
    said: str


class ShopGuess(BaseModel):
    chemist_id: str
    shop_name: str
    area: str
    pin: str
    score: float


class FieldNote(BaseModel):
    text: str
    chemist_id: str | None = None
    shop: ShopGuess | None = None
    shop_candidates: list[ShopGuess] = Field(default_factory=list)
    ran_out: list[Mention] = Field(default_factory=list)
    asked_for: list[Mention] = Field(default_factory=list)
    competitor: list[str] = Field(default_factory=list)
    schemes: list[str] = Field(default_factory=list)
    other_items: list[Mention] = Field(default_factory=list)
    summary: str = ""
    reply_lang: Lang = "hi"
    model: str = "rules"


class SavedFieldNote(BaseModel):
    note_id: str
    stockouts_added: int
    note: FieldNote


# ----------------------------------------------------------------------------- shop


def _shop_key(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", name.lower().replace("-", "")) if t not in _SHOP_GENERIC]


def find_shop(text: str, chemists: list[dict[str, Any]], area_of: Any) -> list[ShopGuess]:
    """Shops the note names, best first. A shop's distinctive words ("Kohinoor", "Al-Shifa") must all appear."""
    seq = re.findall(r"[a-z0-9]+", normalise(to_latin(text)).replace("-", ""))
    # "Al Shifa" spoken as two words still matches "Al-Shifa".
    words = set(seq) | {a + b for a, b in zip(seq, seq[1:], strict=False)}
    out: list[ShopGuess] = []
    for c in chemists:
        key = _shop_key(c.get("shop_name", ""))
        if not key:
            continue
        hits = [max((fuzz.ratio(k, w) for w in words), default=0) for k in key]
        if min(hits) < 85:
            continue
        score = sum(hits) / (100 * len(key))
        # A full name ("Gupta Medical Stores" vs "Gupta Chemist") breaks ties between shops sharing a word.
        tail = [t for t in re.findall(r"[a-z]+", c["shop_name"].lower()) if t in _SHOP_GENERIC and t != "and"]
        for t in tail:
            best = max((fuzz.ratio(t, w) for w in words), default=0)
            score += 0.05 if best >= 90 else 0.0 if best >= 75 else -0.03
        out.append(ShopGuess(chemist_id=c["chemist_id"], shop_name=c["shop_name"], area=area_of(c.get("pin", "")),
                             pin=str(c.get("pin", "")), score=round(score, 3)))
    out.sort(key=lambda g: (-g.score, -len(_shop_key(g.shop_name)), g.chemist_id))
    return out[:5]


# ----------------------------------------------------------------------------- items


def _qty_near(words: list[str], start: int, end: int) -> int | None:
    """A quantity said right before or after an item: '10 Dolo', 'Dolo 10 patta', 'ORS ke 20 packet'."""
    after = words[end:end + 3]
    for i, w in enumerate(after):
        if w.isdigit() and (i + 1 < len(after) and re.fullmatch(_UNITS, after[i + 1])):
            return int(w)
    if start > 0 and words[start - 1].isdigit():
        return int(words[start - 1])
    return None


def find_items(catalogue: Catalogue, text: str) -> list[tuple[Mention, int]]:
    """Catalogue items named in free speech, each with its word position, never overlapping."""
    latin = words_to_digits(to_latin(text))
    words = normalise(latin).split()
    used = [False] * len(words)
    found: list[tuple[Mention, int]] = []
    for size in (3, 2, 1):
        for start in range(0, len(words) - size + 1):
            if any(used[start:start + size]):
                continue
            window = words[start:start + size]
            if window[0].isdigit() or not any(re.search(r"[a-z]", w) for w in window):
                continue
            query = " ".join(window)
            ranked = catalogue.rank(query, limit=2)
            if not ranked:
                continue
            top = ranked[0]
            if top.score < MATCH_FLOOR or not catalogue._names_a_brand(query, top):
                continue
            sku = catalogue.skus[top.sku_id]
            for k in range(start, start + size):
                used[k] = True
            found.append((Mention(sku_id=sku.sku_id, brand=spoken_name(catalogue, sku.sku_id), group=sku.group,
                                  qty=_qty_near(words, start, start + size), said=query), start))
    found.sort(key=lambda m: m[1])
    return found


# ----------------------------------------------------------------------------- the note


def _clauses(text: str) -> list[str]:
    parts = [p.strip() for p in _CLAUSE.split(f" {text} ") if p and p.strip()]
    return parts or [text]


def _chunks(clause: str) -> list[tuple[str, str | None]]:
    """Split a clause after each cue, so "Dolo khatam hai customers ORS maang rahe the" gives
    ("Dolo khatam", out) and ("hai customers ORS maang", asked). Spoken Hindi puts the verb last, so items take the
    cue that follows them; words after the last cue ("ran out of Dolo") take the last cue."""
    cues = sorted([(m.end(), "out") for m in _OUT.finditer(clause)] + [(m.end(), "asked") for m in _ASKED.finditer(clause)])
    out: list[tuple[str, str | None]] = []
    start = 0
    for end, kind in cues:
        if end > start:
            out.append((clause[start:end], kind))
            start = end
    rest = clause[start:]
    if rest.strip():
        out.append((rest, cues[-1][1] if cues else None))
    return out


def _dedupe(items: list[Mention]) -> list[Mention]:
    seen: dict[str, Mention] = {}
    for m in items:
        if m.sku_id not in seen or (m.qty and not seen[m.sku_id].qty):
            seen[m.sku_id] = m
    return list(seen.values())


def _phrase(clause: str) -> str:
    return re.sub(r"\s+", " ", clause).strip()[:140]


def _summary(note: FieldNote, lang: str) -> str:
    def names(ms: list[Mention]) -> str:
        return ", ".join(m.brand for m in ms[:4])
    shop = note.shop.shop_name if note.shop else None
    parts: list[str] = []
    if lang == "en":
        if shop:
            parts.append(f"{shop}.")
        if note.ran_out:
            parts.append(f"Ran out of {names(note.ran_out)}.")
        if note.asked_for:
            parts.append(f"Customers asked for {names(note.asked_for)}.")
        if note.competitor or note.schemes:
            parts.append("Competitor or scheme noted.")
        parts.append("Shall I save it?" if (note.ran_out or note.asked_for or note.competitor or note.schemes)
                     else "I didn't find any medicine or scheme in that. Say it again?")
    elif lang == "mr":
        if shop:
            parts.append(f"{shop}.")
        if note.ran_out:
            parts.append(f"{names(note.ran_out)} संपले.")
        if note.asked_for:
            parts.append(f"ग्राहक {names(note.asked_for)} मागत आहेत.")
        if note.competitor or note.schemes:
            parts.append("स्पर्धक किंवा स्कीम नोंदवली.")
        parts.append("सेव्ह करू का?" if (note.ran_out or note.asked_for or note.competitor or note.schemes)
                     else "कोणतेही औषध किंवा स्कीम सापडली नाही. पुन्हा सांगा?")
    else:
        if shop:
            parts.append(f"{shop}.")
        if note.ran_out:
            parts.append(f"{names(note.ran_out)} khatam.")
        if note.asked_for:
            parts.append(f"Customers {names(note.asked_for)} maang rahe hain.")
        if note.competitor or note.schemes:
            parts.append("Competitor ya scheme note kiya.")
        parts.append("Save karun?" if (note.ran_out or note.asked_for or note.competitor or note.schemes)
                     else "Koi dawa ya scheme samajh nahi aayi. Phir se boliye?")
    return " ".join(parts)


def read_note(req: FieldNoteRequest, catalogue: Catalogue, chemists: list[dict[str, Any]], area_of: Any) -> FieldNote:
    """Turn a salesman's spoken note into structured demand. Nothing is stored here."""
    text = req.text.strip()
    note = FieldNote(text=text, reply_lang=req.lang)

    by_id = {c["chemist_id"]: c for c in chemists}
    if req.chemist_id and req.chemist_id in by_id:
        c = by_id[req.chemist_id]
        note.shop = ShopGuess(chemist_id=c["chemist_id"], shop_name=c["shop_name"], area=area_of(c.get("pin", "")),
                              pin=str(c.get("pin", "")), score=1.0)
    else:
        guesses = find_shop(text, chemists, area_of)
        if guesses and (len(guesses) == 1 or guesses[0].score - guesses[1].score > 0.025):
            note.shop = guesses[0]
        else:
            note.shop_candidates = guesses
    note.chemist_id = note.shop.chemist_id if note.shop else None

    ran_out: list[Mention] = []
    asked: list[Mention] = []
    other: list[Mention] = []
    for clause in _clauses(text):
        if _COMPETITOR.search(clause):
            note.competitor.append(_phrase(clause))
        elif _SCHEME.search(clause):
            note.schemes.append(_phrase(clause))
        for chunk, kind in _chunks(clause):
            items = [m for m, _ in find_items(catalogue, chunk)]
            {"out": ran_out, "asked": asked}.get(kind, other).extend(items)
    note.ran_out = _dedupe(ran_out)
    ran_ids = {m.sku_id for m in note.ran_out}
    note.asked_for = [m for m in _dedupe(asked) if m.sku_id not in ran_ids]
    taken = ran_ids | {m.sku_id for m in note.asked_for}
    note.other_items = [m for m in _dedupe(other) if m.sku_id not in taken]
    note.schemes = [s for s in note.schemes if s not in note.competitor]
    note.summary = _summary(note, req.lang)
    return note
