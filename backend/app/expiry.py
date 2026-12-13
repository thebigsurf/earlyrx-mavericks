"""Expiry on the chemist's shelf, and the return drafted before it is too late.

The shop's shelf is not visible to us. What is visible is every delivery the usual distributor made to it (quantity
supplied plus scheme free goods, which is often the stock that ends up expiring) and the distributor's own batch
records. From those:

1. How fast the shop sells each item: the units it ordered before its latest delivery, over the time they lasted. An
   item the shop has stopped ordering (far longer than its usual gap) is assumed to sell at a fifth of that pace.
2. What is left from each delivery, first in, first out.
3. Which batch each delivery carried: the distributor ships first-expiry-first-out, so the earliest-expiring batch
   made before the delivery and with at least a month of life left. Deliveries of one batch are one lot.
4. How much of each batch will not sell before it expires. That is what to send back, inside the distributor's return
   window, with the checks that get expiry claims rejected done before it goes.

Where an open outbreak alert covers the shop's pin code for the item's illness group, the item is expected to sell
faster (the same capped factor the reorder uses), and if that is enough to clear it the advice is to keep it. A return
is never demand: it does not touch the outbreak signal.

Everything here is computed at request time from the simulated order history and batch list; the return terms are
the simulated distributor's.
"""

from __future__ import annotations

import calendar
import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

import pandas as pd

from .catalogue import Catalogue
from .models import Alert, ExpiryAction, ExpiryLot, ExpiryReport, ReturnTerms
from .reorder import boost_factor

HORIZON_DAYS = 90  # warn about batches expiring within this many days
OPENS_BEFORE = 60  # the distributor takes expiry returns from this many days before the expiry month ends
CLOSES_AFTER = 30  # ... until this many days after it
SHOW_EXPIRED_DAYS = 60  # expired lots older than this are left out: they are long off the shelf or written off
MIN_SPAN_DAYS = 28  # rates are averaged over at least four weeks
DORMANT_FACTOR = 0.2  # an item the shop stopped ordering still sells, slowly
SINGLE_ORDER_DAYS = 90  # an item ordered once is assumed to sell over three months
FRESH_DAYS = 30  # a distributor ships a batch with at least a month left
SIM_NOTE = ("Estimated from this shop's simulated deliveries and the distributor's simulated batch list. "
            "Return terms are the simulated distributor's.")


def month_start(ym: str) -> date:
    y, m = (int(x) for x in ym.split("-")[:2])
    return date(y, m, 1)


def month_end(ym: str) -> date:
    y, m = (int(x) for x in ym.split("-")[:2])
    return date(y, m, calendar.monthrange(y, m)[1])


@dataclass(frozen=True)
class Batch:
    batch_no: str
    made: date
    expiry: str  # YYYY-MM
    expires_on: date


@dataclass
class Lot:
    delivered: date
    qty: float


def load_batches(frame: pd.DataFrame | None) -> dict[str, list[Batch]]:
    """The distributor's batches per item, earliest expiry first."""
    out: dict[str, list[Batch]] = {}
    if frame is None:
        return out
    for sku, no, mfg, exp in zip(frame["sku_id"], frame["batch_no"], frame["mfg"], frame["expiry"], strict=True):
        try:
            b = Batch(str(no), month_start(str(mfg)), str(exp)[:7], month_end(str(exp)))
        except (ValueError, TypeError):
            continue
        out.setdefault(str(sku), []).append(b)
    for batches in out.values():
        batches.sort(key=lambda b: (b.expires_on, b.batch_no))
    return out


def pick_batch(batches: list[Batch], delivered: date) -> Batch | None:
    """First expiry, first out: the earliest-expiring batch already made and with a month of life left."""
    for b in batches:
        if b.made <= delivered and b.expires_on > delivered + timedelta(days=FRESH_DAYS):
            return b
    return None


def deliveries(chemist_id: str, orders: pd.DataFrame | None, lines: pd.DataFrame | None,
               live: Iterable[dict[str, Any]], today: date) -> dict[str, list[Lot]]:
    """What the usual distributor actually delivered to this shop, per item and day: supplied plus free goods, under
    the item that went out (a substitute where one was sent). Live demo orders count as delivered on the demo day."""
    by: dict[str, dict[date, float]] = {}

    def add(sku: str, day: date, qty: float) -> None:
        if qty > 0:
            by.setdefault(sku, {})
            by[sku][day] = by[sku].get(day, 0.0) + qty

    if orders is not None and lines is not None:
        mine = orders.loc[orders["chemist_id"] == chemist_id, ["order_id", "received_at"]]
        merged = lines.merge(mine, on="order_id")
        sub = merged["substituted_sku_id"].fillna("").astype(str) if "substituted_sku_id" in merged else None
        for i, row in enumerate(merged.itertuples(index=False)):
            sku = (sub.iloc[i] if sub is not None and sub.iloc[i] else str(row.sku_id))
            qty = float(row.qty_supplied or 0) + float(getattr(row, "free_qty", 0) or 0)
            add(sku, date.fromisoformat(str(row.received_at)[:10]), qty)
    for order in live:
        if order.get("chemist_id") != chemist_id or not order.get("created_at"):
            continue
        day = min(datetime.fromisoformat(str(order["created_at"])[:19]).date(), today)
        for ln in order.get("lines", []):
            if ln.get("sku_id"):
                add(ln["sku_id"], day, float(ln.get("qty", 0)))
    return {sku: [Lot(d, q) for d, q in sorted(days.items())] for sku, days in by.items()}


@dataclass(frozen=True)
class Pace:
    rate: float  # units a day while the shop was ordering it
    now: float  # units a day today (slower if dormant)
    dormant: bool
    last: date
    gap: float


def pace(lots: list[Lot], today: date) -> Pace:
    first, last = lots[0].delivered, lots[-1].delivered
    if len(lots) == 1:
        rate = lots[0].qty / SINGLE_ORDER_DAYS
        return Pace(rate, rate, False, last, float(SINGLE_ORDER_DAYS))
    gaps = sorted((b.delivered - a.delivered).days for a, b in pairwise(lots))
    gap = float(gaps[len(gaps) // 2])
    rate = sum(lot.qty for lot in lots[:-1]) / max((last - first).days, MIN_SPAN_DAYS)
    dormant = (today - last).days > 2 * gap + 7
    return Pace(rate, rate * DORMANT_FACTOR if dormant else rate, dormant, last, gap)


def consumed(lots: list[Lot], p: Pace, today: date) -> float:
    first = lots[0].delivered
    if not p.dormant:
        return p.rate * (today - first).days
    active_end = p.last + timedelta(days=p.gap)
    return p.rate * (active_end - first).days + p.now * (today - active_end).days


def on_shelf(lots: list[Lot], used: float) -> list[Lot]:
    """What is left of each delivery once `used` units have sold, oldest first."""
    out: list[Lot] = []
    for lot in lots:
        take = min(lot.qty, used)
        used -= take
        if lot.qty - take >= 1:
            out.append(Lot(lot.delivered, math.floor(lot.qty - take)))
    return out


def _d(day: date) -> str:
    return f"{day.day} {day:%b}"


def terms(home: str) -> ReturnTerms:
    return ReturnTerms(
        distributor=home, opens_days_before=OPENS_BEFORE, closes_days_after=CLOSES_AFTER, min_value_rs=0.0,
        checklist=[
            "Full strips and sealed packs only, no cut strips.",
            "A photo of each batch number and expiry date.",
            f"Only batches {home} supplied: EarlyRx matches each to its delivery.",
            "The claim value is filled in at your invoiced price.",
        ],
    )


def shelf_report(chemist: dict[str, Any], catalogue: Catalogue, *, today: date, home: str,
                 orders: pd.DataFrame | None, lines: pd.DataFrame | None, batches: pd.DataFrame | None,
                 prices: dict[str, float], live_orders: list[dict[str, Any]], alerts: list[Alert], area: str,
                 claimed: dict[tuple[str, str], int] | None = None) -> ExpiryReport:
    claimed = claimed or {}
    pin = chemist["pin"]
    rising = {a.group: a for a in alerts if pin in a.pins and a.level == "alert" and a.status in ("open", "confirmed")}
    by_sku = load_batches(batches)
    out: list[ExpiryLot] = []
    for sku_id, lots in deliveries(chemist["chemist_id"], orders, lines, live_orders, today).items():
        sku = catalogue.get(sku_id)
        if sku is None:
            continue
        p = pace(lots, today)
        ahead = 0.0  # units in front of this lot on the shelf, which sell first
        for batch, qty, delivered in _by_batch(on_shelf(lots, consumed(lots, p, today)), by_sku.get(sku_id, [])):
            left = int(qty) - claimed.get((sku_id, batch.batch_no), 0)  # what was sent back is off the shelf
            if left < 1:
                continue
            days_left = (batch.expires_on - today).days
            # Returned or expired packs no longer compete for sales ahead of the next batch.
            in_front = ahead
            if days_left > 0:
                ahead += left
            if days_left > HORIZON_DAYS or days_left < -SHOW_EXPIRED_DAYS:
                continue
            sells = _sells(p.now, days_left, in_front, left)
            at_risk = left - sells
            if at_risk < 1:
                continue
            alert = rising.get(sku.group) if days_left > 0 else None
            action: ExpiryAction
            keep = alert is not None and _sells(p.now * boost_factor(alert.ratio), days_left, in_front, left) >= left
            opens = batch.expires_on - timedelta(days=OPENS_BEFORE)
            closes = batch.expires_on + timedelta(days=CLOSES_AFTER)
            why = (f"You last ordered it on {_d(p.last)}, so about {at_risk} won't sell before it expires."
                   if p.dormant else f"About {at_risk} won't sell before it expires at your pace.")
            if keep and alert is not None:
                action, advice = "keep", (
                    f"{alert.group_label or sku.group} medicine orders around {area} are {alert.ratio:.1f}x normal, "
                    "so it should sell in time. Keep it at the front.")
            elif today > closes:
                action, advice = "too_late", (
                    f"Expired, and {home}'s return window closed on {_d(closes)}. Take it off the shelf.")
            elif today < opens:
                action, advice = "wait", f"{why} Keep it at the front; {home} takes it back from {_d(opens)}."
            elif days_left < 0:
                action, advice = "return", f"Take it off the shelf and send it back by {_d(closes)}."
            else:
                action, advice = "return", f"{why} Send it back by {_d(closes)}."
            ptr = prices.get(sku_id, 0.0)
            out.append(ExpiryLot(
                sku_id=sku_id, brand=sku.brand, strength=sku.strength, unit=sku.unit, group=sku.group,
                batch_no=batch.batch_no, expiry=batch.expiry, expires_on=batch.expires_on.isoformat(),
                days_left=days_left, delivered_on=delivered.isoformat(), left=left, sells=sells, at_risk=at_risk,
                ptr_rs=ptr, value_rs=round(at_risk * ptr, 2), dormant=p.dormant, action=action, advice=advice,
                return_opens=opens.isoformat(), return_closes=closes.isoformat(),
                claimed=claimed.get((sku_id, batch.batch_no), 0),
            ))
    order = {"return": 0, "wait": 1, "keep": 2, "too_late": 3}
    out.sort(key=lambda lot: (order[lot.action], lot.return_closes if lot.action == "return" else "", -lot.value_rs))
    returnable = round(sum(lot.value_rs for lot in out if lot.action == "return"), 2)
    return ExpiryReport(chemist_id=chemist["chemist_id"], today=today.isoformat(), home=home, lots=out,
                        returnable_rs=returnable, terms=terms(home), note=SIM_NOTE)


def _by_batch(shelf: list[Lot], batches: list[Batch]) -> list[tuple[Batch, float, date]]:
    """Shelf lots by the batch each delivery carried, oldest first; deliveries of one batch are one lot. A delivery
    no batch on record fits is left out: EarlyRx never puts a batch on a return it can't trace."""
    out: list[tuple[Batch, float, date]] = []
    for lot in shelf:
        batch = pick_batch(batches, lot.delivered)
        if batch is None:
            continue
        if out and out[-1][0] == batch:
            out[-1] = (batch, out[-1][1] + lot.qty, out[-1][2])
        else:
            out.append((batch, lot.qty, lot.delivered))
    return out


def _sells(rate: float, days_left: int, in_front: float, left: int) -> int:
    """Units of this lot likely to sell before it expires, once the stock in front of it has gone."""
    return int(min(max(rate * max(days_left, 0) - in_front, 0.0), float(left)))


def rejected_sentence(claims: pd.DataFrame | None, home: str) -> str:
    """The distributor's own record of rejected expiry claims, as the reason the checks exist."""
    if claims is None or not len(claims):
        return ""
    e = claims[claims["type"] == "expiry"]
    rej = e[e["status"] == "rejected"]
    if not len(e) or not len(rej):
        return ""
    reasons = rej["reject_reason"].value_counts()
    words = {"batch_not_supplied_by_us": "a batch it didn't supply", "zero_value_claim_not_allowed": "no claim value",
             "outside_return_window": "outside the return window"}
    parts = [f"{n} for {words.get(str(r), str(r).replace('_', ' '))}" for r, n in reasons.items()]
    return (f"{home} rejected {len(rej)} of {len(e)} expiry claims in its records: {', '.join(parts)}. "
            "EarlyRx checks all of these before you send.")
