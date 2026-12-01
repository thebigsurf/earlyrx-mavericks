"""Dawa Samjho: the patient read-back at the chemist counter.

The chemist speaks or types each prescription line ("Augmentin 625 subah shaam khane ke baad paanch din"). Rules,
not a model, turn it into a schedule: medicine (matched to our catalogue with strict bands), time slots, amount,
food rule and days. Anything unclear becomes a question back to the chemist. Patient text comes only from the fixed
templates in `rx_templates.py`: doses are never machine-translated and nothing beyond the prescription is said.

The patient then says the schedule back in their own words. `score_teachback` scores time slots, food rule and days
(correct / partial / wrong / unclear), and `gate` runs first on everything the patient says, in a strict order:
emergency words (108) always win, then clinical-judgement questions (ask the doctor or chemist), then a medicine that
is not on this prescription, then "I didn't understand", then a bare "haan" (which never counts as a teach-back).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from .catalogue import Catalogue, normalise
from .spoken import to_latin, words_to_digits

Slot = Literal["morning", "afternoon", "evening", "night", "bedtime"]
Food = Literal["after", "before", "empty"]
SLOTS: tuple[Slot, ...] = ("morning", "afternoon", "evening", "night", "bedtime")

# Matching bands: sure only at 0.85+ with a 0.05 lead; 0.70-0.85 is "check" with options;
# below 0.70 the name is not guessed at all.
SURE = 0.85
LEAD = 0.05
FLOOR = 0.70

# Look-alike / sound-alike pairs seen at Indian counters. Either side always shows amber with both names.
LASA_PAIRS: tuple[tuple[str, str], ...] = (
    ("Pan 40", "Pan-D"), ("Pantop 40", "Pantop-D"), ("Glycomet 500", "Glycomet-GP 1"), ("Dolo 650", "Dolo 500"),
    ("Telma 40", "Telma-H"), ("Telma 40", "Telma-AM"), ("Losar 50", "Losar-H"), ("Amaryl 1", "Amaryl M 1"),
    ("Norflox 400", "Norflox-TZ"), ("Metrogyl 400", "Metolar XL 50"), ("Allegra 120", "Allegra 180"),
    ("Azee 500", "Azithral 500"), ("Montair-LC", "Levocet-M"), ("Calpol 650", "Calpol 500"),
)


class Option(BaseModel):
    label: str
    value: str


class Question(BaseModel):
    field: Literal["name", "when", "days", "amount"]
    ask: str
    ask_en: str
    options: list[Option] = Field(default_factory=list)


class RxLine(BaseModel):
    said: str
    name: str
    sku_id: str | None = None
    strength: str = ""
    form: str = ""
    match: Literal["sure", "check", "unknown"] = "unknown"
    name_options: list[str] = Field(default_factory=list)
    lasa: list[str] = Field(default_factory=list)
    amount: float | None = None
    amount_unit: str | None = None
    amount_assumed: bool = False
    slots: list[Slot] = Field(default_factory=list)
    as_needed: bool = False
    condition: Literal["fever", "pain", "needed"] | None = None
    max_per_day: int | None = Field(default=None, ge=1)
    food: Food | None = None
    days: int | None = Field(default=None, ge=1)  # "0 din" or a negative count is never read back to a patient
    days_unknown: bool = False
    ongoing: bool = False
    purpose: str | None = None
    questions: list[Question] = Field(default_factory=list)


# ----------------------------------------------------------------------------- text preparation

_DO_BEFORE = re.compile(r"\bdo\s+(?=(?:baar|bar|goli\w*|tablet\w*|tab|din|hafte|hafta|chammach|chamach|spoon\w*|ml|"
                        r"capsule\w*|vela|vel|divas|times|mahine|packet)\b)")
_HALF = {"aadhi": 0.5, "adhi": 0.5, "aadha": 0.5, "adha": 0.5, "half": 0.5, "ardhi": 0.5, "ardha": 0.5,
         "dedh": 1.5, "derh": 1.5, "did": 1.5, "dhai": 2.5, "adich": 2.5}
_WORD_NUM = {"once": "1 baar", "twice": "2 baar", "thrice": "3 baar"}


def prepare(text: str) -> str:
    """Spoken line -> lower-case Latin with digits: 'ऑगमेंटिन 625 सुबह शाम पांच दिन' -> 'ogmentin 625 subah sham 5 din'."""
    t = words_to_digits(text)
    t = to_latin(t).lower()
    t = re.sub(r"[,;:!?।|()\"']", " ", t)
    t = re.sub(r"(?<=\D)\.(?=\D|$)", " ", t)  # sentence dots, but keep 2.5
    t = _DO_BEFORE.sub("2 ", t)
    for w, rep in _WORD_NUM.items():
        t = re.sub(rf"\b{w}\b", rep, t)
    # spoken self-correction: "paanch nahi saat din", "5 din nahi 7 din" -> the number after the last "nahi" wins
    t = re.sub(r"\b\d+(?:\.\d+)?\s+(?:[a-z]+\s+)?(?:nahi|nahin|nai|not|no)\s+(?=\d)", "", t)
    return re.sub(r"\s+", " ", t).strip()


# ----------------------------------------------------------------------------- schedule extraction

_FOOD_PATTERNS: tuple[tuple[Food, re.Pattern[str]], ...] = (
    ("empty", re.compile(r"khali\s*pet|empty\s*stomach|upashi\s*poti|upashipoti|upashi\s*pot\w*|nihar\w*\s*muh\w*")),
    ("after", re.compile(r"khan[aeai]*\s*(?:ke|k)?\s*ba+de?\b|khana\s*kha\s*(?:ke|kar)|khana\s*khakar|khane\s*ke\s*pashchat|"
                         r"after\s*(?:food|meals?|eating|khana|lunch|dinner|breakfast)|jevan\w*\s*nantar|"
                         r"jevlyanantar|jevan\s*zalyavar|nashte\s*ke\s*ba+d|\bpc\b")),
    ("before", re.compile(r"khan[aeai]*\s*(?:se|ke)\s*p[ae]h?a?e?le\b|before\s*(?:food|meals?|eating|lunch|dinner|breakfast)|"
                          r"jevan\w*\s*(?:purvi|aadhi|adhi|aghodar)|nashte\s*se\s*p[ae]h?a?e?le|\bac\b")),
)
_BEDTIME = re.compile(r"sone?\s*(?:se|ke)\s*p[ae]h?a?e?le|sote\s*(?:samay|waqt|vakt)|bed\s*time|before\s*(?:sleep|bed)|"
                      r"\bhs\b|jhop\w*|sone\s*se\s*pahale")
_SLOT_WORDS: tuple[tuple[Slot, re.Pattern[str]], ...] = (
    ("morning", re.compile(r"\b(?:subah|subeh|subha|suba|morning|sakali|sakal|savere|savera|pratah)\b")),
    ("afternoon", re.compile(r"\b(?:dopahar|dopaher|dupahar|dopahr|dupari|dupar|afternoon|noon)\b")),
    ("evening", re.compile(r"\b(?:shaam|sham|shyam|evening|sandhyakali|sandhyakal|sandhya)\b")),
    ("night", re.compile(r"\b(?:raat|rat|ratri|raatri|night|ratree)\b")),
)
_DAILY = re.compile(r"\bdin\s*(?:mein|men|me|mai|bhar)\b|\bdaily\b|\ba\s*day\b|\bper\s*day\b|divsatun|\bdinbhar\b")
_SYMPTOM_IF = re.compile(r"\b([a-z]+)\s+(?:ho|hone\s*par|aaye|aane\s*par|lage|asel|ali|aali)\s+(?:to|tab|tar)\b")
_FREQ = re.compile(r"\b(\d+)\s*(?:baar|bar|times?|vela|vel|veli|velaa)\b")
_ABBREV = {"od": 1, "bd": 2, "bid": 2, "tds": 3, "tid": 3, "qid": 4}
_PATTERN = re.compile(r"\b(\d+(?:\.\d+)?|½)\s*-\s*(\d+(?:\.\d+)?|½)\s*-\s*(\d+(?:\.\d+)?|½)(?:\s*-\s*(\d+(?:\.\d+)?|½))?\b")
_PRN = re.compile(r"(?:bukhar|fever|taap|tap|jwar|bukhaar)\s*(?:ho|hone|aane|aaye|aye|ala|aala|asel|ki\s*halat)|"
                  r"if\s*(?:fever|pain)|when\s*(?:fever|pain)|jab\s*(?:bukhar|dard|bukhaar)|"
                  r"dard\s*(?:ho|hone|asel)|dukh\w*\s*(?:asel|tar)|zaru?rat|jaru?rat|jaroorat|zaroorat|garaj|"
                  r"\bsos\b|if\s*needed|when\s*needed|as\s*needed")
_MAX = re.compile(r"(\d+)\s*(?:baar|bar|times?|vela|vel)\s*(?:tak|se\s*zyada\s*nahi|se\s*jyada\s*nahi|paryant|max)|"
                  r"(?:up\s*to|upto|max(?:imum)?|zyada\s*se\s*zyada|jastit\s*jast)\s*(\d+)")
_AMOUNT = re.compile(r"(\d+(?:\.\d+)?|aadhi|adhi|aadha|adha|half|ardhi|ardha|dedh|derh|dhai)\s*"
                     r"(goli\w*|golya|tablet\w*|tab|capsule\w*|cap|ml|chammach\w*|chamach\w*|chamche|spoon\w*|puff\w*|"
                     r"drop\w*|boond\w*|themb\w*|sachet\w*|packet\w*|pudiya)\b")
_DAYS = re.compile(r"\b(\d+)\s*(?:din|dino|dinon|days?|divas|diwas|dives)\b(?!\s*(?:mein|mai|me|men|bhar|mai)\b)")
_WEEKS = re.compile(r"\b(\d+)\s*(?:hafte|hafta|haftey|weeks?|aathavde|aathavda|athavde|athavda)\b")
_MONTHS = re.compile(r"\b(\d+)\s*(?:mahina|mahine|months?|mahinya|mahinyan)\b")
_FRACTION_DAYS = re.compile(r"\b(\d+)\s*/\s*7\b")
_ONGOING = re.compile(r"lagatar|continue|hamesha|jab\s*tak\s*doctor|chalu\s*rakh|regular|lifelong|life\s*long|"
                      r"roz\s*(?:lena|leni|chalegi|chalega)|until\s*(?:review|doctor)|doctor\s*ke\s*kehne\s*tak|"
                      r"doctor\s*sangtil\s*toparyant|band\s*mat|kayam")
_UNIT_MAP = {"goli": "tablet", "golya": "tablet", "tablet": "tablet", "tab": "tablet", "capsule": "capsule",
             "cap": "capsule", "ml": "ml", "chammach": "spoon", "chamach": "spoon", "chamche": "spoon", "spoon": "spoon",
             "puff": "puff", "drop": "drop", "boond": "drop", "themb": "drop", "sachet": "sachet", "packet": "sachet",
             "pudiya": "sachet"}


def _unit(word: str) -> str:
    for k, v in _UNIT_MAP.items():
        if word.startswith(k):
            return v
    return "tablet"


def _num(token: str) -> float:
    if token in _HALF:
        return _HALF[token]
    if token == "½":
        return 0.5
    return float(token)


class Schedule(BaseModel):
    slots: list[Slot] = Field(default_factory=list)
    count: int | None = None
    food: Food | None = None
    foods: list[Food] = Field(default_factory=list)
    days: int | None = None
    ongoing: bool = False
    as_needed: bool = False
    condition: Literal["fever", "pain", "needed"] | None = None
    max_per_day: int | None = None
    amount: float | None = None
    amount_unit: str | None = None
    slots_from_count: bool = False
    first_index: int | None = None  # where the first schedule word starts (the name sits before it)


def _mark(sched: Schedule, start: int) -> None:
    if sched.first_index is None or start < sched.first_index:
        sched.first_index = start


def extract(t: str) -> Schedule:
    """Read time slots, frequency, food rule, amount, days and 'as needed' from prepared text."""
    s = Schedule()
    work = t
    foods: list[Food] = []
    for food, pat in _FOOD_PATTERNS:  # food first, so "sone se pehle" is never "before food"
        for m in pat.finditer(work):
            foods.append(food)
            _mark(s, m.start())
        work = pat.sub(lambda m: " " * len(m.group(0)), work)
    s.foods = list(dict.fromkeys(foods))
    s.food = s.foods[0] if len(s.foods) == 1 else None
    slots: list[Slot] = []
    m = _PATTERN.search(work)
    if m:
        _mark(s, m.start())
        names: tuple[Slot, ...] = ("morning", "afternoon", "night", "bedtime")
        vals = [g for g in m.groups()]
        nonzero = []
        for slot, v in zip(names, vals):
            if v is not None and _num(v) > 0:
                slots.append(slot)
                nonzero.append(_num(v))
        if nonzero and len(set(nonzero)) == 1:
            s.amount, s.amount_unit = nonzero[0], "tablet"
        work = work[: m.start()] + " " * (m.end() - m.start()) + work[m.end():]
    bm = _BEDTIME.search(work)
    if bm:
        _mark(s, bm.start())
        work = work[: bm.start()] + " " * (bm.end() - bm.start()) + work[bm.end():]
    for slot, pat in _SLOT_WORDS:
        sm = pat.search(work)
        if sm:
            _mark(s, sm.start())
            if slot not in slots:
                slots.append(slot)
    if bm:
        if "night" in slots:
            slots.remove("night")  # "raat ko sone se pehle" is one dose, at bedtime
        slots.append("bedtime")
    pm = _PRN.search(work)
    if pm:
        _mark(s, pm.start())
        s.as_needed = True
        said = pm.group(0)
        s.condition = ("fever" if re.search(r"bukha|fever|taap|tap|jwar", said)
                       else "pain" if re.search(r"dard|pain|dukh", said) else "needed")
    if not pm:
        sm2 = _SYMPTOM_IF.search(work)
        if sm2 and sm2.group(1) not in {"khana", "khane", "subah", "raat", "din"}:
            _mark(s, sm2.start())
            s.as_needed, s.condition = True, "needed"
    dm0 = _DAILY.search(work)
    if dm0:
        _mark(s, dm0.start())
    mx = _MAX.search(work)
    if mx:
        _mark(s, mx.start())
        s.max_per_day = int(mx.group(1) or mx.group(2)) or None
        work = work[: mx.start()] + " " * (mx.end() - mx.start()) + work[mx.end():]
    fm = _FREQ.search(work)
    if fm:
        _mark(s, fm.start())
        s.count = int(fm.group(1))
    for word in re.finditer(r"\b(od|bd|bid|tds|tid|qid)\b", work):
        _mark(s, word.start())
        s.count = _ABBREV[word.group(1)]
    am = _AMOUNT.search(work)
    if am:
        _mark(s, am.start())
        s.amount, s.amount_unit = _num(am.group(1)), _unit(am.group(2))
    for pat, mult in ((_DAYS, 1), (_WEEKS, 7), (_MONTHS, 30), (_FRACTION_DAYS, 1)):
        dm = pat.search(work)
        if dm:
            _mark(s, dm.start())
            s.days = int(dm.group(1)) * mult or None  # "0 din" is not a course length: left to be asked
            break
    om = _ONGOING.search(work)
    if om:
        _mark(s, om.start())
        s.ongoing = True
    if s.as_needed and not slots:
        s.count = None
    if not slots and s.count and not s.as_needed:
        s.slots_from_count = True
        slots = {1: [], 2: ["morning", "night"], 3: ["morning", "afternoon", "night"],
                 4: ["morning", "afternoon", "evening", "night"]}.get(s.count, [])  # type: ignore[assignment]
    s.slots = [x for x in SLOTS if x in slots]
    return s


# ----------------------------------------------------------------------------- medicine name

_PURPOSE_RULES: tuple[tuple[str, str], ...] = (
    (r"amoxicillin|azithromycin|cefixime|norfloxacin|ofloxacin|ciprofloxacin|metronidazole", "antibiotic"),
    (r"insulin|metformin|glimepiride|gliptin", "sugar"),
    (r"telmisartan|amlodipine|losartan|cilnidipine|bisoprolol|metoprolol", "bp"),
    (r"pantoprazole|omeprazole|rabeprazole|ranitidine|antacid", "acidity"),
    (r"oral rehydration", "fluids"),
    (r"ondansetron", "vomiting"),
    (r"phenylephrine", "cold"),
    (r"ambroxol|dextromethorphan|guaifenesin", "cough"),
    (r"cetirizine|fexofenadine|pheniramine|montelukast", "allergy"),
    (r"^paracetamol$", "fever_pain"),
    (r"ibuprofen|diclofenac|aceclofenac|mefenamic", "pain"),
)


def purpose_for(molecule: str) -> str | None:
    """A plain 'what it is for' key, only for molecules we have reviewed wording for; otherwise None (say nothing)."""
    mol = molecule.strip().lower()
    for pat, key in _PURPOSE_RULES:
        if re.search(pat, mol):
            return key
    return None


def _lasa(brand: str) -> list[str]:
    out = []
    for a, b in LASA_PAIRS:
        if brand == a:
            out.append(b)
        elif brand == b:
            out.append(a)
    return out


_NAME_NOISE = re.compile(r"\b(?:tab|tablet|tablets|cap|capsule|syrup|syp|ki|ka|ke|wali|wala|goli|dawa|dawai|le|lo|"
                         r"lena|leni|lijiye|dena|de|do|aur|and|then|phir|mg|ko|ek|1|roz|rozana|daily|din|har)\b")


def _forms_need_amount(form: str) -> Literal["solid", "liquid", "other"]:
    f = form.lower()
    if f in {"tablet", "capsule", "sachet"}:
        return "solid"
    if f in {"syrup", "suspension"}:
        return "liquid"
    return "other"


def _q_name(options: list[str], spoken: str) -> Question:
    opts = [Option(label=o, value=o) for o in options]
    opts.append(Option(label=f"Keep \"{spoken}\" as written", value=f"keep:{spoken}"))
    return Question(field="name", ask=f"Dawa ka naam pakka kijiye: {spoken}?", ask_en=f"Which medicine is \"{spoken}\"?",
                    options=opts)


def parse_line(said: str, catalogue: Catalogue) -> RxLine:
    t = prepare(said)
    sched = extract(t)
    name_part = t[: sched.first_index] if sched.first_index is not None else t
    name_part = re.sub(r"\s+", " ", _NAME_NOISE.sub(" ", name_part)).strip()
    line = RxLine(said=said.strip(), name=name_part.title() or said.strip())
    if name_part:
        ranked = catalogue.rank(name_part, limit=4)
        top = ranked[0] if ranked else None
        second = ranked[1].score if len(ranked) > 1 else 0.0
        brandish = top is not None and catalogue._names_a_brand(name_part, top)
        if top and brandish and (top.exact or (top.score >= SURE and top.score - second >= LEAD)):
            line.match = "sure"
        elif top and top.score >= FLOOR and brandish:
            line.match = "check"
            line.name_options = [catalogue.skus[c.sku_id].brand for c in ranked if c.score >= FLOOR][:3]
        if top and line.match != "unknown":
            sku = catalogue.skus[top.sku_id]
            line.sku_id, line.name, line.strength, line.form = sku.sku_id, sku.brand, sku.strength, sku.form
            line.purpose = purpose_for(sku.molecule)
            line.lasa = _lasa(sku.brand)
    line.slots = sched.slots
    line.food = sched.food
    line.as_needed = sched.as_needed
    line.condition = sched.condition
    line.max_per_day = sched.max_per_day if sched.as_needed else None
    line.days = sched.days
    line.ongoing = sched.ongoing
    line.amount, line.amount_unit = sched.amount, sched.amount_unit
    kind = _forms_need_amount(line.form)
    if line.amount is None and kind == "solid":
        line.amount, line.amount_unit, line.amount_assumed = 1, ("sachet" if line.form == "sachet" else
                                                                  "capsule" if line.form == "capsule" else "tablet"), True
    return check_line(line)


def check_line(line: RxLine) -> RxLine:
    """Recompute the questions for a line (after a parse or after the chemist answered one)."""
    qs: list[Question] = []
    if line.match == "unknown" and not line.name_options:
        if not line.said.lower().startswith("keep:"):
            qs.append(_q_name([], line.name))
    elif line.match == "check":
        qs.append(_q_name(line.name_options, line.name))
    if not line.slots and not line.as_needed:
        qs.append(Question(field="when", ask="Kab leni hai? Subah, dopahar, shaam ya raat?", ask_en="When should it be taken?",
                           options=[Option(label="Morning and night", value="morning,night"),
                                    Option(label="Morning, afternoon, night", value="morning,afternoon,night"),
                                    Option(label="Morning only", value="morning"),
                                    Option(label="Night only", value="night"),
                                    Option(label="Only when needed", value="as_needed")]))
    if line.days is None and not line.ongoing and not line.as_needed and not line.days_unknown:
        qs.append(Question(field="days", ask="Kitne din leni hai?", ask_en="For how many days?",
                           options=[Option(label=f"{d} days", value=str(d)) for d in (3, 5, 7, 10)] +
                           [Option(label="Every day, ongoing", value="ongoing"),
                            Option(label="Not written", value="unknown")]))
    if line.amount is None and _forms_need_amount(line.form) == "liquid":
        qs.append(Question(field="amount", ask="Ek baar mein kitna? ml boliye.", ask_en="How much each time?",
                           options=[Option(label=f"{v} ml", value=str(v)) for v in ("2.5", "5", "10")]))
    line.questions = qs
    return line


def answer_question(line: RxLine, field: str, value: str, catalogue: Catalogue) -> RxLine:
    """Apply a chemist's tap or spoken answer to one question on a line."""
    v = value.strip()
    if field == "name":
        if v.startswith("keep:"):
            line.name, line.match, line.name_options = v[5:].strip() or line.name, "sure", []
            line.sku_id, line.purpose, line.lasa = None, None, []
        else:
            sku = next((s for s in catalogue.skus.values() if s.brand.lower() == v.lower()), None)
            if sku is None:
                ranked = catalogue.rank(prepare(v), limit=1)
                sku = catalogue.skus[ranked[0].sku_id] if ranked and ranked[0].score >= SURE else None
            if sku is not None:
                line.sku_id, line.name, line.strength, line.form = sku.sku_id, sku.brand, sku.strength, sku.form
                line.purpose, line.lasa, line.match, line.name_options = purpose_for(sku.molecule), _lasa(sku.brand), "sure", []
                if line.amount is None and _forms_need_amount(sku.form) == "solid":
                    line.amount, line.amount_unit, line.amount_assumed = 1, "tablet", True
    elif field == "when":
        if v == "as_needed":
            line.as_needed, line.condition, line.slots = True, line.condition or "needed", []
        else:
            parts = [p.strip() for p in v.split(",") if p.strip() in SLOTS]
            if not parts:
                parts = extract(prepare(v)).slots
            line.slots = [s for s in SLOTS if s in parts]  # type: ignore[misc]
    elif field == "days":
        if v == "ongoing":
            line.ongoing = True
        elif v == "unknown":
            line.days_unknown = True
        else:
            sched = extract(prepare(v if re.search(r"[a-zA-Zऀ-ॿ]", v) and not v.isdigit() else f"{v} din"))
            if sched.days is None:
                digits = re.findall(r"\d+", words_to_digits(v))
                sched.days = (int(digits[0]) or None) if digits else None
            line.days = sched.days
            line.ongoing = sched.ongoing or line.ongoing
    elif field == "amount":
        nums = re.findall(r"\d+(?:\.\d+)?", words_to_digits(v))
        if nums:
            line.amount, line.amount_unit, line.amount_assumed = float(nums[0]), "ml", False
    return check_line(line)


def split_lines(text: str) -> list[str]:
    """One prescription line per newline, semicolon or ' | '. A spoken line is one medicine."""
    return [p.strip() for p in re.split(r"[\n;|]+", text) if p.strip()]


# ----------------------------------------------------------------------------- the patient's answer

Verdict = Literal["correct", "partial", "wrong", "unclear"]
PartState = Literal["ok", "wrong", "missing"]


class Part(BaseModel):
    key: str          # "morning", "night", "food", "days", "as_needed"...
    state: PartState


class TeachbackScore(BaseModel):
    verdict: Verdict
    parts: list[Part]
    said_days: int | None = None
    days_needs_check: bool = False


def score_teachback(line: RxLine, sched: Schedule, confirmed_days: int | None = None) -> TeachbackScore:
    """Compare what the patient said back with the prescription line, part by part."""
    parts: list[Part] = []
    if line.as_needed:
        parts.append(Part(key="as_needed", state="ok" if sched.as_needed else ("wrong" if sched.slots else "missing")))
    else:
        expected = set(line.slots)
        said = set() if sched.slots_from_count else set(sched.slots)
        # "shaam" and "raat" are both the evening dose at an Indian counter: one for the other is not a miss.
        for a, b in (("evening", "night"), ("night", "evening")):
            if a in expected and b not in expected and b in said and a not in said:
                said = (said - {b}) | {a}
        if said:
            for slot in line.slots:
                parts.append(Part(key=slot, state="ok" if slot in said else "wrong"))
            for extra in [x for x in SLOTS if x in said - expected]:
                parts.append(Part(key=f"extra_{extra}", state="wrong"))
        elif sched.count is not None:
            state: PartState = "ok" if sched.count == len(expected) else "wrong"
            for slot in line.slots:
                parts.append(Part(key=slot, state=state))
        else:
            for slot in line.slots:
                parts.append(Part(key=slot, state="missing"))
    if line.food:
        if len(sched.foods) > 1:
            parts.append(Part(key="food", state="missing"))  # two different food answers: unclear, not wrong
        elif sched.food is None:
            parts.append(Part(key="food", state="missing"))
        else:
            parts.append(Part(key="food", state="ok" if sched.food == line.food else "wrong"))
    days_check = False
    said_days = sched.days
    if line.days is not None and not line.as_needed:
        if said_days is None:
            parts.append(Part(key="days", state="missing"))
        elif said_days == line.days:
            parts.append(Part(key="days", state="ok"))
        elif confirmed_days is not None and confirmed_days == said_days:
            parts.append(Part(key="days", state="wrong"))
        else:
            days_check = True  # a misheard number is read back before it can count as a mistake
            parts.append(Part(key="days", state="missing"))
    elif line.ongoing:
        parts.append(Part(key="days", state="ok" if sched.ongoing else "missing"))
    states = [p.state for p in parts]
    if not parts or all(s == "missing" for s in states):
        verdict: Verdict = "unclear"
    elif all(s == "ok" for s in states):
        verdict = "correct"
    elif "ok" in states:
        verdict = "partial"
    else:
        verdict = "wrong"
    return TeachbackScore(verdict=verdict, parts=parts, said_days=said_days, days_needs_check=days_check)


def best_of(line: RxLine, alternatives: list[str], confirmed_days: int | None = None) -> tuple[str, TeachbackScore]:
    """Recognisers return a few guesses; a right answer in any of them passes without a 'did you say?'."""
    rank = {"correct": 3, "partial": 2, "wrong": 1, "unclear": 0}
    best: tuple[str, TeachbackScore] | None = None
    for alt in alternatives:
        if not alt.strip():
            continue
        score = score_teachback(line, extract(prepare(alt)), confirmed_days)
        key = (rank[score.verdict], sum(p.state == "ok" for p in score.parts))
        if best is None or key > (rank[best[1].verdict], sum(p.state == "ok" for p in best[1].parts)):
            best = (alt, score)
    if best is None:
        return "", TeachbackScore(verdict="unclear", parts=[])
    return best


# ----------------------------------------------------------------------------- the safety gate

GateKind = Literal["silence", "emergency", "clinical", "not_in_plan", "confused", "only_yes"]

_EMERGENCY_LATIN = re.compile(
    r"saa?ns?\s*(?:nahi|nahin|nai|ruk|phool|ful|lene\s*m\w*\s*(?:dikkat|taklif|taklee?f|problem|pareshani))|"
    r"\bbehosh|s[ie]+ne?\s*m\w*\s*dard|chhati\s*m\w*\s*dard|chest\s*pain|can'?t\s*breathe|cannot\s*breathe|"
    r"not\s*breathing|unconscious|faint(?:ed|ing)|\bfits?\b|\bdaura\b|khoon\s*ki\s*ulti|vomiting\s*blood|"
    r"hont\s*neele|suicide|\bzeher\b|\bpoison|overdose|shwas\s*gheta|beshuddh|chhatit\s*(?:dukh|dard)|"
    r"bolna\s*band|muh\s*tedha|lakwa|paralys")
_EMERGENCY_DEV = ("सांस नहीं", "साँस नहीं", "सांस लेने में", "साँस लेने में", "सांस फूल", "साँस फूल", "बेहोश", "सीने में दर्द",
                  "छाती में दर्द", "श्वास घेता येत नाही", "श्वास लागत", "बेशुद्ध", "छातीत दुख", "छातीत दुखत", "खून की उल्टी",
                  "दौरा", "जहर", "ज़हर")
_CLINICAL_LATIN = re.compile(
    r"band?h?\s*kar\s*(?:du|doon|dun|sakt\w*|de\b|dein|di\s*to)|chhod\s*(?:du|doon|de|dein|sakta|sakti|skta)|"
    r"(?:can|should)\s*i\s*stop|stop\s*kar\s*(?:du|doon|sakt\w*)|"
    r"\bskip\b|bhool\s*(?:gaya|gayi|gai|jaun|jaye|jaaye)|miss\s*ho|chhoot\s*ga|na\s*loon|nahi\s*li\s*to|visarl|"
    r"\bdouble\b|dugni|dugna|2\s*goli\w*\s*(?:ek|1)\s*saath|(?:ek|1)\s*saath\s*2|zyada\s*le|jyada\s*le|extra\s*(?:goli|dose)|jast\s*ghe|"
    r"\bsharab|\bdaa?ru\b|alcohol|\bbeer\b|whisky|\bwine\b|\bpeg\b|liquor|"
    r"pregnan|garbh|pet\s*se\s*hu|breast\s*feed|doodh\s*pila|stanpan|garodar|"
    r"side\s*effect|reaction|nuksa+n|chakkar|khujli|\brash\b|allergy\s*ho|neend\s*aa|sujan|"
    r"(?:dusri|doosri|dusre|doosre|aur\s*koi|other|baki)\s*(?:dawa|dawai|davai|medicine|goli|tablet|aushadh)|"
    r"saath\s*m\w*\s*(?:le|kha)|together\s*with|"
    r"substitute|badle\s*m\w*|ki\s*jagah|instead|sasti|sasta|generic|dusri\s*company|"
    r"kam\s*kar\s*(?:du|doon|sakt)|aadhi\s*kar|half\s*kar|dose\s*badh")
_CLINICAL_DEV = ("बंद कर दूं", "बंद कर दूँ", "बंद कर सकत", "छोड़ द", "छोड़ सकत", "शराब", "दारू", "गर्भ", "प्रेग्नें", "दूध पिला", "गरोदर", "स्तनपान",
                 "साइड इफेक्ट", "चक्कर", "खुजली", "नुकसान", "दूसरी दवा", "दुसरे औषध", "डबल", "भूल गय")
_CONFUSED = re.compile(r"samajh?\s*(?:nahi|nahin|nai|na)\s*a+ya|samjha?\s*(?:nahi|nahin|nai)|nahi\s*samjh|"
                       r"phir\s*se\s*(?:bol|bata|samjha)|dobara|didn'?t\s*understand|did\s*not\s*understand|"
                       r"\brepeat\b|once\s*again|samajl\w*\s*nahi|kalal\w*\s*nahi|punha\s*sang")
_CONFUSED_DEV = ("समझ नहीं", "समझा नहीं", "नहीं समझ", "फिर से", "दोबारा", "समजलं नाही", "समजले नाही", "कळलं नाही",
                 "कळले नाही", "पुन्हा सांगा")
_YES_WORDS = frozenset({
    "haan", "han", "haa", "ha", "haanji", "ji", "theek", "thik", "hai", "samajh", "samjh", "samaj", "gaya", "gayi",
    "gai", "ok", "okay", "yes", "yeah", "ho", "hoy", "bara", "barr", "accha", "achha", "acha", "hmm", "sahi", "right",
    "samajla", "samajle", "samjala", "sir", "madam", "got", "it", "understood", "mala", "kalla", "kalala", "aa"})


class GateResult(BaseModel):
    kind: GateKind
    medicine: str | None = None


def named_medicines(text: str, catalogue: Catalogue) -> set[str]:
    """sku_ids whose exact catalogue name or alias appears in the sentence (1-3 word windows; no fuzzy guessing)."""
    words = normalise(prepare(text)).split()
    found: set[str] = set()
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            chunk = " ".join(words[i: i + n])
            if len(chunk) < 3 or chunk.isdigit():
                continue
            ids = catalogue._exact.get(chunk)
            if ids:
                found |= ids
    return found


def gate(text: str, plan_sku_ids: set[str], catalogue: Catalogue) -> GateResult | None:
    """Strict order: silence, emergency (108), clinical judgement, not on this prescription, confused, bare yes."""
    raw = (text or "").strip()
    if not raw:
        return GateResult(kind="silence")
    latin = prepare(raw)
    if _EMERGENCY_LATIN.search(latin) or any(w in raw for w in _EMERGENCY_DEV):
        return GateResult(kind="emergency")
    if _CLINICAL_LATIN.search(latin) or any(w in raw for w in _CLINICAL_DEV):
        return GateResult(kind="clinical")
    others = named_medicines(raw, catalogue) - plan_sku_ids
    if others and not (named_medicines(raw, catalogue) & plan_sku_ids):
        sku = catalogue.skus[sorted(others)[0]]
        return GateResult(kind="not_in_plan", medicine=sku.brand)
    if _CONFUSED.search(latin) or any(w in raw for w in _CONFUSED_DEV):
        return GateResult(kind="confused")
    words = latin.split()
    if words and all(w in _YES_WORDS for w in words):
        return GateResult(kind="only_yes")
    return None
