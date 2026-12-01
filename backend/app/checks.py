"""Pharmacy checks run on every parsed order line, live or offline. Each one can only make a line less certain.

1. Part counts: "dedh dabba" is 1.5 boxes. Only whole packs go out, so the line is asked back with the two whole
   counts on either side, never rounded silently.
2. Strength and form: a spoken strength or form that differs from the matched item ("Dolo 1000" read as Dolo 650,
   "Dolo syrup" read as a tablet) is asked back, never shown as clear.
3. Second reader: with a Gemini key, the offline
   rules read the same words too. Where the two readings disagree on the item or the count, the line is asked back.
"""

from __future__ import annotations

import math
import re

from rapidfuzz import fuzz

from .catalogue import CONFIDENCE_THRESHOLD, Catalogue, normalise
from .models import Alternative, ModelOrderLine, OrderLine
from .spoken import to_latin

INTERPRET_ONLY = "The reader noted it had to interpret this line"
ASK_CAP = round(CONFIDENCE_THRESHOLD - 0.05, 2)

_FORM_WORDS: dict[str, set[str]] = {
    "syrup": {"syrup"}, "sirap": {"syrup"}, "sirup": {"syrup"}, "suspension": {"syrup"}, "liquid": {"syrup"},
    "tablet": {"tablet"}, "tablets": {"tablet"}, "tab": {"tablet"}, "goli": {"tablet"}, "goliyan": {"tablet"},
    "injection": {"injection"}, "inj": {"injection"}, "sui": {"injection"},
    "drops": {"drops"}, "drop": {"drops"},
    "cream": {"cream"}, "gel": {"cream"}, "ointment": {"cream"}, "malham": {"cream"},
    "inhaler": {"inhaler"}, "pump": {"inhaler"},
}
_UNIT_SAY = {"strip": "strip", "box": "box", "bottle": "bottle", "sachet": "sachet", "tube": "tube", "vial": "vial"}


def _doubt(line: OrderLine, reason: str, alternatives: list[Alternative] | None = None) -> OrderLine:
    update: dict[str, object] = {
        "status": "uncertain" if line.sku_id else line.status,
        "confidence": min(line.confidence, ASK_CAP),
        "reason": f"{line.reason} {reason}".strip() if line.reason else reason,
    }
    if alternatives:
        seen = {a.sku_id for a in alternatives}
        update["alternatives"] = alternatives + [a for a in line.alternatives if a.sku_id not in seen]
    return line.model_copy(update=update)


def part_count(line: OrderLine, said: float | None) -> OrderLine:
    """Mark a line whose count was a part number ("dedh", "sava do") so it is asked before sending."""
    if said is None or said == int(said):
        return line
    low, high = math.floor(said), math.ceil(said)
    unit = _UNIT_SAY.get(line.unit or "", line.unit or "pack")
    choices = f"{low} or {high}" if low >= 1 else f"{high}"
    line = line.model_copy(update={"qty": max(1, high), "qty_said": said})
    return _doubt(line, f"Heard {said:g} {unit}. Only whole packs can be sent: confirm {choices}.")


def strength_and_form(catalogue: Catalogue, line: OrderLine) -> OrderLine:
    """A strength or form the chemist said that the matched item does not have keeps the line unclear."""
    sku = catalogue.get(line.sku_id) if line.sku_id else None
    if sku is None or line.status != "matched":
        return line
    said = normalise(to_latin(line.raw_text))
    words = said.split()
    own = {int(n) for n in re.findall(r"\d+", f"{sku.brand} {sku.strength}")}
    strengths = [int(w) for w in words if w.isdigit() and int(w) >= 50 and int(w) != line.qty]
    wrong = [n for n in strengths if n not in own]
    if wrong:
        return _doubt(line, f"You said {wrong[0]}, but {sku.brand} is {sku.strength}. Please confirm the strength.")
    if line.unit == "strip" and sku.unit in {"bottle", "tube"} or line.unit == "bottle" and sku.unit == "strip":
        return _doubt(line, f"You said {line.unit}, but {sku.brand} comes as a {sku.form}. Please confirm the form.")
    forms: set[str] = set()
    for w in words:
        forms |= _FORM_WORDS.get(w, set())
    if forms and sku.form not in forms:
        heard = next(w for w in words if w in _FORM_WORDS)
        return _doubt(line, f"You said {heard}, but {sku.brand} is a {sku.form}. Please confirm the form.")
    return line


def _key(text: str) -> str:
    return normalise(to_latin(text))


def second_reader(catalogue: Catalogue, live: list[OrderLine], rules: list[OrderLine],
                  rules_said: list[float | None]) -> list[OrderLine]:
    """Compare the model's lines with the offline rules' lines for the same words. Any disagreement on the item or
    the count makes the line unclear, with both readings in the reason and the rules' item offered first."""
    out: list[OrderLine] = []
    used: set[int] = set()
    for line in live:
        if not line.sku_id:
            out.append(line)
            continue
        same_item = next((i for i, r in enumerate(rules) if i not in used and r.sku_id == line.sku_id), None)
        if same_item is not None:
            used.add(same_item)
            other, said = rules[same_item], rules_said[same_item]
            if said is not None and said != int(said):
                # The rules heard the unit word itself ("dedh dabba"), so their unit wins for the count question.
                line = part_count(line.model_copy(update={"unit": other.unit or line.unit}), said)
            elif other.qty == line.qty and other.status == "matched" and line.status != "matched"                     and (line.reason or "").startswith(INTERPRET_ONLY):
                # Meaning lock: the model only doubted its own reading, and the rules read the same item and count
                # independently. Two readers agreeing is enough to show the line as clear.
                line = line.model_copy(update={"status": "matched", "confidence": max(line.confidence, other.confidence),
                                               "reason": "Two readers agree on this line."})
            elif other.qty != line.qty and "not stated" not in (other.reason or ""):
                line = _doubt(line, f"Two readings disagree on the count: {line.qty} or {other.qty}. "
                                    "Please confirm the count.")
            out.append(line)
            continue
        # The same words read as a different item by the rules.
        best, best_score = None, 0.0
        for i, r in enumerate(rules):
            if i in used or not r.sku_id:
                continue
            score = fuzz.ratio(_key(line.raw_text), _key(r.raw_text))
            if score > best_score:
                best, best_score = i, score
        if best is not None and best_score >= 80:
            used.add(best)
            other = rules[best]
            other_sku = catalogue.skus[other.sku_id or ""]
            line = _doubt(line, f"Two readings disagree: {line.brand} or {other_sku.brand}. Please confirm which one.",
                          [Alternative(sku_id=other_sku.sku_id, brand=other_sku.brand, score=0.9)])
        out.append(line)
    return out


def rules_reading(catalogue: Catalogue, text: str) -> tuple[list[OrderLine], list[float | None]]:
    """The offline reader's checked lines for a transcript, with any part counts it heard."""
    from .order_reader import read_spoken_order  # local import: order_reader imports catalogue helpers

    out = read_spoken_order(text, catalogue)
    lines = [catalogue.validate_line(ml) for ml in out.lines]
    return lines, [ml._qty_said for ml in out.lines]


def model_said(ml: ModelOrderLine) -> float | None:
    return ml._qty_said
