"""Refill reminders for a shop's regular BP and diabetes patients, kept by voice.

A neighbourhood chemist already knows who comes every month for Glycomet or Telma; what slips is the day a patient
runs out and doesn't come back. EarlyRx keeps that register for the shop, spoken in as it would be said at the counter
("Sharma ji, Glycomet 500, do patta har mahine", "Sharma ji ne le liya"), works out who is due, drafts the reminder in
the patient's language, and tells the shop what the week's refills need on the shelf.

Two choices worth stating:

- The register stays with the shop. A patient's label never goes to the distributor or into the outbreak signal; the
  stock order for the week's refills carries only items and quantities.
- BP and diabetes orders are the yardstick the outbreak signal divides by (see signal.py, "Chronic"). Refills for
  patients who had already lapsed only come back because EarlyRx reminded them, so those units are recorded as
  prompted and left out of the signal, the same rule as the reorder's alert extra. Refills that were due anyway are
  ordinary demand and stay in.

The register is seeded per shop from its own chronic ordering with simulated patients, labelled as such; anything the
chemist adds or marks is real for the demo.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from .catalogue import Catalogue
from .expiry import Lot, pace
from .models import RefillPatient, RefillReport, RefillStatus, RefillStock
from .spoken import NUMBER_WORDS, english_compounds

EVERY_DAYS = 30
LAPSED_AFTER = 7  # overdue by more than this: the patient has likely gone elsewhere or stopped
DUE_WITHIN = 2
SOON_WITHIN = 7
MAX_SEEDED = 10
SIM_NOTE = ("Simulated patients, seeded from this shop's own BP and diabetes ordering; patients you add are kept. "
            "Names stay in this shop's register, never in a distributor message, the audit log or the outbreak signal, "
            "and reminders are not really sent.")
LABELS = ("Sharma ji", "Patil kaka", "Khan sahab", "D'Souza aunty", "Iyer ji", "Shaikh bhai", "Gupta ji", "More tai",
          "Pawar kaka", "Fernandes uncle", "Joshi ji", "Kulkarni aunty", "Ansari sahab", "Desai ji", "Naik kaka",
          "Pillai aunty")
UNIT_HI = {"strip": "patta", "box": "dabba"}
UNIT_MR = {"strip": "patta", "box": "khoka"}


@dataclass(frozen=True)
class Patient:
    patient_id: str
    label: str
    sku_id: str
    qty: int
    every_days: int
    last_bought: date
    lang: str
    simulated: bool = True
    reminded_on: date | None = None
    stopped: bool = False


def _h(*parts: str) -> int:
    return zlib.crc32("|".join(parts).encode())


def seed(chemist: dict[str, Any], catalogue: Catalogue, delivered: dict[str, list[Lot]], today: date,
         is_chronic: Callable[[str], bool]) -> list[Patient]:
    """A few regular patients per chronic item the shop orders steadily, deterministic per shop."""
    cid = chemist["chemist_id"]
    used: set[str] = set()
    out: list[Patient] = []
    for sku_id, lots in sorted(delivered.items()):
        sku = catalogue.get(sku_id)
        if sku is None or not is_chronic(sku.group) or len(lots) < 3:
            continue
        p = pace(lots, today)
        if p.dormant:
            continue
        n = min(3, max(1, round(p.rate * 30 / 4)))
        for i in range(n):
            h = _h(cid, sku_id, str(i))
            start = (h >> 8) % len(LABELS)
            label = next(LABELS[(start + k) % len(LABELS)] for k in range(len(LABELS))
                         if LABELS[(start + k) % len(LABELS)] not in used)
            used.add(label)
            out.append(Patient(f"{cid}-{sku_id}-{i}", label, sku_id, 1 + h % 3, EVERY_DAYS,
                               today - timedelta(days=(h >> 4) % 44), chemist.get("language") or "hi"))
            if len(used) == len(LABELS):
                return out[:MAX_SEEDED]
    return out[:MAX_SEEDED]


def replay(patients: list[Patient], events: Iterable[dict[str, Any]], chemist_id: str) -> list[Patient]:
    """The register as the shop left it: seeded patients, then what the chemist added and marked, in order."""
    by_id = {p.patient_id: p for p in patients}
    for e in events:
        if e.get("chemist_id") != chemist_id:
            continue
        kind, pid = e.get("kind"), str(e.get("patient_id", ""))
        day = date.fromisoformat(str(e.get("day")))
        if kind == "add":
            by_id[pid] = Patient(pid, str(e["label"]), str(e["sku_id"]), int(e["qty"]), int(e["every_days"]), day,
                                 str(e.get("lang") or "hi"), simulated=False)
        elif pid in by_id:
            p = by_id[pid]
            if kind == "bought":
                by_id[pid] = replace(p, last_bought=day, reminded_on=None)
            elif kind == "remind":
                by_id[pid] = replace(p, reminded_on=day)
            elif kind == "stop":
                by_id[pid] = replace(p, stopped=True)
            elif kind == "resume":
                by_id[pid] = replace(p, stopped=False)
    return list(by_id.values())


def status(p: Patient, today: date) -> tuple[RefillStatus, date, int]:
    due = p.last_bought + timedelta(days=p.every_days)
    d = (due - today).days
    if p.stopped:
        return "stopped", due, d
    if d < -LAPSED_AFTER:
        return "lapsed", due, d
    if d <= DUE_WITHIN:
        return "due", due, d
    return ("soon" if d <= SOON_WITHIN else "ok"), due, d


def _day(d: date) -> str:
    return f"{d.day} {d:%b}"


def unit_word(unit: str, qty: int, lang: str) -> str:
    if lang == "hi":
        return UNIT_HI.get(unit, unit)
    if lang == "mr":
        return UNIT_MR.get(unit, unit)
    return unit if qty == 1 else (f"{unit}es" if unit.endswith(("x", "ch", "sh", "s")) else f"{unit}s")


def every_words(days: int, lang: str) -> str:
    if lang == "en":
        return "month" if days == 30 else "week" if days == 7 else f"{days} days"
    if lang == "mr":
        return "mahinyala" if days == 30 else "aathavdyala" if days == 7 else f"{days} divsanni"
    return "mahine" if days == 30 else "hafte" if days == 7 else f"{days} din"


def reminder(p: Patient, brand: str, unit: str, shop: str, st: RefillStatus, due: date, today: date) -> str:
    """The message to the patient, in their language, from the shop. It never tells anyone to start or stop a
    medicine; for a lapsed patient it leaves room for a doctor's change."""
    u, d = unit_word(unit, p.qty, p.lang), _day(due)
    name = greeting(p.label)
    gone = due < today
    if p.lang == "en":
        if st == "lapsed":
            return (f"Hello {name}, your {brand} ran out around {d}. You can pick it up at {shop}. "
                    "If your doctor changed it, just let us know.")
        return (f"Hello {name}, your {brand} ({p.qty} {u}) {'ran out on' if gone else 'runs out on'} {d}. "
                f"You can pick it up at {shop}.")
    if p.lang == "mr":
        if st == "lapsed":
            return (f"Namaskar {name}, tumchi {brand} {d} la samapli. {shop} madhe milel. "
                    "Doctoranni aushadh badalla asel tar sanga.")
        return (f"Namaskar {name}, tumchi {brand} ({p.qty} {u}) {d} {'la samapli' if gone else 'paryant purel'}. "
                f"{shop} madhe milel.")
    if st == "lapsed":
        return (f"Namaste {name}, aapki {brand} {d} ko khatam ho gayi thi. {shop} mein mil jayegi. "
                "Doctor ne dawai badli ho to bata dijiye.")
    return (f"Namaste {name}, aapki {brand} ({p.qty} {u}) {d} {'ko khatam ho gayi' if gone else 'tak chalegi'}. "
            f"{shop} mein mil jayegi, aakar le jaiye.")


def report(chemist: dict[str, Any], catalogue: Catalogue, patients: list[Patient], today: date) -> RefillReport:
    shop = chemist.get("shop_name", "")
    order: dict[str, int] = {"lapsed": 0, "due": 1, "soon": 2, "ok": 3, "stopped": 4}
    rows: list[RefillPatient] = []
    stock: dict[str, RefillStock] = {}
    for p in patients:
        sku = catalogue.get(p.sku_id)
        if sku is None:
            continue
        st, due, d = status(p, today)
        rows.append(RefillPatient(
            patient_id=p.patient_id, label=p.label, sku_id=p.sku_id, brand=sku.brand, unit=sku.unit, group=sku.group,
            qty=p.qty, every_days=p.every_days, last_bought=p.last_bought.isoformat(), due_on=due.isoformat(),
            days_to_due=d, status=st, reminded_on=p.reminded_on.isoformat() if p.reminded_on else "", lang=p.lang,
            message=reminder(p, sku.brand, sku.unit, shop, st, due, today), simulated=p.simulated,
        ))
        if st in ("lapsed", "due", "soon"):
            s = stock.get(p.sku_id) or RefillStock(sku_id=p.sku_id, brand=sku.brand, unit=sku.unit, qty=0,
                                                   patients=0, lapsed_qty=0)
            stock[p.sku_id] = s.model_copy(update={"qty": s.qty + p.qty, "patients": s.patients + 1,
                                                   "lapsed_qty": s.lapsed_qty + (p.qty if st == "lapsed" else 0)})
    rows.sort(key=lambda r: (order[r.status], r.days_to_due, r.label))
    return RefillReport(chemist_id=chemist["chemist_id"], today=today.isoformat(), shop=shop, patients=rows,
                        stock=sorted(stock.values(), key=lambda s: (-s.qty, s.brand)), note=SIM_NOTE)


# ------------------------------------------------------------------------------------------------ spoken commands

BOUGHT = re.compile(r"(le\s+(liya|liye|li|gaye|gayi|gaya|gye)\b|aa\s+(gaye|gayi|gaya|gye)\b|\bbought\b|\btook\b|"
                    r"picked\s+up|ले\s+(लिया|लिए|ली|गए|गई|गये)|आ\s+(गए|गई|गये)|घेतल)", re.IGNORECASE)
STOP = re.compile(r"(band\s+kar|\bstop\b|chhod|chod\s+d|nahi\s+lenge|बंद|छोड़|बंद\s+करा)", re.IGNORECASE)
REMIND = re.compile(r"(yaad\s+dila|\bremind\b|message\s+bhej|याद\s+दिला|आठवण)", re.IGNORECASE)
WEEK = re.compile(r"(har\s+hafte|every\s+week|weekly|हर\s+हफ्ते|हर\s+हफ़्ते|दर\s+आठवड)", re.IGNORECASE)
DAYS = re.compile(r"(-?\d+(?:\.\d+)?|[a-z\u0900-\u097f]+)\s*(din|days?|दिन|दिवस|hafte|hafton|weeks?|हफ्ते|हफ़्ते|आठवडे|mahine|mahino|months?|महीने|महिने)(?![\w\u0900-\u097f])",
                  re.IGNORECASE)
PER_UNIT = {"din": 1, "day": 1, "days": 1, "दिन": 1, "दिवस": 1, "hafte": 7, "hafton": 7, "week": 7, "weeks": 7,
            "हफ्ते": 7, "हफ़्ते": 7, "आठवडे": 7, "mahine": 30, "mahino": 30, "month": 30, "months": 30, "महीने": 30,
            "महिने": 30}
COUNT_WORDS = {**NUMBER_WORDS, "don": 2, "tin": 3}
SINGLE_INTERVAL = {"a", "per", "every", "har", "हर", "दर"}
# Said about the patient, not to them: kept on the register, left out of the message the patient gets.
CONDITION_WORDS = {"diabetes", "diabetic", "sugar", "bp", "wali", "wale", "wala", "waali", "waale", "heart", "thyroid",
                   "patient", "mareez", "मरीज़", "मरीज", "शुगर", "वाली", "वाले", "वाला"}
FILLER = re.compile(r"[\s,.:;!?-]+$|\s+(ka|ki|ke|ko|को|का|की|के|ला|चा|ची|चे|for)$", re.IGNORECASE)


def find_patient(text: str, patients: list[Patient]) -> Patient | None:
    """The patient the chemist named: the full label, or its first word ("Sharma") when only one label fits. A label
    with two medicines is narrowed by the brand said, else the one due soonest."""
    low = text.lower()

    def said(label: str) -> bool:  # whole words, so "Shaikh" is not found inside "Shaikh bhai"
        return re.search(rf"(?<!\w){re.escape(label.lower())}(?!\w)", low) is not None

    hits = [p for p in patients if said(p.label)]
    if hits:
        longest = max(len(p.label) for p in hits)
        hits = [p for p in hits if len(p.label) == longest]
    else:
        hits = [p for p in patients if said(p.label.split()[0])]
    if not hits or len({p.label for p in hits}) > 1:
        return None
    return min(hits, key=lambda p: (p.stopped, p.last_bought + timedelta(days=p.every_days), p.patient_id))


def narrow(p: Patient | None, patients: list[Patient], text: str, brand_of: Callable[[str], str]) -> Patient | None:
    """Among the named patient's medicines, the one whose brand was said, if any."""
    if p is None:
        return None
    low = text.lower()
    said = [x for x in patients if x.label.lower() == p.label.lower() and brand_of(x.sku_id).lower() in low]
    if not said:
        return p
    active = [x for x in said if not x.stopped]
    return active[0] if len(active) == 1 else None


def intent(text: str) -> str:
    if STOP.search(text):
        return "stop"
    if REMIND.search(text):
        return "remind"
    if BOUGHT.search(text):
        return "bought"
    return "add"


def every_from(text: str) -> int | None:
    """Resolve the refill interval separately from a dose's 'per day'."""
    dose = daily_dose(text)
    if DAILY.search(text) and DOSE.search(text) and dose is None:
        return None  # an unusable dose cannot double as a pack count
    intervals: set[int] = set()
    for m in DAYS.finditer(english_compounds(text)):
        word, per = m.group(1).lower(), PER_UNIT[m.group(2).lower()]
        if dose is not None and per == 1 and word in SINGLE_INTERVAL:
            continue
        if word in SINGLE_INTERVAL:
            n = 1
        else:
            n = int(word) if re.fullmatch(r"-?\d+", word) else COUNT_WORDS.get(word)
        if n is None or not 1 <= n * per <= 120:
            return None
        intervals.add(n * per)
    if WEEK.search(text):
        intervals.add(7)
    return next(iter(intervals), EVERY_DAYS) if len(intervals) <= 1 else None


# "roz do goli", "subah shaam ek goli", "2 tablets a day": a daily dose, not strips a month. Converted to strips for the
# refill interval from the pack size, and read back with the dose so the chemist can check the sum.
DAILY = re.compile(r"(?<!\w)(roz|rozana|roj|daily|har\s+din|every\s+day|per\s+day|a\s+day|din\s+(?:mein|me|bhar)|"
                   r"subah\s+shaam|subah|shaam|raat|morning|night|twice|thrice|baar|times|रोज़?|रोजाना|दररोज|रोज|"
                   r"सुबह|शाम|रात|बार|दिवसातून|सकाळ|संध्याकाळ)(?!\w)", re.IGNORECASE)
DOSE = re.compile(r"(?<!\w)(-?\d+(?:\.\d+)?|[a-z\u0900-\u097f]+)\s*(?:goli|goliyan|goliyaan|tablets?|tabs?|capsules?|caps?|"
                  r"गोली|गोलियां|गोळी|गोळ्या)(?!\w)", re.IGNORECASE)
TWICE = re.compile(r"(subah\s+(?:aur\s+)?shaam|subah\s+(?:aur\s+)?raat|morning\s+and\s+(?:night|evening)|twice|do\s+baar|"
                   r"2\s+baar|2\s+times|two\s+times|सुबह\s+(?:और\s+)?शाम|दो\s+बार|दोन\s+वेळा|सकाळ\s+संध्याकाळ)", re.IGNORECASE)
THRICE = re.compile(r"(thrice|teen\s+baar|3\s+baar|3\s+times|three\s+times|तीन\s+बार|तीन\s+वेळा)", re.IGNORECASE)


def daily_dose(text: str) -> int | None:
    """Tablets a day when a daily dose was said ("roz do goli" gives 2, "subah shaam ek goli" 2), else None."""
    if not DAILY.search(text):
        return None
    doses = list(DOSE.finditer(text))
    if len(doses) != 1:
        return None
    word = doses[0].group(1).lower()
    n = int(word) if word.isdigit() else COUNT_WORDS.get(word)
    if not n:
        return None
    times = 3 if THRICE.search(text) else 2 if TWICE.search(text) else 1
    return n * times if 1 <= n * times <= 12 else None


def strips_for_interval(per_day: int, pack: str, days: int) -> int | None:
    """Whole packs needed to cover the stated interval, rounded up."""
    m = re.search(r"(\d+)\s*(?:tablet|capsule|tab|cap)", pack.lower())
    if not m or int(m.group(1)) <= 0:
        return None
    return -(-per_day * days // int(m.group(1)))


def greeting(label: str) -> str:
    """How the message addresses the patient: the label without what the chemist said about their condition."""
    kept = [w for w in label.split() if w.lower().strip(",.") not in CONDITION_WORDS]
    return " ".join(kept) or label


def label_before(text: str, raw: str) -> str:
    """The patient's label: what was said before the medicine ("Sharma ji, Glycomet 500 ..." gives "Sharma ji")."""
    i = text.lower().find(raw.lower()) if raw else -1
    head = text[:i] if i > 0 else ""
    while True:
        cleaned = FILLER.sub("", head.strip())
        if cleaned == head.strip():
            break
        head = cleaned
    head = head.strip()
    if not head or len(head) > 40 or any(ch.isdigit() for ch in head):
        return ""
    return " ".join(w if not w.islower() or not w.isascii() else w.capitalize() if k == 0 else w
                    for k, w in enumerate(head.split()))


def reply(action: str, lang: str, p: Patient | None = None, brand: str = "", unit: str = "",
          due: date | None = None, per_day: int | None = None) -> str:
    if p is None or action == "unclear":
        return {"en": "Which patient? Say their name and medicine, like “Sharma ji, Glycomet 500, two strips a month”.",
                "mr": "Konta patient? Nav ani aushadh sanga, jase “Sharma ji, Glycomet 500, don patta mahinyala”."}.get(
            lang, "Kaun se mareez? Naam aur dawai boliye, jaise “Sharma ji, Glycomet 500, do patta har mahine”.")
    u, d = unit_word(unit, p.qty, lang), _day(due) if due else ""
    if action == "check":
        dose = ({"en": f" ({per_day} a day)", "mr": f" (roj {per_day} goli)"}.get(lang, f" (roz {per_day} goli)")
                if per_day else "")
        return {"en": f"Add this? {p.label}: {brand}, {p.qty} {u} every {every_words(p.every_days, 'en')}{dose}.",
                "mr": f"He jodu ka? {p.label}, {brand}, {p.qty} {u} {every_words(p.every_days, 'mr')}{dose}."}.get(
            lang, f"Ye jodun? {p.label}, {brand}, {p.qty} {u} har {every_words(p.every_days, 'hi')}{dose}.")
    if action == "add":
        dose = ({"en": f" ({per_day} a day)", "mr": f" (roj {per_day} goli)"}.get(lang, f" (roz {per_day} goli)")
                if per_day else "")
        return {"en": f"Added {p.label}: {brand}, {p.qty} {u} every {every_words(p.every_days, 'en')}{dose}.",
                "mr": f"Jodla: {p.label}, {brand}, {p.qty} {u} {every_words(p.every_days, 'mr')}{dose}."}.get(
            lang, f"Jod diya: {p.label}, {brand}, {p.qty} {u} har {every_words(p.every_days, 'hi')}{dose}.")
    if action == "bought":
        return {"en": f"Noted. I'll remind {p.label} about {brand} on {d}.",
                "mr": f"Nond keli. {p.label} yanna {brand} sathi {d} la aathavan karun deil."}.get(
            lang, f"Theek hai, {p.label} ko {brand} ke liye {d} ko yaad dilaunga.")
    if action == "remind":
        return {"en": f"Marked {p.label} as reminded. In this demo nothing is really sent.",
                "mr": f"{p.label} yanna aathavan dili ase nondla. Demo madhe kharach message jat nahi."}.get(
            lang, f"{p.label} ko yaad dilaya, note kar liya. Demo mein message sach mein nahi jaata.")
    if action == "already":
        return {"en": f"{p.label} is already on the register for {brand}.",
                "mr": f"{p.label} {brand} sathi aadhich yaadit aahet."}.get(
            lang, f"{p.label} {brand} ke liye pehle se list mein hain.")
    return {"en": f"Stopped reminders for {p.label}'s {brand}.", "mr": f"{p.label} yanchi {brand} aathavan band keli."}.get(
        lang, f"{p.label} ki {brand} ka reminder band kar diya.")
