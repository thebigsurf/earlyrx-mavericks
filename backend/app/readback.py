"""The sentence EarlyRx says back before sending an order, the way a chemist would say it.

Counts are said as words in the chemist's language ("das patte", "दहा पट्ट्या", "ten strips") so no browser voice
misreads them; strengths stay as digits inside the medicine name ("Dolo 650"), which hi-IN, mr-IN and en-IN voices
all say the way the counter does. Unclear lines are named, never read as settled.
"""

from __future__ import annotations

import re
from typing import Literal

from .catalogue import Catalogue
from .models import OrderLine

Lang = Literal["hi", "mr", "en"]
# How checks.part_count starts its reason; a line whose only doubt is the part count reads back as "Dolo 650, dedh
# dabba?" rather than "not sure yet".
COUNT_REASON = "Heard "
_SELF_DOUBT = "The reader noted it had to interpret this line; please confirm."

_HI = {1: "ek", 2: "do", 3: "teen", 4: "chaar", 5: "paanch", 6: "chhe", 7: "saat", 8: "aath", 9: "nau", 10: "das",
       11: "gyaarah", 12: "baarah", 13: "terah", 14: "chaudah", 15: "pandrah", 16: "solah", 17: "satrah",
       18: "athaarah", 19: "unnees", 20: "bees", 24: "chaubees", 25: "pachchees", 30: "tees", 40: "chaalees",
       50: "pachaas", 60: "saath", 70: "sattar", 80: "assi", 90: "nabbe", 100: "sau"}
_MR = {1: "एक", 2: "दोन", 3: "तीन", 4: "चार", 5: "पाच", 6: "सहा", 7: "सात", 8: "आठ", 9: "नऊ", 10: "दहा",
       11: "अकरा", 12: "बारा", 13: "तेरा", 14: "चौदा", 15: "पंधरा", 16: "सोळा", 17: "सतरा", 18: "अठरा",
       19: "एकोणीस", 20: "वीस", 24: "चोवीस", 25: "पंचवीस", 30: "तीस", 40: "चाळीस", 50: "पन्नास", 60: "साठ",
       70: "सत्तर", 80: "ऐंशी", 90: "नव्वद", 100: "शंभर"}
_EN = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
       11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen", 16: "sixteen", 17: "seventeen",
       18: "eighteen", 19: "nineteen", 20: "twenty", 25: "twenty five", 30: "thirty", 40: "forty", 50: "fifty",
       60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety", 100: "hundred"}
_WORDS = {"hi": _HI, "mr": _MR, "en": _EN}

# (one, many) per unit and language
_UNITS: dict[str, dict[str, tuple[str, str]]] = {
    "hi": {"strip": ("patta", "patte"), "box": ("dabba", "dabbe"), "bottle": ("botal", "botal"),
           "sachet": ("packet", "packet"), "tube": ("tube", "tube"), "vial": ("vial", "vial")},
    "mr": {"strip": ("पट्टी", "पट्ट्या"), "box": ("डबा", "डबे"), "bottle": ("बाटली", "बाटल्या"),
           "sachet": ("पाकीट", "पाकिटे"), "tube": ("ट्यूब", "ट्यूब"), "vial": ("व्हायल", "व्हायल")},
    "en": {"strip": ("strip", "strips"), "box": ("box", "boxes"), "bottle": ("bottle", "bottles"),
           "sachet": ("sachet", "sachets"), "tube": ("tube", "tubes"), "vial": ("vial", "vials")},
}
_PARTS = {"hi": {1.5: "dedh", 2.5: "dhai"}, "mr": {1.5: "दीड", 2.5: "अडीच"}, "en": {1.5: "one and a half",
                                                                                 2.5: "two and a half"}}

_TEXT = {
    "hi": {"start": "Aapka order:", "ask": "Bhej doon? Haan ya nahi boliye.", "empty": "Order mein abhi kuch nahi hai.",
           "unclear": "{name}: abhi pakka nahi", "check_one": "Ek line abhi pakki nahi hai, pehle use theek karte hain.",
           "check_many": "{n} line abhi pakki nahi hain, pehle unhe theek karte hain.", "or": "ya"},
    "mr": {"start": "तुमची ऑर्डर:", "ask": "पाठवू का? हो किंवा नाही सांगा.", "empty": "ऑर्डरमध्ये अजून काही नाही.",
           "unclear": "{name}: अजून नक्की नाही", "check_one": "एक ओळ अजून नक्की नाही, आधी ती बरोबर करू.",
           "check_many": "{n} ओळी अजून नक्की नाहीत, आधी त्या बरोबर करू.", "or": "की"},
    "en": {"start": "Your order:", "ask": "Shall I send it? Say yes or no.", "empty": "The order is empty.",
           "unclear": "{name}: not sure yet", "check_one": "One line is not clear yet; let's fix it first.",
           "check_many": "{n} lines are not clear yet; let's fix them first.", "or": "or"},
}


def number_words(n: int, lang: str = "hi") -> str:
    """1 to 100 as words in the chemist's language; anything else stays as digits."""
    words = _WORDS.get(lang, _HI)
    if n in words:
        return words[n]
    if lang == "en" and 20 < n < 100 and n % 10 and (n - n % 10) in words:
        return f"{words[n - n % 10]} {words[n % 10]}"
    return str(n)


def count_words(qty: int, unit: str | None, lang: str = "hi") -> str:
    """'das patte', 'दहा पट्ट्या', 'ten strips'."""
    one, many = _UNITS.get(lang, _UNITS["hi"]).get(unit or "", (unit or "", unit or ""))
    label = one if qty == 1 else many
    return f"{number_words(qty, lang)} {label}".strip()


def part_words(said: float, unit: str | None, lang: str = "hi") -> str:
    """How a part count is said back: 'dedh dabba', or '2.25 patta' when there is no common word for it."""
    one, _many = _UNITS.get(lang, _UNITS["hi"]).get(unit or "", (unit or "", unit or ""))
    word = _PARTS.get(lang, _PARTS["hi"]).get(said) or _hindi_part(said, lang) or f"{said:g}"
    return f"{word} {one}".strip()


def _hindi_part(said: float, lang: str) -> str | None:
    """'saadhe teen' (3.5), 'sava do' (2.25), 'paune teen' (2.75): how a Hindi speaker says a part count."""
    if lang != "hi":
        return None
    whole, frac = int(said), round(said - int(said), 2)
    if frac == 0.5 and whole >= 3:
        return f"saadhe {number_words(whole, lang)}"
    if frac == 0.25 and whole >= 1:
        return f"sava {number_words(whole, lang)}"
    if frac == 0.75 and whole >= 1:
        return f"paune {number_words(whole + 1, lang)}"
    return None


def _name(catalogue: Catalogue | None, line: OrderLine) -> str:
    if catalogue is not None and line.sku_id and catalogue.get(line.sku_id) is not None:
        from .talkback import spoken_name  # talkback imports models only; local import avoids a cycle at load
        return spoken_name(catalogue, line.sku_id)
    name = re.sub(r"\s*\([^)]*\)", "", line.brand or line.raw_text).strip()
    return name or line.raw_text


def read_back(lines: list[OrderLine], lang: str = "hi", catalogue: Catalogue | None = None) -> str:
    """The whole order in one short spoken paragraph, ending in the send question when every line is clear."""
    text = _TEXT.get(lang, _TEXT["hi"])
    if not lines:
        return text["empty"]
    parts: list[str] = []
    unclear = 0
    for line in lines:
        name = _name(catalogue, line)
        rest = (line.reason or "").replace(_SELF_DOUBT, "").strip()
        only_count = line.qty_said is not None and line.sku_id and rest.startswith(COUNT_REASON)
        if line.qty_said is not None and (line.status == "matched" or only_count):
            unclear += 1
            parts.append(f"{name}, {part_words(line.qty_said, line.unit, lang)}?")
        elif line.status != "matched":
            unclear += 1
            # Name what was heard ("Crocin"), not the reader's guess ("Crocin Advance").
            heard = name.split()[0] if line.sku_id and name else line.raw_text.strip()
            parts.append(text["unclear"].format(name=heard) + ".")
        else:
            parts.append(f"{name}, {count_words(line.qty, line.unit, lang)}.")
    if unclear == 0:
        tail = text["ask"]
    elif unclear == 1:
        tail = text["check_one"]
    else:
        tail = text["check_many"].format(n=number_words(unclear, lang))
    return " ".join([text["start"], *parts, tail[:1].upper() + tail[1:]])
