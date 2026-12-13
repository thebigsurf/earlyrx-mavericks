"""What live orders added to an alert: "+5 ORS Sachet from today's approved orders, pin 400022".

The officer screen uses this to show that an order just approved is counted. It reads the same live inputs as the
signal (SignalService._live_counts): approved orders, minus units EarlyRx itself suggested ("prompted"), plus the parts
of split orders sent to other distributors. Here they are kept per pin and medicine instead of per pin and group, and
only orders approved today (the IST date, the chemist's clock) count, because the line says "today's". The signal
adds every live order to its last day; on a fresh demo they are the same orders. DEMO_AS_OF is not used here: the
signal only applies it to the history file, never to live orders. One difference from the signal: a line the chemist's
slip held (status not "matched") in a part sent to another distributor is left out here, because nobody confirmed it
and the line says "approved"; the signal still counts it. Nothing is estimated: no orders today for the
alert's pins and group means an empty list.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/counted", tags=["signal"])

IST = ZoneInfo("Asia/Kolkata")


def _local(iso: str) -> datetime | None:
    """An ISO time in the chemist's clock (IST), whatever zone the server runs in."""
    try:
        at = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return at.astimezone(IST) if at.tzinfo else at


class CountedLine(BaseModel):
    pin: str
    sku_id: str
    brand: str  # catalogue brand without the bracketed detail: "ORS Sachet (WHO formula)" -> "ORS Sachet"
    units: float
    unit: str
    orders: int  # how many live orders this came from


class Counted(BaseModel):
    alert_id: str
    group: str
    lines: list[CountedLine]
    total_units: float


def _short(brand: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", brand).strip() or brand


def today_ist() -> date:
    return datetime.now(IST).date()


def _on(order: dict[str, Any], day: date) -> bool:
    """True when the order was approved (created) on `day` in IST. No readable time means not counted."""
    at = _local(str(order.get("created_at") or ""))
    return at is not None and at.date() == day


def live_lines(store: Any, catalogue: Any, pins: list[str], group: str, day: date | None = None) -> list[CountedLine]:
    """Units approved on `day` (default: today in IST) per (pin, medicine), for these pins in this group, biggest first."""
    day = day or today_ist()
    units: dict[tuple[str, str], float] = {}
    orders: dict[tuple[str, str], set[str]] = {}

    def add(order: dict[str, Any], sku_id: str, qty: float) -> None:
        key = (order["pin"], sku_id)
        units[key] = units.get(key, 0.0) + qty
        orders.setdefault(key, set()).add(str(order.get("order_id") or id(order)))

    for order in store.list_orders():
        if order.get("pin") not in pins or not _on(order, day):
            continue
        prompted = dict(order.get("prompted") or {})  # same rule as the signal: EarlyRx's own nudge is not illness
        for line in order.get("lines", []):
            sku_id = line.get("sku_id")
            if not sku_id or line.get("group") != group:
                continue
            qty = float(line.get("qty", 1))
            cut = min(qty, float(prompted.get(sku_id, 0)))
            if cut:
                prompted[sku_id] = prompted[sku_id] - cut
            if qty - cut > 0:
                add(order, sku_id, qty - cut)
    for order in store.list_external_orders():
        if order.get("pin") not in pins or not _on(order, day):
            continue
        for line in order.get("lines", []):
            sku_id = line.get("sku_id")
            if (line.get("status") or "matched") != "matched":
                continue  # held on the chemist's slip and never confirmed: not called approved here
            if sku_id and line.get("group") == group and float(line.get("qty", 0)) > 0:
                add(order, sku_id, float(line["qty"]))

    out: list[CountedLine] = []
    for (pin, sku_id), n in units.items():
        sku = catalogue.get(sku_id)
        out.append(CountedLine(pin=pin, sku_id=sku_id, brand=_short(sku.brand) if sku else sku_id, units=n,
                               unit=sku.unit if sku else "", orders=len(orders[(pin, sku_id)])))
    out.sort(key=lambda c: (-c.units, c.pin, c.brand))
    return out


@router.get("/{alert_id}", response_model=Counted)
def counted(request: Request, alert_id: str) -> Counted:
    c = request.app.state.ctx
    alert = c.signal.alert(alert_id)  # 404 for an unknown alert
    lines = live_lines(c.store, c.catalogue, list(alert.pins), alert.group)
    return Counted(alert_id=alert_id, group=alert.group, lines=lines, total_units=sum(ln.units for ln in lines))
