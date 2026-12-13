"""Export an approved order as a CSV file the distributor's billing software can import.

This is a file export, not an integration: nothing is sent to the billing software. The column order lives in
EXPORT_COLUMNS, so it can follow the layout the distributor's software expects by editing one list.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .catalogue import Catalogue, Sku

IST = timezone(timedelta(hours=5, minutes=30))  # fixed offset: the slim image may not ship tzdata


@dataclass(frozen=True)
class Row:
    """Everything one CSV row can draw on: the order, one of its lines, its catalogue item and the chemist."""

    order: dict[str, Any]
    line: dict[str, Any]
    sku: Sku | None  # None when the SKU is no longer in the catalogue
    chemist: dict[str, Any]


def _sku(attr: str) -> Callable[[Row], Any]:
    return lambda r: getattr(r.sku, attr, "") if r.sku is not None else ""


def _date(r: Row) -> str:
    """The approval date in India, as YYYY-MM-DD so Excel reads it as a date."""
    raw = str(r.order.get("created_at") or "")
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10]
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(IST).date().isoformat()


# (header, value) in file order. Reorder, rename or drop entries here to match the billing software's import layout.
EXPORT_COLUMNS: tuple[tuple[str, Callable[[Row], Any]], ...] = (
    ("Item", lambda r: r.line.get("brand") or getattr(r.sku, "brand", "") or r.line.get("raw_text", "")),
    ("Pack", _sku("pack")),
    ("Unit", lambda r: r.line.get("unit") or _sku("unit")(r)),
    ("Quantity", lambda r: r.line.get("qty", "")),
    ("SKU ID", lambda r: r.line.get("sku_id") or ""),
    ("Salt", lambda r: r.line.get("molecule") or _sku("molecule")(r)),
    ("Strength", lambda r: r.line.get("strength") or _sku("strength")(r)),
    ("Order ID", lambda r: r.order.get("order_id", "")),
    ("Chemist", lambda r: r.chemist.get("shop_name") or r.order.get("chemist_id", "")),
    ("Chemist ID", lambda r: r.order.get("chemist_id", "")),
    ("Date", _date),
)


def _cell(value: Any) -> Any:
    """Keep a text cell from being run as a spreadsheet formula (=, +, -, @ at the start)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def order_csv(order: dict[str, Any], catalogue: Catalogue, chemist: dict[str, Any] | None) -> bytes:
    """The order as CSV bytes: UTF-8 with a byte-order mark and CRLF line ends, so Excel opens it cleanly."""
    buf = io.StringIO()
    writer = csv.writer(buf)  # the csv module's default line end is \r\n
    writer.writerow([header for header, _ in EXPORT_COLUMNS])
    for line in order.get("lines", []):
        row = Row(order=order, line=line, sku=catalogue.get(line.get("sku_id")), chemist=chemist or {})
        writer.writerow([_cell(value(row)) for _, value in EXPORT_COLUMNS])
    return buf.getvalue().encode("utf-8-sig")
