"""Splitting one order across distributors: the rules on hand-made accounts, then the plan, the send and the outbreak
signal on the real seed data (the other distributors are simulated)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.split import HOME, Account, Offer, _fit_credit, _merge, plan_split
from tests.conftest import needs_real_data


def _accounts(home: dict[str, Offer], other: dict[str, Offer], *, room_home: float = 1e6, room_other: float = 1e6) -> dict[str, Account]:
    return {
        HOME: Account(HOME, "Sai Krupa Pharma Distributors", "Sai Krupa", "today", room_home, 0, home),
        "DIST02": Account("DIST02", "Mehta Medical Agencies", "Mehta", "today", room_other, 0, other),
    }


def _where(plan) -> dict[str, str]:  # type: ignore[no-untyped-def]
    return {ln.sku_id: p.distributor_id for p in plan.parts for ln in p.lines}


def test_out_of_stock_goes_elsewhere_and_small_price_gaps_stay_home(real_catalogue: Catalogue) -> None:
    accounts = _accounts({"SKU0001": Offer(35.6, 100), "SKU0021": Offer(16.5, 0)},
                         {"SKU0001": Offer(35.3, 100), "SKU0021": Offer(16.6, 500)})
    plan = plan_split([("SKU0001", 10), ("SKU0021", 50)], accounts, real_catalogue)
    assert _where(plan) == {"SKU0001": HOME, "SKU0021": "DIST02"}  # 1% cheaper isn't worth moving
    assert plan.split and plan.lines_moved_for_stock == 1 and plan.saving_rs == 0
    moved = next(ln for p in plan.parts for ln in p.lines if ln.sku_id == "SKU0021")
    assert moved.why == "Sai Krupa is out of stock."


def test_price_moves_need_a_worthwhile_total_unless_that_distributor_delivers_anyway(real_catalogue: Catalogue) -> None:
    cheaper = {"SKU0001": Offer(30.0, 100)}
    small = plan_split([("SKU0001", 5)], _accounts({"SKU0001": Offer(35.6, 100)}, cheaper), real_catalogue)
    assert _where(small) == {"SKU0001": HOME} and not small.split  # saves ₹28: not worth a second delivery
    big = plan_split([("SKU0001", 20)], _accounts({"SKU0001": Offer(35.6, 100)}, cheaper), real_catalogue)
    assert _where(big) == {"SKU0001": "DIST02"} and big.saving_rs == 112.0
    both = plan_split([("SKU0001", 5), ("SKU0021", 10)],
                      _accounts({"SKU0001": Offer(35.6, 100), "SKU0021": Offer(16, 0)}, {**cheaper, "SKU0021": Offer(16, 50)}),
                      real_catalogue)
    assert _where(both) == {"SKU0001": "DIST02", "SKU0021": "DIST02"}  # Mehta delivers the ORS anyway


def test_short_stock_is_split_and_nobody_having_it_is_reported(real_catalogue: Catalogue) -> None:
    accounts = _accounts({"SKU0001": Offer(35.6, 18), "SKU0021": Offer(16, 0)}, {"SKU0001": Offer(36.0, 100)})
    plan = plan_split([("SKU0001", 30), ("SKU0021", 5)], accounts, real_catalogue)
    qty = {(p.distributor_id, ln.sku_id): ln.qty for p in plan.parts for ln in p.lines}
    assert qty == {(HOME, "SKU0001"): 18, ("DIST02", "SKU0001"): 12}
    assert [(u.sku_id, u.qty) for u in plan.unfilled] == [("SKU0021", 5)]


def test_a_part_over_the_credit_room_moves_on(real_catalogue: Catalogue) -> None:
    accounts = _accounts({"SKU0001": Offer(35.6, 100), "SKU0113": Offer(115.6, 100)},
                         {"SKU0001": Offer(36.0, 100), "SKU0113": Offer(116.0, 100)}, room_home=500)
    plan = plan_split([("SKU0001", 10), ("SKU0113", 10)], accounts, real_catalogue)
    assert _where(plan) == {"SKU0001": HOME, "SKU0113": "DIST02"}
    moved = next(ln for p in plan.parts for ln in p.lines if ln.sku_id == "SKU0113")
    assert moved.why == "Over your credit room at Sai Krupa."
    assert all(not p.over_credit for p in plan.parts)


@needs_real_data
def test_unity_medical_gets_ors_and_zinc_from_mehta(client: TestClient) -> None:
    body = {"chemist_id": "CH020", "lines": [{"sku_id": "SKU0001", "qty": 10}, {"sku_id": "SKU0021", "qty": 50},
                                             {"sku_id": "SKU0036", "qty": 20}]}
    plan = client.post("/api/chemist/split/plan", json=body).json()
    where = {ln["sku_id"]: p["short_name"] for p in plan["parts"] for ln in p["lines"]}
    assert where == {"SKU0001": "Sai Krupa", "SKU0021": "Mehta", "SKU0036": "Mehta"}
    assert plan["split"] and plan["note"].startswith("Other distributors")
    assert [p["simulated"] for p in plan["parts"]] == [False, True]
    bad = client.post("/api/chemist/split/plan", json={"chemist_id": "CH020", "lines": [{"sku_id": "nope", "qty": 1}]})
    assert bad.status_code == 400


@needs_real_data
def test_sending_a_split_reaches_the_inbox_and_the_signal_sees_all_of_it(client: TestClient) -> None:
    signal = client.app.state.ctx.signal  # type: ignore[attr-defined]
    before = sum(c.units for c in signal._live_counts())
    body = {"chemist_id": "CH020", "text": "Dolo das patta, ORS pachaas, zinc bees",
            "lines": [{"sku_id": "SKU0001", "qty": 10}, {"sku_id": "SKU0021", "qty": 50}, {"sku_id": "SKU0036", "qty": 20}]}
    sent = client.post("/api/chemist/split/send", json=body)
    assert sent.status_code == 200, sent.text
    out = sent.json()
    assert [e["distributor"] for e in out["elsewhere"]] == ["Mehta"]
    msg = next(m for m in client.get("/api/inbox").json() if m["id"] == out["message_id"])
    assert msg["status"] == "parsed" and msg["text"] == body["text"] and msg["source"] == "split"
    assert [(ln["sku_id"], ln["qty"]) for ln in msg["parsed"]["lines"]] == [("SKU0001", 10)]
    assert "Mehta" in msg["parsed"]["notes"]
    # The 70 units that went to Mehta count at once; Sai Krupa's 10 count once its clerk approves them.
    assert sum(c.units for c in signal._live_counts()) == before + 70
    assert any(a["kind"] == "split_sent" for a in client.get("/api/audit").json())


# ------------------------------------------------------------------ review fixes (#5, #6, #7, #11)


def _qty(plan) -> dict[tuple[str, str], int]:  # type: ignore[no-untyped-def]
    return {(p.distributor_id, ln.sku_id): ln.qty for p in plan.parts for ln in p.lines}


def test_two_lines_of_one_item_never_send_home_more_than_it_has(real_catalogue: Catalogue) -> None:
    """#6: each line used to check the usual distributor's spare stock on its own, so two 50s both "fit" in 80."""
    accounts = _accounts({"SKU0001": Offer(35.6, 80)}, {"SKU0001": Offer(35.0, 200)})  # too small a gap to move for
    plan = plan_split([("SKU0001", 50), ("SKU0001", 50)], accounts, real_catalogue)
    assert _qty(plan).get((HOME, "SKU0001"), 0) <= 80
    assert sum(_qty(plan).values()) == 100


def test_a_credit_move_counts_what_the_other_distributor_already_sends(real_catalogue: Catalogue) -> None:
    """#5: Mehta has 30 and already sends all 30; moving 10 more there for credit would order 40 of 30."""
    accounts = _accounts({"SKU0001": Offer(36.0, 20)}, {"SKU0001": Offer(30.0, 30)}, room_home=100)
    plan = plan_split([("SKU0001", 40)], accounts, real_catalogue)
    assert _qty(plan)[("DIST02", "SKU0001")] <= 30
    home = next(p for p in plan.parts if p.distributor_id == HOME)
    assert home.over_credit  # it can't move, so it's flagged rather than quietly overfilling Mehta


def test_units_moved_for_credit_never_count_as_a_price_saving() -> None:
    """#5: merging a price move with a credit move used to keep the price reason for all of it."""
    merged = _merge([("DIST02", "SKU0001", 10, "₹2 less a strip than Sai Krupa."),
                     ("DIST02", "SKU0001", 5, "Over your credit room at Sai Krupa.")])
    assert merged == [("DIST02", "SKU0001", 15, "Over your credit room at Sai Krupa.")]


def test_every_distributor_over_its_room_is_flagged(real_catalogue: Catalogue) -> None:
    """#7: only the first distributor over its room used to be flagged."""
    accounts = _accounts({"SKU0001": Offer(35.6, 10), "SKU0113": Offer(115.6, 0)},
                         {"SKU0001": Offer(36.0, 0), "SKU0113": Offer(116.0, 10)}, room_home=50, room_other=50)
    picks, over = _fit_credit([(HOME, "SKU0001", 10, ""), ("DIST02", "SKU0113", 10, "Sai Krupa is out of stock.")], accounts)
    assert over == {HOME, "DIST02"} and len(picks) == 2
    plan = plan_split([("SKU0001", 10), ("SKU0113", 10)], accounts, real_catalogue)
    assert all(p.over_credit for p in plan.parts)


@needs_real_data
def test_an_over_credit_split_is_refused_and_nothing_is_sent(client: TestClient, monkeypatch, real_catalogue: Catalogue) -> None:  # type: ignore[no-untyped-def]
    """#7: the send used to go ahead with parts flagged over credit."""
    tight = _accounts({"SKU0001": Offer(35.6, 100), "SKU0021": Offer(16.5, 0)},
                      {"SKU0001": Offer(36.0, 100), "SKU0021": Offer(16.6, 500)}, room_other=50)
    monkeypatch.setattr("app.service.load_accounts", lambda *a, **k: tight)
    before = len(client.get("/api/inbox").json())
    body = {"chemist_id": "CH020", "lines": [{"sku_id": "SKU0001", "qty": 10}, {"sku_id": "SKU0021", "qty": 50}]}
    assert client.post("/api/chemist/split/plan", json=body).json()["parts"][1]["over_credit"]
    sent = client.post("/api/chemist/split/send", json=body)
    assert sent.status_code == 400 and sent.json()["error"]["code"] == "over_credit"
    assert len(client.get("/api/inbox").json()) == before


@needs_real_data
def test_lines_nothing_matched_still_reach_the_clerk(client: TestClient) -> None:
    """#11: a split used to drop what the catalogue couldn't match."""
    body = {"chemist_id": "CH020", "text": "Dolo das, ORS pachaas, Zifi chaar",
            "lines": [{"sku_id": "SKU0001", "qty": 10}, {"sku_id": "SKU0021", "qty": 50}],
            "unmatched": [{"raw_text": "Zifi", "qty": 4}]}
    out = client.post("/api/chemist/split/send", json=body).json()
    msg = next(m for m in client.get("/api/inbox").json() if m["id"] == out["message_id"])
    lines = msg["parsed"]["lines"]
    assert ("Zifi", 4, None, "unknown") in [(ln["raw_text"], ln["qty"], ln["sku_id"], ln["status"]) for ln in lines]
