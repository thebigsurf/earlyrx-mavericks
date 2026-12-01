"""Predictive reorder: the maths on a hand-made history, then the full loop on the real seed data (suggest, send,
approve), and that EarlyRx's own alert-driven extra never reaches the outbreak signal."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.reorder import ItemHistory, boost_factor, histories, plan_item
from tests.conftest import needs_real_data

AS_OF = date(2026, 11, 19)
TODAY = AS_OF + timedelta(days=1)


def test_boost_is_half_the_rise_and_capped_at_double() -> None:
    assert boost_factor(1.0) == 1.0
    assert boost_factor(0.5) == 1.0  # a fall never cuts an order
    assert boost_factor(2.0) == 1.5
    assert boost_factor(6.6) == 2.0


def test_same_day_lines_count_as_one_order() -> None:
    d = date(2026, 11, 1)
    h = histories([("A", d, 2), ("A", d, 3), ("A", d + timedelta(days=7), 4), ("B", d, 1)])["A"]
    assert (h.orders, h.total, h.last_qty, h.gap) == (2, 9.0, 4.0, 7.0)


def _weekly(last: date, qty: float = 7, orders: int = 6) -> ItemHistory:
    first = last - timedelta(days=7 * (orders - 1))
    return ItemHistory("A", orders, qty * orders, first, last, qty, 7.0)


def test_plan_item_runs_out_after_the_last_delivery_at_the_shop_rate() -> None:
    plan = plan_item(_weekly(date(2026, 11, 14)), AS_OF, TODAY)
    assert plan is not None
    rate, runs_out, days_left = plan
    assert round(rate, 2) == 1.02  # 42 units over the 41 days from the first order to as_of
    assert runs_out == date(2026, 11, 21) and days_left == 1  # 7 units last about 7 days


def test_plan_item_needs_enough_history_and_skips_dormant_items() -> None:
    assert plan_item(_weekly(date(2026, 11, 14), orders=2), AS_OF, TODAY) is None
    assert plan_item(_weekly(date(2026, 10, 1)), AS_OF, TODAY) is None  # 50 days since a weekly item: stopped


@needs_real_data
def test_unity_medical_gets_due_items_and_alert_top_ups(client: TestClient) -> None:
    s = client.get("/api/chemist/reorder", params={"chemist_id": "CH020"}).json()
    assert s["today"] == "2026-11-20" and "Diarrhoea and vomiting" in s["rising"]
    lines = s["lines"]
    assert 1 <= len(lines) <= 8
    for ln in lines:
        assert ln["qty"] == ln["base_qty"] + ln["boost_qty"] and ln["reason"]
        assert ln["boost_qty"] <= max(ln["base_qty"], ln["qty"])  # never more than double, radar lines are all extra
        assert (ln["boost_qty"] > 0) == bool(ln["boost_reason"])
        assert ln["days_left"] >= -3
    boosted = [ln for ln in lines if ln["boost_qty"]]
    assert boosted and all(ln["group"] == "diarrhoea" for ln in boosted)
    assert any(ln["base_qty"] == 0 for ln in boosted), "the radar should add an item the shop isn't due to reorder"
    assert lines[: len(boosted)] == boosted  # alert lines come first
    assert client.get("/api/chemist/reorder", params={"chemist_id": "nope"}).status_code == 404


@needs_real_data
def test_a_shop_with_no_alert_gets_no_boost(client: TestClient) -> None:
    alert_pins = {p for a in client.get("/api/alerts").json() for p in a["pins"]}
    calm = next(c for c in client.get("/api/chemists").json() if c["pin"] not in alert_pins)
    s = client.get("/api/chemist/reorder", params={"chemist_id": calm["chemist_id"]}).json()
    assert s["rising"] == [] and all(ln["boost_qty"] == 0 for ln in s["lines"])


@needs_real_data
def test_accepted_reorder_reaches_the_inbox_and_its_extra_skips_the_signal(client: TestClient) -> None:
    lines = client.get("/api/chemist/reorder", params={"chemist_id": "CH020"}).json()["lines"]
    send = [{"sku_id": ln["sku_id"], "qty": ln["qty"], "boost_qty": ln["boost_qty"]} for ln in lines]
    extra = {ln["sku_id"]: ln["boost_qty"] for ln in lines if ln["boost_qty"]}

    sent = client.post("/api/chemist/reorder", json={"chemist_id": "CH020", "lines": send})
    assert sent.status_code == 200, sent.text
    msg_id = sent.json()["message_id"]
    msg = next(m for m in client.get("/api/inbox").json() if m["id"] == msg_id)
    assert msg["status"] == "parsed" and msg["chemist_id"] == "CH020" and msg["source"] == "reorder"
    order_lines = msg["parsed"]["lines"]
    assert [(ln["sku_id"], ln["qty"]) for ln in order_lines] == [(s["sku_id"], s["qty"]) for s in send]
    approved = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": msg_id, "lines": order_lines,
                                                "approved_by": "Aman"})
    assert approved.status_code == 200, approved.text
    order = client.get("/api/orders").json()[0]
    assert order["prompted"] == extra

    signal = client.app.state.ctx.signal  # type: ignore[attr-defined]
    counted = sum(c.units for c in signal._live_counts())
    total = sum(ln["qty"] for ln in order["lines"] if ln.get("group"))
    assert counted == total - sum(extra.values())
    kinds = {a["kind"] for a in client.get("/api/audit").json()}
    assert {"reorder_sent", "order_approved"} <= kinds


@needs_real_data
def test_send_rejects_unknown_items_and_caps_the_extra(client: TestClient) -> None:
    bad = client.post("/api/chemist/reorder", json={"chemist_id": "CH020", "lines": [{"sku_id": "x", "qty": 1}]})
    assert bad.status_code == 400
    sku = client.get("/api/chemist/reorder", params={"chemist_id": "CH020"}).json()["lines"][0]["sku_id"]
    ok = client.post("/api/chemist/reorder", json={"chemist_id": "CH020",
                                                    "lines": [{"sku_id": sku, "qty": 2, "boost_qty": 9}]})
    assert ok.status_code == 200
    audit = next(a for a in client.get("/api/audit").json() if a["kind"] == "reorder_sent")
    assert audit["detail"]["prompted"] == {sku: 2}
