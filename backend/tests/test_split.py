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
    assert msg["status"] == "parsed" and msg["source"] == "split"
    assert [(ln["sku_id"], ln["qty"]) for ln in msg["parsed"]["lines"]] == [("SKU0001", 10)]
    # Sai Krupa sees its own part only: not the spoken order, not what went to Mehta or at what price.
    assert msg["text"].endswith(" 10") and "ORS" not in msg["text"] and "ORS" not in msg["parsed"]["transcript"]
    assert "Mehta" not in msg["parsed"]["notes"] and "another distributor" in msg["parsed"]["notes"]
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


# ------------------------------------------------------------------ a line the chemist's slip held stays held

PETI = "A carton (peti, case) was said: check how many boxes that is."
HELD_ORDER = "Dolo 650 das patta, Pan 40 ek peti, ORS pachaas"


def _slip_items(client: TestClient, said: str, *, with_hold: bool = True) -> list[dict]:  # type: ignore[type-arg]
    """The split payload the phone builds from the chemist's slip: a held line carries its status, reason and words."""
    slip = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": said}).json()["lines"]
    return [{"sku_id": ln["sku_id"], "qty": ln["qty"],
             **({"status": ln["status"], "reason": ln["reason"], "raw_text": ln["raw_text"]}
                if with_hold and ln["status"] != "matched" else {})} for ln in slip if ln["sku_id"]]


def _inbox_lines(client: TestClient, message_id: str) -> dict[str, dict]:  # type: ignore[type-arg]
    msg = next(m for m in client.get("/api/inbox").json() if m["id"] == message_id)
    return {ln["brand"]: ln for ln in msg["parsed"]["lines"]}


@needs_real_data
def test_a_line_held_on_the_slip_is_held_in_the_split_part(client: TestClient) -> None:
    """Live bug: "Pan 40 ek peti" was held on the chemist's slip and arrived at Sai Krupa as MATCHED 100%."""
    items = _slip_items(client, HELD_ORDER)
    assert [i.get("status") for i in items] == [None, "uncertain", None]
    out = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": HELD_ORDER, "lines": items}).json()
    lines = _inbox_lines(client, out["message_id"])
    pan, dolo = lines["Pan 40"], lines["Dolo 650"]
    assert (pan["status"], pan["reason"], pan["raw_text"], pan["qty"]) == ("uncertain", PETI, "pan 40", 1)
    assert pan["confidence"] < 0.8
    assert (dolo["status"], dolo["reason"], dolo["confidence"]) == ("matched", None, 1.0)
    # The clerk's screen blocks approval on any line that is not matched; once they accept it, the audit says so.
    order = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": out["message_id"],
                                             "lines": [dolo, pan], "approved_by": "Aman"})
    assert order.status_code == 200, order.text
    approved = next(a for a in client.get("/api/audit").json() if a["kind"] == "order_approved")
    assert approved["detail"]["uncertain_lines_accepted"] == 1


@needs_real_data
def test_reading_a_split_part_again_keeps_the_hold(client: TestClient) -> None:
    """The part's text is only "Pan 40 1": "Read again" in the inbox used to be able to turn the held line green."""
    out = client.post("/api/chemist/split/send", json={
        "chemist_id": "CH020", "text": HELD_ORDER, "lines": _slip_items(client, HELD_ORDER)}).json()
    again = client.post("/api/orders/parse", data={"message_id": out["message_id"]}).json()
    got = {ln["brand"]: (ln["status"], ln["reason"]) for ln in again["lines"]}
    assert got == {"Dolo 650": ("matched", None), "Pan 40": ("uncertain", PETI)}
    assert _inbox_lines(client, out["message_id"])["Pan 40"]["status"] == "uncertain"


@needs_real_data
def test_a_held_line_sent_to_another_distributor_is_marked_held_there(client: TestClient) -> None:
    said = "Dolo 650 das patta, ORS ek peti"
    items = _slip_items(client, said)
    assert [i.get("status") for i in items] == [None, "uncertain"]
    out = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": said, "lines": items}).json()
    assert [e["distributor"] for e in out["elsewhere"]] == ["Mehta"]
    ext = client.app.state.ctx.store.list_external_orders()[-1]  # type: ignore[attr-defined]
    assert [(ln["sku_id"], ln["status"], ln["reason"]) for ln in ext["lines"]] == [("SKU0021", "uncertain", PETI)]
    assert all(ln["status"] == "matched" for ln in _inbox_lines(client, out["message_id"]).values())


@needs_real_data
def test_a_split_with_no_held_line_is_as_before(client: TestClient) -> None:
    """With or without the new fields, a slip with nothing held gives the same parts, all matched, nothing stored."""
    said = "Dolo 650 das patta, ORS pachaas"
    seen = []
    for items in (_slip_items(client, said), [{**i, "status": "matched", "reason": None, "raw_text": "x"}
                                              for i in _slip_items(client, said)]):
        assert all(set(i) >= {"sku_id", "qty"} for i in items)
        out = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": said, "lines": items}).json()
        msg = next(m for m in client.get("/api/inbox").json() if m["id"] == out["message_id"])
        assert "held_lines" not in msg
        seen.append([(ln["sku_id"], ln["qty"], ln["status"], ln["confidence"], ln["reason"], ln["raw_text"])
                     for ln in msg["parsed"]["lines"]])
        assert "status" not in client.app.state.ctx.store.list_external_orders()[-1]["lines"][0]  # type: ignore[attr-defined]
    assert seen[0] == seen[1] == [("SKU0001", 10, "matched", 1.0, None, "Dolo 650 10")]


@needs_real_data
def test_an_old_phone_without_the_hold_fields_still_sends_and_keeps_its_receipt_digest(client: TestClient) -> None:
    """A payload of bare {sku_id, qty} behaves as it did, and its retry digest is the one stored before the change."""
    import hashlib

    items = _slip_items(client, HELD_ORDER, with_hold=False)
    assert items == [{"sku_id": "SKU0001", "qty": 10}, {"sku_id": "SKU0137", "qty": 1}, {"sku_id": "SKU0021", "qty": 50}]
    body = {"chemist_id": "CH020", "text": HELD_ORDER, "lines": items, "send_key": "old-phone-1"}
    first = client.post("/api/chemist/split/send", json=body)
    assert first.status_code == 200, first.text
    assert all(ln["status"] == "matched" for ln in _inbox_lines(client, first.json()["message_id"]).values())
    old_format = ('{"lines":[{"sku_id":"SKU0001","qty":10},{"sku_id":"SKU0137","qty":1},{"sku_id":"SKU0021","qty":50}],'
                  '"unmatched":[]}')
    stored = client.app.state.ctx.store.get_split_receipt("CH020:old-phone-1")  # type: ignore[attr-defined]
    assert stored["digest"] == hashlib.sha256(old_format.encode()).hexdigest()
    assert client.post("/api/chemist/split/send", json=body).json() == first.json()


@needs_real_data
def test_a_retry_of_a_split_with_a_held_line_returns_the_same_receipt(client: TestClient) -> None:
    body = {"chemist_id": "CH020", "text": HELD_ORDER, "lines": _slip_items(client, HELD_ORDER), "send_key": "held-123"}
    first = client.post("/api/chemist/split/send", json=body)
    assert first.status_code == 200, first.text
    before = len(client.get("/api/inbox").json())
    assert client.post("/api/chemist/split/send", json=body).json() == first.json()
    assert len(client.get("/api/inbox").json()) == before
    # The hold is part of what was sent: the same key without it is a different order, not a silent replay.
    bare = {**body, "lines": [{"sku_id": i["sku_id"], "qty": i["qty"]} for i in body["lines"]]}
    assert client.post("/api/chemist/split/send", json=bare).status_code == 409
