"""Blind spots for an alert: who in the alerting pin codes has gone quiet, so the rise may be bigger than it looks.

- Chemists who normally order every few days but have not ordered for 2 or more days.
- Chemists in the area with no orders in the last 28 days, whose sales EarlyRx cannot see at all.
- ASHAs covering the area with no visit report for 2 or more days, and pin codes with no ASHA on the roster.

Uses the per-shop order log and ASHA report log in data/extended (simulated) plus live orders and reports from the app,
which count as today. The idea of listing silent reporters beside an alert is borrowed from community surveillance
tools; the code is ours.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import pandas as pd

from .models import BlindSpot, BlindSpots

SILENT_DAYS = 2  # quiet this long, in an alerting pin, is worth a call
REGULAR_GAP_DAYS = 3  # a shop whose median gap between orders is at most this is a regular orderer
LOOKBACK_DAYS = 28


def _last_by(frame: pd.DataFrame | None, key: str, col: str, since: date, until: date) -> dict[str, list[date]]:
    if frame is None or not len(frame):
        return {}
    days = pd.to_datetime(frame[col].astype(str).str[:10], errors="coerce").dt.date
    sel = frame.assign(_d=days)
    sel = sel[(sel["_d"] >= since) & (sel["_d"] <= until)]
    return {str(k): sorted(set(g["_d"])) for k, g in sel.groupby(key)}


def _median_gap(days: list[date]) -> float | None:
    if len(days) < 3:
        return None
    gaps = sorted((b - a).days for a, b in pairwise(days))
    mid = len(gaps) // 2
    return float(gaps[mid]) if len(gaps) % 2 else (gaps[mid - 1] + gaps[mid]) / 2


def blind_spots(pins: list[str], as_of: date, ref: Any, orders: pd.DataFrame | None, asha_reports: pd.DataFrame | None,
                live_orders: list[dict[str, Any]], live_reports: list[dict[str, Any]]) -> BlindSpots:
    since = as_of - timedelta(days=LOOKBACK_DAYS - 1)  # both endpoints are inclusive
    order_days = _last_by(orders, "chemist_id", "received_at", since, as_of)
    report_days = _last_by(asha_reports, "asha_id", "date", since, as_of)
    live_shops = {str(o.get("chemist_id")) for o in live_orders}
    live_ashas = {str(r.get("asha_id")) for r in live_reports}
    pinset = set(pins)

    silent: list[BlindSpot] = []
    invisible: list[BlindSpot] = []
    for c in ref.chemists:
        if c["pin"] not in pinset:
            continue
        days = order_days.get(c["chemist_id"], [])
        area = ref.area(c["pin"])
        if c["chemist_id"] in live_shops:
            continue
        if not days:
            invisible.append(BlindSpot(kind="not_a_customer", id=c["chemist_id"], name=c["shop_name"], pin=c["pin"],
                                       area=area, why=f"No orders from this shop in the last {LOOKBACK_DAYS} days, so its sales are invisible here."))
            continue
        gap = _median_gap(days)
        quiet = (as_of - days[-1]).days
        if gap is not None and gap <= REGULAR_GAP_DAYS and quiet >= max(SILENT_DAYS, 2 * gap):
            silent.append(BlindSpot(kind="silent_chemist", id=c["chemist_id"], name=c["shop_name"], pin=c["pin"],
                                    area=area, last=days[-1].isoformat(), days_quiet=quiet,
                                    why=f"Usually orders every {gap:g} day{'s' if gap != 1 else ''}; nothing for {quiet} days."))

    ashas: list[BlindSpot] = []
    covered = set()
    for a in ref.asha:
        if a["pin"] not in pinset:
            continue
        covered.add(a["pin"])
        if a["asha_id"] in live_ashas:
            continue
        days = report_days.get(a["asha_id"], [])
        quiet = (as_of - days[-1]).days if days else None
        if quiet is None or quiet >= SILENT_DAYS:
            ashas.append(BlindSpot(kind="silent_asha", id=a["asha_id"], name=a["first_name"], pin=a["pin"],
                                   area=ref.area(a["pin"]), last=days[-1].isoformat() if days else "",
                                   days_quiet=quiet,
                                   why=f"No visit report for {quiet} days." if quiet is not None
                                   else f"No visit report in the last {LOOKBACK_DAYS} days."))
    uncovered = [BlindSpot(kind="no_asha", id=p, name=ref.area(p), pin=p, area=ref.area(p),
                           why="No ASHA on the roster for this pin code, so nobody can check on the ground and the drafted "
                               "ASHA visit list has no stops here.")
                 for p in pins if p not in covered]

    shops_total = sum(1 for c in ref.chemists if c["pin"] in pinset)
    parts = []
    if silent:
        parts.append(f"{len(silent)} regular shop{'s' if len(silent) != 1 else ''} gone quiet")
    if invisible:
        parts.append(f"{len(invisible)} of {shops_total} shops with no orders in {LOOKBACK_DAYS} days")
    if ashas:
        parts.append(f"{len(ashas)} ASHA{'s' if len(ashas) != 1 else ''} without a recent report")
    if uncovered:
        parts.append(f"{len(uncovered)} pin code{'s' if len(uncovered) != 1 else ''} with no ASHA")
    summary = ("; ".join(parts) + ". The rise may be bigger than the orders show.") if parts else \
        "Every regular shop and ASHA in these pin codes reported recently."
    return BlindSpots(silent_chemists=silent, not_customers=invisible, silent_ashas=ashas, no_asha=uncovered,
                      summary=summary[0].upper() + summary[1:], as_of=as_of.isoformat())
