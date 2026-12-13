"""Concurrency and order identity across the chemist, distributor and ASHA flows."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.errors import AppError
from app.models import LedgerVoice, OrderCreate
from app.talkback import HeardLine


def _race(fn):
    start = Barrier(2)

    def call(_):
        start.wait(timeout=5)
        try:
            return fn()
        except AppError as err:
            return err.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(call, range(2)))


def _approval(mid, shop="C00", qty=2):
    return OrderCreate.model_validate({"chemist_id": shop, "message_id": mid, "approved_by": "clerk",
                                       "lines": [{"sku_id": "S1", "qty": qty, "raw_text": "Dolo 650"}]})


def test_two_clerks_approving_one_message_save_one_order(fixture_ctx):
    svc = fixture_ctx.services
    mid = svc.send_from_chemist("C00", None, "Dolo 650 2 strip")["message_id"]
    results = _race(lambda: svc.create_order(_approval(mid)))
    assert results.count(409) == 1
    assert len(fixture_ctx.store.list_orders()) == 1
    assert [a["kind"] for a in fixture_ctx.store.list_audit()].count("order_approved") == 1


def test_saved_message_stays_with_its_shop_and_content(fixture_client):
    for data in ({"chemist_id": "C01"}, {"text": "Dolo 650 25 strip"}):
        r = fixture_client.post("/api/orders/parse", data={"message_id": "m1", **data})
        assert r.status_code == 400
    assert fixture_client.post("/api/orders", json=_approval("m1", "C01").model_dump()).status_code == 400
    assert fixture_client.post("/api/orders", json=_approval("missing").model_dump()).status_code == 404
    assert fixture_client.get("/api/orders").json() == []


def test_learned_alias_cannot_override_read_back_hold(fixture_ctx):
    svc = fixture_ctx.services
    fixture_ctx.store.add_learned_alias({"word": "crosin", "sku_id": "S3", "chemist_id": "C00"})
    mid = svc.send_from_chemist("C00", None, "crosin 5 patta", heard=[HeardLine(sku_id="S3", qty=2)])["message_id"]
    parsed = svc.parse_order(None, mid, None, None)
    assert parsed.lines[0].status != "matched"
    assert "read-back" in parsed.notes


def test_repeat_uses_confirmed_quantity_even_after_a_different_distributor_read(fixture_ctx):
    svc = fixture_ctx.services
    mid = svc.send_from_chemist("C00", None, "Dolo 650 8 strip", heard=[HeardLine(sku_id="S1", qty=2)])["message_id"]
    svc.parse_order(None, mid, None, None)
    again = svc.parse_order("C00", None, None, "same as last time")
    assert [(ln.sku_id, ln.qty) for ln in again.lines] == [("S1", 2)]


def test_same_second_sends_and_clerk_edits_remain_distinct(fixture_ctx):
    store = fixture_ctx.store
    for mid, qty in (("msg_1", 3), ("msg_2", 5)):
        store.add_message({"id": mid, "source": "chemist_send", "chemist_id": "C00",
                           "received_at": "2026-12-13T10:30:00+05:30", "sent_lines": [{"sku_id": "S1", "qty": qty}]})
    svc = fixture_ctx.services
    again = svc.parse_order("C00", None, None, "same as last time")
    assert [(ln.sku_id, ln.qty) for ln in again.lines] == [("S1", 5)]
    svc.create_order(_approval("msg_2", qty=7))
    svc.create_order(_approval("msg_1", qty=9))  # processing an older message later doesn't make it the latest send
    again = svc.parse_order("C00", None, None, "same as last time")
    assert [(ln.sku_id, ln.qty) for ln in again.lines] == [("S1", 7)]


def test_delayed_clerk_read_of_repeat_does_not_pull_in_newer_order(fixture_ctx):
    svc = fixture_ctx.services
    svc.send_from_chemist("C00", None, "Dolo 650 2 strip")
    mid = svc.send_from_chemist("C00", None, "same as last time")["message_id"]
    svc.send_from_chemist("C00", None, "Pan 40 3 strip")
    again = svc.parse_order(None, mid, None, None)
    assert again.message_id == mid
    assert [(ln.sku_id, ln.qty) for ln in again.lines] == [("S1", 2)]


def test_two_concurrent_payments_cannot_both_clear_one_balance(fixture_ctx):
    def say(text):
        return fixture_ctx.services.ledger_voice(LedgerVoice(chemist_id="C00", text=text)).action

    assert say("Rao ji ka 120 rupaye udhaar likh do") == "credit"
    assert sorted(_race(lambda: say("Rao ji ne 120 de diye"))) == ["paid", "unclear"]
    assert [ev["kind"] for ev in fixture_ctx.store.list_ledger_events()] == ["credit", "paid"]


@pytest.mark.parametrize("correct", [False, True])
def test_same_visit_cannot_be_submitted_or_replaced_twice(fixture_ctx, correct):
    svc = fixture_ctx.services
    prior = svc.asha_report("A1", "400001-01", None, "12 ghar, 3 bukhar").report_id if correct else None
    results = _race(lambda: svc.asha_report("A1", "400001-01", None, "20 ghar, 4 bukhar", prior))
    assert results.count(404 if correct else 409) == 1
    assert len(fixture_ctx.store.list_asha_reports()) == 1


def test_repeating_a_split_combines_only_its_own_parts_and_includes_the_clerk_edit(fixture_ctx):
    svc, store = fixture_ctx.services, fixture_ctx.store
    at = "2026-12-13T10:30:00+05:30"
    for split_id, qty in (("split_1", 100), ("split_2", 5)):
        store.add_message({"id": split_id, "source": "split", "chemist_id": "C00", "split_id": split_id,
                           "received_at": at, "sent_lines": [{"sku_id": "S1", "qty": qty}]})
        store.add_external_order({"split_id": split_id, "chemist_id": "C00", "created_at": at,
                                  "lines": [{"sku_id": "S1", "qty": qty}, {"sku_id": "S4", "qty": qty}]})
    svc.create_order(_approval("split_2", qty=7))
    again = svc.parse_order("C00", None, None, "same as last time")
    assert [(ln.sku_id, ln.qty) for ln in again.lines] == [("S1", 12), ("S4", 5)]


def test_reorder_excludes_prompted_units_across_duplicate_lines(fixture_client):
    lines = [{"sku_id": "S1", "qty": 5, "boost_qty": 2}, {"sku_id": "S1", "qty": 6, "boost_qty": 3}]
    mid = fixture_client.post("/api/chemist/reorder", json={"chemist_id": "C00", "lines": lines}).json()["message_id"]
    assert fixture_client.post("/api/orders", json=_approval(mid, qty=6).model_dump()).status_code == 200
    assert fixture_client.get("/api/orders").json()[0]["prompted"] == {"S1": 5}


def test_asha_duplicate_window_tracks_the_local_day(fixture_ctx, monkeypatch):
    svc = fixture_ctx.services
    monkeypatch.setattr("app.service.utc_now", lambda: "2026-12-13T18:29:59+00:00")
    svc.asha_report("A1", "400001-01", None, "20 ghar, 4 bukhar")
    monkeypatch.setattr("app.service.utc_now", lambda: "2026-12-13T18:30:00+00:00")
    svc.asha_report("A1", "400001-01", None, "20 ghar, 4 bukhar")
    monkeypatch.setattr("app.service.utc_now", lambda: "2026-12-14T00:01:00+00:00")
    with pytest.raises(AppError) as exc:
        svc.asha_report("A1", "400001-01", None, "20 ghar, 4 bukhar")
    assert exc.value.status_code == 409


def test_split_distributes_duplicate_skus_within_available_stock(fixture_catalogue):
    from app.split import HOME, Account, Offer, plan_split
    accounts = {d: Account(d, d, d, "today", 5000, 0, {"S1": Offer(price, 5)})
                for d, price in [(HOME, 21), ("B", 22)]}
    plan = plan_split([("S1", 7), ("S1", 9)], accounts, fixture_catalogue)
    assert [(p.distributor_id, p.lines[0].qty) for p in plan.parts] == [(HOME, 5), ("B", 5)]
    assert [(ln.sku_id, ln.qty) for ln in plan.unfilled] == [("S1", 6)]


@pytest.mark.parametrize("home", [True, False])
def test_split_retry_returns_original_receipt_even_if_plan_changes(fixture_ctx, monkeypatch, home):
    from app.models import SplitSend
    from app.split import HOME, Account, Offer
    from app.store import LocalStore

    svc = fixture_ctx.services
    accounts = {d: Account(d, d, d, "today", 5000, 0, {"S1": Offer(price, stock)})
                for d, price, stock in [(HOME, 21, 5 if home else 0), ("B", 22, 10)]}
    monkeypatch.setattr("app.service.load_accounts", lambda *a: accounts)
    body = SplitSend.model_validate({"chemist_id": "C00", "send_key": "split-123", "lines": [{"sku_id": "S1", "qty": 8}]})
    first, second = _race(lambda: svc.send_split(body))
    assert first == second
    assert bool(first["message_id"]) == home and len(first["elsewhere"]) == 1
    assert len(svc.store.list_messages()) == int(home)
    assert len(svc.store.list_external_orders()) == 1
    assert [a["kind"] for a in svc.store.list_audit()].count("split_sent") == 1
    svc.store = LocalStore(fixture_ctx.settings.state_file)
    accounts.clear()
    assert svc.send_split(body) == first
    changed = body.model_copy(deep=True)
    changed.lines[0].qty = 2
    with pytest.raises(AppError) as exc:
        svc.send_split(changed)
    assert exc.value.status_code == 409
    for fresh in ({"send_key": "fresh-123"}, {"chemist_id": "C01"}, {"send_key": None}, {"send_key": None}):
        assert svc.send_split(body.model_copy(update=fresh))["message_id"] != first["message_id"]
    assert len(svc.store.list_messages()) == int(home) + 4


def test_split_retry_after_local_storage_failure_commits_all_parts_once(fixture_client, monkeypatch):
    from app.split import HOME, Account, Offer

    store = fixture_client.app.state.ctx.store
    accounts = {d: Account(d, d, d, "today", 5000, 0, {"S1": Offer(price, 5)})
                for d, price in [(HOME, 21), ("B", 22)]}
    monkeypatch.setattr("app.service.load_accounts", lambda *a: accounts)
    body = {"chemist_id": "C00", "send_key": "split-123", "lines": [{"sku_id": "S1", "qty": 8}]}
    path = "/api/chemist/split/send"

    def unavailable():
        raise AppError(503, "storage_unavailable", "Storage unavailable")

    with monkeypatch.context() as failure:
        failure.setattr(store, "_persist", unavailable)
        assert fixture_client.post(path, json=body).status_code == 503
    assert not store.list_external_orders() and not store.list_messages() and not store.list_audit()
    first = fixture_client.post(path, json=body)
    assert first.status_code == 200
    assert first.json() == fixture_client.post(path, json=body).json()
    assert len(store.list_external_orders()) == len(store.list_messages()) == len(store.list_audit()) == 1
    assert fixture_client.post(path, json={**body, "send_key": "bad!"}).status_code == 422
