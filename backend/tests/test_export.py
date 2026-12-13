"""Order export: an approved order downloads as a CSV that Excel opens cleanly (UTF-8 BOM, header row, CRLF)."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi.testclient import TestClient

from app import export
from app.catalogue import Catalogue
from tests.conftest import needs_real_data

HEADER = ["Item", "Pack", "Unit", "Quantity", "SKU ID", "Salt", "Strength", "Order ID", "Chemist", "Chemist ID", "Date"]


def _rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


def _approve(client: TestClient) -> tuple[str, dict[str, Any]]:
    message = next(m for m in client.get("/api/inbox").json() if m["type"] == "voice")
    parsed = client.post("/api/orders/parse", data={"message_id": message["id"], "chemist_id": message["chemist_id"]})
    lines = [ln for ln in parsed.json()["lines"] if ln["sku_id"]]
    created = client.post("/api/orders", json={"chemist_id": message["chemist_id"], "message_id": message["id"],
                                               "lines": lines, "approved_by": "Rohan"})
    assert created.status_code == 200, created.text
    order_id = created.json()["order_id"]
    return order_id, next(o for o in client.get("/api/orders").json() if o["order_id"] == order_id)


@needs_real_data
def test_approved_order_downloads_as_excel_friendly_csv(client: TestClient) -> None:
    order_id, order = _approve(client)
    r = client.get(f"/api/orders/{order_id}/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == f'attachment; filename="earlyrx-{order_id}.csv"'
    assert r.content.startswith(b"\xef\xbb\xbf")  # BOM, so Excel reads the file as UTF-8
    assert b"\r\n" in r.content and r.content.count(b"\r\n") == len(order["lines"]) + 1

    rows = _rows(r.content)
    assert rows[0] == HEADER
    assert len(rows) == len(order["lines"]) + 1
    cat = client.app.state.ctx.catalogue  # type: ignore[attr-defined]
    chemist = client.app.state.ctx.ref.chemist(order["chemist_id"])  # type: ignore[attr-defined]
    for row, line in zip(rows[1:], order["lines"], strict=True):
        cell = dict(zip(HEADER, row, strict=True))
        sku = cat.get(line["sku_id"])
        assert cell["Item"] == line["brand"] == sku.brand
        assert cell["Pack"] == sku.pack and cell["Pack"]
        assert cell["Unit"] == line["unit"]
        assert cell["Quantity"] == str(line["qty"])
        assert cell["SKU ID"] == line["sku_id"]
        assert cell["Salt"] == sku.molecule and cell["Strength"] == sku.strength
        assert cell["Order ID"] == order_id
        assert cell["Chemist"] == chemist["shop_name"] and cell["Chemist ID"] == order["chemist_id"]
        assert len(cell["Date"]) == 10 and cell["Date"][4] == "-"


def test_unknown_order_is_a_404(fixture_client: TestClient) -> None:
    r = fixture_client.get("/api/orders/ord_nope/export.csv")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_column_order_comes_from_one_constant(fixture_catalogue: Catalogue, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    sku = next(iter(fixture_catalogue.skus.values()))
    order = {"order_id": "ord_1", "chemist_id": "CH001", "created_at": "2026-12-01T20:00:00+00:00",
             "lines": [{"raw_text": "x", "sku_id": sku.sku_id, "qty": 3, "unit": "strip"}]}
    default = _rows(export.order_csv(order, fixture_catalogue, {"shop_name": "Unity Medical"}))
    assert default[0] == HEADER
    assert default[1][HEADER.index("Item")] == sku.brand  # filled from the catalogue when the line lacks it
    assert default[1][HEADER.index("Date")] == "2026-12-02"  # 20:00 UTC is the next morning in India

    swapped = (export.EXPORT_COLUMNS[3], export.EXPORT_COLUMNS[4], export.EXPORT_COLUMNS[0])
    monkeypatch.setattr(export, "EXPORT_COLUMNS", swapped)
    assert _rows(export.order_csv(order, fixture_catalogue, None)) == [["Quantity", "SKU ID", "Item"],
                                                                      ["3", sku.sku_id, sku.brand]]


def test_hindi_text_survives_and_formula_like_cells_are_neutralised(fixture_catalogue: Catalogue) -> None:
    order = {"order_id": "ord_2", "chemist_id": "CH009", "created_at": "bad date",
             "lines": [{"raw_text": "=HYPERLINK(1)", "sku_id": None, "qty": 1}]}
    rows = _rows(export.order_csv(order, fixture_catalogue, {"shop_name": "शिव मेडिकल"}))
    cell = dict(zip(HEADER, rows[1], strict=True))
    assert cell["Chemist"] == "शिव मेडिकल"
    assert cell["Item"] == "'=HYPERLINK(1)"
    assert cell["Pack"] == "" and cell["Date"] == "bad date"[:10]
