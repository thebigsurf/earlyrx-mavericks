"""Spoken numbers and positions in Indian languages, with no domain knowledge.

Reusable by any voice feature: "das", "दस", "दहा" and "10" are all 10; "teesri", "तीसरी" and "तिसरी" are all 3rd;
"aakhri" is the last. Devanagari digits become ASCII. Nothing here knows about orders or medicines.
"""

from __future__ import annotations

import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS: dict[str, int] = {
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
    # Hinglish
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "paach": 5, "chhe": 6, "che": 6, "chheh": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "dus": 10, "gyarah": 11, "barah": 12, "baarah": 12, "pandrah": 15,
    "bees": 20, "bis": 20, "pachchis": 25, "pachees": 25, "pachchees": 25, "pacchees": 25, "tees": 30, "chalis": 40, "pachas": 50, "pachaas": 50,
    "sau": 100,
    # Devanagari (Hindi and Marathi)
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दस": 10, "बारह": 12, "पंद्रह": 15, "बीस": 20, "पच्चीस": 25, "तीस": 30, "पचास": 50, "सौ": 100,
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9, "दहा": 10, "वीस": 20, "पन्नास": 50, "शंभर": 100,
    "पाचशे": 500, "सहाशे": 600, "दोनशे": 200, "तीनशे": 300, "चारशे": 400, "पंधरा": 15, "बारा": 12, "तीस ": 30,
    # Latin spellings of Marathi and Devanagari forms, as speech recognisers and transliteration give them
    "daha": 10, "dahaa": 10, "pach": 5, "saha": 6, "baara": 12, "pandhara": 15, "pannas": 50, "vees": 20, "wees": 20,
    "pachashe": 500, "pachshe": 500, "sahashe": 600, "donshe": 200, 
    "fourteen": 14, "thirteen": 13, "sixteen": 16, "eighteen": 18, "sixty": 60,
    "seventeen": 17, "nineteen": 19, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hinglish 13 to 99 as counters say them, in the spellings speech recognisers give
    "terah": 13, "tehra": 13, "chaudah": 14, "chauda": 14, "chaudha": 14, "pandra": 15, "pandhra": 15, "solah": 16,
    "sola": 16, "satrah": 17, "satra": 17, "atharah": 18, "athara": 18, "attharah": 18, "unnis": 19, "unees": 19,
    "unnees": 19, "ikkis": 21, "ekkis": 21, "baais": 22, "bais": 22, "teis": 23, "tais": 23, "chaubis": 24,
    "chobis": 24, "pachis": 25, "pacchis": 25, "chhabbis": 26, "chabbis": 26, "sattais": 27, "satais": 27,
    "athais": 28, "atthais": 28, "untees": 29, "unatis": 29, "paintees": 35, "pentis": 35, "chaalis": 40,
    "chalees": 40, "paintalis": 45, "pentalis": 45, "pachpan": 55, "sattar": 70, "pachattar": 75, "pichattar": 75,
    "assi": 80, "nabbe": 90, "nabe": 90,
    "तेरह": 13, "चौदह": 14, "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "इक्कीस": 21, "बाईस": 22,
    "तेईस": 23, "चौबीस": 24, "छब्बीस": 26, "चालीस": 40, "पैंतालीस": 45, "साठ": 60, "सत्तर": 70, "पचहत्तर": 75,
    "अस्सी": 80, "नब्बे": 90, "चौदा": 14, "सोळा": 16, "चाळीस": 40,
    # Ambiguous words below count only before a unit: "saath" is also "with", "tera" "your", "bara" "big"
    "saath": 60, "sath": 60, "tera": 13, "bara": 12, "साथ": 60,
}
# "do" is also the Hindi verb "give"; it only counts as 2 right before a unit or "line".
AMBIGUOUS_NUMBER_WORDS = {"do", "दो", "saath", "sath", "साथ", "tera", "bara", "che"}
# "bhej do", "Pan ke saath", Marathi "Dolo che das patte" (che = of): counts only before a unit
# unless a unit follows

ORDINALS: dict[str, int] = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "pehli": 1, "pahli": 1, "pehla": 1, "pahla": 1, "doosri": 2, "dusri": 2, "doosra": 2, "dusra": 2,
    "teesri": 3, "tisri": 3, "teesra": 3, "chauthi": 4, "chautha": 4, "paanchvi": 5, "panchvi": 5,
    "chhathi": 6, "satvi": 7, "aathvi": 8,
    "पहली": 1, "पहला": 1, "दूसरी": 2, "दूसरा": 2, "तीसरी": 3, "तीसरा": 3, "चौथी": 4, "चौथा": 4,
    "पांचवी": 5, "पाँचवीं": 5, "पांचवीं": 5, "छठी": 6, "पहिली": 1, "दुसरी": 2, "तिसरी": 3,
    "pehle": 1, "pahle": 1, "doosre": 2, "dusre": 2, "teesre": 3, "tisre": 3, "pahila": 1, "dusara": 2,
    "पहले": 1, "दूसरे": 2, "तीसरे": 3, "पहिला": 1, "दुसरा": 2, "तिसरा": 3,
    "last": -1, "aakhri": -1, "akhri": -1, "आखिरी": -1, "शेवटची": -1,
}

LAST = -1


def norm(text: str) -> str:
    """Devanagari digits to ASCII, runs of spaces collapsed."""
    return re.sub(r"\s+", " ", text.translate(DEVANAGARI_DIGITS)).strip()


def tokens(text: str) -> list[str]:
    """Lower-cased words, keeping Devanagari letters and signs together."""
    return re.findall(r"[\wऀ-ॿ]+", text.lower())


def number_word(token: str) -> int | None:
    """The value of a number word or digits ("das", "दहा", "12"), else None. Ambiguous words ("do") return None."""
    t = token.lower().translate(DEVANAGARI_DIGITS)
    if t.isdigit():
        return int(t)
    if t in AMBIGUOUS_NUMBER_WORDS:
        return None
    return NUMBER_WORDS.get(t)


def ordinal(token: str, count: int | None = None) -> int | None:
    """1-based position for an ordinal ("teesri" is 3). "last" resolves to `count` when given, else LAST."""
    value = ORDINALS.get(token.lower())
    if value == LAST and count is not None:
        return count if count >= 1 else None
    return value


_UNIT_AFTER = re.compile(r"^(?:strips?|patta|patte|pata|boxe?s?|dabba|dabbe|bottles?|botal|sachets?|packet|tubes?|"
                         r"peti|cases?|cartons?|पेटी|"
                         r"vials?|tablets?|goli|पत्ते|पत्ता|डब्बा|बोतल|पट्ट्या|पाकिट)$", re.I)


_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_O, _T, _N = "|".join(_ONES), "|".join(_TENS), "|".join(_TEENS)
_ENGLISH_COMPOUND = re.compile(
    rf"\b(?:(?P<h>a|one|{_O})\s+hundred(?:\s+and)?(?:\s+(?P<ht>{_T})(?:[\s-]+(?P<ho>{_O}))?|\s+(?P<hr>{_O}|{_N}))?"
    rf"|(?P<t>{_T})[\s-]+(?P<o>{_O}))\b", re.I)


_ONES_BEFORE = re.compile(rf"\b(?:{_O})\s+$", re.I)


def _english_compound(m: re.Match[str]) -> str:
    g = {k: (v.lower() if v else None) for k, v in m.groupdict().items()}
    if g["t"] and _ONES_BEFORE.search(m.string[:m.start()]):
        return m.group(0)  # "Augmentin six twenty five" is the strength 625, read by the order reader
    if g["t"]:
        return str(_TENS[g["t"]] + _ONES.get(g["o"] or "", 0))
    value = 100 * (1 if g["h"] in ("a", "one") else _ONES.get(g["h"] or "", 1))
    value += _TENS.get(g["ht"] or "", 0) + _ONES.get(g["ho"] or "", 0)
    if g["hr"]:
        value += _ONES.get(g["hr"]) or _TEENS[g["hr"]]
    return str(value)


def english_compounds(text: str) -> str:
    """"twenty five" -> "25", "a hundred and twenty" -> "120"; "six twenty five" is left for the strength reader."""
    return _ENGLISH_COMPOUND.sub(_english_compound, text)


def words_to_digits(text: str) -> str:
    """'Dolo 650 das patta, ORS paanch' -> 'Dolo 650 10 patta, ORS 5'. "do" becomes 2 only before a unit word.
    English compounds are joined first: "twenty five" is 25, "a hundred and twenty" is 120."""
    out: list[str] = []
    text = english_compounds(text)
    parts = re.split(r"([\wऀ-ॿ]+)", text.translate(DEVANAGARI_DIGITS))
    words = [p for p in parts if re.fullmatch(r"[\wऀ-ॿ]+", p or "")]
    wi = 0
    for p in parts:
        if not re.fullmatch(r"[\wऀ-ॿ]+", p or ""):
            out.append(p)
            continue
        low = p.lower()
        nxt = words[wi + 1] if wi + 1 < len(words) else ""
        wi += 1
        if low in AMBIGUOUS_NUMBER_WORDS:
            out.append(str(NUMBER_WORDS[low]) if _UNIT_AFTER.match(nxt) else p)
        elif low in NUMBER_WORDS:
            out.append(str(NUMBER_WORDS[low]))
        else:
            out.append(p)
    return "".join(out)


# Check before tokenising: dropping a minus or taking just one endpoint changes the order.
# A brand hyphen ("D-3") and a decimal strength ("Amlong 2.5") are not signed counts.
UNSAFE_COUNT = re.compile(
    r"(?<!\w)(?:[-−]|minus\b|negative\b|माइनस)\s*,?\s*\d+"
    r"|\b\d+(?:[-–−/⁄]|\s+[-–−/⁄]\s+|\s+(?:or|ya|kinva|या|किंवा)\s+,?\s*)\d+\b"
    r"|\b\d+(?:,\d{3})+\b", re.I)


def unclear_count(text: str) -> bool:
    """Review and clarification only accept whole pack counts. Ask again if a fraction could be misread."""
    digits = words_to_digits(text)
    return bool(UNSAFE_COUNT.search(digits) or re.search(r"\d\.\d", digits))


# ----------------------------------------------------------------------------- Devanagari to Latin
# Browsers recognising hi-IN or mr-IN write brand names in Devanagari ("डोलो 650"), while catalogues are in Latin
# letters. This is a plain phonetic transliteration, good enough for fuzzy matching, not for display.

_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh",
    "फ़": "f", "य़": "y",
}
_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai",
           "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e"}
_MATRAS = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o",
           "ौ": "au", "ॉ": "o", "ॅ": "e"}
_VIRAMA, _NUKTA = "्", "़"
_NASAL = {"ं": "n", "ँ": "n", "ः": "h"}


def _phonetic(text: str) -> str:
    """'डोलो 650 दस पत्ते' -> 'dolo 650 das patte'. Latin text passes through unchanged."""
    text = text.translate(DEVANAGARI_DIGITS)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if i + 1 < n and text[i + 1] == _NUKTA and ch + _NUKTA in _CONSONANTS:
            ch, i = ch + _NUKTA, i + 1
        if ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 1
            elif nxt == _VIRAMA:
                i += 1
            else:
                # Inherent "a", dropped at the end of a word (schwa deletion: "दस" is "das", not "dasa").
                at_end = not nxt or not ("ऀ" <= nxt <= "ॿ") or nxt in _NASAL
                if not at_end or nxt in _NASAL:
                    out.append("a")
        elif ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
        elif ch in _NASAL:
            out.append(_NASAL[ch])
        elif ch in (_VIRAMA, _NUKTA, "।"):
            out.append("" if ch != "।" else ".")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


# English letters spoken as names ("ओआरएस" is O-R-S, "डी" in "पैन डी" is D): common in Indian brand names.
_LETTER_NAMES = {"ए": "a", "बी": "b", "सी": "c", "डी": "d", "ई": "e", "एफ": "f", "जी": "g", "एच": "h", "आई": "i",
                 "जे": "j", "के": "k", "एल": "l", "एम": "m", "एन": "n", "ओ": "o", "पी": "p", "क्यू": "q", "आर": "r",
                 "एस": "s", "टी": "t", "यू": "u", "वी": "v", "डब्ल्यू": "w", "एक्स": "x", "वाई": "y", "ज़ेड": "z", "जेड": "z"}
_LETTER_KEYS = sorted(_LETTER_NAMES, key=len, reverse=True)


def _spelled(word: str) -> str | None:
    out, i = [], 0
    while i < len(word):
        for key in _LETTER_KEYS:
            if word.startswith(key, i):
                out.append(_LETTER_NAMES[key])
                i += len(key)
                break
        else:
            return None
    return "".join(out)


def to_latin(text: str) -> str:
    """Devanagari to Latin for matching: 'डोलो 650 दस पत्ते' -> 'dolo 650 das patte', 'ओआरएस' -> 'ors'."""
    def one(m: re.Match[str]) -> str:
        word = m.group(0)
        spelled = _spelled(word)
        return spelled if spelled and (len(spelled) >= 2 or word in {"डी", "बी", "सी"}) else _phonetic(word)

    return re.sub(r"[ऀ-ॿ]+", one, text.translate(DEVANAGARI_DIGITS))
