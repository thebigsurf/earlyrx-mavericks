"""The finale's "counted" beat: approving Rakesh's spoken order visibly moves the Sion alert on the officer screen.

Rakesh's shop (CH020) is in pin 400022, inside the Sion diarrhoea alert. His order "ORS paanch" adds 5 units there,
and the alert's shown numbers (shops moving, confidence, x normal) go up. If this stops being true, the demo script
line "the order we just placed is counted here" must change.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

from app.counted import IST, live_lines
from tests.conftest import needs_real_data

SAYS = "Dolo 650 das patta, ORS paanch, Crocin ek box"
ALERT = "diarrhoea-400019"


def _alert(client: TestClient) -> dict:
    resp = client.get(f"/api/alerts/{ALERT}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _approve_hero_order(client: TestClient) -> None:
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": SAYS}).json()
    parsed = client.post("/api/orders/parse", data={"chemist_id": "CH020", "message_id": sent["message_id"], "text": SAYS}).json()
    lines = [{k: ln[k] for k in ("raw_text", "sku_id", "qty", "status", "unit", "brand", "group") if k in ln} for ln in parsed["lines"]]
    resp = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": sent["message_id"], "lines": lines,
                                            "approved_by": "clerk@saikrupa.demo"})
    assert resp.status_code == 200, resp.text


@needs_real_data
def test_approving_the_hero_order_moves_the_sion_alert(client: TestClient) -> None:
    before = _alert(client)
    today_before = {p["pin"]: p["today"] for p in before["pin_details"]}

    _approve_hero_order(client)
    after = _alert(client)
    today_after = {p["pin"]: p["today"] for p in after["pin_details"]}

    assert today_after["400022"] - today_before["400022"] == 5  # ORS paanch, nothing else in the diarrhoea group
    assert today_after["400019"] == today_before["400019"]
    # What the officer sees change, as the screen rounds it: shops moving, confidence, and x normal.
    assert round(after["breadth"] * 100) > round(before["breadth"] * 100)
    assert round(after["confidence"] * 100) > round(before["confidence"] * 100)
    assert after["ratio"] > before["ratio"]


def _counted(client: TestClient) -> dict:
    resp = client.get(f"/api/counted/{ALERT}")
    assert resp.status_code == 200, resp.text
    return resp.json()


@needs_real_data
def test_counted_line_appears_after_an_approved_order(client: TestClient) -> None:
    _approve_hero_order(client)
    got = _counted(client)
    assert got["group"] == "diarrhoea"
    # Only the ORS line is in the alert's group; Dolo and Crocin are fever medicines.
    assert [(ln["pin"], ln["brand"], ln["units"], ln["orders"]) for ln in got["lines"]] == [("400022", "ORS Sachet", 5.0, 1)]
    assert got["total_units"] == 5.0


@needs_real_data
def test_counted_is_empty_with_no_live_orders_and_after_a_reset(client: TestClient) -> None:
    assert _counted(client) == {"alert_id": ALERT, "group": "diarrhoea", "lines": [], "total_units": 0.0}
    _approve_hero_order(client)
    assert _counted(client)["lines"]
    assert client.post("/api/demo/reset").status_code == 200
    assert _counted(client)["lines"] == []


@needs_real_data
def test_counted_agrees_with_the_signal_live_counts(client: TestClient) -> None:
    _approve_hero_order(client)
    _approve_hero_order(client)
    signal = client.app.state.ctx.signal
    from_signal = sum(lc.units for lc in signal._live_counts() if lc.pin == "400022" and lc.group == "diarrhoea")
    assert _counted(client)["total_units"] == from_signal == 10.0


@needs_real_data
def test_counted_unknown_alert_is_404(client: TestClient) -> None:
    assert client.get("/api/counted/nope-000000").status_code == 404


@needs_real_data
def test_counted_only_counts_orders_approved_today_in_ist(client: TestClient) -> None:
    """On a persistent disk, yesterday's approved order must not be labelled as today's."""
    _approve_hero_order(client)
    store = client.app.state.ctx.store
    order = store.list_orders()[0]
    assert client.post("/api/demo/reset").status_code == 200

    yesterday = (datetime.now(IST) - timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)
    store.add_order({**order, "order_id": "ord_yesterday", "created_at": yesterday.isoformat()})
    assert _counted(client)["lines"] == []

    _approve_hero_order(client)  # approved now, so today
    got = _counted(client)
    assert [(ln["pin"], ln["brand"], ln["units"], ln["orders"]) for ln in got["lines"]] == [("400022", "ORS Sachet", 5.0, 1)]


class _Store:
    def __init__(self, orders: list[dict]) -> None:
        self.orders = orders

    def list_orders(self) -> list[dict]:
        return self.orders

    def list_external_orders(self) -> list[dict]:
        return []


class _NoCatalogue:
    def get(self, sku_id: str) -> None:
        return None


def test_counted_day_is_the_ist_date_not_the_utc_date() -> None:
    # 20:00 UTC on 1 Dec is 01:30 IST on 2 Dec.
    order = {"order_id": "o1", "pin": "400022", "chemist_id": "CH020", "created_at": "2026-12-01T20:00:00+00:00",
             "lines": [{"sku_id": "SKU0021", "group": "diarrhoea", "qty": 5}]}
    store = _Store([order])
    assert [ln.units for ln in live_lines(store, _NoCatalogue(), ["400022"], "diarrhoea", day=date(2026, 12, 2))] == [5.0]
    assert live_lines(store, _NoCatalogue(), ["400022"], "diarrhoea", day=date(2026, 12, 1)) == []
    # No readable time: not counted as today.
    assert live_lines(_Store([{**order, "created_at": ""}]), _NoCatalogue(), ["400022"], "diarrhoea", day=date(2026, 12, 2)) == []


# A split order: Sai Krupa's part (Dolo) lands in the clerk's inbox, Mehta's part (ORS, zinc) is an external order.
SPLIT_SAYS = "Dolo 650 das patta, ORS pachaas, zinc bees patta"


def _send_split(client: TestClient, hold: str = "") -> dict:
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": SPLIT_SAYS}).json()
    items = [{"sku_id": ln["sku_id"], "qty": ln["qty"],
              **({"status": "uncertain", "reason": "Count not clear on the slip."} if hold and ln["brand"].startswith(hold) else {})}
             for ln in preview["lines"]]
    sent = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": SPLIT_SAYS, "lines": items})
    assert sent.status_code == 200, sent.text
    return sent.json()


def _approve_inbox_part(client: TestClient, message_id: str) -> None:
    parse = client.app.state.ctx.store.get_parse(message_id)
    lines = [{**{k: ln[k] for k in ("raw_text", "sku_id", "qty", "unit", "brand", "group") if ln.get(k) is not None}, "status": "matched"}
             for ln in parse["lines"]]
    resp = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": message_id, "lines": lines,
                                            "approved_by": "clerk@saikrupa.demo"})
    assert resp.status_code == 200, resp.text


def _live(client: TestClient, group: str) -> list[tuple[str, float, int]]:
    c = client.app.state.ctx
    return [(ln.brand, ln.units, ln.orders) for ln in live_lines(c.store, c.catalogue, ["400022"], group)]


@needs_real_data
def test_split_order_counts_the_inbox_part_and_the_external_part_once_each(client: TestClient) -> None:
    sent = _send_split(client)
    assert [e["distributor"] for e in sent["elsewhere"]] == ["Mehta"]
    diarrhoea = [("ORS Sachet", 50.0, 1), ("Zinc Dispersible Tablet", 20.0, 1)]
    assert _live(client, "diarrhoea") == diarrhoea  # the external part counts when it is sent, as in the signal
    assert _live(client, "fever") == []  # the inbox part is not counted before the clerk approves it

    _approve_inbox_part(client, sent["message_id"])
    assert _live(client, "fever") == [("Dolo 650", 10.0, 1)]
    assert _live(client, "diarrhoea") == diarrhoea  # approving the inbox part does not add the external part again
    signal = client.app.state.ctx.signal
    assert sum(lc.units for lc in signal._live_counts() if lc.pin == "400022") == 80.0
    assert _counted(client)["total_units"] == 70.0


@needs_real_data
def test_held_inbox_line_is_not_counted_before_the_clerk_approves(client: TestClient) -> None:
    sent = _send_split(client, hold="Dolo")
    held = client.app.state.ctx.store.get_parse(sent["message_id"])["lines"]
    assert [ln["status"] for ln in held] == ["uncertain"]
    assert _live(client, "fever") == []
    _approve_inbox_part(client, sent["message_id"])
    assert _live(client, "fever") == [("Dolo 650", 10.0, 1)]


@needs_real_data
def test_held_line_sent_to_another_distributor_is_not_called_approved(client: TestClient) -> None:
    """No clerk sees the external part, so its held line is never confirmed. The signal counts it; this line does not."""
    _send_split(client, hold="ORS")
    ext = client.app.state.ctx.store.list_external_orders()
    assert [(ln["brand"], ln.get("status")) for o in ext for ln in o["lines"]] == [
        ("ORS Sachet (WHO formula)", "uncertain"), ("Zinc Dispersible Tablet", None)]
    assert _live(client, "diarrhoea") == [("Zinc Dispersible Tablet", 20.0, 1)]
    signal = client.app.state.ctx.signal
    assert sum(lc.units for lc in signal._live_counts() if lc.pin == "400022" and lc.group == "diarrhoea") == 70.0
