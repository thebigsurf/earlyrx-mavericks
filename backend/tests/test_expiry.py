"""Expiry on the chemist's shelf: the shelf model on hand-made deliveries (pace, first in first out, the batch each
delivery carried, the return window, an outbreak alert that clears the stock), then the loop on the seed data: the
warnings for a shop, a checked return sent and taken off the shelf, the checks that get expiry claims rejected, and
that a return never touches the outbreak signal."""

from __future__ import annotations

from datetime import date

import pandas as pd
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.expiry import (
    Lot,
    consumed,
    deliveries,
    load_batches,
    on_shelf,
    pace,
    pick_batch,
    shelf_report,
)
from app.models import Alert
from tests.conftest import needs_real_data

TODAY = date(2026, 11, 20)
SHOP = {"chemist_id": "CH900", "pin": "400070"}


def _frames(rows: list[tuple[str, str, int, int]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(order_id, day, qty supplied, free goods) for one item, SKU0027 (Ondem 4)."""
    orders = pd.DataFrame([{"order_id": o, "chemist_id": "CH900", "received_at": f"{d}T10:00:00+05:30"}
                           for o, d, _, _ in rows])
    lines = pd.DataFrame([{"order_id": o, "sku_id": "SKU0027", "qty": q, "qty_supplied": q, "free_qty": f,
                           "substituted_sku_id": None} for o, _, q, f in rows])
    return orders, lines


BATCHES = pd.DataFrame([
    {"sku_id": "SKU0027", "batch_no": "OLD1", "mfg": "2024-01", "expiry": "2026-12"},
    {"sku_id": "SKU0027", "batch_no": "NEW1", "mfg": "2026-09", "expiry": "2028-08"},
])


def _report(catalogue: Catalogue, rows: list[tuple[str, str, int, int]], alerts: list[Alert] | None = None,
            claimed: dict[tuple[str, str], int] | None = None):  # type: ignore[no-untyped-def]
    orders, lines = _frames(rows)
    return shelf_report(SHOP, catalogue, today=TODAY, home="Sai Krupa", orders=orders, lines=lines, batches=BATCHES,
                        prices={"SKU0027": 46.6}, live_orders=[], alerts=alerts or [], area="Kurla West",
                        claimed=claimed)


def test_pace_first_in_first_out_and_the_batch_each_delivery_carried() -> None:
    lots = [Lot(date(2026, 8, 1), 10), Lot(date(2026, 8, 15), 10), Lot(date(2026, 8, 29), 10)]
    p = pace(lots, TODAY)
    assert p.rate == 20 / 28 and p.gap == 14 and p.dormant  # 83 days since the last of a fortnightly item
    used = consumed(lots, p, TODAY)
    left = on_shelf(lots, used)
    assert sum(lot.qty for lot in left) < 10 and all(lot.delivered == date(2026, 8, 29) for lot in left)
    batches = load_batches(BATCHES)["SKU0027"]
    assert pick_batch(batches, date(2026, 8, 29)).batch_no == "OLD1"  # first expiry, first out
    assert pick_batch(batches, date(2026, 12, 5)).batch_no == "NEW1"  # under a month left on OLD1 by then
    assert pick_batch(batches, date(2023, 1, 1)) is None  # nothing made yet: never guess a batch


def test_free_goods_and_substitutes_count_as_delivered() -> None:
    orders, lines = _frames([("o1", "2026-09-01", 10, 2)])
    lines.loc[0, "substituted_sku_id"] = "SKU0028"
    got = deliveries("CH900", orders, lines, [], TODAY)
    assert list(got) == ["SKU0028"] and got["SKU0028"][0].qty == 12


@needs_real_data
def test_an_item_the_shop_stopped_ordering_is_returned_inside_the_window(real_catalogue: Catalogue) -> None:
    rows = [("o1", "2026-08-01", 10, 0), ("o2", "2026-08-15", 10, 0), ("o3", "2026-08-29", 30, 10)]  # a scheme
    report = _report(real_catalogue, rows)
    [lot] = report.lots
    assert (lot.batch_no, lot.expiry, lot.expires_on) == ("OLD1", "2026-12", "2026-12-31")
    assert lot.dormant and lot.action == "return" and lot.at_risk == lot.left - lot.sells > 0
    assert lot.value_rs == round(lot.at_risk * 46.6, 2) == report.returnable_rs
    assert (lot.return_opens, lot.return_closes) == ("2026-11-01", "2027-01-30")
    assert lot.advice.startswith("You last ordered it on 29 Aug") and lot.advice.endswith("Send it back by 30 Jan.")
    assert any("batch" in c for c in report.terms.checklist)

    # once part of it has gone back, only the rest is on the shelf
    after = _report(real_catalogue, rows, claimed={("SKU0027", "OLD1"): lot.at_risk - 1})
    [rest] = after.lots
    assert (rest.left, rest.at_risk, rest.claimed) == (lot.sells + 1, 1, lot.at_risk - 1)
    assert _report(real_catalogue, rows, claimed={("SKU0027", "OLD1"): lot.at_risk}).lots == []


@needs_real_data
def test_a_rising_illness_nearby_turns_a_return_into_keep_it(real_catalogue: Catalogue) -> None:
    rows = [("o1", "2026-09-20", 10, 0), ("o2", "2026-10-04", 10, 0), ("o3", "2026-10-18", 10, 0),
            ("o4", "2026-11-01", 60, 0)]
    plain = _report(real_catalogue, rows)
    assert [lot.action for lot in plain.lots] == ["return"] and not plain.lots[0].dormant
    alert = Alert(alert_id="a1", pins=["400070"], group="diarrhoea", group_label="Diarrhoea and vomiting",
                  level="alert", ratio=3.0, breadth=0.5, started="2026-11-10", confidence=0.8, status="open",
                  asha_reports=2, reasons=[])
    rising = _report(real_catalogue, rows, alerts=[alert])
    [lot] = rising.lots
    assert lot.action == "keep" and "3.0x normal" in lot.advice and rising.returnable_rs == 0
    elsewhere = _report(real_catalogue, rows, alerts=[alert.model_copy(update={"pins": ["400001"]})])
    assert elsewhere.lots[0].action == "return"


@needs_real_data
def test_unity_medical_sends_back_the_expired_pacimol_and_the_signal_ignores_it(client: TestClient) -> None:
    report = client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()
    lots = {lot["batch_no"]: lot for lot in report["lots"]}
    assert report["home"] == "Sai Krupa" and "rejected 86 of 430 expiry claims" in report["rejected"]
    for lot in report["lots"]:
        if lot["action"] == "return":
            assert lot["return_opens"] <= report["today"] <= lot["return_closes"]
    pacimol = lots["PA23E114"]
    assert pacimol["action"] == "return" and pacimol["days_left"] < 0 and pacimol["at_risk"] == pacimol["left"]

    signal = client.app.state.ctx.signal  # type: ignore[attr-defined]
    before = [(c.pin, c.group, c.units) for c in signal._live_counts()]
    body = {"chemist_id": "CH020", "photos_confirmed": True,
            "lots": [{"sku_id": pacimol["sku_id"], "batch_no": "PA23E114", "qty": pacimol["left"]}]}
    sent = client.post("/api/chemist/returns", json=body)
    assert sent.status_code == 200, sent.text
    claim = sent.json()
    assert claim["distributor"] == "Sai Krupa" and claim["value_rs"] == pacimol["value_rs"]
    assert claim["lines"][0]["expiry"] == "2026-10"

    again = client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()
    assert "PA23E114" not in {lot["batch_no"] for lot in again["lots"]}
    assert again["returnable_rs"] == round(report["returnable_rs"] - pacimol["value_rs"], 2)
    assert [(c.pin, c.group, c.units) for c in signal._live_counts()] == before  # a return is not demand
    audit = client.get("/api/audit").json()
    entries = audit if isinstance(audit, list) else audit.get("entries", [])
    assert any(e.get("kind") == "return_sent" and e.get("ref_id") == claim["claim_id"] for e in entries)


@needs_real_data
def test_a_return_is_checked_before_it_goes(client: TestClient) -> None:
    report = client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()
    by_action = {lot["action"]: lot for lot in report["lots"]}
    ret = by_action["return"]

    def send(lots: list[dict[str, object]], photos: bool = True) -> dict[str, object]:
        r = client.post("/api/chemist/returns", json={"chemist_id": "CH020", "lots": lots, "photos_confirmed": photos})
        assert r.status_code == 400, r.text
        return r.json()

    one = {"sku_id": ret["sku_id"], "batch_no": ret["batch_no"], "qty": 1}
    assert "photograph" in str(send([one], photos=False)).lower()
    assert "batch_not_supplied" in str(send([{**one, "batch_no": "XX00000"}]))
    assert "more_than_left" in str(send([{**one, "qty": ret["left"] + 1}]))
    for late in ("wait", "too_late"):
        if late in by_action:
            lot = by_action[late]
            assert "outside_return_window" in str(send([{"sku_id": lot["sku_id"], "batch_no": lot["batch_no"], "qty": 1}]))
    assert client.post("/api/chemist/returns", json={"chemist_id": "nope", "lots": [one],
                                                     "photos_confirmed": True}).status_code == 404


# ------------------------------------------------------------------ review fixes (#3, #8)


@needs_real_data
def test_one_batch_listed_twice_is_checked_as_one(client: TestClient) -> None:
    """#3: each line used to be checked against the shelf on its own, so 3 x 6 of a batch of 6 went through."""
    ret = next(lot for lot in client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()["lots"]
               if lot["action"] == "return")
    one = {"sku_id": ret["sku_id"], "batch_no": ret["batch_no"], "qty": ret["left"]}
    r = client.post("/api/chemist/returns", json={"chemist_id": "CH020", "lots": [one, one, one], "photos_confirmed": True})
    assert r.status_code == 400 and r.json()["error"]["code"] == "more_than_left"
    ok = client.post("/api/chemist/returns", json={"chemist_id": "CH020", "lots": [one], "photos_confirmed": True})
    assert ok.status_code == 200, ok.text


@needs_real_data
def test_two_taps_at_once_return_a_batch_only_once(client: TestClient) -> None:
    """#8: the shelf check and the write weren't locked, so two requests at once could both pass the check."""
    import threading

    from app.errors import AppError
    from app.models import ReturnSend

    services = client.app.state.ctx.services  # type: ignore[attr-defined]
    ret = next(lot for lot in client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()["lots"]
               if lot["action"] == "return")
    body = ReturnSend(chemist_id="CH020", photos_confirmed=True,
                      lots=[{"sku_id": ret["sku_id"], "batch_no": ret["batch_no"], "qty": ret["left"]}])  # type: ignore[list-item]
    results: list[str] = []
    start = threading.Barrier(6)

    def tap() -> None:
        start.wait()
        try:
            services.send_return(body)
            results.append("sent")
        except AppError as e:
            results.append(e.code)

    threads = [threading.Thread(target=tap) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("sent") == 1  # the others find the batch already gone back
    assert set(results) - {"sent"} <= {"more_than_left", "batch_not_supplied"}
