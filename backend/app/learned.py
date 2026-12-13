"""Names the clerk teaches by correcting a line.

When a clerk approves an order after picking the right medicine for a line EarlyRx was unsure of (or read as
something else), the chemist's own word for it is remembered for that chemist: "crosin" from Unity Medical is Crocin
650 next time, already green, with the reason shown. The same word taught by two or more shops becomes a pre-selected
suggestion for every shop, still amber, so one clerk's slip never turns green for everyone.

Safety: a word that is a catalogue item's own brand name is never learned, a word must have letters and at least
three characters, and the newest correction wins, so a wrong lesson is undone by correcting it once.

Idea after SuppliAgent's catalog matching, which keeps learned descriptions per customer (MIT); written here.
"""

from __future__ import annotations

import re
from typing import Any

from .catalogue import Catalogue, normalise
from .models import Alternative, LineStatus, OrderLine, ParsedOrder
from .order_reader import FILLERS, UNIT_WORDS
from .parsing import _flag_twice
from .spoken import to_latin, words_to_digits
from .store import Store, utc_now

MIN_CHARS = 3
SHOPS_FOR_EVERYONE = 2


def spoken_product(raw_text: str, qty: int | None = None) -> str:
    """The chemist's words for the medicine itself: "Crosin 650 das patta" -> "crosin 650" (qty and units dropped)."""
    words = normalise(to_latin(words_to_digits(raw_text))).split()
    dropped_qty = False
    kept: list[str] = []
    for w in words:
        if w in UNIT_WORDS or w in FILLERS:
            continue
        if w.isdigit() and qty is not None and int(w) == qty and not dropped_qty:
            dropped_qty = True
            continue
        kept.append(w)
    return " ".join(kept)


def _exact_names(catalogue: Catalogue, word: str) -> set[str]:
    """Items whose own brand, or brand and strength, is exactly this word (not a sound-alike, not a listed alias:
    an alias such as "crosin" is the catalogue's guess, and a shop that means something else by it may teach that)."""
    key = normalise(word)
    return {e.sku_id for e in catalogue._entries if e.text == key and not e.is_alias}


def _teachable(catalogue: Catalogue, word: str, sku_id: str) -> bool:
    if len(word.replace(" ", "")) < MIN_CHARS or not any(c.isalpha() for c in word):
        return False
    # Some item's own brand name: never overwrite the catalogue, and nothing to learn if it is this item's.
    return not _exact_names(catalogue, word)


def learn_from_approval(store: Store, catalogue: Catalogue, *, chemist_id: str, order_id: str, actor: str,
                        original: list[dict[str, Any]] | None, final: list[OrderLine]) -> list[dict[str, Any]]:
    """Remember each line whose medicine the clerk changed (or picked for an unread line). Returns what was learned.
    A line approved as EarlyRx read it teaches nothing, since approving may not mean the clerk looked closely."""
    if not original:
        return []
    remaining = list(original)
    learned: list[dict[str, Any]] = []
    for line in final:
        idx = next((i for i, o in enumerate(remaining) if o.get("raw_text") == line.raw_text), None)
        if idx is None or not line.sku_id:
            continue
        before = remaining.pop(idx)
        if before.get("sku_id") == line.sku_id:
            continue  # accepted as read (maybe without a close look): not a lesson

        word = spoken_product(line.raw_text, before.get("qty"))
        if not _teachable(catalogue, word, line.sku_id):
            continue
        row = {"word": word, "sku_id": line.sku_id, "chemist_id": chemist_id, "order_id": order_id,
               "by": actor, "at": utc_now(), "was": before.get("sku_id")}
        store.add_learned_alias(row)
        store.add_audit(actor, "alias_learned", order_id,
                        f"Learned that '{word}' from this shop means {line.brand} {line.strength or ''}".strip() + ".",
                        before={"sku_id": before.get("sku_id")}, after={"sku_id": line.sku_id},
                        detail={"word": word, "chemist_id": chemist_id})
        learned.append(row)
    return learned


def _lessons(rows: list[dict[str, Any]], word: str) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]]]:
    """Newest lesson per shop for this word, and which shops currently agree on each item."""
    per_shop: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("word") == word:
            per_shop[row["chemist_id"]] = row  # list is oldest first, so the newest lesson wins
    agree: dict[str, set[str]] = {}
    for shop, row in per_shop.items():
        agree.setdefault(row["sku_id"], set()).add(shop)
    return per_shop, agree


def apply_learned(store: Store, catalogue: Catalogue, parsed: ParsedOrder) -> ParsedOrder:
    """Use earlier corrections on lines EarlyRx is unsure of. Lines already read with certainty are left alone."""
    if not any(ln._name_only for ln in parsed.lines):
        return parsed
    rows = store.list_learned_aliases()
    if not rows:
        return parsed
    lines: list[OrderLine] = []
    changed = False
    for line in parsed.lines:
        new = _apply_one(rows, catalogue, parsed.chemist_id, line)
        changed = changed or new is not line
        lines.append(new)
    return parsed.model_copy(update={"lines": _flag_twice(lines)}) if changed else parsed


# Doubts a learned name settles: which item was meant. Every other reason on a line (no count said, tablets turned
# into strips, a carton, a fraction, a count said twice) is about how many or which pack, and a name cannot settle it.
_NAME_DOUBT = re.compile(
    r"is only a bare name and \d+ catalogue items share it|No single item was clear from what was said|"
    r"which is not a listed spelling of|Could also be .*the strength was not clear|Confidence is below 80%|"
    r"No catalogue item matches this wording|Pick one or leave it out|Gemini chose|Gemini returned a code")


def _other_doubts(reason: str | None) -> str:
    """The sentences of a line's reason that are not about which item was meant."""
    parts = re.split(r"(?<=[.?!])\s+(?=[A-Z0-9'\"‘“])", (reason or "").strip())
    return " ".join(p for p in parts if p and not _NAME_DOUBT.search(p))


def _apply_one(rows: list[dict[str, Any]], catalogue: Catalogue, chemist_id: str, line: OrderLine) -> OrderLine:
    if not line._name_only or line.status == "matched" or not line.raw_text:
        return line
    word = spoken_product(line.raw_text, line.qty)
    if len(word) < MIN_CHARS:
        return line
    per_shop, agree = _lessons(rows, word)
    own = per_shop.get(chemist_id)
    if own and (sku := catalogue.get(own["sku_id"])):
        if line.unit and line.unit not in {sku.unit, "box"}:
            return line
        when = str(own.get("at", ""))[:10]
        said = f"Learned: this shop's '{word}' was corrected to {sku.brand} on {when}."
        if rest := _other_doubts(line.reason):
            # The name is settled; the count or the pack is not, so the line still waits for a person.
            return _with_sku(catalogue, line, sku.sku_id, "uncertain", min(line.confidence, 0.75), f"{said} {rest}")
        return _with_sku(catalogue, line, sku.sku_id, "matched", 0.95, said)
    shared = [(sku_id, shops) for sku_id, shops in agree.items() if len(shops) >= SHOPS_FOR_EVERYONE]
    if len(shared) == 1 and (sku := catalogue.get(shared[0][0])):
        if line.unit and line.unit not in {sku.unit, "box"}:
            return line
        n = len(shared[0][1])
        return _with_sku(catalogue, line, sku.sku_id, "uncertain", max(line.confidence, 0.8),
                         f"{n} other shops' '{word}' was corrected to {sku.brand}. Please check.")
    return line


def _with_sku(catalogue: Catalogue, line: OrderLine, sku_id: str, status: LineStatus, confidence: float,
              reason: str) -> OrderLine:
    sku = catalogue.skus[sku_id]
    unit = line.unit if line.unit in {"strip", "box", "bottle", "sachet", "tube", "vial"} else sku.unit
    alternatives = [a for a in line.alternatives if a.sku_id != sku_id]
    if line.sku_id and line.sku_id != sku_id and line.brand:  # keep EarlyRx's own reading one tap away
        alternatives = [Alternative(sku_id=line.sku_id, brand=line.brand, score=line.confidence), *alternatives][:3]
    return line.model_copy(update={
        "sku_id": sku_id, "brand": sku.brand, "strength": sku.strength, "form": sku.form, "molecule": sku.molecule,
        "group": sku.group, "unit": unit, "status": status, "confidence": confidence, "reason": reason, "learned": True,
        "alternatives": alternatives, "how": [*line.how, f"Then a past clerk correction changed it to {sku.brand}."],
    })
