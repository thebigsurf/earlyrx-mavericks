"""'Same as last time': a chemist can say "pichli baar wala" and get their last order back as the draft.

The phrase is cut out before the parser sees the message, so neither Gemini nor the offline reader turns it into a
junk line. Anything else they said ("pichli baar wala, bas Dolo paanch patta") is parsed as usual and wins over the
repeated line for the same item. Every repeated line says which order it came from, so the clerk can check it.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from .catalogue import Catalogue
from .models import OrderLine, ParsedOrder

# Hindi/Hinglish, Marathi and English ways of saying "the same as my last order".
_REPEAT = re.compile(
    r"(?:\b(?:same|wahi|vahi|wohi|woh?i|bilkul)\s+)?"
    r"(?:"
    r"\bsame\s+(?:as\s+)?(?:the\s+)?(?:last|previous|pichli|pichhli)(?:\s+(?:time|order|week|baar|bar))?"
    r"|\b(?:repeat|dobara|phir\s+se)\s+(?:the\s+|my\s+)?(?:last|previous|pichla|pichhla)\s+order"
    r"|\b(?:last|previous|pichla|pichhla)\s+order\s+(?:repeat|dobara|phir\s+se)(?:\s+karo|\s+kar\s+do|\s+kardo)?"
    r"|\b(?:last\s+time|pichli\s+baa?r|pichhli\s+baa?r|picchli\s+baa?r|pichle\s+hafte|pichhle\s+hafte)"
    r"(?:\s+(?:jaisa|jaisaa|jaise|jaisi|jitna|wala|waala|wali|waali|wale|waale|ka|ki|ke|wahi|vahi|same))+"
    r"|\b(?:wahi|vahi|wohi|jo)\s+(?:jo\s+)?(?:last\s+time|pichli\s+baa?r|pichhli\s+baa?r)"
    r"(?:\s+(?:tha|thi|the|liya\s+tha|li\s+thi|bheja\s+tha|mangaya\s+tha|aaya\s+tha|wala|wali))*"
    r"|\bpichla\s+order"
    r"|\bmagchya\s+vel\w*(?:\s+sarkh\w*)?"
    r")"
    r"(?:\s+(?:wala|waala|wali|waali|order|maal|saman|samaan|bhejo|bhej\s+do|de\s+do|dena|chahiye|karo|kar\s+do))*",
    re.IGNORECASE,
)
_REPEAT_DEVANAGARI = re.compile(
    r"(?:वही\s+)?(?:पिछली\s+बार|पिछले\s+हफ्ते|पिछला\s+ऑर्डर|लास्ट\s+टाइम|मागच्या\s+वेळ\S*)"
    r"(?:\s+(?:जैसा|जैसे|जैसी|वाला|वाली|वाले|का|की|के|वही|सारखं|सारखा|सारखे|ऑर्डर|माल|भेजो|चाहिए))*"
)
# What is left once the phrase is gone that still asks for nothing: greetings, fillers, politeness.
_FILLER = {
    "bhaiya", "bhai", "bhaiyya", "sir", "ji", "haan", "han", "ha", "ok", "okay", "please", "pls", "plz", "aur",
    "and", "bas", "hi", "hello", "namaste", "kal", "tak", "aaj", "jaldi", "bhi", "send", "bhejo", "dena", "de", "do",
    "the", "order", "same", "wahi", "bhejna", "bhej", "dijiye", "tha", "wale", "wala", "भैया", "जी", "और", "बस", "भेजो", "दो", "कल", "तक", "नमस्ते",
}


# "pichle hafte wala bill nahi aaya" is about a bill, not a repeat order: the phrase is followed by a non-order noun.
_NOT_ORDER = {
    "bill", "bil", "bills", "invoice", "challan", "payment", "paisa", "paise", "paisaa", "hisaab", "hisab", "udhaar",
    "udhar", "credit", "cheque", "check", "baat", "call", "phone", "delivery", "scheme", "offer", "rate", "rates",
    "discount", "return", "returns", "complaint", "बिल", "पेमेंट", "पैसा", "पैसे", "हिसाब", "उधार", "बात", "डिलीवरी",
}
_NEXT_WORD = re.compile(r"\s*([\wऀ-ॿ]+)")


# "pichli baar wala maal kharab nikla", "pichli baar wali galti mat karna": a complaint about the last order, not a repeat.
_COMPLAINT = {
    "kharab", "galti", "galat", "late", "der", "pending", "baaki", "baki", "return", "wapas", "vapas", "expiry",
    "expire", "expired", "problem", "issue", "damage", "damaged", "toota", "tuta", "phata", "cancel", "tarah", "short",
    "kam", "missing", "complaint", "खराब", "गलती", "गलत", "वापस", "बाकी", "कैंसल",
}
_NEGATION = {"mat", "nahi", "nahin", "nai", "no", "not", "nako", "naka", "मत", "नहीं", "नको"}
# "same as last time but no Dolo", "pichli baar wala bas Dolo mat bhejna": the negation is about one item.
_NEGATION_OK_AFTER = {"but", "bas", "sirf", "except", "lekin", "par", "magar", "बस", "लेकिन", "पर", "सिर्फ"}
# A count or a unit before the phrase in the same clause means it is about that item ("Crocin 650 last time wala").
_COUNTED = re.compile(r"\d|\b(?:das|paanch|panch|teen|chaar|char|patta|patte|strips?|box|tablets?|goli)\b", re.I)
_LEAVE_OUT_CUE = re.compile(r"\b(?:bina|chhod|without|except|mat|nahi|no|nako)\b|बिना|छोड़", re.I)
_CLAUSE_END = re.compile(r"[,.;।|!?]")
_WORD = re.compile(r"[\wऀ-ॿ]+")


def _is_chatter(text: str, m: re.Match[str]) -> bool:
    """True when the phrase sits in a clause about something else: a count before it, or a complaint after it."""
    starts = [x.end() for x in _CLAUSE_END.finditer(text, 0, m.start())]
    before = text[starts[-1] if starts else 0:m.start()]
    if _COUNTED.search(before) and not _LEAVE_OUT_CUE.search(before):
        return True
    end = _CLAUSE_END.search(text, m.end())
    after = _WORD.findall(text[m.end():end.start() if end else len(text)].lower())
    for k, w in enumerate(after):
        if w in _COMPLAINT:
            return True
        if w in _NEGATION and not (k and after[k - 1] in _NEGATION_OK_AFTER):
            return True
    return False


def _sub_unless_about_something_else(pattern: re.Pattern[str], text: str) -> tuple[str, int]:
    hits = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal hits
        nxt = _NEXT_WORD.match(text, m.end())
        if nxt and nxt.group(1).lower() in _NOT_ORDER:
            return m.group(0)
        if _is_chatter(text, m):
            return m.group(0)
        hits += 1
        return " "

    return pattern.sub(repl, text), hits


def split_repeat(text: str | None) -> tuple[bool, str]:
    """(asked for the last order, the rest of the message with that phrase taken out)."""
    if not text:
        return False, text or ""
    rest, n = _sub_unless_about_something_else(_REPEAT, text)
    rest, m = _sub_unless_about_something_else(_REPEAT_DEVANAGARI, rest)
    if not (n or m):
        return False, text
    rest = re.sub(r"\s*[,;.]\s*(?=[,;.]|$)", "", rest)
    rest = re.sub(r"\s+", " ", rest).strip(" ,;.-")
    return True, rest


_LEAVE_OUT = [
    # "but no Dolo", "without Dolo", "except Dolo": said after "same as last time", these leave an item out.
    (re.compile(r"\b(?:but\s+)?(?:no|without|except|minus|bina|siway|sivay|sodun|vagal(?:un)?)\s+([A-Za-z][\w-]*(?:\s+\d+)?)", re.I),
     r"\1 mat bhejo"),
    # "Dolo ke bina", "Dolo chhod ke", "Dolo nako", "Dolo hata do".
    (re.compile(r"\b([A-Za-z][\w-]*(?:\s+\d+)?)\s+(?:ke\s+bina|chhod\s*ke|chhod\s*kar|chhodkar|ko\s+chhod\s*ke|hata\s+do|hatao|nako|naka|"
                r"sodun|vagalun)\b", re.I),
     r"\1 mat bhejo"),
]


def leave_out_as_cancels(rest: str, catalogue: Catalogue) -> str:
    """Say an exclusion the way the reader takes a line back, so the repeated item is left out.

    Only for a word that names a catalogue brand: "no problem" stays as said, so it never takes back a line."""
    from .order_reader import SPAN_FLOOR  # local import: order_reader is heavy and imports more of the app

    def brand(word: str) -> bool:
        ranked = catalogue.rank(word.lower(), limit=1)
        return bool(ranked and ranked[0].score >= SPAN_FLOOR and catalogue._names_a_brand(word.lower(), ranked[0]))

    for pattern, repl in _LEAVE_OUT:
        rest = pattern.sub(lambda m, r=repl: m.expand(r) if brand(m.group(1).split()[0]) else m.group(0), rest)
    return rest


def _first_word(text: str) -> str:
    m = re.match(r"\s*([a-z0-9]+)", text.lower())
    return m.group(1) if m else ""


def asks_for_more(rest: str) -> bool:
    """True when the rest of the message names something beyond greetings and fillers."""
    words = re.findall(r"[\wऀ-ॿ]+", rest.lower())
    return any(w not in _FILLER for w in words)


def _when(value: Any) -> datetime:
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def last_order(chemist_id: str, orders: pd.DataFrame | None, lines: pd.DataFrame | None,
               live: list[dict[str, Any]]) -> tuple[str, list[tuple[str, int]]] | None:
    """The shop's newest order as (day, [(sku_id, qty)]).

    `live` holds what the shop sent or had approved in this app, each as {"created_at", "chemist_id", "lines"}; the
    newest of those wins. With none, the order history is used.
    """
    mine = [o for o in live if o.get("chemist_id") == chemist_id and o.get("lines")]
    if mine:
        newest = max(reversed(mine), key=lambda o: _when(o.get("created_at")))
        day = str(newest.get("created_at", ""))[:10]
        items = [(str(ln["sku_id"]), int(ln.get("qty") or 1)) for ln in newest["lines"] if ln.get("sku_id")]
        if items:
            return day, items
    if orders is None or lines is None or orders.empty or lines.empty:
        return None
    shop = orders.loc[orders["chemist_id"].astype(str) == chemist_id, ["order_id", "received_at"]]
    if shop.empty:
        return None
    newest_id, at = shop.sort_values("received_at").iloc[-1]
    rows = lines.loc[lines["order_id"] == newest_id, ["sku_id", "qty"]]
    items = [(str(s), max(1, int(q))) for s, q in zip(rows["sku_id"], rows["qty"]) if pd.notna(q)]
    return (str(at)[:10], items) if items else None


def _day_words(day: str) -> str:
    try:
        return datetime.fromisoformat(day).date().strftime("%-d %b")
    except ValueError:
        return day or "earlier"


def repeat_lines(catalogue: Catalogue, found: tuple[str, list[tuple[str, int]]]) -> list[OrderLine]:
    day, items = found
    when = _day_words(day)
    out: list[OrderLine] = []
    for sku_id, qty in items:
        sku = catalogue.get(sku_id)
        if sku is None:
            continue
        line = OrderLine(raw_text=f"same as last time ({sku.brand})", sku_id=sku_id, qty=min(qty, 10000),
                         confidence=0.9, status="matched", reason=f"Repeated from the last order on {when}.",
                         how=[f"Copied from this shop's own order on {when}: same item, same count.",
                              "Not read from speech, so no catalogue guess was needed."])
        out.append(catalogue.enrich(line))
    return out


def merge(parsed: ParsedOrder, repeated: list[OrderLine], day: str) -> ParsedOrder:
    """The repeated lines first, minus any item the chemist named again; then what they said this time."""
    named = {ln.sku_id for ln in parsed.lines if ln.sku_id}
    struck = {s.lower().strip() for s in parsed.struck_out if s.strip()}
    struck_first = {_first_word(s) for s in struck} - {""}

    def left_out(ln: OrderLine) -> bool:
        brand = (ln.brand or "").lower()
        # "Dolo mat bhejna" leaves out Dolo 650: a struck name matches the brand it starts.
        return brand in struck or any(brand.startswith(s) for s in struck) or _first_word(brand) in struck_first

    dropped = [ln for ln in repeated if left_out(ln)]
    kept = [ln for ln in repeated if ln.sku_id not in named and not left_out(ln)]
    resaid = len(repeated) - len(kept) - len(dropped)
    note = f"Same as the last order on {_day_words(day)}: {len(kept)} item{'s' if len(kept) != 1 else ''} repeated."
    if dropped:
        note += " Left out as asked: " + ", ".join(ln.brand or ln.raw_text for ln in dropped) + "."
    if resaid > 0:
        note += " Items said again this time use the new count."
    rest_notes = parsed.notes or ""
    if dropped:
        rest_notes = rest_notes.replace("The whole order was taken back.", "").strip()
    return parsed.model_copy(update={"lines": kept + list(parsed.lines),
                                     "notes": f"{note} {rest_notes}".strip()})


def no_last_order(parsed: ParsedOrder) -> ParsedOrder:
    note = "They asked for the same as last time, but this shop has no earlier order here. Ask what they need."
    return parsed.model_copy(update={"notes": f"{note} {parsed.notes}".strip()})

