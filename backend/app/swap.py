"""Same-salt swaps, and the Jan Aushadhi generic for the same salt.

Two different things a chemist means by "same salt":

- At the order: the usual distributor is out of the brand the chemist asked for, but has another brand with the same
  molecules, strengths and form. Offering that swap keeps the order in one delivery and the shelf filled. We only offer
  a swap when stock forces it: swapping a prescribed brand just for price is the doctor's and the patient's call, not
  ours.
- At the counter: a patient asks for something cheaper. The government's Jan Aushadhi generic for the same salt is
  often a fraction of the brand's MRP. It is sold only through Jan Aushadhi Kendras, so it is shown as a price to tell
  the patient (or to order, for a shop that is a Kendra), not as a line to send to the distributor.

The salt match is strict: every molecule with its strength, and the form. The brand MRPs (A-Z Indian Medicine
Dataset) and the Jan Aushadhi MRPs (PMBJP list) are real; the distributor's stock and prices are simulated.
"""

from __future__ import annotations

import csv
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from .catalogue import Catalogue, Sku
from .models import JanAushadhi, SaltLine, SwapLine, SwapPlan
from .split import Account

SIM_NOTE = ("Brand and Jan Aushadhi MRPs are real public lists; your distributor's stock and prices are simulated. "
            "Jan Aushadhi generics are sold only at Jan Aushadhi Kendras.")

SaltKey = tuple[tuple[tuple[str, str], ...], str]


def _norm_strength(s: str) -> str:
    return re.sub(r"\s+", "", s.lower())


def salt_key(molecule: str, strength: str, form: str) -> SaltKey:
    """Molecules paired with their strengths, order-free, plus the form. "Montelukast + Levocetirizine, 10 mg + 5 mg"
    and "Levocetirizine + Montelukast, 5 mg + 10 mg" are the same salt; a shared "/5 ml" goes on every part."""
    mols = [m.strip().lower() for m in molecule.split("+") if m.strip()]
    parts = [p.strip() for p in strength.split("+") if p.strip()]
    per = ""
    if parts and "/" in parts[-1]:
        last, per = parts[-1].split("/", 1)
        parts[-1] = last
        per = "/" + per
    if len(parts) == len(mols) and len(mols) > 1:
        pairs = tuple(sorted((m, _norm_strength(p + per)) for m, p in zip(mols, parts, strict=True)))
    else:
        pairs = tuple(sorted((m, "") for m in mols)) + (("*", _norm_strength(strength)),)
    return pairs, form.strip().lower()


def sku_salt(sku: Sku) -> SaltKey:
    return salt_key(sku.molecule, sku.strength, sku.form)


def same_salt(catalogue: Catalogue, sku: Sku) -> list[Sku]:
    """Other catalogue brands with exactly this salt, strength and form."""
    key = sku_salt(sku)
    return [s for s in catalogue.skus.values() if s.sku_id != sku.sku_id and sku_salt(s) == key]


def _pack(text: str) -> tuple[float, str] | None:
    """How much a pack or unit size holds and of what: ("15 tablets") -> (15, "count"), ("60 ml") -> (60, "ml"),
    ("tube of 20 gm Cream") -> (20, "g"). A listing like "2.5 ml Respules" is one respule, so it counts as 1."""
    t = (text or "").lower()
    m = re.match(r"\s*(?:\w+\s+of\s+)?(\d+(?:\.\d+)?)\s*('s|[a-z]+)?", t)
    if not m:
        return None
    unit = m.group(2) or ""
    kind = "ml" if unit == "ml" else "g" if unit in ("g", "gm", "gms") else "count"
    if kind == "ml" and "respule" in t:
        return 1.0, "count"
    return float(m.group(1)), kind


def per_pack(price: float, ours: str, theirs: str) -> float | None:
    """`price` for a pack of `theirs`, scaled to a pack of `ours`. None when the two don't measure the same thing."""
    a, b = _pack(ours), _pack(theirs)
    if not a or not b or a[1] != b[1] or not b[0]:
        return None
    return price if a[0] == b[0] else round(price / b[0] * a[0], 2)


def swap_qty(qty: int, ours: str, theirs: str) -> int:
    """Packs of `theirs` that hold at least what `qty` packs of `ours` hold: 10 strips of 15 tablets become 15 strips
    of 10. When the packs don't measure the same thing, the count stays as said."""
    a, b = _pack(ours), _pack(theirs)
    if not a or not b or a[1] != b[1] or not b[0] or a[0] == b[0]:
        return qty
    return max(1, math.ceil(qty * a[0] / b[0] - 1e-9))


@dataclass(frozen=True)
class JaRow:
    drug_code: str
    name: str
    unit_size: str
    mrp_rs: float
    match: Literal["exact", "near"]
    note: str
    key: SaltKey


@lru_cache(maxsize=4)
def load_jan_aushadhi(path: Path) -> dict[SaltKey, JaRow]:
    try:
        with path.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        return {}
    out: dict[SaltKey, JaRow] = {}
    for r in rows:
        key = salt_key(r["molecule"], r["strength"], r["form"])
        match: Literal["exact", "near"] = "near" if r.get("match") == "near" else "exact"
        out.setdefault(key, JaRow(r["drug_code"], r["generic_name"], r["unit_size"], float(r["mrp_rs"]), match,
                                  r.get("note") or "", key))
    return out


def jan_aushadhi_for(sku: Sku, ja: dict[SaltKey, JaRow]) -> JanAushadhi | None:
    row = ja.get(sku_salt(sku))
    if row is None:
        return None
    return JanAushadhi(drug_code=row.drug_code, name=row.name, unit_size=row.unit_size, mrp_rs=row.mrp_rs,
                       per_pack_rs=per_pack(row.mrp_rs, sku.pack, row.unit_size), pack=sku.pack, match=row.match, note=row.note)


def brand_mrp(sku: Sku, real: dict[str, dict[str, str]]) -> float | None:
    """The brand's real MRP for the catalogue's pack, scaled from the A-Z listing's pack where they differ."""
    r = real.get(sku.sku_id)
    if not r:
        return None
    try:
        mrp = float(r["mrp_inr"])
    except (KeyError, ValueError):
        return None
    return per_pack(mrp, sku.pack, r.get("pack_real", ""))


def salt_line(sku: Sku, ja: dict[SaltKey, JaRow], real: dict[str, dict[str, str]]) -> SaltLine:
    return SaltLine(sku_id=sku.sku_id, brand=sku.brand, pack=sku.pack, brand_mrp_rs=brand_mrp(sku, real),
                    jan_aushadhi=jan_aushadhi_for(sku, ja))


def plan_swaps(lines: list[tuple[int, str, int]], home: Account | None, catalogue: Catalogue,
               ja: dict[SaltKey, JaRow], real: dict[str, dict[str, str]],
               stocked: Counter[str] | None = None) -> SwapPlan:
    """`lines` are (ref, sku_id, qty) as the chemist's slip numbers them. A line gets a swap when the usual
    distributor can't fill it and has a same-salt brand that can. Among those, the brand this shop has ordered most
    comes first (it already sells it), then the cheaper one."""
    stocked = stocked or Counter()
    swaps: list[SwapLine] = []
    salts: list[SaltLine] = []
    seen: set[str] = set()
    for ref, sku_id, qty in lines:
        sku = catalogue.get(sku_id)
        if sku is None or qty <= 0:
            continue
        if sku_id not in seen:
            seen.add(sku_id)
            salts.append(salt_line(sku, ja, real))
        if home is None:
            continue
        have = home.offers.get(sku_id)
        if have is not None and have.available >= qty:
            continue
        # Same tablets, not same strips: the count is converted by pack size before checking stock.
        options = [(s, home.offers[s.sku_id], n) for s in same_salt(catalogue, sku)
                   if s.sku_id in home.offers and home.offers[s.sku_id].available >= (n := swap_qty(qty, sku.pack, s.pack))]
        if not options:
            continue
        to, offer, to_qty = min(options, key=lambda o: (-stocked[o[0].sku_id], o[1].price * o[2], o[0].brand))
        if have is None:
            short = f"{home.short_name} doesn't carry {sku.brand}."
        elif have.available <= 0:
            short = f"{home.short_name} is out of {sku.brand}."
        else:
            short = f"{home.short_name} has only {have.available} {sku.brand}."
        why = f"{short} {to.brand} is the same salt and strength, and in stock."
        if to_qty != qty:
            why += f" Its pack is {to.pack}, so {qty} becomes {to_qty} to keep the same tablets."
        if stocked[to.sku_id]:
            why += " You've stocked it before."
        swaps.append(SwapLine(ref=ref, sku_id=sku_id, brand=sku.brand, qty=qty, unit=sku.unit, group=sku.group,
                              to_sku_id=to.sku_id, to_brand=to.brand, to_group=to.group, to_qty=to_qty,
                              from_price_rs=have.price if have else None, to_price_rs=offer.price, why=why))
    return SwapPlan(home=home.short_name if home else "", swaps=swaps, salts=salts, note=SIM_NOTE)


def shop_stocked(chemist_id: str, rows: Iterable[tuple[str, str]]) -> Counter[str]:
    """How many times this shop ordered each item: (chemist_id, sku_id) rows from its order history."""
    return Counter(sku for cid, sku in rows if cid == chemist_id)
