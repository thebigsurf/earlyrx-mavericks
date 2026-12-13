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

import dataclasses
import re
import unicodedata
from dataclasses import dataclass, field

from .catalogue import Catalogue, normalise, phonetic_key
from .models import ModelOrderLine, ModelOrderOut
from .spoken import _UNIT_AFTER, NUMBER_WORDS, UNSAFE_COUNT, english_compounds, to_latin, words_to_digits

SPAN_FLOOR = 0.86
MAX_SPAN = 4
MAX_QTY = 999

UNIT_WORDS: dict[str, str] = {
    "strip": "strip", "strips": "strip", "patta": "strip", "patte": "strip", "pattay": "strip", "pata": "strip",
    "patti": "strip", "pattya": "strip", "pattyaa": "strip", "pattiya": "strip",
    "box": "box", "boxes": "box", "dabba": "box", "dabbe": "box", "dibba": "box", "dibbe": "box", "daba": "box",
    "dabe": "box",
    # A carton ("peti", "case") holds many boxes: kept as its own unit so the catalogue check holds it for a look.
    "carton": "case", "cartons": "case", "peti": "case", "petiyan": "case", "petya": "case", "case": "case",
    "cases": "case", "पेटी": "case", "पेट्या": "case",
    "bottle": "bottle", "bottles": "bottle", "botal": "bottle", "batli": "bottle", "baatli": "bottle",
    "batlya": "bottle", "batalya": "bottle", "shishi": "bottle",
    "sachet": "sachet", "sachets": "sachet", "packet": "sachet", "packets": "sachet", "paket": "sachet",
    "pakit": "sachet", "pakite": "sachet", "pouch": "sachet", "paiket": "sachet", "pekat": "sachet",
    "paikit": "sachet", "batali": "bottle", "baatali": "bottle",
    "tube": "tube", "tubes": "tube", "vial": "vial", "vials": "vial",
    # A count of tablets is not a count of strips: "tees goli" is 30 tablets. The catalogue check turns it into strips
    # from the pack size and holds the line for a look.
    "tablet": "tablet", "tablets": "tablet", "tab": "tablet", "tabs": "tablet", "goli": "tablet", "goliyan": "tablet",
    "goliya": "tablet", "golya": "tablet",
}
# Said right after a product name, these say which form is meant ("Combiflam syrup", "Digene tablet"), not a count.
FORM_WORDS = frozenset({"syrup", "sirap", "sirup", "suspension", "susp", "tablet", "tablets", "tab", "goli", "capsule",
                        "capsules", "cap", "gel", "cream", "krim", "ointment", "malam", "drops", "drop", "injection",
                        "inj", "spray", "powder", "lotion"})
# Pack codes said after a brand name. A lone Hindi word ("do", "ho", "na") is never one.
_SUFFIXES = frozenset({"cv", "ds", "dsr", "dx", "gp", "hd", "ip", "lc", "ls", "oz", "rf", "sp", "sr", "tz", "xl", "xr",
                       "er", "cr", "mr", "od", "xt", "mf", "ct", "nf", "lp", "am", "duo", "met", "plus", "forte", "kid",
                       "max", "gold", "trio", "mx", "fe", "total", "advance", "advanced", "junior", "strong",
                       "extra", "nasal"})
_FORM_NAME = {"sirap": "syrup", "sirup": "syrup", "susp": "suspension", "tab": "tablet", "tablets": "tablet",
              "goli": "tablet", "capsules": "capsule", "cap": "capsule", "krim": "cream", "malam": "ointment",
              "drop": "drops", "inj": "injection"}
# Words that never carry meaning in an order: greetings, politeness, hesitation, "send", "I need".
FILLERS = frozenset(["um", "umm", "uh", "uhh", "hmm", "hm", "er", "erm", "acha", "accha", "achha", "haan", "han", "ha", "ok", "okay", "theek", "thik", "bhaiya", "bhai", "bhaiyya", "ji", "sir", "madam", "please", "pls", "plz", "send", "bhej", "bhejo", "bhejna", "bhejiye", "bhejdo", "bhejdena", "dena", "de", "dijiye", "do", "dedo", "dedena", "dijie", "chahiye", "chaiye", "chahie", "mujhe", "hame", "hamein", "humko", "mere", "mera", "meri", "liye", "i", "we", "need", "want", "order", "give", "us", "me", "also", "bhi", "ke", "ka", "ki", "ko", "of", "the", "a", "an", "some", "more", "aur", "and", "plus", "phir", "then", "next", "fir", "uske", "baad", "baad", "mein", "se", "wala", "wali", "wale", "vala", "vali", "vale", "yeh", "ye", "woh", "wo", "is", "hai", "hain", "tha", "the", "thi", "abhi", "aaj", "kal", "jaldi", "jaldi", "tak", "urgent", "zaroor", "zarur", "jo", "bolo", "bolta", "bol", "raha", "likho", "likh", "lo", "note", "karo", "karo", "kar", "dijiye", "dedijiye", "bas", "itna", "hi", "itne", "sab", "total", "in", "all", "for", "shop", "dukaan", "dukan", "medical", "store", "mg", "ml", "gm", "are", "arre", "arey", "yaar", "yar", "dya", "dyaa", "pahije", "usme", "usmein", "isme", "ismein", "usmese", "waise", "vaise", "ya", "or", "kinva"])
_SEPARATORS = frozenset({",", ".", ";", "|", "aur", "and", "plus", "phir", "then", "next", "fir", "ani", "aani"})
# A self-correction: what follows replaces what was just said.
_CORRECTION = re.compile(r"^(nahi nahi|nahin nahin|nai nai|no no|sorry|matlab|i mean|mean|galti|galat|actually|"
                         r"wait|ruko|nahi balki|balki|correction|scratch that|na na|"
                         # "das ki jagah bees", "Combiflam ke badle Brufen": what follows replaces what came before
                         r"ki jagah|ke jagah|ki jaga|ke jaga|jagah|ke badle|ki badle|ki bajaye|ke bajaye|"
                         r"instead of|instead|aivaji|chya aivaji|aiwaji)$")
_TIME_WORDS = frozenset({"baje", "bje", "baj", "oclock", "o'clock", "am", "pm", "बजे", "वाजता",
                         # "ek minute ruko", "do second": a wait, never a count
                         "minute", "minutes", "min", "mins", "minat", "minit", "second", "seconds", "sec", "secs",
                         "ghanta", "ghante", "ghanton", "मिनट", "मिनिट", "सेकंड", "सेकंद", "घंटा", "घंटे", "तास"})
_WAIT = re.compile(
    r"(?:\b(?:arre|are|arey)\s+)?(?:\b(?:ruko|rukiye|rukna|ruk\s+jao|wait|thamba|thamb)\s+)?"
    r"\b(?:ek|1|do|2|paanch|panch|5|bas\s+ek)\s+(?:minute|minutes|min|mins|minat|minit|second|seconds|sec|secs)\b"
    r"|(?:अरे\s+)?(?:(?:रुको|रुकिए|रुकिये|थांबा)\s+)?(?:एक|दो|पाँच|पांच)\s+(?:मिनट|मिनिट|सेकंड|सेकंद)",
    re.IGNORECASE,
)
_SET_PHRASE = re.compile(r"\b(?:ek\s+kaam\s+karo|ek\s+kaam\s+kar\s+do|ek\s+baat\s+aur|ek\s+aur\s+baat|ek\s+baat|"
                         r"ek\s+aur\s+cheez|ek\s+aur\s+chiz|koi\s+ek|ek\s+number|one\s+more\s+thing|one\s+thing)\b"
                         r"|एक\s+काम\s+करो|एक\s+बात", re.IGNORECASE)
_WEAK_CORRECTION = frozenset({"ruko", "wait", "zara"})
_BARE_NO = frozenset({"nahi", "nahin", "nai", "na", "no"})
_INSTEAD = frozenset({"jagah", "jagha", "jageh", "badle", "badley", "bajaye", "bajay", "जगह", "बदले", "बजाय"})
_CORRECTION_FIRST = frozenset({"nahi", "nahin", "nai", "no", "sorry", "matlab", "i", "galti", "galat", "actually",
                               "wait", "ruko", "balki", "correction", "scratch", "na", "ki", "ke", "jagah", "instead",
                               "aivaji", "chya", "aiwaji"})
# "sab cancel karo": the whole order is taken back.
_CANCEL_ALL = re.compile(r"^(sab cancel|sab cancel karo|sab kuch cancel|saara cancel|sara cancel|poora cancel|pura cancel|"
                         r"order cancel|cancel everything|cancel all|cancel the order|sab hatao|sab hata do|"
                         r"sab rehne do|sab rahne do|kuch mat bhejo|kuch nahi chahiye|kuch nahin chahiye|sab radd|"
                         r"sagla radd|sagla cancel|sagle cancel|"
                         # Everything, the order, or "anything at all", then a word that takes it back: "order rehne
                         # do", "kuch bhi mat bhejna", "sab kuch mat bhejna", "saara order radd kar do".
                         r"(?:(?:sab(?: kuchh?)?|sabhi|saara|sara|saare|poora|pura|pure|sagla|sagle|sagli)(?: order)?|"
                         r"(?:ye |yeh |the |whole |entire |mera |my )?order|everything|kuchh?(?: bhi)?) "
                         r"(?:cancel|radd|mat bhej(?:o|na|ana|iye)|mat do|mat dena|hatao|hata do|rehne do|rahne do|"
                         r"rahane do|nako)|"
                         r"kuchh?(?: bhi)? (?:nahi|nahin|mat) (?:chahiye|chahie|bhejna|bhejo|bhejana|dena)|"
                         r"cancel (?:the |that |this |my )?(?:whole |entire )?order|cancel (?:it )?all)$")
# The chemist takes a line back.
_CANCEL = re.compile(r"^(mat bhejo|mat bhejna|mat bhejana|mat do|mat dena|hatao|hata do|hata dena|hatana|cancel|nikalo|nikal do|"
                     r"rehne do|rahne do|rahane do|nahi chahiye|nahin chahiye|nahin chahie|nahi chahie|nako|don't send|"
                     r"dont send|do not send|remove|skip|cancel karo|cancel kar do|hata dijiye)$")
# Marathi "didn't arrive last time". The complaint alone is not a new order.
_PREVIOUS_SHORT = re.compile(r"^(?:gelya|magachya|magchya) veli (?:aalan|aala|aale|ala|ale) (?:navhatan|navhta|nahi)$")
_RESEND = re.compile(r"^(?:te )?(?:yaveli |ya veli )?(?:pathava|pathva)$")
# Something didn't come or ran out (reported to the distributor, not ordered).
_UNAVAILABLE = re.compile(r"^(nahi aaya|nahi aya|nahin aaya|nahi mila|nahi aa raha|khatam|khatam hai|khatam ho gaya|"
                          r"short|short hai|nahi hai|out of stock|not available|nahi tha)$")


class ReadLine(ModelOrderLine):
    """A line from this reader. `hold_reason` says in plain words why the reader held it (a fraction, a range, a
    strength that isn't sold, an edit it could not apply); the catalogue check shows it beside the line. It is not
    part of what Gemini is asked for, so it lives here and not on ModelOrderLine."""

    hold_reason: str | None = None


class _Marked(str):
    """A number said with what it measures ("60 ml", "80 mg"): a volume or a strength, never a count."""

    mark: str = ""

    def __new__(cls, value: str, mark: str) -> "_Marked":
        made = super().__new__(cls, value)
        made.mark = mark
        return made


_DECIMAL = re.compile(r"^\d+\.\d+$")


_DID_NOT_COME = re.compile(r"^(nahi aaya|nahi aya|nahin aaya|nahi mila|nahi aa raha|nahi tha)$")
_ASKS = frozenset({"bhej", "bhejo", "bhejna", "bhejdo", "bhejiye", "bhejdena", "send", "chahiye", "chaiye", "chahie",
                   "dedo", "dijiye", "mangwao", "mangao", "pathva", "pathava", "pahije", "dya", "need", "want"})
@dataclass
class _Line:
    words: list[str]
    start: int
    hold: str | None = None  # why the reader holds this line for the clerk, in plain words
    qty: int | None = None
    unit: str | None = None
    unavailable: bool = False
    cancelled: bool = False
    corrected: bool = False
    strength_said: bool = False
    changes: bool = False  # "Dolo bees karo": a new count for an item already on the order
    carried: bool = False  # its count was said before a separator: shown, but held for a look
    form: str | None = None  # "Combiflam syrup": the form said with the name
    more: bool = False  # "do aur": a count added to the one already said
    variant_left: bool = False  # "Omez D": a variant letter said after the name that the match doesn't carry
    # "Dolo 650, das patta Pan 40": the 10 could be Pan's. Settled at the end: if Pan gets a count of its own, the 10
    # was Dolo's; if not, both are held.
    count_or_next: bool = False
    from_pending: bool = False  # its count was said before its name: "das patta Dolo 650"
    # "das patta Dolo 650, paanch patta Pan 40": counts said before each name. The second count is Pan's if Pan takes it;
    # settled at the end, else held like any line with two counts.
    count_first: bool = False


@dataclass
class _State:
    lines: list[_Line] = field(default_factory=list)
    pending_qty: int | None = None
    pending_unit: str | None = None
    correcting: bool = False
    # "ruko" / "wait" may be said to someone else; only "nahi nahi", "sorry", "matlab"... surely take a line back.
    weak_correction: bool = False
    instead: bool = False  # "instead of Dolo, Crocin 650": the next name said is the one being replaced
    last_named: str = ""  # "line" or "loose": what was named most recently, so a free count goes to it
    pending_crossed: bool = False  # the waiting count was said before a separator ("Zifi 5 patta, aur Pan 40")
    hold_next: str | None = None  # a doubt heard before any product was named: it holds the next one
    lost_counts: list[int] = field(default_factory=list)  # counts said after a line that no line took
    # The name we don't stock that was said last ("ziffy 200 chhe patta"): how many numbers it has taken, whether one
    # came with a unit, and where the last one ended. Its strength and its count stay with it.
    loose_counts: int = 0
    loose_unit: bool = False
    bound_end: int = -1
    correcting_from: int = -1  # where the words after the last correction phrase begin
    unplaced: list[str] = field(default_factory=list)
    odd_counts: list[int] = field(default_factory=list)  # 0 or absurd counts heard, left out for the clerk


_MARATHI = re.compile(r"(पट्ट्या|आहे|नाही|पाठव|दहा|पाच|दोन|हवे|हवेत|मध्ये)")
_HINGLISH = re.compile(r"\b(patta|patte|bhej|bhejo|chahiye|aur|nahi|ke|das|paanch|bees|dabba|bhaiya)\b", re.IGNORECASE)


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


def _plain_latin(text: str) -> str:
    """Drop accents on Latin letters only ("dahā" -> "daha"); Devanagari vowel signs are kept."""
    out: list[str] = []
    for ch in unicodedata.normalize("NFKD", text):
        if unicodedata.combining(ch) and out and out[-1].isascii():
            continue
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _compose_numbers(words: list[str], strengths: set[int]) -> list[str]:
    """Join spoken compound numbers: "6 100 50" (chhe sau pachas) -> 650, "saadhe 6 100" -> 650,
    "six fifty" -> 650 when 650 is a strength on sale, "dedh 100" -> 150."""
    out: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        if isinstance(w, _Marked):
            out.append(w)  # "60 ml", "80 mg": never part of a spoken compound
            i += 1
            continue
        part = _PART.get(w)  # "saadhe" adds a half, "sawa" a quarter, "paune" takes a quarter off
        half = part is not None
        j = i + 1 if half else i
        if half and j < len(words) and words[j] in {"do", "doh"} and j + 1 < len(words) and words[j + 1] == "100":
            out.append(str(200 + part))  # "saadhe do sau": "do" is two here, never "give"
            i = j + 2
            continue
        if j < len(words) and words[j].isdigit() and int(words[j]) < 10 and j + 1 < len(words) and words[j + 1] == "100":
            value = int(words[j]) * 100 + (part or 0)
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
        if half:
            # "saadhe teen patta" is three and a half strips: written as 3.5, which is never read as a count of 3.
            n = j + 1 if j < len(words) and words[j] == "," else j
            if n < len(words) and words[n].isdigit() and 0 < int(words[n]) <= MAX_QTY and words[n] != "100":
                whole = int(words[n]) - (1 if part < 0 else 0)
                out.append(f"{whole}.{ {50: '5', 25: '25', -25: '75'}[part] }")
                i = n + 1
                continue
        # "Dolo das patta, do aur": two more. "do" alone is "give", so only before "aur"/"more" at the end of a phrase.
        if (w in {"do", "doh"} and i + 1 < len(words) and words[i + 1] in _MORE
                and (i + 2 == len(words) or words[i + 2] in {",", ".", ";", "|"})):
            out.append("2")
            i += 1
            continue
        # "do sau goli": "do" is also "give", but before "sau" it is two hundred.
        if w in {"do", "doh"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("200")
            i += 2
            continue
        # "ek darjan" is 12, "aadha darjan" 6; "das hazaar" is 10,000, which no chemist means as strips.
        if i + 1 < len(words) and words[i + 1] in _DOZEN and (w.isdigit() or w in {"aadha", "adha", "half", "do", "doh", "a"}):
            out.append(str(int(w) * 12) if w.isdigit() else "24" if w in {"do", "doh"} else "12" if w == "a" else "6")
            i += 2
            continue
        if w.isdigit() and i + 1 < len(words) and words[i + 1] in _THOUSAND:
            out.append(str(int(w) * 1000))
            i += 2
            continue
        if w in {"dedh", "derh"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("150")
            i += 2
            continue
        if w in {"dhai", "dhaai", "adhai", "dhaee", "adhaee", "dhaai"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("250")
            i += 2
            continue
        if w in {"sawa", "sava"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("125")
            i += 2
            continue
        if w in {"paune", "pauna", "pone"} and i + 1 < len(words) and words[i + 1] == "100":
            out.append("75")
            i += 2
            continue
        # Marathi "सहाशे पन्नास" reads as "600 50": join to 650 only when 650 is a strength on sale.
        if (w.isdigit() and int(w) % 100 == 0 and 100 <= int(w) <= 900 and i + 1 < len(words) and words[i + 1].isdigit()
                and 0 < int(words[i + 1]) < 100 and int(w) + int(words[i + 1]) in strengths):
            out.append(str(int(w) + int(words[i + 1])))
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
_PART = {"saadhe": 50, "sadhe": 50, "saade": 50, "sade": 50, "sawa": 25, "sava": 25, "paune": -25, "pauna": -25,
         "pone": -25}
_MORE = {"aur", "more", "extra", "zyada", "jyada", "ajun", "ajoon"}
_AGAIN = _MORE | {"again", "dobara", "dubara", "phirse"}
_DOZEN = {"darjan", "darjen", "dozen", "dozens", "darzan", "दर्जन", "डझन", "dazan"}
_THOUSAND = {"hazaar", "hazar", "hajar", "hajaar", "thousand", "हज़ार", "हजार"}
# A typed list numbers its items: "1. Dolo 650 10 2. Pan 40 5". Those numbers are not counts.
_LIST_MARK = re.compile(r"(?:(?<=\s)|^)(\d{1,2})[.)]\s+(?=[^\W\d_])", re.UNICODE)


def _without_list_marks(text: str) -> str:
    """Drop "1." "2." "3." only when they run 1, 2, 3... in order, so "Dolo 650 10. Pan 40 5" keeps its 10."""
    marks = list(_LIST_MARK.finditer(text))
    if len(marks) < 2 or [int(m.group(1)) for m in marks] != list(range(1, len(marks) + 1)):
        return text
    for m in reversed(marks):
        text = f"{text[:m.start()]} , {text[m.end():]}"
    return text
# "dhai sau", "dedh sau", "saadhe teen sau", "sawa sau": the fraction word belongs to the count that follows it.
_FRACTIONS = {"dedh", "derh", "dhai", "dhaai", "adhai", "dhaee", "adhaee", "अढ़ाई", "saadhe", "sadhe", "saade", "sade", "sawa", "sava",
              "डेढ़", "डेढ", "ढाई", "साढ़े", "साढे", "सवा", "paune", "pauna", "pone", "पौने", "साडे"}
# Part-count words still standing after the numbers are joined: the count beside them is not a whole number.
_PART_LEFT = frozenset({w for w in _FRACTIONS if w.isascii()} | {"half", "aadha", "adha", "aadhi", "adhi", "quarter",
                                                                  "paav", "pav", "ardha", "point"})
# Between two numbers these make a range or a choice, not a count: "teen se chaar", "teen ya chaar", "3 to 4".
_BETWEEN = frozenset({"se", "ya", "to", "or", "kinva", "kiva", "athva", "athwa"})


def _count_doubts(words: list[str]) -> list[tuple[int, str]]:
    """Where in the words a count is not a plain whole number, and why: a part-count word left over ("sawa teen",
    "dedh patta"), or two numbers with "se"/"ya"/"to"/"or" between them. The line they sit in is held."""
    found: list[tuple[int, str]] = []
    for k, w in enumerate(words):
        if w in _PART_LEFT:
            found.append((k, f"A part count was heard (\"{w}\"): check how many."))
        elif w in _BETWEEN and k > 0:
            a = k - 1
            if words[a] in UNIT_WORDS and a > 0:
                a -= 1
            b = k + 1
            if b < len(words) and words[b] == ",":
                b += 1
            if words[a].isdigit() and b < len(words) and words[b].isdigit():
                found.append((k, f"Two counts were said ({words[a]} {w} {words[b]}): check which is meant."))
    return found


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
        while j < len(words) and (words[j].lower().strip(",.") in NUMBER_WORDS
                                  or (words[j].lower().strip(",.") in _FRACTIONS and j + 1 < len(words))):
            j += 1
        if j > k and j < len(words) and _UNIT_AFTER.match(words[j].strip(",.")):
            start = j - 1  # the count: the last number word, or the whole run when it ends in "sau"
            if words[start].lower() in _MULTIPLIERS:
                start = k
            before = out + words[k:start]
            if before and not before[-1].endswith(",") and before[-1].lower() not in _SEPARATORS:
                out.extend(words[k:start])
                out.append(",")
                out.extend(words[start:j])
                k = j
                continue
        out.extend(words[k:max(j, k + 1)])
        k = max(j, k + 1)
    return " ".join(out)


_POSITION_ONE = re.compile(r"\b(first|second|third|fourth|last|middle)\s+(one|item|line)\b", re.IGNORECASE)


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# English said into a Hindi recogniser comes back in Devanagari: "फाइव स्ट्रिप्स ऑफ पैन 40". Its Latin spelling, put
# back into English. Only for an utterance with Devanagari in it, and only words with no Hindi meaning.
_DEVA_ENGLISH = {"faiv": "five", "phaiv": "five", "thri": "three", "thrii": "three", "siks": "six", "sevan": "seven",
                 "sevn": "seven", "nain": "nine", "ilevan": "eleven", "tvelv": "twelve", "tvelva": "twelve",
                 "fiftin": "fifteen", "tventi": "twenty", "twenti": "twenty", "tvenTi": "twenty", "thirti": "thirty",
                 "pharti": "forty", "farti": "forty", "fifti": "fifty", "hundred": "hundred", "handred": "hundred",
                 "end": "and", "aiand": "and", "pain": "pan", "strip": "strip", "stripas": "strips",
                 "tebalet": "tablets", "tebalets": "tablets", "botal": "bottle", "botals": "bottles", "pliz": "please",
                 "plij": "please", "aaee": "i", "aai": "i", "aaii": "i", "nid": "need", "niid": "need", "vaant": "want",
                 "vant": "want", "gived": "give"}


def _vowel_key(word: str) -> str:
    """phonetic_key with any opening vowel taken as one: "ilektral" and "electral", "emalong" and "amlong"."""
    key = phonetic_key(word)
    return "a" + key[1:] if key[:1] in "aeiou" else key


_SNAP_CACHE: dict[int, dict[str, str]] = {}


def _catalogue_words(catalogue: Catalogue) -> dict[str, str]:
    """Each brand word of four letters or more, by its sound, where only one catalogue word has that sound."""
    if id(catalogue) in _SNAP_CACHE:
        return _SNAP_CACHE[id(catalogue)]
    seen: dict[str, dict[str, set[str]]] = {}  # sound -> word -> brand families it names
    in_brand: set[str] = set()
    for sku in catalogue.skus.values():
        family = normalise(sku.brand).split()[0]
        for name in (sku.brand, *sku.aliases):
            for w in normalise(name).split():
                if len(w) >= 4 and w.isascii() and w.isalpha():
                    seen.setdefault(_vowel_key(w), {}).setdefault(w, set()).add(family)
                    if name == sku.brand:
                        in_brand.add(w)
    index: dict[str, str] = {}
    for key, words in seen.items():
        families = set().union(*words.values())
        # A skeleton of four sounds or more: "avl" (Avil) also fits the Marathi "yaveli", so short ones never snap.
        if len(families) == 1 and len(key) >= 4:  # "cetzine", "setzine" both name Cetzine: one brand, one answer
            index[key] = min(words, key=lambda w: (w not in in_brand, w))
    _SNAP_CACHE[id(catalogue)] = index
    return index


def _snap_heard(tokens: list[str], catalogue: Catalogue | None) -> list[str]:
    """A brand heard in Devanagari comes out of transliteration spelled by ear: "सेट्ज़िन" is "setzin", "ग्लाइकोमेट" is
    "glaikomet". Where the sound matches one catalogue word and no other, use the catalogue's spelling. Words we
    already know, numbers and short words are left alone, so a Hindi word is never turned into a brand."""
    if catalogue is None:
        return tokens
    index = _catalogue_words(catalogue)
    known = set(index.values())
    out: list[str] = []
    for t in tokens:
        if (len(t) >= 4 and t.isalpha() and t not in known and t not in FILLERS and t not in UNIT_WORDS
                and t not in NUMBER_WORDS and t not in _SEPARATORS):
            hit = index.get(_vowel_key(t))
            out.append(hit if hit and abs(len(hit) - len(t)) <= 3 else t)
        else:
            out.append(t)
    return out


# Numbers that are never a count, found while the punctuation that gives them away is still there: a clock time
# ("3:30 baje tak"), a date ("14/12 ko", "expiry 06/2027"), money ("₹50", "Rs 500", "120/-"), a phone number (ten
# digits, or digits after "phone") and a pin code.
_NEVER_COUNTS = re.compile(
    r"\b\d{1,2}:\d{2}\b(?:\s*(?:baje|bje|baj|am|pm|vajta|wajta))?(?:\s+(?:tak|se|ke|pe|par)\b)?"
    r"|\b(?:0?[1-9]|1[0-2])\s*/\s*(?:19|20)\d\d\b"
    r"|\b(?:0?[1-9]|[12]\d|3[01])\s*/\s*(?:0?[1-9]|1[0-2])(?:\s*/\s*(?:\d{4}|\d{2}))?\b"
    r"(?=\s*(?:ko|tak|se\s+pehle|tarikh|tareekh|taarikh|date|ki\s+date|ka\s+date)\b)"
    r"|(?<=\bdate\s)\s*(?:0?[1-9]|[12]\d|3[01])\s*/\s*(?:0?[1-9]|1[0-2])(?:\s*/\s*(?:\d{4}|\d{2}))?\b"
    r"|₹\s*\d+(?:\.\d+)?|\brs\.?\s*\d+(?:\.\d+)?\b|\b\d+\s*/-"
    r"|\b(?:phone|fone|mobile|contact|whatsapp)\b(?:\s+(?:number|no|nambar))?\s*[:.-]?\s*\d(?:[\s-]*\d){5,}"
    r"|\b\d{10}\b|\b(?:\d{2}\s+){4}\d{2}\b|\b(?:\d\s+){7,}\d\b"
    r"|\bpin(?:\s*code)?\s*[:.-]?\s*\d{3}\s?\d{3}\b|\b\d{3}\s?\d{3}\b(?=\s*pin\b)")


_SLASH_PAIR = re.compile(r"\b(\d+)\s*/\s*(\d+)\b")


def _slash_names(catalogue: Catalogue | None) -> set[tuple[str, str]]:
    """Number pairs written with a slash in a stocked brand's name, such as ("50", "500") for "Galvus Met 50/500"."""
    if catalogue is None:
        return set()
    return {pair for sku in catalogue.skus.values() for pair in _SLASH_PAIR.findall(sku.brand)}


# "Dolo 650 - 10 patta", "Crocin - 5": in a typed list a dash with a space on each side, standing after the product
# name or after the strength written in that name, sets the count apart. It is not a minus sign and not a range.
# A dash after any other number ("Dolo 650 10 - 12", "Cyclopam 20 - 30") is left alone, so a range is still held for
# review; so is a count that has another spaced dash after it ("Dolo 650 - 10 - 12").
_DASH_GAP = re.compile(r"(?<![\w'./-])([^\W\d_][\w'-]*)((?:[ \t]+\d+(?:[ \t]*(?:mg|mcg|ml|gm|g)\b)?)?)"
                       r"[ \t]+[-–—−][ \t]+(?=(?:,[ \t]*)?\d+(?!\d)(?![ \t]+[-–—−][ \t]))")
_BRAND_WORD = re.compile(r"[^\W\d_][\w'-]*")
_NOT_A_PRODUCT = frozenset({"or", "ya", "kinva", "se", "to", "minus", "negative", "nahi", "nahin", "aur", "and"})


def _dash_separators(latin: str, catalogue: Catalogue | None) -> str:
    named: set[tuple[str, int]] | None = None

    def gap(m: re.Match[str]) -> str:
        nonlocal named
        word, number = m.group(1), m.group(2)
        if _UNIT_AFTER.match(word) or word in _NOT_A_PRODUCT or word in NUMBER_WORDS:
            return m.group(0)  # "10 patta - 12", "10 ya - 12", "do - teen patta": no product stands to the left
        if number:
            if named is None:  # ("dolo", 650), ("telma", 40): a word of a stocked name and a number written in it
                skus = catalogue.skus.values() if catalogue is not None else ()
                named = {(w, int(n)) for sku in skus for w in _BRAND_WORD.findall(sku.brand.lower())
                         for n in re.findall(r"\d+", sku.brand)}
            if (word, int(re.search(r"\d+", number).group(0))) not in named:
                return m.group(0)  # "Cyclopam 20 - 30": 20 is not part of the name, so this may be a range of counts
        return f"{word}{number} "
    return _DASH_GAP.sub(gap, latin)


def _tokens(text: str, strengths: set[int], catalogue: Catalogue | None = None) -> list[str]:
    text = _POSITION_ONE.sub(r"\1 wala", text)  # "the second one": a place in the order, never a count of one
    heard_devanagari = bool(_DEVANAGARI.search(text))
    if heard_devanagari:
        latin_first = to_latin(words_to_digits(text)).lower()
        latin_first = " ".join(_DEVA_ENGLISH.get(w, w) for w in latin_first.split())
        text = english_compounds(latin_first)
    text = _spoken_counts_apart(english_compounds(text))
    # Number words first (Devanagari "दहा" is a number; its Latin "daha" is less certain), then the Latin pass.
    latin = words_to_digits(to_latin(words_to_digits(text))).lower()
    # "Galvus Met 50/500", "Mixtard 30/70": a slash pair that is part of a stocked product's name is a name, not a
    # range of counts, so it is set apart before the unsafe-count check below.
    named = _slash_names(catalogue)
    if named:
        latin = _SLASH_PAIR.sub(lambda m: f"{m.group(1)} {m.group(2)}" if (m.group(1), m.group(2)) in named else m.group(0), latin)
    latin = _dash_separators(latin, catalogue)
    # Keep the product and hold the count for review. Otherwise tokenising "-5" silently orders five.
    latin = UNSAFE_COUNT.sub(" invalidcount ", latin)
    latin = _NEVER_COUNTS.sub(" ", latin)
    latin = re.sub(r"\b(\d+)\s+point\s*,?\s*(\d+)\b", r"\1.\2", latin)  # "three point five boxes" is 3.5
    latin = re.sub(r"\b(\d+)\s+and\s+a\s+half\b", r"\1.5", latin)  # "one and a half boxes" is 1.5
    # "650mg" -> "650", remembered as a strength; "60 ml" -> "60", remembered as a volume. Neither is ever a count.
    latin = re.sub(r"(\d)\s*(?:mg|mcg|milligram|miligram)\b", r"\1 zzmg ", latin)
    latin = re.sub(r"(\d)\s*(?:ml|mililitre|millilitre|mililiter|milliliter)\b", r"\1 zzml ", latin)
    latin = re.sub(r"(\d)\s*(gm|g)\b", r"\1", latin)
    latin = re.sub(r"[^\w\s,.;|+'-]", " ", latin)
    # "Amlong 2.5" keeps its decimal strength whole; a lone "." still ends a phrase.
    raw = re.findall(r"\d+\.\d+|[a-z0-9']+(?:-[a-z0-9]+)*|[,.;|]", latin)
    raw = [str(_TENS[t]) if t in _TENS else t for t in raw]
    marked: list[str] = []
    for t in raw:
        if t in ("zzmg", "zzml"):
            if marked and (marked[-1].isdigit() or _DECIMAL.match(marked[-1])):
                marked[-1] = _Marked(marked[-1], t[2:])
            continue
        marked.append(t)
    raw = marked
    if heard_devanagari:
        raw = _snap_heard(raw, catalogue)
    return _compose_numbers(_letter_names(raw), strengths)


# English letters said by name, as chemists spell pack suffixes: "Ascoril एल एस" (LS), "Norflox टीझेड" (TZ), "Pan डी".
# Only a run of two or more names is joined, so a lone Hindi word ("di", "ti") is never taken for a letter.
_LETTER = {"el": "l", "ell": "l", "es": "s", "ess": "s", "aar": "r", "ar": "r", "di": "d", "dee": "d", "ti": "t",
           "tee": "t", "zed": "z", "jhed": "z", "jed": "z", "zhed": "z", "jhad": "z", "em": "m", "en": "n", "pi": "p",
           "pee": "p", "si": "c", "see": "c", "bi": "b", "bee": "b", "ef": "f", "eks": "x",
           **{c: c for c in "bcdefghjklmnopqrstuvwxyz"}}  # "सी" comes out of transliteration as a bare "c"
# Two names said as one word: "tijhed", "teezed", "elles".
_LETTER_PAIR = re.compile(r"^(ti|tee|di|dee|el|es|em|en|pi|si|bi)(zed|jhed|jed|zhed|es|el|aar|ar|di|ti)$")


def _letter_names(words: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(words):
        m = _LETTER_PAIR.match(words[i])
        if m and out and out[-1].isalpha() and out[-1] not in _LETTER:
            out.append(_LETTER[m.group(1)] + _LETTER[m.group(2)])
            i += 1
            continue
        j = i
        while j < len(words) and words[j] in _LETTER:
            j += 1
        if j - i >= 2 and (out and out[-1].isalpha() or j - i >= 3):
            out.append("".join(_LETTER[w] for w in words[i:j]))
            i = j
            continue
        out.append(words[i])
        i += 1
    return out


_TITLE = (r"(?i:mr|mrs|ms|miss|shrimati|smt|shri|sri|dr|doctor|doc|daktar|dactar|uncle|aunty|auntie|aunti|bhabhi|"
          r"didi|श्रीमती|श्री|डॉ|डॉक्टर|डाक्टर|आंटी|अंकल|भाभी|दीदी)")
# What a name leaves behind: "Sharma ji ka Saridon" -> "Saridon", "Mehta ne likha" -> "likha".
_PARTICLE = (r"(?:\s+(?i:ka|ki|ke|wala|wali|wale|waala|waali|vala|vali|ko|ne|का|की|के|वाला|वाली|वाले|को|ने|चा|ची|चे))?")
_NAME_AFTER_TITLE = re.compile(r"\b" + _TITLE + r"\.?\s+(?:[A-Z][\w']*|[\u0900-\u097F]+)(?:\s+[A-Z][\w']*)?" + _PARTICLE)
_FOR_SOMEONE = re.compile(r"(?:\b[A-Z][\w']*\s+){0,2}\b[A-Z][\w']*\s+(?i:ke|ki|ka)\s+(?i:liye|liya|lie|leye|waste|vaste)\b"
                          r"|(?:[\u0900-\u097F]+\s+)(?:के|की)\s+(?:लिए|लिये|वास्ते)|[\u0900-\u097F]+च्यासाठी|[\u0900-\u097F]+साठी")
_HONORIFIC = re.compile(r"(?:\b[A-Z][\w']*\s+)?\b[A-Z][\w']*\s+(?i:ji|jee|bhai|bhaiya|didi|aunty|uncle|sahab|saab|sahib|madam|bhau|tai|kaka)\b"
                        + r"(?:\s+(?i:ke|ki)\s+(?i:liye|lie))?" + _PARTICLE
                        + r"|[\u0900-\u097F]+\s+(?:जी|भाई|भैया|दीदी|साहब|ताई|काका|भाऊ)(?=\s|$|[,.।])" + _PARTICLE)
_SYMPTOM_WORD = re.compile(r"^(?:bukha+r|khaa?nsi|sardi|zuka+m|dard|ulti|khujli|fever|cough|cold|pain)$")
# Lower-case speech ("sunita ke liye", "sharma ji ka"): the same cues, one word, checked against words that are not names.
_FOR_SOMEONE_LOWER = re.compile(r"\b([a-z][\w']*)\s+(?:ke|ki)\s+(?:liye|lie|leye)\b")
_HONORIFIC_LOWER = re.compile(r"\b([a-z][\w']*)\s+(?:ji|jee|didi|aunty|uncle|sahab|saab|bhabhi)\b" + _PARTICLE)
_NOT_A_NAME = frozenset({
    "haan", "han", "ha", "theek", "thik", "accha", "acha", "achha", "nahi", "ok", "okay", "bas", "aur", "bhi", "sab",
    "bachchon", "bachon", "bacchon", "baccho", "bachche", "baby", "bachcha", "bukhar", "bukhaar", "fever", "khansi",
    "cough", "sardi", "zukam", "cold", "dast", "ulti", "dard", "pain", "sir", "gas", "pet", "acidity", "allergy",
    "khujli", "bp", "sugar", "diabetes", "thyroid", "shop", "dukaan", "dukan", "ghar", "gaon", "mummy", "papa", "maa",
    "kal", "aaj", "abhi", "subah", "shaam", "raat", "unke", "inke", "mere", "mera", "meri", "hamare", "tumhare",
    "aapke", "apne", "inki", "unki", "iske", "uske", "kisi", "didi", "ji", "jee", "bhai", "bhaiya", "aunty", "uncle",
    "sahab", "saab", "bhabhi", "madam", "dada", "dadi", "nana", "nani", "chacha", "chachi", "mama", "mami", "beta",
})
_POSSESSIVE = re.compile(r"\b([A-Z][a-z']+)\s+(?:ka|ki|ke|wala|wali|wale|waala|waali|ko|ne)\b")


def safe_to_show(fragment: str) -> bool:
    """Whether a fragment the reader could not place may be echoed back in a note. Only order words and numbers are:
    anything else might be a customer's name ("Neha", "Patil kakan sathi"), and a note goes where the distributor sees
    it, so it is counted, never quoted."""
    known = FILLERS | _SEPARATORS | _NOT_A_NAME | _BARE_NO | _NOT_THIS | _BOTH | _CHANGE | _WEAK_CORRECTION \
        | _POSITION_FIRST | _POSITION_LAST | _POSITION_MIDDLE | _POSITION_PAD | set(_POSITION_NTH) | _TIME_WORDS
    words = re.findall(r"[^\s,.;|]+", fragment.lower())
    return bool(words) and all(w.isdigit() or w in known or w in UNIT_WORDS or w in NUMBER_WORDS for w in words)


def without_names(text: str, catalogue: Catalogue) -> str:
    """Take people's names out before reading: "Sunita ke liye Zifi", "Mrs Gupta wali dawai", "Sharma ji ka Saridon".

    A customer's or patient's name has no place on an order line, in a note, or anywhere the distributor sees. Names
    are found by how they are said (a title before, "ke liye" or "ji" after, a capitalised word before "ka/ki/wali"),
    never from a list of names. A word that is a catalogue brand is never taken for a name.
    """
    def brand(word: str) -> bool:
        ranked = catalogue.rank(word.lower(), limit=1)
        return bool(ranked and ranked[0].score >= SPAN_FLOOR and catalogue._names_a_brand(word.lower(), ranked[0]))

    def drop(m: re.Match[str]) -> str:
        words = re.findall(r"[\w']+", m.group(0))
        return m.group(0) if any(brand(w) for w in words[:2]) else " "

    def drop_lower(m: re.Match[str]) -> str:
        w = m.group(1)
        if (w in _NOT_A_NAME or w in FILLERS or w in UNIT_WORDS or w in NUMBER_WORDS or w.isdigit() or brand(w)
                or _SYMPTOM_WORD.match(w)):
            return m.group(0)
        return " "

    def drop_titled(m: re.Match[str]) -> str:
        # "Mr Iyer's Telma 40": the second capitalised word may be the product, not a surname. Keep from the brand on.
        found = list(re.finditer(r"[\w']+", m.group(0)))
        for k, w in enumerate(found[1:3], start=1):
            if brand(w.group(0)):
                return m.group(0) if k == 1 else " " + m.group(0)[w.start():]
        return " "

    text = _NAME_AFTER_TITLE.sub(drop_titled, text)
    text = _HONORIFIC.sub(drop, text)
    text = _FOR_SOMEONE.sub(drop, text)
    text = _HONORIFIC_LOWER.sub(drop_lower, text)
    text = _FOR_SOMEONE_LOWER.sub(drop_lower, text)
    # "14 December ko bhejna": a month is not a person
    return _POSSESSIVE.sub(lambda m: m.group(0) if m.group(1).lower() in _MONTHS or brand(m.group(1)) else " ", text)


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
        if _DECIMAL.match(window[-1]):
            sku = catalogue.skus[top.sku_id]
            if float(window[-1]) not in {float(x) for x in re.findall(r"\d+(?:\.\d+)?", f"{sku.brand} {sku.strength}")}:
                break  # "Dolo 650 1.5 boxes": the 1.5 is not Dolo's
        if window[-1].isdigit():
            sku = catalogue.skus[top.sku_id]
            if window[-1] not in re.findall(r"\d+", f"{sku.brand} {sku.strength}"):
                break
            # "setzin 10 patte": a number only the strength carries, said right before a unit, is the count
            # (Cetzine is 10 mg, but "10 patte" is 10 strips). "Ondem 4 10 patte" keeps 4: the brand carries it.
            after = words[i + n] if i + n < len(words) else ""
            if after in UNIT_WORDS and window[-1] not in re.findall(r"\d+", sku.brand):
                break
        if top.score >= best[1] - 0.01:
            best = (n, top.score)
    return best


_NOT_THIS = frozenset({"mat", "nahi", "nahin", "nai", "na", "no", "not"})
_BOTH = frozenset({"dono", "donon", "both", "दोनों", "dono ko"})


# "pehla wala hata do", "last wala mat bhejo", "beech wala hatao": a line taken back by where it stood in the order.
_POSITION_FIRST = frozenset({"pehla", "pehli", "pehle", "pahla", "pahli", "pahle", "first", "पहला", "पहली", "पहले"})
_POSITION_LAST = frozenset({"last", "aakhri", "akhri", "aakhiri", "aakhir", "antim", "आखिरी", "आख़िरी", "लास्ट"})
_POSITION_NTH = {"doosra": 2, "dusra": 2, "doosri": 2, "dusri": 2, "doosre": 2, "dusre": 2, "second": 2, "दूसरा": 2,
                 "दूसरी": 2, "teesra": 3, "tisra": 3, "teesri": 3, "tisri": 3, "teesre": 3, "third": 3, "तीसरा": 3,
                 "तीसरी": 3, "chautha": 4, "chauthi": 4, "fourth": 4, "चौथा": 4}
_POSITION_MIDDLE = frozenset({"beech", "bich", "beechwala", "middle", "बीच"})
_POSITION_PAD = frozenset({"wala", "wali", "wale", "vala", "vali", "vale", "waala", "waali", "waale", "ko", "one", "the",
                           "item", "line", "dawai", "dawa", "1", "वाला", "वाली", "वाले", "को", "का", "ka", "ki"})


_PLACE_WORDS = _POSITION_FIRST | _POSITION_LAST | frozenset(_POSITION_NTH) | _POSITION_MIDDLE | _BOTH


def _hold_all(state: _State, why: str) -> None:
    for ln in state.lines:
        if not ln.cancelled and not ln.unavailable:
            ln.hold = ln.hold or why


def _by_position(state: _State, loose: list[str]) -> bool:
    """A cancel said about a place in the order ("pehla wala", "last wala", "beech wala", "doosra"). Takes back that
    line when the place picks exactly one; when it can't ("beech wala" in a two-line order), every line is held for a
    person instead, because the chemist plainly meant one of them not to go. Returns whether loose was a position."""
    said = [w for w in loose if w not in _POSITION_PAD and w not in FILLERS]
    if len(said) != 1:
        return False
    w = said[0]
    live = [ln for ln in state.lines if not ln.cancelled and not ln.unavailable]
    pick: int | None = None
    if w in _POSITION_FIRST:
        pick = 0
    elif w in _POSITION_LAST:
        pick = len(live) - 1
    elif w in _POSITION_NTH:
        pick = _POSITION_NTH[w] - 1
    elif w in _POSITION_MIDDLE:
        pick = 1 if len(live) == 3 else None
    else:
        return False
    if pick is not None and 0 <= pick < len(live) and len(live) > 1:
        live[pick].cancelled = True
    else:
        state.unplaced.append(" ".join(loose))
        for ln in live:
            ln.carried = True  # which line was meant is unclear: hold them all for a look
    return True


_KEEP = re.compile(r"^(?:(?:nahi|nahin|nai|no)(?:\s+(?:nahi|nahin|nai|no))*\s*,?\s*(?:rehne do|rahne do|rakho|rakh do|rakhna|"
                   r"rakh lo|bhejo|bhej do|keep it|keep|send it)|galti se(?:\s+(?:bola|bol diya|kaha))?|my mistake|"
                   r"sorry(?:\s+(?:rakho|keep it|rehne do))?|wapas (?:daalo|dalo|add karo))$")


def _taken_back_again(words: list[str], i: int) -> int:
    """Right after a cancel: "nahi rehne do", "nahi nahi rakho", "galti se bola" undo it. Returns where reading goes
    on, or 0 when the cancel stands."""
    j = i
    while j < len(words) and words[j] in {",", ";", "."}:
        j += 1
    for n in range(min(6, len(words) - j), 0, -1):
        if _KEEP.match(" ".join(w for w in words[j:j + n] if w != ",")):
            return j + n
    return 0


_THAT = frozenset({"that", "it", "this", "usko", "isko", "use", "ise", "usse", "isse"})
# "make that twenty", "increase to twenty", "reduce to five": the count that follows replaces the one said.
_SET_TO = re.compile(r"^(?:make (?:that|it|them)|(?:change|increase|reduce|decrease|raise|lower)(?: it| that)? to)$")
_BUT = frozenset({"but", "lekin", "magar", "except"})
# "never mind", "forget it", "chhodo": the last line, or the whole order? Every line is held.
_NEVER_MIND = re.compile(r"^(never mind|nevermind|forget it|forget that|leave it|chhodo|chodo|chhod do|chod do|jaane do|"
                         r"jane do|rehne dete hain)$")
# "double kar do", "dugna kar do": the count said is no longer the count meant.
_SCALE = frozenset({"double", "dabal", "dugna", "duguna", "dugana", "triple", "tiguna", "tigna"})
# Said in one breath with a line and its count, these make it a return or a complaint, not surely an order.
_COMPLAINT = frozenset({"wapas", "vapas", "waapas", "vaapas", "return", "returns", "expire", "expired", "kharab",
                        "damaged", "toota", "tuta", "leak"})
# After a second number: "teen patta kam kar do", "usme se teen nikaal do" take it off the count already said.
_LESS = frozenset({"kam", "less", "minus", "nikaal", "nikal", "nikaalo", "nikalo", "ghata", "ghatao", "ghatado"})
# Before or after a second number: "add another five", "teen patta aur daal do" add it on.
_ADD_BEFORE = frozenset({"add", "another", "plus", "extra"})
_ADD_AFTER = frozenset({"daal", "dal", "daalo", "dalo", "daaldo", "daldo", "badha", "badhao", "jod", "jodo", "add"})


def _take_back(catalogue: Catalogue, state: _State, words: list[str], i: int, n: int, loose: list[str]) -> int:
    """A cancel word ("hatao", "mat bhejo", "cancel", "skip") at words[i:i+n]. Returns where reading goes on.

    What it takes back depends on what it is said about: a product named right after it ("cancel Pan 40"), the bare
    names right before it ("Dolo aur Pan hata do"), "dono", or else the line just said. Said about anything else
    ("raat ko mat bhejna", "bill mat bhejna", "remove the old stock") or negated ("skip karna mat", "cancel nahi"), it
    takes nothing back: a line is never lost to a word that was not about it."""
    after = i + n
    state.correcting = False  # "ruko, cancel karo Dolo 650": a cancel, never a correction that brings the line back
    if loose and _by_position(state, loose):
        return after
    if loose:
        about = list(loose)
        state.unplaced.append(" ".join(loose))
        state.last_named = "loose"
        if about[-1] not in _BOTH and any(x in _PLACE_WORDS for x in about):
            # "dusra nahi pehla hatao": a line is taken back by its place, but which place is not clear.
            _hold_all(state, "A line was taken back by its place in the order, but which one is not clear: check.")
        if about[-1] in _BOTH:
            state.unplaced.pop()
            live = [ln for ln in state.lines if not ln.cancelled]
            for ln in live[-2:]:
                ln.cancelled = True
        return after
    nxt = after
    said_that = False
    while nxt < len(words) and (words[nxt] in FILLERS or words[nxt] in _THAT) and words[nxt] not in _SEPARATORS:
        said_that = said_that or words[nxt] in _THAT  # "cancel that", "usko hata do": the line just said
        nxt += 1
    if nxt < len(words) and (words[nxt] in _NOT_THIS or words[nxt:nxt + 2] == ["karna", "mat"]):
        # "skip karna mat", "cancel nahi, rehne do": the line stays.
        end = nxt + (2 if words[nxt] == "karna" else 1)
        while end < len(words) and (words[end] in _SEPARATORS or words[end] in FILLERS):
            end += 1
        more = _phrase_at(words, end, _CANCEL)
        last = state.lines[-1] if state.lines else None
        if last is not None and last.qty is None and not last.cancelled and \
                _earlier_match(catalogue, state.lines[:-1], last.words) is not None:
            last.cancelled = True  # "Dolo 650 das patta, Dolo hatana mat": "Dolo" there points back; no new line
        return end + more
    end = nxt
    while end < len(words) and end - nxt < 4 and words[end] not in _SEPARATORS and not _span_at(catalogue, words, end)[0]:
        end += 1
    place = words[nxt:end]
    if place and (end == len(words) or words[end] in _SEPARATORS) and any(w in _POSITION_PAD for w in place) \
            and _by_position(state, place):
        return end  # "remove the last one", "hata do pehla wala"
    length = _span_at(catalogue, words, nxt)[0] if nxt < len(words) else 0
    if length:
        # "cancel Pan 40", "hatao Combiflam", "don't send Crocin 650": the product named after the cancel.
        _cancel_earlier(catalogue, state.lines, words[nxt:nxt + length])
        end = nxt + length
        if end < len(words) and words[end].isdigit() and not _count_follows(words, end + 1):
            end += 1  # "cancel Crocin 650" with the strength said apart
        return end
    if nxt < len(words) and words[nxt] not in _SEPARATORS and not words[nxt].isdigit():
        # "Pan 40 paanch patta, remove the old stock": about something we can't place, so nothing is taken back.
        return after
    if said_that:
        after = nxt  # the "that" is used up: it is not a leftover word
    if not state.lines:
        return after
    if nxt < len(words) and words[nxt].isdigit():
        last, less = state.lines[-1], int(words[nxt])
        if last.qty is not None and not last.cancelled and 0 < less < last.qty:
            # "ten strips, remove five": five come off the count; the line stays, held for a look.
            last.qty -= less
            last.hold = last.hold or f"{less} was taken off the count said first: check the total."
            return nxt + (2 if nxt + 1 < len(words) and words[nxt + 1] in UNIT_WORDS else 1)
    k = len(state.lines) - 1
    taken = state.lines[k]
    taken.cancelled = True
    if taken.qty is None:
        # "..., Crocin 650 paanch patta, Crocin mat bhejo": a bare re-mention takes back the earlier line.
        _cancel_earlier(catalogue, state.lines[:k], taken.words)
        # "Dolo aur Pan hata do": every bare name said together before the cancel goes.
        while k > 0:
            prev = state.lines[k - 1]
            gap = words[prev.start + len(prev.words):state.lines[k].start]
            if prev.qty is not None or prev.cancelled or not all(x in _SEPARATORS or x in FILLERS for x in gap):
                break
            k -= 1
            prev.cancelled = True
            _cancel_earlier(catalogue, state.lines[:k], prev.words)
    return after


_MONTHS = frozenset({"january", "february", "march", "april", "june", "july", "august", "september", "october",
                     "november", "december", "jan", "feb", "apr", "aug", "sep", "sept", "oct", "nov", "dec",
                     "janvari", "janwari", "farvari", "farwari", "pharvari", "aprail", "joon", "julai", "agast",
                     "sitambar", "aktubar", "aktoobar", "navambar", "nawambar", "disambar", "dismbar"})
_NOT_COUNT_AFTER = _MONTHS | frozenset({"rupay", "rupaiye", "rupiye", "rupye", "rupey", "rupya", "rupaiya", "rupae",
                                        "rupe", "rupaiya", "bucks", "pin", "pincode"}) | frozenset({
                              "rupaye", "rupaya", "rupees", "rupee", "rs", "rupiya", "paise", "din", "dino", "dinon",
                              "days", "day", "tareekh", "tarikh", "taarikh", "number", "log", "logon", "people", "item",
                              "items", "hua", "huye", "hue", "mahine", "mahina", "mahinon", "months", "month", "saal",
                              "percent", "chhutta", "chutta", "baar", "bar", "times"})
_NOT_COUNT_BEFORE = frozenset({"total", "kul", "number", "room", "mrp", "rate", "price", "bill", "code",
                               # "cash 500 dunga", "dukaan 12 pe dena", "date 14 December", "expiry 6 2027"
                               "cash", "upi", "udhaar", "udhar", "date", "dated", "tarikh", "tareekh",
                               "taarikh", "expiry", "phone", "mobile", "dukaan", "dukan", "shop", "flat",
                               "gali", "sector", "ward", "house", "pin", "pincode"})
_INSIDE = frozenset({"mein", "me", "main", "men", "mai", "madhe", "madhye", "in", "per"})


def _pack_described(words: list[str], i: int) -> int:
    """"1 box mein 10 strip wala": what a pack holds, said to name the pack. Returns how many words it takes, or 0."""
    if (i + 4 < len(words) and words[i + 1] in UNIT_WORDS and words[i + 2] in _INSIDE and words[i + 3].isdigit()
            and words[i + 4] in UNIT_WORDS):
        return 6 if i + 5 < len(words) and words[i + 5] in {"wala", "wali", "wale", "vala", "vali", "ka", "ki"} else 5
    return 0


def _not_a_count(words: list[str], i: int) -> bool:
    nxt = words[i + 1] if i + 1 < len(words) else ""
    after = words[i + 2] if i + 2 < len(words) else ""
    if nxt in _NOT_COUNT_AFTER or (i > 0 and words[i - 1] in _NOT_COUNT_BEFORE):
        return True
    if nxt == "ka" and after in {"aata", "ata", "pack", "packing", "padta", "milta", "hai"}:
        return True  # "jo 35 ka aata hai", "10 ka pack": a price or a pack size
    # "Dolo 650, 32 wala, das patta": the 32-rupee one
    return nxt in {"wala", "wali", "vala", "vali", "wale"} and i > 0 and words[i - 1] in {",", "jo"} | FILLERS


_VARIANTS = frozenset({"advance", "plus", "forte", "extra", "kid", "kids", "junior", "max", "gold"})


def _sells(catalogue: Catalogue, words: list[str]) -> bool:
    """Some catalogue item is named by exactly these words, close enough to be taken without a guess."""
    ranked = catalogue.rank(" ".join(words), limit=1)
    return bool(ranked and ranked[0].score >= SPAN_FLOOR)


def _reads_as_strength(catalogue: Catalogue, name: list[str], value: int, words: list[str], j: int) -> bool:
    """A bare number right after a product whose packs are named by strength ("Atorva 10"), which that product isn't
    sold in. Read as the strength (so the line is held for the clerk to pick) when it is big for a count, when "mg"
    follows, or when "do" or another number follows; a small number said alone ("Azithral 10") stays the count."""
    if any(x.isdigit() for x in name) or (j < len(words) and words[j] in UNIT_WORDS):
        return False
    ranked = catalogue.rank(" ".join(name), limit=1)
    sku = catalogue.get(ranked[0].sku_id) if ranked else None
    if sku is None:
        return False
    head = normalise(sku.brand).split()[0] if normalise(sku.brand) else ""
    family = [x for x in catalogue.skus.values() if normalise(x.brand).split()[:1] == [head]]
    sold = {int(n) for x in family for n in re.findall(r"\d+", f"{x.brand} {x.strength}")}
    if not any(re.search(r"\d", x.brand) for x in family) or value in sold:
        return False
    after = words[j] if j < len(words) else ""
    # "Cilacar 20" (sold as Cilacar 10): twice or four times a strength the name is sold in is most likely the next
    # strength up. "Omez das" (sold as Omez 20) and "Azithral 10" (sold as 250 and 500) stay counts.
    named = [int(n) for x in family for n in re.findall(r"\d+", x.brand)]
    doubled = any(value in (n * 2, n * 4, n * 8) for n in named)
    return value > 30 or doubled or after in {"mg", "mcg", "do"} or after.isdigit()


def _measure(catalogue: Catalogue, state: _State, words: list[str], at: int) -> None:
    """A number said with "mg" or "ml", or a decimal, outside a product's name: "Dolo 120 syrup 60 ml", "Atorva 80mg",
    "Budecort 1.0", "Telma H 40 25.0". It is a strength or a pack size, never a count. When it is one the product just
    named comes in, nothing more is needed; when it is not, the line is held: the chemist asked for something else."""
    w = words[at]
    said = f"{w} {w.mark}" if isinstance(w, _Marked) else str(w)
    last = state.lines[-1] if state.lines else None
    if last is None or last.cancelled or last.unavailable:
        state.hold_next = f"{said} was said before the name: check the strength."
        return
    ranked = catalogue.rank(" ".join(last.words), limit=1)
    sku = catalogue.get(ranked[0].sku_id) if ranked else None
    name = sku.brand if sku is not None else " ".join(last.words)
    if sku is not None and float(w) in {float(n) for n in re.findall(r"\d+(?:\.\d+)?",
                                                                    f"{sku.brand} {sku.strength} {sku.pack}")}:
        return  # "Dolo 120 syrup 60 ml": the 60 ml bottle is the one we sell
    if at + 1 < len(words) and words[at + 1] in UNIT_WORDS and not isinstance(w, _Marked):
        last.hold = last.hold or f"A part count was said ({said} {words[at + 1]}): check how many."
        return
    if isinstance(w, _Marked) and w.mark == "mg" and w.isdigit() and last.qty is None \
            and last.start + len(last.words) == at:
        last.words = [*last.words, str(w)]  # "Atorva 80mg": kept with the name, as it was said
        last.strength_said = True
    last.hold = last.hold or f"{said} was said, and {name} does not come in that strength or pack: check which is meant."


def _strength_change(catalogue: Catalogue, last: _Line, value: int, words: list[str], j: int) -> bool:
    if j + 1 < len(words) and words[j + 1] in UNIT_WORDS:
        return False  # "nahi 500 goli" is a count
    base = [w for w in last.words if not w.isdigit()]
    if not base or not any(w.isdigit() for w in last.words) or str(value) in last.words:
        return False
    swapped = [*base, str(value)]
    ranked = catalogue.rank(" ".join(swapped), limit=1)
    sku = catalogue.get(ranked[0].sku_id) if ranked else None
    if sku is None or str(value) not in re.findall(r"\d+", f"{sku.brand} {getattr(sku, 'strength', '')}"):
        return False
    last.words = swapped
    last.strength_said = True
    if value <= 50:
        last.carried = True  # "Telma 40 das, nahi 20": 20 could be the count too, so the clerk looks
    return True


def _variant_change(catalogue: Catalogue, last: _Line, word: str) -> bool:
    if not (word in _SUFFIXES or word in _VARIANTS or (len(word) == 1 and word.isalpha())):
        return False
    base = [w for w in last.words if not w.isdigit()]
    swapped = [*base, word]
    if not base or not _sells(catalogue, swapped):
        return False
    last.words = swapped
    return True


def _earlier_match(catalogue: Catalogue, earlier: list[_Line], words: list[str]) -> _Line | None:
    said = catalogue.rank(" ".join(words), limit=1)
    for ln in reversed(earlier):
        if ln.cancelled:
            continue
        ranked = catalogue.rank(" ".join(ln.words), limit=1)
        same_word = ln.words[0] == words[0]
        same_sku = bool(said and ranked and said[0].sku_id == ranked[0].sku_id)
        if same_word or same_sku:
            return ln
    return None


def _cancel_earlier(catalogue: Catalogue, earlier: list[_Line], words: list[str]) -> None:
    ln = _earlier_match(catalogue, earlier, words)
    if ln is not None:
        ln.cancelled = True


_CHANGE = frozenset({"karo", "kardo", "kar", "karna", "kariye", "kijiye", "karde", "करो", "कर", "करदो", "करा"})


def _change_earlier(catalogue: Catalogue, lines: list[_Line]) -> None:
    """After the read-back: "Dolo bees karo" or "Dolo das nahi bees" for an item already on the order changes that
    item's count instead of adding a second line. Only the same product counts: "Dolo" changes "Dolo 650", but
    "Dolo 500" never changes "Dolo 650"."""
    for k, ln in enumerate(lines):
        if not (ln.changes or ln.corrected) or ln.qty is None or ln.cancelled or ln.unavailable:
            continue
        said = catalogue.rank(" ".join(ln.words), limit=1)
        for old in reversed(lines[:k]):
            if old.cancelled or old.unavailable or old.qty is None:
                continue
            ranked = catalogue.rank(" ".join(old.words), limit=1)
            same_sku = bool(said and ranked and said[0].sku_id == ranked[0].sku_id)
            shorter = len(ln.words) < len(old.words) and old.words[:len(ln.words)] == ln.words
            if same_sku or shorter:
                old.qty, old.unit, old.corrected = ln.qty, ln.unit or old.unit, True
                ln.cancelled = True
                ln.words = []  # merged into the earlier line, not a cut item
                break


def _count_follows(words: list[str], j: int) -> bool:
    """A count comes next, maybe after the comma that _spoken_counts_apart puts before a spoken count."""
    if j < len(words) and words[j] in _SEPARATORS:
        j += 1
    return j < len(words) and words[j].isdigit()


def _counts_lead(catalogue: Catalogue, words: list[str], j: int, said_with_unit: bool) -> bool:
    """After a line whose count came before its name, the next count also leads a name: "ten strips Dolo 650 five
    strips Pan 40", "20 ORS and 10 zinc". With a unit on the first count, a unit may sit between ("five strips Pan");
    without one, the next count must be followed straight by a product we sell."""
    if j < len(words) and words[j] in _SEPARATORS:
        j += 1
    if not (j < len(words) and words[j].isdigit()):
        return False
    j += 1
    if said_with_unit and j < len(words) and words[j] in UNIT_WORDS:
        j += 1
        if j < len(words) and words[j] in {"of", "ke", "ka", "ki"}:
            j += 1
    return j < len(words) and _span_at(catalogue, words, j)[0] > 0


def _unit_count_follows(words: list[str], j: int) -> bool:
    """A count with its unit comes next: "Ecosprin 175 das patta". Then the number before it was meant as a strength,
    even one we don't sell, so the line is held instead of ordering 175 strips."""
    if j < len(words) and words[j] in _SEPARATORS:
        j += 1
    return j + 1 < len(words) and words[j].isdigit() and words[j + 1] in UNIT_WORDS


# Letters that make a different medicine of the same family: Pan-D, Telma-H, Galvus Met, Moxikind-CV, Neurobion Forte.
_VARIANT_MARKS = frozenset({"d", "h", "m", "met", "am", "mt", "gp", "dsr", "cv", "av", "ds", "xr", "sr", "ls", "ld",
                            "mf", "forte", "trio", "z", "p", "l"})
# Families whose everyday name already carries the letter: "Glucon" is Glucon-D, "Uprise" is Uprise-D3.
_VARIANT_IN_NAME = frozenset({"glucon", "uprise"})


def _variant_unsaid(catalogue: Catalogue, words: list[str]) -> bool:
    """True when the best match carries a variant mark that wasn't said: "Galvus das patta" is not Galvus Met."""
    ranked = catalogue.rank(" ".join(words), limit=1)
    sku = catalogue.skus.get(ranked[0].sku_id) if ranked else None
    if sku is None:
        return False
    said = set(re.findall(r"[a-z]+|\d+", " ".join(words).lower()))
    marks = re.findall(r"[a-z]+|\d+", sku.brand.lower())
    if not marks or marks[0] in _VARIANT_IN_NAME:
        return False
    return any(t in _VARIANT_MARKS and t not in said for t in marks[1:])


def _put_qty(state: _State, qty: int, unit: str | None, next_is_product: bool) -> None:
    last = state.lines[-1] if state.lines else None
    if state.correcting and last is not None:
        last.qty, last.unit, last.corrected = qty, unit or last.unit, True
        state.correcting = False
        return
    if last is not None and last.qty is None and not last.cancelled and not last.unavailable:
        last.qty, last.unit = qty, unit
        return
    if next_is_product or last is None or last.qty is not None:
        if state.pending_qty is not None:
            state.lost_counts.append(state.pending_qty)  # a count nothing took, pushed out by the next one
        state.pending_qty, state.pending_unit = qty, unit
        return
    state.unplaced.append(str(qty))


# Everyday words that sound like a brand. "pan" is Marathi for "but" ("Dolo das patta, pan Crocin nako"); "body pain"
# is a symptom, not Pan 40; "page refresh" is not Refresh Tears. Each is a product only with what makes it one after it.
_EVERYDAY = {"pain": frozenset(), "page": frozenset(), "refresh": frozenset({"tears", "plus", "liquigel", "eye"})}
_PAN_AFTER = frozenset({"d", "dsr", "hp", "iv", "tablet", "tab", "strip", "strips", "patta", "patte"})


def _everyday_word(words: list[str], i: int, catalogue: Catalogue | None = None) -> bool:
    w = words[i]
    after = words[i + 1] if i + 1 < len(words) else ""
    if w in _EVERYDAY:
        # "pain d" is how पैन डी comes out: a pack letter or code after it makes it a product again.
        return after not in _EVERYDAY[w] and not after.isdigit() and len(after) > 1 and after not in _SUFFIXES
    if w == "pan" and i > 0:
        # "pan" right after a finished line and before another word that is not a count or a Pan pack is "but".
        before = words[i - 1]
        ended = before in {",", ".", ";", "|"} or before in UNIT_WORDS or before.isdigit()
        if not (ended and after and not after.isdigit() and after not in _PAN_AFTER):
            return False  # "Dolo 650 das patta aur Pan" ends on the product: never "but", never past the last word
        return catalogue is None or _span_at(catalogue, words, i + 1)[0] > 0
    return False


def read_spoken_order(text: str, catalogue: Catalogue) -> ModelOrderOut:
    """Read a spoken or typed order into model-style lines, offline and without guessing products."""
    text = unicodedata.normalize("NFKC", text)  # full-width "Ｄｏｌｏ ６５０" from some phone keyboards
    text = _plain_latin(text)  # "dahā" typed with a macron is "daha"
    # A typed list may mark an item it cut: "[struck out] Avil 25  5" or "~~Avil 25 5~~". Never order it.
    cut: list[str] = []
    def _cut(m: re.Match[str]) -> str:
        cut.append(re.sub(r"\s+\d+\s*$", "", m.group(1).strip()))
        return " , "
    text = re.sub(r"~~(.+?)~~", _cut, text)
    text = re.sub(r"\[(?:struck out|crossed out|cut|kata hua)\]\s*([^\n,]+)", _cut, text, flags=re.I)
    # "arre ruko ek minute" is said to someone else; it is neither a correction ("ruko" alone) nor a count ("ek").
    text = _WAIT.sub(" , ", text)
    text = _SET_PHRASE.sub(" , ", text)  # "ek kaam karo", "ek baat aur": never a count of one
    text = _without_list_marks(text)
    strengths = _known_strengths(catalogue)
    words = _tokens(text, strengths, catalogue)
    state = _State()
    previous_shorts: list[str] = []
    i = 0
    loose: list[str] = []
    loose_end = -1  # where the last unknown words ended, so a count right after them stays with them

    def flush_loose() -> None:
        nonlocal loose_end
        if loose:
            state.unplaced.append(" ".join(loose))
            loose.clear()
            loose_end = i
            state.last_named = "loose"
            state.loose_counts, state.loose_unit, state.bound_end = 0, False, -1

    while i < len(words):
        w = words[i]
        if _everyday_word(words, i, catalogue):
            flush_loose()
            i += 1
            continue
        said = state.lines[-1] if state.lines else None
        counted = said is not None and said.qty is not None and not said.cancelled and not said.unavailable
        n = _phrase_at(words, i, _SET_TO) if counted else 0
        if n or (counted and w == "nako"):
            j = i + (n or 1)
            while j < len(words) and (words[j] in FILLERS or words[j] in {",", ";"}):
                j += 1
            if j < len(words) and words[j].isdigit() and not isinstance(words[j], _Marked):
                # "ten strips, make that twenty", "daha pattya nako vees pattya dya": the new count replaces the old.
                flush_loose()
                state.correcting, state.weak_correction = True, False
                i = j
                continue
        if w in {"no", "not"} and i > 0 and words[i - 1] in _BUT and i + 1 < len(words) \
                and (length := _span_at(catalogue, words, i + 1)[0]):
            # "Pan 40 five strips but no Crocin 650": Crocin is left out; it never replaces Pan.
            if loose and loose[-1] in _BUT:
                loose.pop()
            flush_loose()
            _cancel_earlier(catalogue, state.lines, words[i + 1:i + 1 + length])
            i += 1 + length
            continue
        n = _phrase_at(words, i, _NEVER_MIND)
        if n and state.lines:
            flush_loose()
            _hold_all(state, f"\"{' '.join(words[i:i + n])}\" was said after the order: is it still wanted? Check.")
            i += n
            continue
        if counted and said is not None and (w in _SCALE or w in _COMPLAINT):
            b = i - 1
            while b >= 0 and words[b] not in _SEPARATORS and not words[b].isdigit() and words[b] not in UNIT_WORDS:
                b -= 1
            if b >= 0 and words[b] not in _SEPARATORS or w in _SCALE:
                said.hold = said.hold or (
                    f"A change to the count was heard (\"{w}\"): check the count." if w in _SCALE else
                    f"\"{w}\" was said with this line: an order, a return or a complaint? Check.")
                i += 1
                continue
        n = _phrase_at(words, i, _CANCEL_ALL)
        if n:
            flush_loose()
            for ln in state.lines:
                ln.cancelled = True
            state.pending_qty = state.pending_unit = None
            state.correcting = False
            i += n
            continue
        n = _phrase_at(words, i, _CANCEL)
        if n:
            if loose and all(x in _THAT for x in loose):
                loose.clear()  # "ise hata do", "usko cancel karo": the line just said
            live = [ln for ln in state.lines if not ln.cancelled]
            i = _take_back(catalogue, state, words, i, n, loose)
            loose.clear()
            taken = [ln for ln in live if ln.cancelled]
            if taken and (back := _taken_back_again(words, i)):
                for ln in taken:  # "Dolo hata do, nahi rehne do", "Pan hatao, galti se bola": the line stays
                    ln.cancelled = ln.qty is None and len(taken) > 1  # the bare "Dolo" that pointed back stays gone
                i = back
            continue
        if w in {"gelya", "magachya", "magchya"} and (n := _phrase_at(words, i, _PREVIOUS_SHORT)):
            flush_loose()
            i += n
            if state.last_named != "line" or not state.lines:
                continue
            last = state.lines[-1]
            if last.cancelled or last.qty is not None:
                continue
            while i < len(words) and words[i] in {",", "an", "umm"}:
                i += 1
            resend = _phrase_at(words, i, _RESEND)
            if resend:
                previous_shorts.append(" ".join(last.words))
                last.carried = True  # the separated count still needs the clerk's check
                i += resend
                while i < len(words) and words[i] in {",", "an", "umm"}:
                    i += 1
            else:
                last.unavailable = True
            continue
        n = _phrase_at(words, i, _UNAVAILABLE)
        if n:
            told = state.lines[-1] if state.lines else None
            b = i - 1
            while b >= 0 and words[b] in FILLERS and words[b] not in _SEPARATORS:
                b -= 1
            joined = b >= 0 and (words[b].isdigit() or words[b] in UNIT_WORDS)  # no pause before it: one breath
            if not joined and _DID_NOT_COME.match(" ".join(words[i:i + n])):
                # "Dolo 650 das patta pichli baar nahi aaya": other words between, but still no pause.
                while b >= 0 and words[b] not in _SEPARATORS and not words[b].isdigit() and words[b] not in UNIT_WORDS:
                    b -= 1
                joined = b >= 0 and words[b] not in _SEPARATORS
            if joined and told is not None and told.qty is not None and not told.cancelled and all(
                    x not in _SEPARATORS or x == "," for x in words[told.start + len(told.words):b + 1]):
                # "kal Pan 40 chhe patta nahi aaya tha": said right after the line and its count, so it is about them.
                told.hold = told.hold or "It was said this did not come or is short: a new order or a complaint? Check."
            flush_loose()
            # "Crocin 650 khatam hai, paanch patta bhej do": ran out at the shop, and a count to send follows. That is
            # an order for the item, not a report that it didn't come.
            j = i + n
            while j < len(words) and j - (i + n) < 7 and not words[j].isdigit() and words[j] != "." \
                    and not _span_at(catalogue, words, j)[0]:
                j += 1
            reorder = j < len(words) and words[j].isdigit() and state.lines and state.lines[-1].qty is None
            if reorder:
                if _DID_NOT_COME.match(" ".join(words[i:i + n])) and not any(x in _ASKS for x in words[i + n:j + 4]):
                    # "Pan 40 nahi mila tha kal chhe patta": last time's six did not come. Nothing asks for it again.
                    state.lines[-1].hold = ("It was said this did not come, with a count but no word asking for it "
                                            "again: a new order or a complaint? Check.")
                i = j
                continue
            if state.lines and state.lines[-1].qty is None:
                state.lines[-1].unavailable = True
            i += n
            continue
        if words[i:i + 2] == ["instead", "of"]:
            flush_loose()
            state.instead = True
            i += 2
            continue
        n = _phrase_at(words, i, _CORRECTION) if w in _CORRECTION_FIRST else 0
        if not n and w in _BARE_NO and state.lines and state.lines[-1].qty is None and not state.lines[-1].cancelled \
                and any(x.isdigit() for x in state.lines[-1].words):
            j = i + 1
            while j < len(words) and (words[j] in _SEPARATORS or words[j] in FILLERS) and words[j] != ".":
                j += 1
            if j < len(words) and words[j].isdigit() and _strength_change(catalogue, state.lines[-1], int(words[j]),
                                                                          words, j):
                i = j + 1  # "Dolo 500 nahi 650 das patta": the strength is changed before any count was said
                continue
        if not n and w in _BARE_NO and state.lines and state.lines[-1].qty is not None and not state.lines[-1].cancelled:
            j = i + 1
            while j < len(words) and (words[j] in _SEPARATORS or words[j] in FILLERS) and words[j] != ".":
                j += 1
            last = state.lines[-1]
            nxt = words[j] if j < len(words) else ""
            if nxt.isdigit() and _strength_change(catalogue, last, int(nxt), words, j):
                # "Dolo 650 das patta, nahi 500": the strength changes, the count stays. Never 500 strips.
                i = j + 1
                continue
            if nxt and not nxt.isdigit() and _variant_change(catalogue, last, nxt):
                i = j + 1  # "Pan 40 das patta nahi D": Pan-D, ten strips
                continue
            if nxt.isdigit():
                # "Dolo 650 paanch patta nahi teen", "teen nahi, chaar patta": a "nahi" before a new count corrects it.
                n = j - i
        if not n and w in _BARE_NO and state.lines:
            # "Dolo 650 das, nahi Dolo 500 das", "Combiflam das, nahi Brufen": a "nahi" right before another product
            # takes back the line it is about.
            j = i + 1
            while j < len(words) and words[j] in _SEPARATORS:
                j += 1
            if j < len(words) and _span_at(catalogue, words, j)[0] > 0:
                n = j - i
        if n:
            flush_loose()
            state.correcting = bool(state.lines)
            state.weak_correction = all(x in _WEAK_CORRECTION for x in words[i:i + n])
            i += n
            state.correcting_from = i
            continue
        if w in _INSTEAD and i > 0 and words[i - 1] in {"ki", "ke", "ka"} and state.lines \
                and state.lines[-1].qty is None and not state.lines[-1].cancelled:
            # "Dolo ki jagah Calpol 650", "Pan ke badle Pan D": what comes next replaces the name just said.
            flush_loose()
            state.correcting, state.weak_correction = True, False
            i += 1
            continue
        if w in _SEPARATORS:
            flush_loose()
            if state.pending_qty is not None:
                state.pending_crossed = True
            i += 1
            continue
        if isinstance(w, _Marked) or _DECIMAL.match(w):
            if loose:
                loose.append(str(w))  # "ziffy 200mg": the strength of a name we don't stock stays with that name
            else:
                _measure(catalogue, state, words, i)
            i += 1
            continue
        if w.isdigit() and i + 1 < len(words) and words[i + 1] in _TIME_WORDS:
            i += 3 if i + 2 < len(words) and words[i + 2] in {"tak", "se", "ke", "pe", "par"} else 2
            continue  # "kal 3 baje tak": a time, never a count
        if w == "invalidcount":
            if state.lines:
                state.lines[-1].carried = True
            state.unplaced.append("unclear quantity")
            i += 1
            continue
        if w.isdigit() and (described := _pack_described(words, i)):
            i += described  # "1 box mein 10 strip wala, saat box": the pack is described; the count comes after
            continue
        if w.isdigit() and _not_a_count(words, i):
            # "tees rupaye wala", "teen din mein", "room number 4", "matlab total pandrah": a price, a day, a number or a
            # total, never a count for the product said before it.
            i += 2 if i + 1 < len(words) and words[i + 1] in _NOT_COUNT_AFTER else 1
            continue
        if w.isdigit() and loose and state.lines and state.lines[-1].qty is None and not state.lines[-1].cancelled \
                and state.lines[-1].start + len(state.lines[-1].words) + len(loose) == i \
                and not any(x.isdigit() for x in state.lines[-1].words) \
                and all(x.isalpha() and len(x) <= 3 and x not in FILLERS and x not in UNIT_WORDS for x in loose):
            # "Ecosprin AV 75 das patta": letters we don't sell after the name are its variant, so the 75 is its
            # strength and the line is held, never 75 strips of plain Ecosprin.
            state.lines[-1].words = [*state.lines[-1].words, *loose]
            state.lines[-1].carried = True
            loose.clear()
        if w.isdigit() and loose and any(x in _PLACE_WORDS for x in loose) \
                and any(ln.qty is not None and not ln.cancelled and not ln.unavailable for ln in state.lines):
            # "pehle wale ko saat karo", "dono saat saat karo": a count changed by its place in the order. Which line,
            # and to what, is for a person to settle: every line is held, and the number is not made into a line.
            _hold_all(state, f"A change was said by place in the order ({' '.join(loose)} {w}): check which line and "
                             "the count.")
            loose.clear()
            i += 1
            while i < len(words) and (words[i].isdigit() or words[i] in UNIT_WORDS or words[i] in _CHANGE
                                      or words[i] in FILLERS) and words[i] not in _SEPARATORS:
                i += 1
            continue
        if w.isdigit():
            start = i
            flush_loose()
            qty = int(w)
            unit = None
            j = i + 1
            last = state.lines[-1] if state.lines else None
            if (last is not None and last.qty is None and not state.correcting and last.start + len(last.words) == i
                    and (qty in strengths or _unit_count_follows(words, j)) and _count_follows(words, j)):
                # "Paracetamol 650 das strip": a strength said right after the product, then a count, is part of the
                # product name, never 650 strips. If no pack of that strength is sold the line stays unsure.
                last.words = [*last.words, w]
                last.strength_said = True
                i = j
                continue
            if (last is not None and last.qty is None and not state.correcting and last.start + len(last.words) == i
                    and _reads_as_strength(catalogue, last.words, qty, words, j)):
                # "Atorva 40", "Atorva 80", "Rosuvas 20 do": a strength we don't sell, never 80 strips of Atorva 10.
                last.words = [*last.words, w]
                last.strength_said = True
                last.hold = last.hold or (f"{qty} was said right after the name and is not a strength we sell it in: "
                                          "a strength or a count? Check.")
                i = j
                continue
            if j < len(words) and words[j] in UNIT_WORDS:
                unit = UNIT_WORDS[words[j]]
                j += 1
            if j < len(words) and words[j] in {"of", "ke", "ka", "ki"}:
                j += 1
            k = start - 1
            while k >= 0 and words[k] in _SEPARATORS:
                k -= 1
            last = state.lines[-1] if state.lines else None
            free = not state.correcting and (last is None or last.qty is not None or last.cancelled or last.unavailable)
            nxt_product = j < len(words) and _span_at(catalogue, words, j)[0] > 0
            counted_last = last is not None and last.qty is not None and not last.cancelled \
                and not last.unavailable and not state.correcting
            more = (j < len(words) and words[j] in _MORE and counted_last
                    and all(x in _SEPARATORS or x in FILLERS or x in _ADD_AFTER for x in words[j + 1:]))
            if 0 < qty <= MAX_QTY and more and last is not None and last.qty is not None:
                # "Dolo das patta, do aur", "teen patta aur daal do": more of the last item, held for a look.
                last.qty += qty
                last.more = True
                last.hold = last.hold or f"{qty} more was added to the count said first: check the total."
                i = len(words)  # only "aur", "daal do" and fillers are left
                continue
            if (0 < qty <= MAX_QTY and counted_last and last is not None and last.qty is not None and state.unplaced
                    and loose_end == k + 1 and all(x in _ADD_BEFORE for x in state.unplaced[-1].split())
                    and all(x in _SEPARATORS or x in FILLERS or x in _MORE for x in words[j:])):
                # "ten strips, add another five": five more of the last item, held for a look.
                state.unplaced.pop()
                last.qty += qty
                last.more = True
                last.hold = last.hold or f"{qty} more was added to the count said first: check the total."
                i = j
                continue
            taken_off = _phrase_at(words, j, _CANCEL) if j < len(words) and counted_last and last is not None \
                and last.qty is not None and qty < last.qty else 0
            if taken_off and last is not None and last.qty is not None:
                # "nau patta, teen hata do": three come off the count; the line stays, held for a look.
                last.qty -= qty
                last.hold = last.hold or f"{qty} was taken off the count said first: check the total."
                i = j + taken_off
                continue
            if (0 < qty <= MAX_QTY and counted_last and last is not None and last.qty is not None and j < len(words)
                    and words[j] in _LESS and words[j:j + 3] != ["kam", "se", "kam"]):
                # "nau patta, teen patta kam kar do", "usme se teen nikaal do": taken off the count, held for a look.
                if qty < last.qty:
                    last.qty -= qty
                    last.hold = last.hold or f"{qty} was taken off the count said first: check the total."
                else:
                    last.hold = last.hold or f"A change to the count was heard ({qty} {words[j]}): check the count."
                i = j + 1
                continue
            adjacent = bool(state.unplaced) and loose_end == k + 1
            # "ziffy 200 chhe patta": a strength, then the count. Both are the unknown name's, whatever comes next.
            chained = bool(state.unplaced) and state.loose_counts == 1 and not state.loose_unit \
                and state.bound_end == k + 1 and state.last_named == "loose"
            open_line = last is not None and last.qty is None and not last.cancelled and not last.unavailable \
                and not state.correcting
            if 0 < qty <= MAX_QTY and (chained or (adjacent and open_line and _count_follows(words, j)) or (
                    free and state.unplaced and (adjacent or (state.last_named == "loose" and not nxt_product)))):
                # Also "Zifi 200 paanch patta aur Pan 40": the count goes with the name we don't stock that was said
                # last, never forward onto the next product.
                # "Pantocid DSR teen strip aur Dolo 650 das patta": the count belongs to the name we don't stock,
                # not to the next product, which has its own count.
                # "Dolo 650 ziffy 200 chhe patta": nor back onto the product named before it.
                plain_unit = unit if unit in {"strip", "box", "bottle", "sachet", "tube", "vial"} else None
                if plain_unit:
                    state.unplaced[-1] = f"{state.unplaced[-1]} {qty} {plain_unit}"
                elif chained:
                    state.unplaced[-1] = f"{state.unplaced[-1]} x{qty}"
                else:
                    state.unplaced[-1] = f"{state.unplaced[-1]} {qty}"
                state.loose_counts += 1
                state.loose_unit = unit is not None
                state.bound_end = j
            elif 0 < qty <= MAX_QTY:
                had_pending = state.pending_qty is not None
                before = state.lines[-1] if state.lines else None
                before_open = before is not None and before.qty is None and not before.cancelled
                _put_qty(state, qty, unit, nxt_product)
                if before_open and before is not None and before.qty == qty and nxt_product and not state.correcting \
                        and any(x in _SEPARATORS for x in words[before.start + len(before.words):start]):
                    # "Dolo 650, teen Pan 40": the 3 may be Dolo's or Pan's. It stays with Dolo, and is held for a look
                    # unless Pan is given its own count ("Dolo 650 das patta ORS pachaas", as a recogniser writes it).
                    before.count_or_next = True
                if state.pending_qty is not None and not had_pending:
                    state.pending_crossed = False
                if j < len(words) and words[j] in _CHANGE and state.lines and state.lines[-1].qty == qty:
                    state.lines[-1].changes = True
                    j += 2 if j + 1 < len(words) and words[j + 1] in {"do", "dena", "dijiye", "dete"} else 1
            elif unit is not None or (state.lines and state.lines[-1].start + len(state.lines[-1].words) == i):
                state.odd_counts.append(qty)  # "Dolo 650 0 patta", "10000000 patta": never guess what was meant
            i = j
            continue
        last = state.lines[-1] if state.lines else None
        if (w in FORM_WORDS and last is not None and last.form is None and last.qty is None
                and last.start + len(last.words) == i):
            last.form = w  # "Combiflam syrup", "Digene tablet": the form, checked against the catalogue item
            i += 1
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
                         carried=state.pending_qty is not None and state.pending_crossed,
                         from_pending=state.pending_qty is not None, hold=state.hold_next)
            state.hold_next = None
            state.pending_qty = state.pending_unit = None
            state.pending_crossed = False
            if i + length < len(words) and words[i + length] in _VARIANT_MARKS \
                    and words[i + length] not in span:
                line.variant_left = True  # "Omez D paanch": Omez D is another medicine from Omez 20
            own_count = _count_follows(words, i + length)
            if line.qty is not None and own_count \
                    and line.qty == 1 + sum(1 for x in state.lines if not x.cancelled and x.qty is not None):
                # "ek Dolo 650 das patta, do Pan 40 paanch": 1, 2, 3 number the list; each item says its own count.
                line.qty, line.unit, line.carried = None, None, False
            elif line.qty is not None and own_count and not state.correcting:
                if _counts_lead(catalogue, words, i + length, line.unit is not None):
                    line.count_first = True  # "ten strips Dolo 650 five strips Pan 40": each count before its name
                else:
                    line.carried = True  # "paanch Dolo 650 das patta": five or ten? Two counts; held, never picked.
            if state.correcting and state.lines and state.weak_correction and own_count:
                pass  # "Dolo 30 strip, ruko, Crocin 20": a new item with its own count adds to the order
            elif state.correcting and state.lines:
                # "Dolo 500 nahi nahi Dolo 650": the new product replaces the last one and keeps its quantity,
                # unless it comes with its own count ("Dolo 30 nahi nahi Crocin 20" is Crocin 20).
                # "Dolo 650 das, ORS bees, nahi Dolo 500": the line for the same brand is the one taken back.
                at = next((k for k in range(len(state.lines) - 1, -1, -1)
                           if state.lines[k].words and state.lines[k].words[0] == span[0]
                           and not state.lines[k].cancelled), len(state.lines) - 1)
                old = state.lines.pop(at)
                if old.qty is None and (prior := _earlier_match(catalogue, state.lines, old.words)) is not None \
                        and prior.qty is not None:
                    # "Dolo 650 das, ..., Dolo ki jagah Calpol 650": the bare "Dolo" points back to the counted line,
                    # and that is the line being replaced.
                    prior.cancelled = True
                    old = dataclasses.replace(old, qty=prior.qty, unit=prior.unit)
                if len(span) < len(old.words) and old.words[:len(span)] == list(span):
                    line.words = list(old.words)  # "Dolo 650 das, nahi, Dolo paanch": still Dolo 650, now 5
                if not own_count:
                    line.qty = line.qty or old.qty
                    line.unit = line.unit or old.unit
                line.corrected = True
            state.correcting = False
            state.lines.append(line)
            state.last_named = "line"
            i += length
            if state.instead and line.qty is None:
                state.instead, state.correcting = False, True  # "instead of Dolo, Crocin 650": Dolo is replaced
            continue
        if w in FILLERS or len(w) < 2:
            i += 1
            continue
        last = state.lines[-1] if state.lines else None
        if (not loose and w in _SUFFIXES and last is not None and last.qty is None and not last.cancelled
                and last.start + len(last.words) == i):
            # "Shelcal HD", "Pantop DSR": a pack code said with the name belongs to it. If the catalogue item has no
            # such code, the line no longer matches cleanly and goes to the clerk instead of to the plain brand.
            last.words = [*last.words, w]
            i += 1
            continue
        loose.append(w)
        i += 1
    flush_loose()
    if state.pending_qty is not None:
        state.unplaced.append(str(state.pending_qty))
        state.lost_counts.append(state.pending_qty)

    _change_earlier(catalogue, state.lines)
    live = [ln for ln in state.lines if not ln.cancelled and not ln.unavailable and ln.words]
    if state.correcting and not state.weak_correction and live and state.correcting_from >= 0 \
            and all(x in _SEPARATORS or x in FILLERS for x in words[state.correcting_from:]):
        # "..., Pan 40 five strips, scratch that": a correction was begun and nothing came after it.
        live[-1].hold = live[-1].hold or "A correction was started after this line and nothing followed: check it."
    for at, why in _count_doubts(words):
        if any(ln.start <= at < ln.start + len(ln.words) for ln in state.lines):
            continue  # inside a product's own name ("Budecort aadha")
        owner = next((ln for ln in reversed(state.lines) if ln.start <= at), live[0] if live else None)
        if owner is not None and owner in live:
            owner.hold = owner.hold or why
    if state.lost_counts and live:
        # "Dolo 650 teen chaar patta", "Dolo 650 nau patta, teen patta kam kar do": a second number came after the
        # line's count and no line took it. The count shown may not be the one meant.
        said = ", ".join(str(n) for n in state.lost_counts)
        live[-1].hold = live[-1].hold or f"Another number was heard after this line ({said}) and fits nowhere: check the count."
    for k in range(len(state.lines) - 1, -1, -1):  # from the end, so a chain of count-first lines settles in order
        ln = state.lines[k]
        after: _Line | None = next((x for x in state.lines[k + 1:] if not x.cancelled), None)
        if ln.count_or_next and (after is None or after.qty is None or after.carried):
            ln.carried = True
        if ln.count_first and (after is None or after.qty is None or after.carried or not after.from_pending):
            ln.carried = True
    lines: list[ModelOrderLine] = []
    asked_again: list[bool] = []  # per line: "... aur chahiye" was said right after it
    unavailable = previous_shorts
    struck: list[str] = []
    starts = sorted(x.start for x in state.lines)
    for ln in state.lines:
        raw = " ".join(ln.words)
        if ln.cancelled and not ln.words:
            continue  # its count went to the earlier line for the same item
        if ln.cancelled:
            struck.append(raw)
            continue
        if ln.unavailable:
            unavailable.append(raw)
            continue
        confidence = 0.7
        if ln.strength_said:
            ranked = catalogue.rank(raw, limit=1)
            sku = catalogue.skus[ranked[0].sku_id] if ranked else None
            if sku is None or ln.words[-1] not in re.findall(r"\d+", f"{sku.brand} {sku.strength}"):
                confidence = 0.4  # the strength said isn't sold under that name: the clerk must pick
        if ln.variant_left or _variant_unsaid(catalogue, ln.words):
            confidence = 0.4  # "Galvus" is not Galvus Met; "Omez D" is not Omez 20: another medicine, never swapped
        if ln.carried or ln.more or ln.hold:
            confidence = 0.4  # the count was said apart from the name, or added to: the read-back and a look settle it
        unit = ln.unit
        hold = ln.hold
        if (ln.carried or ln.more) and not hold:
            hold = "The count was said apart from the name, or more than one count was heard: check the count."
        if unit == "case":
            confidence, unit = 0.4, "box"  # a carton holds a distributor-set number of boxes: a person checks the pack
            hold = hold or "A carton (peti, case) was said: check how many boxes that is."
        if ln.form:
            raw = f"{raw} {_FORM_NAME.get(ln.form, ln.form)}"
        lines.append(ReadLine(raw_text=raw, raw_text_latin=raw, qty=ln.qty, unit=unit, confidence=confidence,
                              hold_reason=hold))
        until = next((x for x in starts if x > ln.start), len(words))
        tail = words[ln.start + len(ln.words):until]
        asked_again.append(any(
            x in _AGAIN and all(y in FILLERS and y not in _SEPARATORS for y in tail[k + 1:])
            for k, x in enumerate(tail)))
    # A chemist who says the same line twice ("Dolo 650 das patta ... haan Dolo 650 das patta") means it once.
    # Different quantities stay as separate lines for the clerk to see, rather than being added up or dropped.
    kept: list[ModelOrderLine] = []
    seen: set[tuple[str, int | None, str | None]] = set()
    for ml, again in zip(lines, asked_again):
        key = (normalise(ml.raw_text), ml.qty, ml.unit)
        if key not in seen:
            seen.add(key)
            kept.append(ml)
        elif again:
            # "Dolo 650 nau patta, Dolo 650 nau patta aur chahiye": a second lot was asked for, not a repeat for
            # emphasis. One lot or two is for a person to settle.
            at = next(k for k, x in enumerate(kept) if (normalise(x.raw_text), x.qty, x.unit) == key)
            kept[at] = kept[at].model_copy(update={
                "confidence": 0.4,
                "hold_reason": getattr(kept[at], "hold_reason", None)
                or f"Said twice, the second time asking for more ({ml.qty} and {ml.qty} again): one lot or two? Check."})
    return ModelOrderOut(
        language=_language(text), transcript=text, lines=kept, not_available=unavailable,
        unplaced=state.unplaced, struck_out=struck + cut,
        notes=" ".join(["Read by the offline speech reader (no Gemini call).",
                        *(f"A count of {n} was heard and left out: ask how many." for n in state.odd_counts)]),
    )
