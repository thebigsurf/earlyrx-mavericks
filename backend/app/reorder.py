"""Predictive reorder: what a chemist will run out of soon, from the shop's own ordering, plus what the outbreak radar
says is rising around the shop.

The shop's sales are not visible to us; its orders to the distributor are, and they track its sales over weeks. So for
each item the shop orders regularly we work out a daily rate, when the last delivery runs out, and a week's cover.

Where an open alert covers the shop's pin code for an item's illness group, a capped extra is suggested and shown as a
separate number with its reason. That extra is *prompted* demand: if the chemist accepts it, the order records it, and
the outbreak signal leaves it out, so EarlyRx never mistakes its own nudge for a new rise in illness (a feedback loop).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

import pandas as pd

from .catalogue import Catalogue
from .models import Alert, RadarItem, ReorderLine, ReorderSuggestion

HORIZON_DAYS = 3  # suggest an item if its last delivery runs out within this many days of today
COVER_DAYS = 7  # a suggested line covers a week
MIN_ORDERS = 3  # need at least this many orders of an item to trust its rate
MIN_SPAN_DAYS = 28  # rates are averaged over at least four weeks
BOOST_CAP = 2.0  # never more than double a line because of an alert
MAX_LINES = 8
OVERDUE_DAYS = 3  # an item overdue by more than this is left out rather than pushed
SIM_NOTE = "From this shop's simulated order history (90 days) and live orders in the demo."

# The only medicines an alert may add stock for: oral rehydration and supportive items a chemist sells over the
# counter. An outbreak alert must never push antibiotics (Norflox, Oflox-OZ, Metrogyl), antimotility drugs
# (loperamide), antiemetics or anything else that needs a prescription: stocking those up on the strength of an
# unconfirmed order signal invites over-the-counter antibiotic use, which public-health guidance for diarrhoea warns
# against (ORS and zinc are the treatment). Such items still get their ordinary runs-out-soon line from the shop's
# own demand, with no extra units and no alert badge. Matched on the whole molecule, so a combination is never allowed.
ALERT_TOP_UP_MOLECULES = frozenset({
    "oral rehydration salts",  # ORS, Electral
    "zinc sulphate",
    "saccharomyces boulardii", "lactic acid bacillus", "lactobacillus", "bacillus clausii",  # probiotics
})


@dataclass
class ItemHistory:
    sku_id: str
    orders: int
    total: float
    first: date
    last: date
    last_qty: float
    gap: float = 0.0  # median days between orders


def _per_week(rate: float) -> str:
    n = rate * 7
    return f"{n:.0f}" if n >= 1.5 else "1" if n >= 0.75 else "1 every two weeks" if n >= 0.35 else "a few"


def boost_factor(ratio: float) -> float:
    """Half the alert's rise, capped: a 6.6x rise in orders across a pin code is not 6.6x more for one shop to stock."""
    return round(min(1 + max(ratio - 1, 0) * 0.5, BOOST_CAP), 2)


def alert_top_up_allowed(molecule: str) -> bool:
    """True only for the oral rehydration and supportive items in ALERT_TOP_UP_MOLECULES."""
    return molecule.strip().lower() in ALERT_TOP_UP_MOLECULES


def histories(rows: Iterable[tuple[str, date, float]]) -> dict[str, ItemHistory]:
    """Per item: how many times it was ordered, total units, first and last order, and the last order's size.
    `rows` are (sku_id, day, qty); several lines of one item on one day count as one order."""
    by_day: dict[str, dict[date, float]] = {}
    for sku, day, qty in rows:
        by_day.setdefault(sku, {})
        by_day[sku][day] = by_day[sku].get(day, 0.0) + float(qty)
    out: dict[str, ItemHistory] = {}
    for sku, days in by_day.items():
        ordered = sorted(days)
        gaps = sorted((b - a).days for a, b in pairwise(ordered))
        gap = float(gaps[len(gaps) // 2]) if gaps else 0.0
        out[sku] = ItemHistory(sku, len(ordered), sum(days.values()), ordered[0], ordered[-1], days[ordered[-1]], gap)
    return out


def plan_item(h: ItemHistory, as_of: date, today: date) -> tuple[float, date, int] | None:
    """(daily rate, the day the last delivery runs out, days left from today), or None if there is too little history
    or the shop seems to have stopped ordering the item (far longer since the last order than its usual gap)."""
    if h.orders < MIN_ORDERS or h.total <= 0 or h.gap <= 0:
        return None
    if (today - h.last).days > 2 * h.gap + 7:
        return None  # dormant: seasonal, or switched to another item. Not ours to push.
    span = max((as_of - h.first).days + 1, MIN_SPAN_DAYS)
    rate = h.total / span
    # The last delivery lasts its size at the shop's rate, but never longer than twice its usual gap.
    lasts = min(max(1, round(h.last_qty / rate)), round(2 * h.gap))
    runs_out = h.last + timedelta(days=lasts)
    return rate, runs_out, (runs_out - today).days


def _shop_rows(chemist_id: str, orders: pd.DataFrame | None, lines: pd.DataFrame | None,
               live: list[dict[str, Any]], today: date) -> list[tuple[str, date, float]]:
    """History rows, then live demo orders. The demo replays the day after the history ends, so a live order counts
    as placed on that day, whatever the clock says."""
    rows: list[tuple[str, date, float]] = []
    if orders is not None and lines is not None:
        mine = orders.loc[orders["chemist_id"] == chemist_id, ["order_id", "received_at"]]
        merged = lines.merge(mine, on="order_id")
        for sku, at, qty in zip(merged["sku_id"], merged["received_at"], merged["qty"]):
            rows.append((str(sku), date.fromisoformat(str(at)[:10]), float(qty)))
    for order in live:
        if order.get("chemist_id") != chemist_id:
            continue
        day = datetime.fromisoformat(str(order.get("created_at", ""))[:19]).date() if order.get("created_at") else None
        for line in order.get("lines", []):
            if line.get("sku_id") and day:
                rows.append((line["sku_id"], min(day, today), float(line.get("qty", 0))))
    return rows


def _recent_shortages(chemist_id: str, shortages: pd.DataFrame | None, as_of: date) -> dict[str, int]:
    if shortages is None:
        return {}
    since = (as_of - timedelta(days=14)).isoformat()
    mine = shortages[(shortages["chemist_id"] == chemist_id) & (shortages["date"] >= since)]
    return {str(k): int(v) for k, v in mine.groupby("sku_id")["qty_short"].sum().items()}


def suggest(chemist: dict[str, Any], catalogue: Catalogue, alerts: list[Alert], *, as_of: date,
            orders: pd.DataFrame | None, lines: pd.DataFrame | None, shortages: pd.DataFrame | None,
            live_orders: list[dict[str, Any]], area: str, radar: list[RadarItem] | None = None) -> ReorderSuggestion:
    today = as_of + timedelta(days=1)
    pin = chemist["pin"]
    rising = {a.group: a for a in alerts
              if pin in a.pins and a.level == "alert" and a.status in ("open", "confirmed")}
    short = _recent_shortages(chemist["chemist_id"], shortages, as_of)
    out: list[ReorderLine] = []
    hist = histories(_shop_rows(chemist["chemist_id"], orders, lines, live_orders, today))
    for h in hist.values():
        sku = catalogue.get(h.sku_id)
        plan = plan_item(h, as_of, today)
        if sku is None or plan is None:
            continue
        rate, runs_out, days_left = plan
        # Never for antibiotics or other prescription items: see ALERT_TOP_UP_MOLECULES.
        alert = rising.get(sku.group) if alert_top_up_allowed(sku.molecule) else None
        horizon = HORIZON_DAYS + (4 if alert else 0)  # a rising item is worth topping up a little earlier
        if days_left > horizon or days_left < -OVERDUE_DAYS:
            continue  # long overdue: the shop likely bought it elsewhere or sells less now; not ours to push
        base = max(1, math.ceil(rate * COVER_DAYS))
        boost, boost_reason = 0, None
        if alert:
            factor = boost_factor(alert.ratio)
            boost = math.ceil(base * (factor - 1))
            label = alert.group_label or sku.group
            boost_reason = (f"{label} medicine orders around {area} are {alert.ratio:.1f}x normal, so {boost} more "
                            f"(capped at double). Not counted as new illness if you accept it.")
        # When it runs out is shown as its own label on the slip; the reason is the evidence behind it.
        reason = f"Last order {h.last_qty:g} {sku.unit} on {h.last.day} {h.last:%b}, about {_per_week(rate)} a week."
        if short.get(h.sku_id):
            reason += f" Short by {short[h.sku_id]} in the last two weeks."
        out.append(ReorderLine(
            sku_id=h.sku_id, brand=sku.brand, strength=sku.strength, unit=sku.unit, group=sku.group,
            qty=base + boost, base_qty=base, boost_qty=boost, per_week=round(rate * 7, 1), days_left=days_left,
            runs_out=runs_out.isoformat(), last_ordered=h.last.isoformat(), last_qty=int(h.last_qty),
            reason=reason, boost_reason=boost_reason,
        ))
    out.extend(_radar_lines(chemist, catalogue, rising, radar or [], hist, {ln.sku_id for ln in out}, area, today))
    out.sort(key=lambda ln: (ln.boost_qty == 0, ln.days_left, -ln.per_week))
    return ReorderSuggestion(chemist_id=chemist["chemist_id"], as_of=as_of.isoformat(), today=today.isoformat(),
                             lines=out[:MAX_LINES], note=SIM_NOTE,
                             rising=[a.group_label or a.group for a in rising.values()])


def _radar_lines(chemist: dict[str, Any], catalogue: Catalogue, rising: dict[str, Alert], radar: list[RadarItem],
                 hist: dict[str, ItemHistory], taken: set[str], area: str, today: date) -> list[ReorderLine]:
    """Items the stock radar says are moving in this pin code's rising illness group that the shop isn't due to
    reorder anyway: a small top-up, all of it prompted (left out of the outbreak signal if accepted)."""
    out: list[ReorderLine] = []
    for item in radar:
        alert = rising.get(item.group)
        if item.pin != chemist["pin"] or alert is None:
            continue
        allowed = [r for r in item.skus if (c := catalogue.get(r.sku_id)) and alert_top_up_allowed(c.molecule)]
        for r in allowed[:3]:
            sku = catalogue.get(r.sku_id)
            h = hist.get(r.sku_id)
            if sku is None or r.sku_id in taken or (h is not None and (today - h.last).days <= 3):
                continue  # already on the list, or ordered in the last few days
            shops = max(item.chemists_affected, 1)
            qty = max(1, math.ceil(r.suggested_qty / shops / 2))  # half a share of the pin's suggested top-up
            had = f"Last ordered {h.last.day} {h.last:%b}." if h else "Not ordered in the last 90 days."
            label = alert.group_label or item.group
            out.append(ReorderLine(
                sku_id=sku.sku_id, brand=sku.brand, strength=sku.strength, unit=sku.unit, group=sku.group,
                qty=qty, base_qty=0, boost_qty=qty, per_week=0.0, days_left=0, runs_out="",
                last_ordered=h.last.isoformat() if h else "", last_qty=int(h.last_qty) if h else 0,
                reason=f"{label} medicine orders nearby are {alert.ratio:.1f}x normal. {had}",
                boost_reason="All of it is suggested because of the alert, so none of it counts as new illness.",
            ))
            taken.add(sku.sku_id)
    return out[:3]


def order_text(lines: list[ReorderLine]) -> str:
    """The order as a chemist would write it, for the distributor's inbox."""
    return ", ".join(f"{ln.brand} {ln.qty} {ln.unit}" for ln in lines)
