"""The udhaar (credit) book, kept by voice.

Nearly every neighbourhood chemist sells on credit to regulars and writes it in a notebook. Here the chemist says it
instead: "Sharma ji ka 240 udhaar likh do", "Sharma ji ne 200 de diye", "Sharma ji ka kitna baaki hai". The book shows
who owes what and since when, drafts a polite settle-up note in the customer's language for anyone a month or more
behind, and sets what customers owe the shop beside what the shop owes its distributors.

The book is the shop's alone: no name or amount reaches the distributor, the audit log or the outbreak signal, and the
reminder is drafted, never sent. Seeded customers and their entries are SIMULATED; entries the chemist adds are kept.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .models import LedgerCustomer, LedgerDistributor, LedgerEntry, LedgerReport
from .refill import FILLER, LABELS

OVERDUE_DAYS = 30
SEEDED = 6
MAX_AMOUNT = 100_000
SIM_NOTE = ("Simulated customers and entries; what you add is kept. The book stays on this screen and reminders are "
            "drafted, not sent. Distributor dues are simulated too.")


@dataclass(frozen=True)
class Entry:
    entry_id: str
    customer: str  # the shop's own label for them
    kind: str  # "credit" (taken on udhaar) or "paid"
    amount: int  # rupees
    day: date
    note: str = ""
    simulated: bool = True


@dataclass
class Account:
    label: str
    entries: list[Entry] = field(default_factory=list)
    reminded_on: date | None = None
    lang: str = "hi"

    @property
    def balance(self) -> int:
        return sum(e.amount if e.kind == "credit" else -e.amount for e in self.entries)

    def open_since(self) -> date | None:
        """The day of the oldest credit not yet paid off, payments clearing the oldest credit first."""
        paid = sum(e.amount for e in self.entries if e.kind == "paid")
        for e in sorted((e for e in self.entries if e.kind == "credit"), key=lambda e: e.day):
            if paid >= e.amount:
                paid -= e.amount
                continue
            return e.day
        return None

    def last_paid(self) -> date | None:
        days = [e.day for e in self.entries if e.kind == "paid"]
        return max(days) if days else None


def customer_id(label: str) -> str:
    return f"cu{zlib.crc32(label.strip().lower().encode()):08x}"


def _h(*parts: str) -> int:
    return zlib.crc32("|".join(parts).encode())


def seed(chemist_id: str, today: date) -> list[Entry]:
    """A handful of regulars with a believable book: small credits over the last two and a half months, some paid off,
    one or two a month or more behind. The same every time for the same shop."""
    out: list[Entry] = []
    used: set[str] = set()
    for k in range(SEEDED):
        h = _h(chemist_id, "udhaar", str(k))
        label = next(LABELS[(h + j) % len(LABELS)] for j in range(len(LABELS)) if LABELS[(h + j) % len(LABELS)] not in used)
        used.add(label)
        n = 1 + h % 4
        for j in range(n):
            hj = _h(chemist_id, label, str(j))
            day = today - timedelta(days=4 + (hj >> 3) % 72)
            out.append(Entry(f"s{k}{j}", label, "credit", 60 + 10 * ((hj >> 9) % 70), day))
        credits = [e for e in out if e.customer == label]
        if (h >> 5) % 3 == 0:  # paid part of it back
            first = min(credits, key=lambda e: e.day)
            out.append(Entry(f"s{k}p", label, "paid", first.amount, first.day + timedelta(days=6 + (h >> 7) % 10)))
    return [e for e in out if e.day <= today]


def replay(seeded: list[Entry], events: Iterable[dict[str, Any]], chemist_id: str) -> dict[str, Account]:
    accounts: dict[str, Account] = {}
    for e in seeded:
        accounts.setdefault(e.customer.lower(), Account(e.customer)).entries.append(e)
    for ev in events:
        if ev.get("chemist_id") != chemist_id:
            continue
        label = str(ev.get("customer", "")).strip()
        if not label:
            continue
        acc = accounts.setdefault(label.lower(), Account(label, lang=str(ev.get("lang") or "hi")))
        day = date.fromisoformat(str(ev["day"]))
        if ev.get("kind") == "remind":
            acc.reminded_on = day
        elif ev.get("kind") in ("credit", "paid"):
            acc.entries.append(Entry(str(ev.get("entry_id", "")), acc.label, str(ev["kind"]), int(ev["amount"]), day,
                                     str(ev.get("note", "")), simulated=False))
    return accounts


def _rs(n: int) -> str:
    """Indian grouping: 12,500 and 1,25,000."""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"₹{'-' if n < 0 else ''}{s}"


def _day(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


def settle_note(label: str, balance: int, since: date, shop: str, lang: str) -> str:
    """A polite settle-up note, in the customer's language. It asks, never threatens, and names no medicine."""
    if lang == "en":
        return (f"Hello {label}, a gentle reminder from {shop}: {_rs(balance)} is pending since {_day(since)}. "
                "Please settle it whenever convenient. Thank you!")
    if lang == "mr":
        return (f"Namaskar {label}, {shop} madhe {_day(since)} pasun {_rs(balance)} baaki aahe. "
                "Jamel tevha dyal ka? Dhanyavaad!")
    return (f"Namaste {label}, {shop} mein {_day(since)} se {_rs(balance)} baaki hai. "
            "Jab suvidha ho, de dijiyega. Dhanyavaad!")


def report(chemist: dict[str, Any], accounts: dict[str, Account], today: date,
           distributors: list[tuple[str, float]]) -> LedgerReport:
    shop = chemist.get("shop_name", "")
    out: list[LedgerCustomer] = []
    for acc in accounts.values():
        bal = acc.balance
        since = acc.open_since()
        days = (today - since).days if since and bal > 0 else 0
        status = "settled" if bal <= 0 else "overdue" if days >= OVERDUE_DAYS else "open"
        lp = acc.last_paid()
        entries = [e for _, e in sorted(enumerate(acc.entries), key=lambda ie: (ie[1].day, ie[0]), reverse=True)]
        out.append(LedgerCustomer(
            customer_id=customer_id(acc.label), label=acc.label, balance_rs=max(bal, 0), since=since.isoformat() if since and bal > 0 else "",
            days_open=days, last_paid=lp.isoformat() if lp else "", status=status,  # type: ignore[arg-type]
            reminded_on=acc.reminded_on.isoformat() if acc.reminded_on else "", lang=acc.lang,
            message=settle_note(acc.label, bal, since, shop, acc.lang) if status == "overdue" and since else "",
            entries=[LedgerEntry(entry_id=e.entry_id, day=e.day.isoformat(), kind=e.kind,  # type: ignore[arg-type]
                                 amount_rs=e.amount, note=e.note, simulated=e.simulated) for e in entries[:6]],
            simulated=all(e.simulated for e in acc.entries)))
    rank = {"overdue": 0, "open": 1, "settled": 2}
    out.sort(key=lambda c: (rank[c.status], -c.balance_rs, c.label))
    dues = [LedgerDistributor(name=n, owed_rs=round(o)) for n, o in distributors if o > 0]
    return LedgerReport(
        chemist_id=chemist["chemist_id"], today=today.isoformat(), shop=shop, customers=out,
        owed_to_you_rs=sum(c.balance_rs for c in out),
        overdue_rs=sum(c.balance_rs for c in out if c.status == "overdue"),
        owed_by_you_rs=sum(d.owed_rs for d in dues), distributors=dues, note=SIM_NOTE)


# ---------------------------------------------------------------------------------------------------- spoken lines

ONES = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7,
        "aath": 8, "nau": 9, "das": 10, "bees": 20, "tees": 30, "chalis": 40, "chaalis": 40, "pachas": 50,
        "pachaas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90, "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5,
        "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
        "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "डेढ़": 1.5,
        "ढाई": 2.5}
SCALE = {"sau": 100, "so": 100, "सौ": 100, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "हज़ार": 1000, "हजार": 1000}
DIGITS = re.compile(r"(?<![\w.])(\d[\d,]*)(?![\w]|\.\d)")  # "200." at the end of a dictated line is still 200
MONEY = re.compile(r"(?:₹|\brs\.?|\binr\b)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:rs\b|rupa?y[ea]|rupees?|रुपये|रुपए|रुपया)",
                   re.IGNORECASE)
DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")

QUERY = re.compile(r"(kitna|kitne|kitni|how\s+much|balance|कितना|कितने|किती)", re.IGNORECASE)
PAID = re.compile(r"(de\s+(diye|diya|gaye|gayi|gaya|gye)|\bdiye\b|jama\s+kar|\bpaid\b|chuka|lauta|wapas\s+kiy|"
                  r"दे\s+दिए|दे\s+दिये|दिए|जमा|चुका|लौटा|दिले)", re.IGNORECASE)
# Words that only ever mean money coming back, even beside "udhaar" ("udhaar chuka diya", "udhaar ke 500 lauta diye").
REPAID = re.compile(r"(jama\s+kar|\bpaid\b|chuka|lauta|wapas\s+(kiy|de|di)|जमा|चुका|लौटा|परत)", re.IGNORECASE)
# "Rao ji NE ... de diye" is the customer paying; "Rao ji KO ... udhaar de diya" is the shop giving on credit.
BY_CUSTOMER = re.compile(r"(?<!\w)ne(?!\w)|(?<![\u0900-\u097F])ने(?![\u0900-\u097F])", re.IGNORECASE)
CREDIT = re.compile(r"(udhaar|udhar|udhari|likh\s+(do|lo|de|dena|lena)|khate\s+mein|khaate\s+mein|\bcredit\b|"
                    r"उधार|लिख|खाते)", re.IGNORECASE)
REMIND = re.compile(r"(yaad\s+dila|\bremind\b|याद\s+दिला|आठवण)", re.IGNORECASE)
UNITS = (r"(?:strips?|patt[ae]|पत्ते|पत्ता|tab(?:let)?s?|goli(?:yan|yaan)?|गोली|bottles?|botal|बोतल|box(?:es)?|"
         r"dibb[ae]|डिब्बा|pack(?:et)?s?|sheets?|sachets?|pouch|tubes?|vials?|inhalers?|syrups?)")
_NUMWORD = "|".join(sorted((re.escape(w) for w in ONES), key=len, reverse=True))
# A count said with its unit ("2 strip", "teen patta") is a quantity of medicine, never the rupee amount.
COUNT = re.compile(rf"(?<!\w)(?:\d+|{_NUMWORD})\s*{UNITS}(?!\w)", re.IGNORECASE)


def mask_items(text: str, items: Iterable[str]) -> str:
    """The line with each medicine said, and a count or strength next to it, blanked out ("2 Crocin 650" and
    "Dolo 650"), so neither is taken for the rupee amount or the customer's name. Lengths are kept."""
    text = text.translate(DEVANAGARI)
    for raw in items:
        if not raw:
            continue
        m = re.search(rf"(\d+\s*)?{re.escape(raw)}(\s*\d+(?:\s*mg)?)?", text, re.IGNORECASE)
        if m:
            text = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
    return COUNT.sub(lambda m: " " * len(m.group(0)), text)


def amount_in(text: str, masked: str | None = None) -> tuple[int, str] | None:
    """The rupee amount said, and the words it was said in: money said as money ("₹240", "240 rupaye") first, then a
    bare number outside the medicines said, then Hindi number words ("do sau chalis", "dedh hazaar")."""
    text = text.translate(DEVANAGARI)
    # Money said as money first ("₹240", "240 rupaye"), so the 650 in "Dolo 650" isn't taken for the amount.
    m = MONEY.search(text)
    if m:
        n = int((m.group(1) or m.group(2)).replace(",", ""))
        return (n, m.group(0).strip()) if 0 < n <= MAX_AMOUNT else None
    src = masked if masked is not None else text
    m = DIGITS.search(src)
    if m:
        n = int(m.group(1).replace(",", ""))
        return (n, m.group(0).strip()) if 0 < n <= MAX_AMOUNT else None
    words = src.split()
    best: tuple[int, int, int] | None = None  # (amount, start, end)
    i = 0
    while i < len(words):
        total, cur, j = 0.0, 0.0, i
        while j < len(words):
            w = words[j].lower().strip(",.")
            if w in ONES:
                cur += ONES[w]
            elif w in SCALE and (cur or j > i):
                total += (cur or 1) * SCALE[w]
                cur = 0
            else:
                break
            j += 1
        n = int(total + cur)
        if j > i and (total or n >= 10) and (best is None or n > best[0]):
            best = (n, i, j)
        i = max(j, i + 1)
    if best is None or not 0 < best[0] <= MAX_AMOUNT:
        return None
    return best[0], " ".join(words[best[1]:best[2]])


def intent(text: str) -> str:
    if QUERY.search(text):
        return "balance"
    if REMIND.search(text):
        return "remind"
    if REPAID.search(text):
        return "paid"
    if CREDIT.search(text):  # "udhaar de diya" gives credit; only "X ne udhaar ke 500 de diye" is a payment
        return "paid" if PAID.search(text) and BY_CUSTOMER.search(text) and not re.search(r"likh|लिख", text, re.IGNORECASE) \
            else "credit"
    if PAID.search(text):
        return "paid"
    return "credit" if amount_in(text) else "unclear"


def said_label(label: str, low: str) -> bool:
    """The label said as whole words, so "Sharma" is not found inside "Sharma ji" and "Ram" not inside "Ramesh"."""
    return re.search(rf"(?<!\w){re.escape(label.lower())}(?!\w)", low) is not None


def candidates(text: str, accounts: dict[str, Account]) -> list[Account]:
    """Everyone the line could mean: the longest full label said, else everyone whose first name was said."""
    low = text.lower()
    hits = [a for a in accounts.values() if said_label(a.label, low)]
    if hits:
        longest = max(len(a.label) for a in hits)
        return [a for a in hits if len(a.label) == longest]
    return [a for a in accounts.values() if said_label(a.label.split()[0], low)]


def find(text: str, accounts: dict[str, Account]) -> Account | None:
    """The customer named: the full label, or its first word when only one customer has it. Two that fit: ask."""
    hits = candidates(text, accounts)
    return hits[0] if len(hits) == 1 else None


def name_before(text: str, said: str, masked: str | None = None) -> str:
    """A new customer's label: what was said before the amount or the first medicine ("Mehta aunty ka 240 ..." and
    "Mehta aunty ka Dolo aur ORS, 120 rupaye" both give "Mehta aunty")."""
    text = text.translate(DEVANAGARI)
    cuts = [text.lower().find(said.lower()) if said else -1]
    if masked is not None:
        cuts.append(next((k for k, (a, b) in enumerate(zip(text, masked)) if a != b), -1))
    i = min((c for c in cuts if c >= 0), default=-1)
    head = text[:i].strip() if i > 0 else ""
    while True:
        cleaned = FILLER.sub("", head).strip()
        if cleaned == head:
            break
        head = cleaned
    head = re.sub(r"^(aur|and|और)\s+", "", head, flags=re.IGNORECASE)
    if not head or len(head) > 40 or any(ch.isdigit() for ch in head) or CREDIT.search(head):
        return ""
    words = head.split()
    return " ".join(w.capitalize() if k == 0 and w.isascii() and w.islower() else w for k, w in enumerate(words))


def reply(action: str, lang: str, label: str = "", amount: int = 0, balance: int = 0) -> str:
    """What the shop hears back, in its language."""
    en = lang == "en"
    if action == "credit":
        return (f"Noted {_rs(amount)} on credit for {label}. {_rs(balance)} pending in all." if en
                else f"Likh diya: {label}, {_rs(amount)} udhaar. Kul {_rs(balance)} baaki.")
    if action == "paid":
        tail = ("All settled." if en else "Hisaab saaf.") if balance <= 0 else (
            f"{_rs(balance)} still pending." if en else f"Ab {_rs(balance)} baaki.")
        return f"{label} paid {_rs(amount)}. {tail}" if en else f"{label} ne {_rs(amount)} diye. {tail}"
    if action == "balance":
        if balance <= 0:
            return f"{label} owes nothing." if en else f"{label} ka kuch baaki nahi."
        return f"{label} owes {_rs(balance)}." if en else f"{label} ka {_rs(balance)} baaki hai."
    if action == "remind":
        return (f"Settle-up note for {label} is ready to send." if en
                else f"{label} ke liye yaad dilane wala sandesh taiyaar hai.")
    if action == "overpaid":
        return (f"{label} only owes {_rs(balance)}. How much did they pay?" if en
                else f"{label} ka sirf {_rs(balance)} baaki hai. Kitne diye?")
    if action == "no_amount":
        return "How much?" if en else "Kitne rupaye?"
    if action == "which":  # label holds the names that fit, joined
        return f"Which one: {label}?" if en else f"Kaun se? {label}?"
    if action == "who":
        return "Whose account? Please say the name." if en else "Kiska khaata? Naam bataiye."
    return ("Say it like: \"Sharma ji ka 240 udhaar\" or \"Sharma ji ne 200 de diye\"." if en
            else "Aise boliye: \"Sharma ji ka 240 udhaar\" ya \"Sharma ji ne 200 de diye\".")
