"""After the order is sent: the chemist's phone call to the distributor, done by voice.

Field insight (30 Nov 2026): chemists send a WhatsApp photo of a handwritten list, then phone the distributor to
(a) ask whether the order was placed, when it comes and what the bill is, and (b) add small items to the order
already sent. This module owns those two calls.

1. Add-on: "ek aur add karo, Dolo 650 do patta", "usme Pan D bhi daal do", "Azithral nikaal do",
   "Augmentin 2 ki jagah 3 kar do". Read with the same reader and catalogue as a new order, read back, and applied
   only after "haan" (`/apply`). Before billing it folds into the original order with a change marker; once the
   clerk has approved (billed) the order, it becomes a new linked mini-order flagged "added after billing".
2. Status: "mera order kahan hai", "aaj ka order aayega kya", "kitna bill hua" -> an answer from the order's real
   state: received, being checked, approved and billed. Delivery is only ever the distributor's own stated delivery
   rule. No state is invented.

Nothing is stored by `/understand`; `/apply` stores the change as an inbox message, so the clerk approves it the
same way as any order.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .catalogue import Catalogue, normalise
from .errors import BadRequest, NotFound
from .models import OrderLine, ParsedOrder
from .parsing import parse_order
from .ratelimit import client_ip
from .spoken import norm, number_word
from .store import new_id

# The limits OrderLine itself enforces (qty le=10000, raw_text max_length=200), named here for the add-on lines.
MAX_LINE_QTY = 10000
MAX_RAW_TEXT = 200

# Counts as words, for the read-back of a change. Private copies of the two helpers the 1 Dec build kept in
# readback.py, which this build does not have.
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

Lang = Literal["hi", "mr", "en"]
Intent = Literal["addon", "status", "unclear"]
OpKind = Literal["add", "remove", "set"]

ADDON_SOURCE = "chemist_addon"

# --------------------------------------------------------------------------------------------------- the words

_STATUS_RE = re.compile(
    r"(kahan|kahaan|kidhar|kab tak|kab aa|kab aayega|kab ayega|kab milega|aayega kya|ayega kya|aaega kya|aaya kya|"
    r"aa raha|aa rha|pahunch|pohoch|status|kya hua|kya scene|place hua|placed|lag gaya|laga kya|mila kya|mil gaya kya|"
    r"bill|kitne ka|kitna hua|kitna bana|total kitna|kitna paisa|kitne paise|kitna amount|amount|"
    r"where is|when will|has it|did you get|how much|"
    r"कहाँ|कहां|कब|आएगा|आयेगा|बिल|कितना|कितने|पहुं|पहुँ|कुठे|केव्हा|किती|येईल)", re.I)
_BILL_RE = re.compile(r"(bill|kitne ka|kitna hua|kitna bana|total kitna|kitna paisa|kitne paise|amount|how much|"
                      r"बिल|कितना|कितने|किती)", re.I)
_REMOVE_RE = re.compile(
    r"\b(nikaal|nikal|nikaalo|nikalo|nikaal do|nikal do|hata|hatao|hata do|hata dena|cancel kar|cancel karo|remove|"
    r"mat bhejna|mat bhejo|mat dena|nahi chahiye|nahin chahiye|nai chahiye|delete)\b|निकाल|हटा|हटाओ|नहीं चाहिए|काढा|नको",
    re.I)
_SWAP_RE = re.compile(r"\b(?:ki jagah|ke jagah|ki jaga|ke badle|ki badle|instead of|ऐवजी)\b|की जगह|के बदले", re.I)
# Lead-ins that only say "add something": cut before reading, so "ek" in "ek aur add karo" is not a count.
_ADD_LEAD_RE = re.compile(
    r"^\s*(?:(?:aur\s+)?ek\s+aur\s+(?:cheez|item|dawai|dawa)?\s*(?:add|jod|jodo|daal|dal|likh|likho)\w*"
    r"(?:\s+(?:karo|kar do|kardo|kar dena|do|dena|dijiye))?|(?:add|jod|jodo)\s+(?:karo|kar do|kardo|kijiye)"
    r"|(?:ek\s+)?aur\s+(?:add|jod)\w*(?:\s+(?:karo|kar do|do))?|एक और जोड़\w*(?:\s+दो)?|और जोड़\w*(?:\s+दो)?)"
    r"\s*[,.:;-]*\s*", re.I)
_ADD_TAIL_RE = re.compile(
    r"\b(?:bhi\s+)?(?:add|jod|jodo|jod do|daal|dal|daalo|daal do|dal do|daal dena|likh do|likho|bhej do|bhejo|"
    r"plus kar do|plus karo)\b(?:\s+(?:karo|kar do|kardo|do|dena|dijiye))?|जोड़ दो|जोड़ो|डाल दो|डालो|भी", re.I)
_CONTEXT_RE = re.compile(
    r"\b(?:usme|usmein|usmai|us mein|isme|ismein|us order mein|order mein|aaj ke order mein|aaj wale order mein|"
    r"pichle order mein|wahi order mein|bhi|please|bhaiya|bhai|ji|sir)\b|उसमें|इसमें|ऑर्डर में", re.I)
_REMOVE_STRIP_RE = re.compile(
    r"\b(?:nikaal|nikal|nikaalo|nikalo|hata|hatao|hata|cancel|remove|mat|bhejna|bhejo|dena|nahi|nahin|nai|chahiye|"
    r"delete|do|dena|karo|kar|de|dijiye)\b|निकाल\w*|हटा\w*|नहीं|चाहिए|दो|काढा|नको", re.I)
_SET_STRIP_RE = re.compile(r"\b(?:kar do|kardo|karo|kar dena|kar|kijiye|dijiye|de do|bana do|ho jaye|chahiye)\b|कर दो|करो",
                           re.I)

YES_RE = re.compile(r"^\s*(haan|haa|han|ha|haanji|haan ji|ji haan|hanji|yes|yeah|ok|okay|theek hai|thik hai|jod do|"
                    r"kar do|bilkul|हाँ|हां|हो|जी|ठीक है)(?=$|[\s,.!?])", re.I)
NO_RE = re.compile(r"^\s*(nahi|nahin|nai|na|no|mat|rehne do|cancel|नहीं|नको|नाही)(?=$|[\s,.!?])", re.I)


def yes_no(text: str) -> Literal["yes", "no"] | None:
    """A spoken yes or no to "jod doon?". Anything else is neither (silence is never a yes)."""
    if NO_RE.search(text):
        return "no"
    if YES_RE.search(text):
        return "yes"
    return None


def classify(text: str) -> Intent:
    """Status question or change to the order. A question about the order wins over medicine words in it."""
    t = norm(text).lower()
    if not t:
        return "unclear"
    if _STATUS_RE.search(t) and not _REMOVE_RE.search(t) and not _SWAP_RE.search(t) and not _ADD_TAIL_RE.search(t):
        return "status"
    return "addon"


def _num(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    return number_word(token)


# -------------------------------------------------------------------------------------------------- the models


class FollowUpRequest(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1, max_length=500)
    message_id: str | None = Field(default=None, max_length=40)


class Change(BaseModel):
    """One change to the sent order, in plain words for the screen."""

    op: OpKind
    sku_id: str | None = None
    name: str
    qty: int = Field(default=1, ge=0, le=10000)
    qty_before: int | None = None
    unit: str | None = None
    status: str = "matched"
    raw_text: str = ""
    note: str = ""


class OrderState(BaseModel):
    message_id: str
    stage: Literal["received", "checking", "billed"]
    stage_label: str
    sent_at: str
    lines: int
    lines_unclear: int = 0
    total_rs: float | None = None
    total_is_estimate: bool = True
    delivers: str = ""
    distributor: str = ""
    addons_waiting: int = 0


class FollowUpResult(BaseModel):
    intent: Intent
    reply: str  # spoken and shown, in the chemist's language
    changes: list[Change] = Field(default_factory=list)
    after_billing: bool = False
    needs_confirm: bool = False
    order: OrderState | None = None
    problems: list[str] = Field(default_factory=list)


class ApplyRequest(BaseModel):
    chemist_id: str = Field(min_length=1, max_length=20)
    message_id: str | None = Field(default=None, max_length=40)
    changes: list[Change] = Field(min_length=1, max_length=20)
    said: str = Field(default="", max_length=500)


class ApplyResult(BaseModel):
    message_id: str  # the add-on's own id
    order_message_id: str
    after_billing: bool
    reply: str


# ------------------------------------------------------------------------------------------------ the words back

_T: dict[str, dict[str, str]] = {
    "hi": {
        "add": "{line}", "remove": "{name} hata doon", "set": "{name}, {before} ki jagah {after}",
        "ask_open": "{items}, aaj ke order mein jod doon? Haan ya nahi boliye.",
        "ask_change": "{items}. Aaj ke order mein yeh badlav kar doon? Haan ya nahi boliye.",
        "ask_billed": "Aaj ka order bill ho chuka hai. {items}, alag chhote order mein bhej doon? Haan ya nahi boliye.",
        "unclear": "Kya jodna hai, samajh nahi aaya. Dawai ka naam aur ginti boliye, jaise 'Dolo 650 do patta'.",
        "not_found": "{name} aapke order mein nahi hai.",
        "no_order": "Aapka koi order abhi bheja hua nahi hai. Pehle order boliye.",
        "done_open": "Jod diya. Sai Krupa ko aapke order par badlav dikh raha hai.",
        "done_billed": "Bhej diya. Sai Krupa ko 'bill ke baad joda' likha hua chhota order mil gaya.",
        "kept": "Theek hai, kuch nahi badla.",
        "received": "Aapka order {dist} ko mil gaya hai, {when} bheja tha. Abhi khola nahi gaya.",
        "checking": "Aapka order {dist} par check ho raha hai. Order mein {n} line hain{unclear}.",
        "checking_unclear": ", {u} abhi pakki nahi",
        "billed": "Aapka order pass ho gaya, bill ban gaya.",
        "bill_total": "Bill lagbhag {rs} rupaye.",
        "bill_estimate": "Bill abhi bana nahi. Ab tak ka andaaza lagbhag {rs} rupaye.",
        "bill_none": "Bill abhi bana nahi.",
        "delivers": "{dist} ki delivery: {rule}.",
        "delivers_after": "Bill banne ke baad {dist} ki delivery: {rule}.",
        "addons": "Baad mein jodi hui {n} cheez bhi saath hai.",
    },
    "mr": {
        "add": "{line}", "remove": "{name} काढू", "set": "{name}, {before} ऐवजी {after}",
        "ask_open": "{items}, आजच्या ऑर्डरमध्ये जोडू का? हो किंवा नाही सांगा.",
        "ask_change": "{items}. आजच्या ऑर्डरमध्ये हा बदल करू का? हो किंवा नाही सांगा.",
        "ask_billed": "आजची ऑर्डर बिल झाली आहे. {items}, वेगळी छोटी ऑर्डर पाठवू का? हो किंवा नाही सांगा.",
        "unclear": "काय जोडायचं ते समजलं नाही. औषधाचं नाव आणि संख्या सांगा, जसं 'Dolo 650 दोन पट्ट्या'.",
        "not_found": "{name} तुमच्या ऑर्डरमध्ये नाही.",
        "no_order": "तुमची कोणतीही ऑर्डर अजून पाठवलेली नाही. आधी ऑर्डर सांगा.",
        "done_open": "जोडलं. Sai Krupa ला तुमच्या ऑर्डरवरचा बदल दिसतोय.",
        "done_billed": "पाठवलं. Sai Krupa ला 'बिलानंतर जोडलं' अशी छोटी ऑर्डर मिळाली.",
        "kept": "ठीक आहे, काही बदललं नाही.",
        "received": "तुमची ऑर्डर {dist} ला मिळाली आहे, {when} पाठवली होती. अजून उघडली नाही.",
        "checking": "तुमची ऑर्डर {dist} मध्ये तपासली जात आहे. {n} ओळी आहेत{unclear}.",
        "checking_unclear": ", {u} अजून नक्की नाहीत",
        "billed": "तुमची ऑर्डर पास झाली, बिल झालं.",
        "bill_total": "बिल अंदाजे {rs} रुपये.",
        "bill_estimate": "बिल अजून झालं नाही. आत्तापर्यंतचा अंदाज {rs} रुपये.",
        "bill_none": "बिल अजून झालं नाही.",
        "delivers": "{dist} ची डिलिव्हरी: {rule}.",
        "delivers_after": "बिल झाल्यावर {dist} ची डिलिव्हरी: {rule}.",
        "addons": "नंतर जोडलेल्या {n} वस्तूही सोबत आहेत.",
    },
    "en": {
        "add": "{line}", "remove": "remove {name}", "set": "{name}, {after} instead of {before}",
        "ask_open": "{items}. Add this to today's order? Say yes or no.",
        "ask_change": "{items}. Make this change to today's order? Say yes or no.",
        "ask_billed": "Today's order is already billed. {items}. Send it as a small separate order? Say yes or no.",
        "unclear": "I did not catch what to add. Say the medicine and the count, like 'Dolo 650 two strips'.",
        "not_found": "{name} is not in your order.",
        "no_order": "You have not sent an order yet. Say your order first.",
        "done_open": "Added. Sai Krupa sees the change on your order.",
        "done_billed": "Sent. Sai Krupa has a small order marked 'added after billing'.",
        "kept": "Okay, nothing changed.",
        "received": "{dist} has your order, sent {when}. It has not been opened yet.",
        "checking": "{dist} is checking your order. It has {n} lines{unclear}.",
        "checking_unclear": ", {u} still to be checked",
        "billed": "Your order is approved and billed.",
        "bill_total": "The bill is about {rs} rupees.",
        "bill_estimate": "The bill is not made yet. So far it is about {rs} rupees.",
        "bill_none": "The bill is not made yet.",
        "delivers": "{dist} delivers {rule}.",
        "delivers_after": "Once billed, {dist} delivers {rule}.",
        "addons": "{n} items added later are with it.",
    },
}

_RULE_WORDS = {
    "hi": [("today", "aaj"), ("tomorrow morning", "kal subah"), ("tomorrow", "kal"), ("by", ""), ("pm", "baje tak")],
    "mr": [("today", "आज"), ("tomorrow morning", "उद्या सकाळी"), ("tomorrow", "उद्या"), ("by", ""),
           ("pm", "वाजेपर्यंत")],
    "en": [],
}


def _lang(lang: str | None) -> Lang:
    return lang if lang in ("hi", "mr", "en") else "hi"  # type: ignore[return-value]


def rule_words(rule: str, lang: str) -> str:
    """'today, by 4 pm' -> 'aaj, 4 baje tak' (hi). Only the distributor's own words, translated."""
    out = rule
    for en, local in _RULE_WORDS.get(lang, []):
        out = re.sub(rf"\b{re.escape(en)}\b", local, out, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"\s+,", ",", out)).strip(" ,")


_HI_99 = ("ek do teen chaar paanch chhe saat aath nau das gyaarah baarah terah chaudah pandrah solah satrah athaarah "
          "unnees bees ikkees baaees teyees chaubees pachchees chhabbees sattaees atthaaees untees tees ikattees "
          "battees taintees chauntees paintees chhattees saintees adtees untaalees chaalees iktaalees bayaalees "
          "taintaalees chavaalees paintaalees chhiyaalees saintaalees adtaalees unchaas pachaas ikyaavan baavan "
          "tirpan chauvan pachpan chhappan sattaavan atthaavan unsath saath iksath baasath tirsath chausath painsath "
          "chhiyaasath sadsath adsath unhattar sattar ikhattar bahattar tihattar chauhattar pachhattar chhihattar "
          "satattar athattar unaasi assi ikyaasi bayaasi tiraasi chauraasi pachaasi chhiyaasi sattaasi atthaasi "
          "navaasi nabbe ikyaanave baanave tiraanave chauraanave pachaanave chhiyaanave sattaanave atthaanave "
          "ninyaanave").split()


def rupees_words(amount: float, lang: str = "hi") -> str:
    """Rupees the way a chemist says them: 1240 -> 'baarah sau chaalees', 2350 -> 'do hazaar teen sau pachaas'.
    Parts with no common word fall back to digits, which every Indian voice reads correctly."""
    rs = int(round(amount))
    if lang == "en":
        return f"{rs:,}"
    if lang == "mr":
        return str(rs)  # mr-IN voices read digits in Marathi; our Marathi word table stops at 100
    if rs <= 0:
        return "0"

    def small(n: int) -> str:
        return _HI_99[n - 1] if 1 <= n <= 99 else str(n)

    if rs < 100:
        return small(rs)
    if 1100 <= rs < 2000:
        hundreds, rest = divmod(rs, 100)
        parts = [f"{small(hundreds)} sau"]
    else:
        thousands, rest_t = divmod(rs, 1000)
        hundreds, rest = divmod(rest_t, 100)
        parts = []
        if thousands:
            parts.append(f"{small(thousands)} hazaar")
        if hundreds:
            parts.append(f"{small(hundreds)} sau")
    if rest:
        parts.append(small(rest))
    return " ".join(parts)


IST = ZoneInfo("Asia/Kolkata")


def _local(iso: str) -> datetime | None:
    """An ISO time in the chemist's clock (IST), whatever zone the server runs in."""
    try:
        at = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return at.astimezone(IST) if at.tzinfo else at


def delivery_rule(rule: str, sent_at: str) -> str:
    """'today, by 4 pm' only holds for an order sent before 4 pm; a later order goes out tomorrow morning."""
    m = re.match(r"\s*today,?\s*by\s+(\d{1,2})\s*pm\b", rule, re.I)
    at = _local(sent_at) if sent_at else None
    if m and at is not None and at.hour >= int(m.group(1)) % 12 + 12:
        return "tomorrow morning"
    return rule


def _when(iso: str, lang: str) -> str:
    at = _local(iso)
    if at is None:
        return ""
    hour = at.hour % 12 or 12
    if lang == "en":
        return f"at {hour}:{at.minute:02d} {'am' if at.hour < 12 else 'pm'}"
    if lang == "mr":
        return f"{hour}:{at.minute:02d} वाजता"
    return f"{hour}:{at.minute:02d} baje"


# --------------------------------------------------------------------------------------------- reading a change


def _name_of(catalogue: Catalogue, line: OrderLine) -> str:
    if line.sku_id and catalogue.get(line.sku_id) is not None:
        from .talkback import spoken_name
        return spoken_name(catalogue, line.sku_id)
    return re.sub(r"\s*\([^)]*\)", "", line.brand or line.raw_text).strip() or line.raw_text


def _family(text: str) -> str:
    words = normalise(text).split()
    return words[0] if words else ""


def find_in_order(catalogue: Catalogue, spoken: OrderLine, order_lines: list[OrderLine]) -> list[int]:
    """Which lines of the sent order a spoken name means: same item, one of its offered options, or the same brand
    family ("Augmentin" finds "Augmentin 625 Duo"). More than one hit means the chemist must say which."""
    if spoken.sku_id:
        exact = [i for i, ln in enumerate(order_lines) if ln.sku_id == spoken.sku_id]
        if exact:
            return exact
    options = {a.sku_id for a in spoken.alternatives}
    if options:
        hits = [i for i, ln in enumerate(order_lines) if ln.sku_id in options]
        if hits:
            return hits
    fam = _family(spoken.raw_text)
    if not fam:
        return []
    return [i for i, ln in enumerate(order_lines)
            if fam in {_family(ln.brand or ""), _family(ln.raw_text)} or normalise(ln.raw_text) == normalise(spoken.raw_text)]


def _read(ctx: Any, chemist: dict[str, Any], text: str) -> list[OrderLine]:
    text = text.strip(" ,.;")
    if not text:
        return []
    return parse_order(ctx.gemini, ctx.catalogue, chemist, text=text).lines


def _qty_numbers(text: str) -> list[int]:
    out = []
    for tok in re.findall(r"[\wऀ-ॿ]+", norm(text).lower()):
        n = _num(tok)
        if n is not None and tok != "do":  # "do" here is the verb ("kar do")
            out.append(n)
    return out


def read_changes(ctx: Any, chemist: dict[str, Any], text: str, order_lines: list[OrderLine],
                 lang: str) -> tuple[list[Change], list[str]]:
    """The changes a chemist asked for, read with the order reader, and anything that could not be placed."""
    cat: Catalogue = ctx.catalogue
    t = _lang(lang)
    said = norm(text)
    problems: list[str] = []
    changes: list[Change] = []

    swap = _SWAP_RE.search(said)
    if swap:
        # "Augmentin 2 ki jagah 3 kar do": the count after "ki jagah" is the new count.
        before_part, after_part = said[:swap.start()], said[swap.end():]
        after_nums = _qty_numbers(_SET_STRIP_RE.sub(" ", after_part))
        name_text = re.sub(r"\b\d+\b\s*$", "", _CONTEXT_RE.sub(" ", before_part)).strip()
        name_words = [w for w in name_text.split() if _num(w.lower()) is None or re.fullmatch(r"\d{3,4}", w)]
        name_text = " ".join(name_words)
        spoken = _read(ctx, chemist, name_text)
        if not after_nums or not spoken:
            return [], [_T[t]["unclear"]]
        hits = find_in_order(cat, spoken[0], order_lines)
        if len(hits) != 1:
            return [], [_T[t]["not_found"].format(name=spoken[0].raw_text.title())]
        ln = order_lines[hits[0]]
        changes.append(Change(op="set", sku_id=ln.sku_id, name=_name_of(cat, ln), qty=after_nums[0], qty_before=ln.qty,
                              unit=ln.unit, status=ln.status, raw_text=ln.raw_text))
        return changes, problems

    if _REMOVE_RE.search(said):
        name_text = _REMOVE_STRIP_RE.sub(" ", _CONTEXT_RE.sub(" ", said))
        for spoken in _read(ctx, chemist, name_text):
            hits = find_in_order(cat, spoken, order_lines)
            if len(hits) != 1:
                problems.append(_T[t]["not_found"].format(name=spoken.raw_text.title()))
                continue
            ln = order_lines[hits[0]]
            changes.append(Change(op="remove", sku_id=ln.sku_id, name=_name_of(cat, ln), qty=0, qty_before=ln.qty,
                                  unit=ln.unit, status=ln.status, raw_text=ln.raw_text))
        if not changes and not problems:
            problems.append(_T[t]["unclear"])
        return changes, problems

    # Add, or "Augmentin teen kar do" (a new count for a line already there).
    body = _ADD_LEAD_RE.sub("", said, count=1)
    explicit_add = bool(_ADD_LEAD_RE.match(said)) or bool(_ADD_TAIL_RE.search(said))
    body = _ADD_TAIL_RE.sub(" ", _CONTEXT_RE.sub(" ", body))
    set_words = bool(_SET_STRIP_RE.search(body))
    body = _SET_STRIP_RE.sub(" ", body)
    for spoken in _read(ctx, chemist, body):
        hits = find_in_order(cat, spoken, order_lines)
        if not explicit_add and set_words and len(hits) == 1:
            ln = order_lines[hits[0]]
            changes.append(Change(op="set", sku_id=ln.sku_id, name=_name_of(cat, ln), qty=spoken.qty,
                                  qty_before=ln.qty, unit=ln.unit, status=ln.status, raw_text=ln.raw_text))
            continue
        changes.append(Change(op="add", sku_id=spoken.sku_id, name=_name_of(cat, spoken), qty=spoken.qty,
                              unit=spoken.unit, status=spoken.status, raw_text=spoken.raw_text,
                              note="" if spoken.status == "matched" else (spoken.reason or "")))
    if not changes:
        problems.append(_T[t]["unclear"])
    return changes, problems


def change_words(change: Change, lang: str) -> str:
    t = _T[_lang(lang)]
    if change.op == "add":
        if change.status != "matched":
            sure = {"hi": "pakka nahi, Sai Krupa check karega", "mr": "नक्की नाही, Sai Krupa तपासेल",
                    "en": "not sure, Sai Krupa will check"}[_lang(lang)]
            return f"{change.name}, {count_words(change.qty, change.unit, lang)} ({sure})"
        return t["add"].format(line=f"{change.name}, {count_words(change.qty, change.unit, lang)}")
    if change.op == "remove":
        return t["remove"].format(name=change.name)
    return t["set"].format(name=change.name, before=number_words(change.qty_before or 0, lang),
                           after=count_words(change.qty, change.unit, lang))


# ---------------------------------------------------------------------------------------------- the order state


def latest_order(services: Any, chemist_id: str, message_id: str | None = None) -> dict[str, Any] | None:
    """The order the chemist means: the one named, else their latest sent order (never an add-on itself)."""
    items = [m for m in services.inbox() if m.get("chemist_id") == chemist_id and m.get("source") != ADDON_SOURCE]
    if message_id:
        hit = next((m for m in items if m["id"] == message_id), None)
        if hit is not None:
            return hit
    if not items:
        return None
    return max(items, key=lambda m: m.get("received_at") or "")


def _prices(ctx: Any) -> dict[str, float]:
    frame = ctx.extended.frame("sku_prices")
    if frame is None:
        return {}
    return {str(k): float(v) for k, v in zip(frame["sku_id"], frame["ptr_rs"], strict=True)}


def _distributor(ctx: Any) -> tuple[str, str]:
    """Short name and stated delivery rule of the demo distributor (Sai Krupa), from data/extended/distributors.json."""
    path = Path(ctx.settings.data_dir) / "extended" / "distributors.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        d = rows[0]
        return d.get("short_name") or d.get("name") or "Sai Krupa", d.get("delivers") or ""
    except (OSError, ValueError, IndexError, KeyError):
        return "Sai Krupa", ""


def merge_lines(lines: list[dict[str, Any]], changes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply add-on changes to an order's lines. Returns (lines, removed lines). Each touched line carries
    `change` ("added" / "count changed" / "added again") and, for a count change, `qty_before`."""
    out = [dict(ln) for ln in lines]
    removed: list[dict[str, Any]] = []

    def find(ch: dict[str, Any]) -> int | None:
        for i, ln in enumerate(out):
            if ch.get("sku_id") and ln.get("sku_id") == ch["sku_id"]:
                return i
        for i, ln in enumerate(out):
            if not ch.get("sku_id") and normalise(ln.get("raw_text", "")) == normalise(ch.get("raw_text", "")):
                return i
        return None

    for ch in changes:
        i = find(ch)
        if ch["op"] == "remove":
            if i is not None:
                gone = out.pop(i)
                removed.append({**gone, "change": "removed"})
            continue
        if ch["op"] == "set":
            if i is not None:
                before = out[i].get("qty_before", out[i].get("qty"))
                out[i] = {**out[i], "qty": max(1, int(ch["qty"])), "change": "count changed", "qty_before": before}
            continue
        # add
        if i is not None:
            before = out[i].get("qty_before", out[i].get("qty"))
            out[i] = {**out[i], "qty": int(out[i].get("qty", 0)) + int(ch["qty"]), "change": "count changed",
                      "qty_before": before}
            continue
        out.append({"raw_text": ch.get("raw_text") or ch["name"], "sku_id": ch.get("sku_id"), "brand": ch["name"],
                    "qty": max(1, int(ch["qty"])), "unit": ch.get("unit"), "status": ch.get("status") or "unknown",
                    "confidence": 1.0 if ch.get("status") == "matched" else 0.5, "alternatives": [],
                    "change": "added", "reason": ch.get("note") or None})
    return out, removed


def fold_addons(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For the distributor inbox: add-ons made before billing are folded into their original order (lines merged,
    each change marked, the add-on message hidden). Add-ons after billing stay as their own linked mini-order.
    What the clerk needs to see is also put under `parsed.followup`, so the order screen can show it."""
    by_id = {m["id"]: m for m in items}
    hidden: set[str] = set()
    for m in items:
        if m.get("source") != ADDON_SOURCE or m.get("after_billing"):
            continue
        orig = by_id.get(m.get("addon_of", ""))
        if orig is None:
            continue
        hidden.add(m["id"])
        note = {"at": m.get("received_at"), "said": m.get("said") or m.get("text"),
                "changes": [_plain_change(c) for c in m.get("changes", [])]}
        orig.setdefault("addons", []).append({"id": m["id"], **note})
        orig["changed_by_chemist"] = True
        parsed = orig.get("parsed")
        if not parsed:
            continue
        if orig.get("status") != "approved":
            lines, removed = merge_lines(parsed.get("lines", []), m.get("changes", []))
            parsed = {**parsed, "lines": lines, "removed_lines": [*parsed.get("removed_lines", []), *removed]}
        follow = dict(parsed.get("followup") or {})
        follow["changes"] = [*follow.get("changes", []), note]
        orig["parsed"] = {**parsed, "followup": follow}
    for m in items:
        if m.get("source") == ADDON_SOURCE and m.get("after_billing"):
            orig = by_id.get(m.get("addon_of", ""))
            if orig is not None:
                orig.setdefault("later_orders", []).append(m["id"])
            if m.get("parsed"):
                m["parsed"] = {**m["parsed"], "followup": {
                    "after_billing": True, "order_sent_at": (orig or {}).get("received_at"), "said": m.get("said"),
                    "changes": [_plain_change(c) for c in m.get("changes", [])]}}
    return [m for m in items if m["id"] not in hidden]


def _plain_change(c: dict[str, Any]) -> str:
    """One change in plain words for the clerk: 'Added Pan-D, 1 strip', 'Augmentin 625 Duo: 2 to 3', 'Removed ...'."""
    unit = c.get("unit") or ""
    plural = "es" if unit == "box" else "s"
    count = f"{c.get('qty')} {unit}{plural if unit and c.get('qty') != 1 else ''}".strip()
    if c.get("op") == "remove":
        return f"Removed {c.get('name')}"
    if c.get("op") == "set":
        return f"{c.get('name')}: {c.get('qty_before')} to {c.get('qty')}"
    return f"Added {c.get('name')}, {count}"


def order_state(ctx: Any, item: dict[str, Any], lang: str) -> OrderState:
    dist, rule = _distributor(ctx)
    folded = fold_addons([dict(m) for m in ctx.services.inbox()])
    item = next((m for m in folded if m["id"] == item["id"]), item)
    status = item.get("status")
    parsed = item.get("parsed") or {}
    lines = parsed.get("lines") or []
    prices = _prices(ctx)
    total: float | None = None
    estimate = True
    if status == "approved":
        order = next((o for o in ctx.store.list_orders() if o.get("order_id") == item.get("order_id")), None)
        lines = (order or {}).get("lines") or lines
        estimate = False
    priced = [ln for ln in lines if ln.get("sku_id") in prices]
    if priced:
        total = round(sum(prices[ln["sku_id"]] * int(ln.get("qty") or 0) for ln in priced), 2)
    stage = "billed" if status == "approved" else "checking" if status == "parsed" else "received"
    labels = {"received": "Received, not opened yet", "checking": "Being checked by Sai Krupa",
              "billed": "Approved and billed"}
    later = [m for m in folded if m.get("source") == ADDON_SOURCE and m.get("addon_of") == item["id"]
             and m.get("status") != "approved"]
    return OrderState(
        message_id=item["id"], stage=stage, stage_label=labels[stage], sent_at=item.get("received_at") or "",
        lines=len(lines), lines_unclear=sum(1 for ln in lines if ln.get("status") != "matched"),
        total_rs=total, total_is_estimate=estimate, delivers=delivery_rule(rule, item.get("received_at") or ""),
        distributor=dist,
        addons_waiting=len(later) + (len(item.get("addons", [])) if stage != "billed" else 0),
    )


def status_reply(state: OrderState, asked: str, lang: str) -> str:
    """The answer from the real state only. Delivery is the distributor's stated rule, never a made-up dispatch."""
    lg = _lang(lang)
    t = _T[lg]
    dist = state.distributor
    parts: list[str] = []
    if state.stage == "received":
        parts.append(t["received"].format(dist=dist, when=_when(state.sent_at, lg)).replace(" ,", ","))
    elif state.stage == "checking":
        unclear = t["checking_unclear"].format(u=number_words(state.lines_unclear, lg)) if state.lines_unclear else ""
        parts.append(t["checking"].format(dist=dist, n=number_words(state.lines, lg), unclear=unclear))
    else:
        parts.append(t["billed"])
    wants_bill = bool(_BILL_RE.search(norm(asked).lower()))
    if wants_bill:
        if state.total_rs is None:
            parts.append(t["bill_none"])
        elif state.stage == "billed":
            parts.append(t["bill_total"].format(rs=rupees_words(state.total_rs, lg)))
        else:
            parts.append(t["bill_estimate"].format(rs=rupees_words(state.total_rs, lg)))
    if state.delivers and (not wants_bill or state.stage == "billed"):
        key = "delivers" if state.stage == "billed" else "delivers_after"
        parts.append(t[key].format(dist=dist, rule=rule_words(state.delivers, lg)))
    if state.addons_waiting:
        parts.append(t["addons"].format(n=number_words(state.addons_waiting, lg)))
    return " ".join(parts)


# ----------------------------------------------------------------------------------------------- the two calls


def understand(ctx: Any, req: FollowUpRequest) -> FollowUpResult:
    chemist = ctx.ref.chemist(req.chemist_id)
    if chemist is None:
        raise NotFound("Chemist", req.chemist_id)
    lang = _lang(chemist.get("language"))
    item = latest_order(ctx.services, req.chemist_id, req.message_id)
    intent = classify(req.text)
    if item is None:
        return FollowUpResult(intent=intent, reply=_T[lang]["no_order"])
    state = order_state(ctx, item, lang)
    if intent == "status":
        return FollowUpResult(intent="status", reply=status_reply(state, req.text, lang), order=state)
    folded = fold_addons([dict(m) for m in ctx.services.inbox()])
    current = next((m for m in folded if m["id"] == item["id"]), item)
    parsed = current.get("parsed") or {}
    order_lines = [OrderLine.model_validate({k: v for k, v in ln.items() if k in OrderLine.model_fields})
                   for ln in parsed.get("lines", [])]
    if not order_lines and current.get("type") == "text" and current.get("text"):
        # Not opened by the clerk yet: read it in memory (not saved, so the order still shows as "received").
        order_lines = _read(ctx, chemist, current["text"])
    changes, problems = read_changes(ctx, chemist, req.text, order_lines, lang)
    if not changes:
        return FollowUpResult(intent="unclear" if not problems else "addon", reply=" ".join(problems), order=state,
                              problems=problems)
    after = state.stage == "billed"
    if after:
        # A billed order cannot shrink by voice: removals and lower counts go to the clerk as a request.
        for ch in changes:
            if ch.op == "set" and ch.qty_before is not None and ch.qty > ch.qty_before:
                ch.note = f"{ch.qty - ch.qty_before} more on top of the billed {ch.qty_before}"
    items = "; ".join(change_words(c, lang) for c in changes)
    key = "ask_billed" if after else "ask_open" if all(c.op == "add" for c in changes) else "ask_change"
    ask = _T[lang][key].format(items=items)
    if problems:
        ask = " ".join([*problems, ask])
    return FollowUpResult(intent="addon", reply=ask, changes=changes, after_billing=after, needs_confirm=True,
                          order=state, problems=problems)


def _mini_order_lines(ctx: Any, changes: list[Change]) -> tuple[list[OrderLine], list[str]]:
    """After billing: what can be billed as a new small order, and what the clerk has to handle by hand."""
    cat: Catalogue = ctx.catalogue
    lines: list[OrderLine] = []
    requests: list[str] = []
    for ch in changes:
        if ch.op == "add":
            line = OrderLine(raw_text=(ch.raw_text or ch.name)[:MAX_RAW_TEXT], sku_id=ch.sku_id, qty=max(1, ch.qty),
                             unit=ch.unit,
                             status=ch.status if ch.status in ("matched", "uncertain", "unknown") else "unknown",  # type: ignore[arg-type]
                             confidence=1.0 if ch.status == "matched" else 0.5, reason=ch.note or None)
            lines.append(cat.enrich(line) if ch.sku_id and cat.get(ch.sku_id) else line)
        elif ch.op == "set" and ch.qty_before is not None and ch.qty > ch.qty_before:
            extra = ch.qty - ch.qty_before
            line = OrderLine(raw_text=f"{ch.name[:MAX_RAW_TEXT - 20]} (+{extra})", sku_id=ch.sku_id,
                             qty=min(extra, MAX_LINE_QTY), unit=ch.unit,
                             status="matched" if ch.sku_id else "unknown", confidence=1.0 if ch.sku_id else 0.5,
                             reason=f"Count raised from {ch.qty_before} to {ch.qty} after billing")
            lines.append(cat.enrich(line) if ch.sku_id and cat.get(ch.sku_id) else line)
        elif ch.op == "remove":
            requests.append(f"Chemist asks to take {ch.name} off the billed order.")
        else:
            requests.append(f"Chemist asks to change {ch.name} from {ch.qty_before} to {ch.qty} on the billed order.")
    return lines, requests


def apply(ctx: Any, req: ApplyRequest) -> ApplyResult:
    """Store a confirmed change. Called only after the chemist said haan or tapped the confirm button."""
    chemist = ctx.ref.chemist(req.chemist_id)
    if chemist is None:
        raise NotFound("Chemist", req.chemist_id)
    lang = _lang(chemist.get("language"))
    item = latest_order(ctx.services, req.chemist_id, req.message_id)
    if item is None:
        raise BadRequest("There is no sent order to change. Send an order first.", code="no_order")
    for ch in req.changes:
        if ch.sku_id and ctx.catalogue.get(ch.sku_id) is None:
            raise BadRequest(f"'{ch.name}' is not on the distributor's list.", code="line_without_sku")
    after = item.get("status") == "approved"
    if not after and item.get("status") == "new":
        # Read the original now (same reader the clerk's screen uses) so the add-on shows merged into its lines.
        ctx.services.parse_order(None, item["id"], None, None)
    addon_id = new_id("msg")
    said = req.said.strip() or "; ".join(change_words(c, "en") for c in req.changes)
    msg: dict[str, Any] = {
        "id": addon_id, "chemist_id": req.chemist_id,
        "received_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "type": "text", "text": f"Added after billing: {said}" if after else said, "said": said, "media": None, "expected": None, "source": ADDON_SOURCE,
        "addon_of": item["id"], "after_billing": after, "changes": [c.model_dump() for c in req.changes],
    }
    with ctx.services._write_lock:
        ctx.store.add_message(msg)
        if after:
            lines, requests = _mini_order_lines(ctx, req.changes)
            parsed = ParsedOrder(message_id=addon_id, chemist_id=req.chemist_id, language=lang, transcript=said,
                                 lines=lines, notes=" ".join(["Added after billing.", *requests]),
                                 model="chemist add-on")
            ctx.store.save_parse(addon_id, parsed.model_dump())
    who = chemist.get("owner_first_name") or req.chemist_id
    ctx.store.add_audit(who, "order_addon", addon_id,
                        f"{chemist['shop_name']} changed a sent order by voice ({len(req.changes)} changes"
                        + (", after billing)." if after else ")."),
                        detail={"chemist_id": req.chemist_id, "order_message_id": item["id"], "after_billing": after})
    return ApplyResult(message_id=addon_id, order_message_id=item["id"], after_billing=after,
                       reply=_T[lang]["done_billed" if after else "done_open"])


# ---------------------------------------------------------------------------------------------------- the routes

router = APIRouter(prefix="/followup", tags=["orders"])


def _throttle(request: Request) -> None:
    """The same per-IP window api.py puts on /chemist/send (api.py imports this module, so it is restated here)."""
    c = request.app.state.ctx
    c.limiter.check(client_ip(request))


def _throttle_if_live(request: Request) -> None:
    """As for the other voice turns: offline the reading is cheap rules; with a key it can spend Gemini money."""
    if not request.app.state.ctx.gemini.offline:
        _throttle(request)


@router.post("/understand", response_model=FollowUpResult, dependencies=[Depends(_throttle_if_live)])
def followup_understand(request: Request, body: FollowUpRequest) -> FollowUpResult:
    """What the chemist said after sending: a status question (answered from the real order state) or a change
    (read back and waiting for "haan"). Nothing is stored."""
    return understand(request.app.state.ctx, body)


@router.post("/apply", response_model=ApplyResult, dependencies=[Depends(_throttle)])
def followup_apply(request: Request, body: ApplyRequest) -> ApplyResult:
    """Store a change the chemist confirmed. Before billing it shows on the original order; after billing it is a
    linked small order flagged 'added after billing'."""
    return apply(request.app.state.ctx, body)
