"""Split one order across the chemist's distributors by price, stock and credit.

A chemist with accounts at two or three distributors phones around when the usual one is short or dear. Here each line
goes to the cheapest distributor that has it in stock and has credit room for it. Two rules keep it sensible:

- a second delivery has to be worth it: if moving lines away from the usual distributor only for price saves less than
  MIN_SAVING_RS in total, those lines stay with the usual one;
- a distributor's part must fit the chemist's remaining credit there, or the most expensive lines move on.

The other distributors and their prices, stock and credit are SIMULATED (data/extended/distributor_*.csv).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .catalogue import Catalogue
from .models import SplitLine, SplitPart, SplitPlan

HOME = "DIST01"
MIN_SAVING_RS = 50.0  # a second delivery for price alone has to save at least this much in all
MIN_LINE_PCT = 0.02  # and each line moved for price has to be at least this much cheaper (else it's noise)
SIM_NOTE = "Other distributors, their prices, stock and your credit with them are simulated for the demo."


@dataclass
class Offer:
    price: float
    available: int


@dataclass
class Account:
    distributor_id: str
    name: str
    short_name: str
    delivers: str
    limit: float
    outstanding: float
    offers: dict[str, Offer] = field(default_factory=dict)

    @property
    def room(self) -> float:
        return max(self.limit - self.outstanding, 0.0)


def load_accounts(chemist_id: str, data_dir: Path, offers: pd.DataFrame | None,
                  credit: pd.DataFrame | None) -> dict[str, Account]:
    """The distributors this chemist holds an account with, each with its offers and the chemist's credit there."""
    try:
        dists = {d["distributor_id"]: d for d in json.loads((data_dir / "distributors.json").read_text())}
    except (OSError, ValueError):
        return {}
    if offers is None or credit is None:
        return {}
    out: dict[str, Account] = {}
    mine = credit[credit["chemist_id"] == chemist_id]
    for row in mine.itertuples(index=False):
        d = dists.get(row.distributor_id)
        if d is None:
            continue
        acc = Account(row.distributor_id, d["name"], d.get("short_name") or d["name"], d.get("delivers", ""),
                      float(row.credit_limit_rs), float(row.outstanding_rs))
        rows = offers[offers["distributor_id"] == row.distributor_id]
        acc.offers = {str(s): Offer(float(p), int(q)) for s, p, q in zip(rows["sku_id"], rows["ptr_rs"], rows["available_qty"])}
        out[acc.distributor_id] = acc
    return out


def _rs(x: float) -> str:
    return f"₹{x:,.0f}" if x >= 100 else f"₹{x:.2f}"


def plan_split(lines: list[tuple[str, int]], accounts: dict[str, Account], catalogue: Catalogue) -> SplitPlan:
    """`lines` are (sku_id, qty). Returns where each line (or part of a line) should go, and why."""
    home = accounts.get(HOME)
    # assignment: list of (distributor_id, sku_id, qty, why)
    picks: list[tuple[str, str, int, str]] = []
    unfilled: list[SplitLine] = []
    # Allocate stock once per SKU. Repeated lines must share each supplier's remaining quantity.
    requested: dict[str, int] = {}
    for sku_id, qty in lines:
        if qty > 0:
            requested[sku_id] = requested.get(sku_id, 0) + qty
    for sku_id, qty in requested.items():
        sku = catalogue.get(sku_id)
        if sku is None:
            continue
        options = sorted((a.offers[sku_id].price, a.distributor_id != HOME, a.distributor_id)
                          for a in accounts.values() if sku_id in a.offers and a.offers[sku_id].available > 0)
        left = qty
        home_offer = home.offers.get(sku_id) if home else None
        for price, _, did in options:
            if left <= 0:
                break
            take = min(left, accounts[did].offers[sku_id].available)
            why = _why(did, sku.unit, price, home_offer, home.short_name if home else "")
            picks.append((did, sku_id, take, why))
            left -= take
        if left > 0:
            unfilled.append(SplitLine(sku_id=sku_id, brand=sku.brand, unit=sku.unit, qty=left, price_rs=0, amount_rs=0,
                                      why="None of your distributors has it in stock."))

    picks = _keep_worthwhile(picks, accounts)
    picks, over = _fit_credit(picks, accounts)
    return _build(picks, accounts, catalogue, unfilled, over)


def _why(did: str, unit: str, price: float, home_offer: Offer | None, home_name: str) -> str:
    if did == HOME:
        return ""
    if home_offer is None:
        return f"{home_name} doesn't carry it."
    if home_offer.available <= 0:
        return f"{home_name} is out of stock."
    if price < home_offer.price:
        return f"{_rs(home_offer.price - price)} less a {unit} than {home_name}."
    return f"{home_name} has only {home_offer.available}."


def _keep_worthwhile(picks: list[tuple[str, str, int, str]], accounts: dict[str, Account]) -> list[tuple[str, str, int, str]]:
    """Lines moved away from the usual distributor only for price go back if the total saving is too small to be
    worth a second delivery, unless that distributor is delivering anyway. Lines moved for stock stay put."""
    home = accounts.get(HOME)
    if home is None:
        return picks
    at_home: dict[str, int] = {}
    for did, sku, qty, _ in picks:
        if did == HOME:
            at_home[sku] = at_home.get(sku, 0) + qty

    # A line is "price only" when the usual distributor could still send it. Its spare stock is used up as lines
    # qualify, so two parts of one item can never both count on the same spare strips.
    spare = {sku: o.available - at_home.get(sku, 0) for sku, o in home.offers.items()}
    price_only_at: list[bool] = []
    for did, sku, qty, _ in picks:
        ok = did != HOME and sku in spare and spare[sku] >= qty
        if ok:
            spare[sku] -= qty
        price_only_at.append(ok)

    by_dist: dict[str, float] = {}
    delivering: set[str] = set()  # distributors sending something the usual one can't: a price move there is free
    for (did, sku, qty, _), price_only in zip(picks, price_only_at, strict=True):
        h = home.offers.get(sku)
        if price_only and h is not None:
            by_dist[did] = by_dist.get(did, 0.0) + (h.price - accounts[did].offers[sku].price) * qty
        elif did != HOME:
            delivering.add(did)
    out = []
    for (did, sku, qty, why), price_only in zip(picks, price_only_at, strict=True):
        h = home.offers.get(sku)
        too_small = price_only and h is not None and (
            (h.price - accounts[did].offers[sku].price) < MIN_LINE_PCT * h.price
            or (did not in delivering and by_dist.get(did, 0.0) < MIN_SAVING_RS))
        if too_small:
            out.append((HOME, sku, qty, ""))
        else:
            out.append((did, sku, qty, why))
    return _merge(out)


def _merge(picks: list[tuple[str, str, int, str]]) -> list[tuple[str, str, int, str]]:
    """One line per distributor and item. When parts merge for different reasons, a stock or credit reason wins over a
    price one, so units moved for credit are never counted as a price saving."""
    merged: dict[tuple[str, str], list[Any]] = {}
    for did, sku, qty, why in picks:
        if (did, sku) in merged:
            merged[(did, sku)][2] += qty
            if " less a " in merged[(did, sku)][3] and " less a " not in why:
                merged[(did, sku)][3] = why
        else:
            merged[(did, sku)] = [did, sku, qty, why]
    return [tuple(v) for v in merged.values()]  # type: ignore[misc]


def _fit_credit(picks: list[tuple[str, str, int, str]], accounts: dict[str, Account]
                ) -> tuple[list[tuple[str, str, int, str]], set[str]]:
    """Move lines on from a distributor whose part is over the chemist's remaining credit there, most expensive first,
    to the next cheapest with stock and room. Returns the picks and the distributors still over their room."""
    picks = list(picks)
    stuck: set[str] = set()  # over their room with nothing left that can move: flagged, never quietly sent
    for _ in range(4 * len(picks) + 4):
        totals: dict[str, float] = {}
        taken: dict[tuple[str, str], int] = {}  # what each distributor already sends of each item
        for did, sku, qty, _w in picks:
            totals[did] = totals.get(did, 0.0) + accounts[did].offers[sku].price * qty
            taken[(did, sku)] = taken.get((did, sku), 0) + qty
        over = [d for d, t in totals.items() if t > accounts[d].room and d not in stuck]
        if not over:
            break
        did = over[0]
        mine = sorted((p for p in picks if p[0] == did), key=lambda p: -accounts[did].offers[p[1]].price * p[2])
        moved = False
        for p in mine:
            for alt in sorted(accounts.values(), key=lambda a: a.offers[p[1]].price if p[1] in a.offers else 1e9):
                aid = alt.distributor_id
                if aid == did or p[1] not in alt.offers or alt.offers[p[1]].available - taken.get((aid, p[1]), 0) < p[2]:
                    continue
                alt_cost = alt.offers[p[1]].price * p[2]
                if totals.get(aid, 0.0) + alt_cost <= alt.room:
                    picks.remove(p)
                    name = accounts[did].short_name
                    picks.append((aid, p[1], p[2], f"Over your credit room at {name}."))
                    moved = True
                    break
            if moved:
                break
        if not moved:
            stuck.add(did)
        picks = _merge(picks)
    totals = {}
    for did, sku, qty, _w in picks:
        totals[did] = totals.get(did, 0.0) + accounts[did].offers[sku].price * qty
    return _merge(picks), {d for d, t in totals.items() if t > accounts[d].room}


def _build(picks: list[tuple[str, str, int, str]], accounts: dict[str, Account], catalogue: Catalogue,
           unfilled: list[SplitLine], over: set[str]) -> SplitPlan:
    home = accounts.get(HOME)
    parts: dict[str, list[SplitLine]] = {}
    saving = 0.0
    for did, sku_id, qty, why in picks:
        sku = catalogue.get(sku_id)
        price = accounts[did].offers[sku_id].price
        parts.setdefault(did, []).append(SplitLine(sku_id=sku_id, brand=sku.brand if sku else sku_id,
                                                   unit=sku.unit if sku else "", qty=qty, price_rs=price,
                                                   amount_rs=round(price * qty, 2), why=why))
        h = home.offers.get(sku_id) if home else None
        if did != HOME and h is not None and " less a " in why:  # moved for price, not for stock or credit
            saving += (h.price - price) * qty
    order = sorted(parts, key=lambda d: (d != HOME, d))
    out_parts = []
    for did in order:
        a = accounts[did]
        total = round(sum(ln.amount_rs for ln in parts[did]), 2)
        out_parts.append(SplitPart(distributor_id=did, name=a.name, short_name=a.short_name, delivers=a.delivers,
                                   lines=parts[did], total_rs=total, credit_room_rs=round(a.room, 2),
                                   over_credit=did in over, simulated=did != HOME))
    moved_for_stock = sum(1 for p in out_parts if p.distributor_id != HOME for ln in p.lines
                          if ln.why.endswith(("out of stock.", "doesn't carry it.")) or " has only " in ln.why)
    return SplitPlan(parts=out_parts, unfilled=unfilled, saving_rs=round(max(saving, 0.0), 2),
                     split=len(out_parts) > 1 or (bool(out_parts) and out_parts[0].distributor_id != HOME),
                     lines_moved_for_stock=moved_for_stock, note=SIM_NOTE)
