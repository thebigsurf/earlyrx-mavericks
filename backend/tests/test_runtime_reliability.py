"""Durable local writes and startup configuration for the single-worker demo."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import LocalStore
from tests.conftest import FIXTURES, make_settings


def test_blank_model_overrides_use_defaults(monkeypatch):
    for name in ("FAST", "REASON", "TTS"):
        monkeypatch.setenv(f"GEMINI_MODEL_{name}", " , ")
    settings = Settings.from_env()
    assert settings.model_fast == Settings().model_fast
    assert settings.model_reason == Settings().model_reason
    assert settings.model_tts == Settings().model_tts


@pytest.mark.parametrize("name,value", [
    ("GEMINI_MAX_CONCURRENCY", "0"), ("PARSE_DEADLINE_S", "nan"), ("WARM_DEADLINE_S", "-1"),
    ("DAILY_GEMINI_BUDGET_INR", "inf"), ("USD_INR", "0"),
])
def test_invalid_runtime_settings_fail_at_startup(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings.from_env()


@pytest.mark.parametrize("bad", [b'{"orders":', b'[]', b'{"orders":{"list":"oops"}}', b'\xff'])
def test_do_not_replace_unreadable_state_with_empty_data(tmp_path, bad):
    # An unreadable file no longer stops the server from starting. It is kept under a new name, so the empty store
    # that starts in its place cannot overwrite the only copy.
    path = tmp_path / "state.json"
    path.write_bytes(bad)
    store = LocalStore(path)
    assert store.list_orders() == []
    kept = list(tmp_path.glob("state.json.corrupt-*"))
    assert len(kept) == 1 and kept[0].read_bytes() == bad
    store.add_order({"order_id": "o1"})
    assert kept[0].read_bytes() == bad


def test_persistence_failure_does_not_acknowledge_send_or_reset(tmp_path):
    settings = make_settings(tmp_path, FIXTURES)
    store = LocalStore(settings.state_file)
    form = {"chemist_id": "C00", "text": "Dolo 650 3 strip", "send_key": "retry_key1"}
    with TestClient(create_app(settings, store)) as client:
        with patch("pathlib.Path.replace", side_effect=OSError("disk full")):
            failed = client.post("/api/chemist/send", data=form)
        assert failed.status_code == 503
        assert failed.json()["error"]["code"] == "storage_unavailable"
        assert store.list_messages() == [] and store.list_audit() == []
        success = client.post("/api/chemist/send", data=form).json()
        assert success["status"] == "new"
        with patch("pathlib.Path.replace", side_effect=OSError("disk full")):
            assert client.post("/api/demo/reset").status_code == 503
        assert store.list_messages()[0]["id"] == success["message_id"]
    with TestClient(create_app(settings)) as restarted:
        again = restarted.post("/api/chemist/send", data=form).json()
        assert again["status"] == "already_sent" and again["message_id"] == success["message_id"]


def test_approval_and_edits_are_one_write_and_rollback_together(fixture_client):
    store = fixture_client.app.state.ctx.store
    parsed = fixture_client.post("/api/orders/parse", data={"message_id": "m1"}).json()
    line = dict(parsed["lines"][0], qty=9)
    order = {"message_id": "m1", "chemist_id": "C00", "lines": [line], "approved_by": "Clerk"}
    before = store.list_audit()
    with patch("pathlib.Path.replace", side_effect=OSError("disk full")):
        assert fixture_client.post("/api/orders", json=order).status_code == 503
    assert store.list_orders() == [] and store.list_audit() == before
    with patch.object(store, "_persist", wraps=store._persist) as persist:
        assert fixture_client.post("/api/orders", json=order).is_success
        assert persist.call_count == 1
    reloaded = LocalStore(fixture_client.app.state.ctx.settings.state_file)
    assert len(reloaded.list_orders()) == 1
    assert reloaded.list_audit()[-1]["kind"] == "order_approved"


def test_parse_failure_restores_previous_map_and_log(fixture_client):
    store = fixture_client.app.state.ctx.store
    store.save_parse("m1", {"transcript": "original"})
    with patch("pathlib.Path.replace", side_effect=OSError("disk full")):
        assert fixture_client.post("/api/orders/parse", data={"message_id": "m1"}).status_code == 503
    assert store.get_parse("m1") == {"transcript": "original"}
    assert store.list_stockouts() == [] and store.parse_log() == []


def test_health_reflects_actual_fallback_store(tmp_path):
    settings = make_settings(tmp_path, FIXTURES, storage="firestore")
    with TestClient(create_app(settings, LocalStore())) as client:
        assert client.get("/api/health").json()["storage"] == "local"


@pytest.mark.parametrize("text", [
    "crosin", "crosin 0 patta", "crosin 5 tablet", "crosin 3 bottle", "crosin 5 patta hai kya?",
    "crosin 10 patta, crosin 5 patta",
])
def test_clerk_spelling_lesson_cannot_confirm_other_doubts(client, text):
    store = client.app.state.ctx.store
    sku = next(row["sku_id"] for row in client.get("/api/catalogue").json() if row["brand"] == "Crocin 650")
    store.add_learned_alias({"word": "crosin", "sku_id": sku, "chemist_id": "CH001"})
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH001", "text": text}).json()
    assert preview["lines"] and all(line["status"] != "matched" for line in preview["lines"])


def test_changed_quantity_cannot_reuse_a_send_key(fixture_client):
    form = {"chemist_id": "C00", "text": "Dolo 650 3 strip", "send_key": "retry_key1",
            "heard": '[{"sku_id":"S1","qty":3}]'}
    assert fixture_client.post("/api/chemist/send", data=form).is_success
    form["heard"] = '[{"sku_id":"S1","qty":5}]'
    assert fixture_client.post("/api/chemist/send", data=form).status_code == 409
    assert len(fixture_client.app.state.ctx.store.list_messages()) == 1


def test_rate_limit_memory_stays_bounded_during_a_burst(monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(ratelimit, "MAX_CLIENTS", 2)
    limiter = ratelimit.RateLimiter(2, clock=lambda: 0.0)
    for key in ("one", "two", "one", "three"):
        limiter.check(key)
    assert list(limiter._hits) == ["one", "three"]
    with pytest.raises(ratelimit.RateLimited) as err:
        limiter.check("one")
    assert err.value.retry_after_s == 60


@pytest.mark.parametrize("qty", [0, -2, 10001])
def test_out_of_range_model_counts_require_review(fixture_catalogue, qty):
    from app.models import ModelOrderLine

    checked = fixture_catalogue.validate_line(ModelOrderLine(raw_text="Dolo 650", sku_id="S1", qty=qty))
    assert checked.status != "matched"
    assert "Quantity" in checked.reason


@pytest.mark.parametrize("text,brand,count", [
    ("डोलो ६५० गेल्या वेळी आले नाही, या वेळी पाठवा पाच पट्ट्या", "Dolo 650", 5),
    ("ORS मागच्या वेळी आलं नव्हतं, ते यावेळी पाठवा दहा", "ORS Sachet (WHO formula)", 10),
    ("Dolo 650 gelya veli aala navhta ya veli pathva 3", "Dolo 650", 3),
])
def test_marathi_previous_shortfall_with_explicit_reorder(real_catalogue, text, brand, count):
    from app.parsing import offline_text_read

    result = offline_text_read(text, real_catalogue)
    checked = [real_catalogue.validate_line(line) for line in result.lines]
    assert [(line.brand, line.qty) for line in checked] == [(brand, count)]
    assert result.not_available


def test_marathi_previous_shortfall_does_not_borrow_the_next_count(real_catalogue):
    from app.parsing import offline_text_read

    result = offline_text_read("डोलो ६५० गेल्या वेळी आले नाही, ORS दहा", real_catalogue)
    assert [(real_catalogue.validate_line(line).brand, line.qty) for line in result.lines] == [
        ("ORS Sachet (WHO formula)", 10)]
    assert result.not_available == ["dolo 650"]


def test_revised_visit_list_replaces_dropped_stops_even_in_same_second(client, monkeypatch):
    monkeypatch.setattr("app.service.utc_now", lambda: "2026-12-13T06:00:00+00:00")
    alert = next(a for a in client.get("/api/alerts").json() if a["group"] == "diarrhoea" and "400070" in a["pins"])
    plan = client.post("/api/agent/explain", json={"alert_id": alert["alert_id"]}).json()
    drafted = plan["actions"]["asha_visit_list"]
    assert len(drafted) >= 2
    body = {"alert_id": alert["alert_id"], "action": "asha_visit_list", "approved_by": "Officer"}
    assert client.post("/api/actions/approve", json=body).is_success
    assert client.post("/api/actions/approve", json={**body, "visit_list": drafted[1:]}).is_success
    dropped = drafted[0]["locality_id"]
    pin = client.app.state.ctx.ref.locality(dropped)["pin"]
    worker = next(a for a in client.get("/api/asha").json() if a["pin"] == pin)
    visits = client.get("/api/asha/visits", params={"asha_id": worker["asha_id"]}).json()
    assert all(v["locality_id"] != dropped for v in visits)
    assert client.post("/api/actions/approve", json={**body, "visit_list": []}).status_code == 400


def test_offline_eval_cannot_score_a_duplicate_as_two_right_lines(monkeypatch, fixture_catalogue, tmp_path):
    from app.models import ModelOrderLine, ModelOrderOut
    from tests import eval_offline

    sample = tmp_path / "one.expected.json"
    sample.write_text('{"lines":[{"sku_id":"S1","qty":3}]}')
    line = ModelOrderLine(raw_text="Dolo 650", sku_id="S1", qty=3, confidence=1)
    monkeypatch.setattr(eval_offline, "offline_text_read", lambda *_: ModelOrderOut(lines=[line, line]))
    result = eval_offline.score(fixture_catalogue, [sample])[0]
    assert result["right"] == result["green"] == 1
    assert len(result["silent"]) == 1
