"""Regression tests for inputs a stranger can send: counts no order or round can hold, files that are not what they
say, oversized orders, a typed X-Forwarded-For, and metrics that must not mix the data's dates with the clock."""

from __future__ import annotations

import dataclasses
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import create_app
from app.models import (
    MAX_ASHA_CASES,
    MAX_ASHA_HOUSEHOLDS,
    MAX_ORDER_LINES,
    MAX_RAW_TEXT,
    AshaStructured,
    ModelOrderLine,
    OrderCreate,
    OrderLine,
)
from app.parsing import Upload, detect_mime, rule_based_asha, with_count_checks
from app.ratelimit import client_ip
from app.rx_counter import RxLine, extract, prepare
from app.store import LocalStore

from .conftest import REAL_DATA, make_settings, needs_real_data

# ------------------------------------------------------------------ order quantities


@needs_real_data
@pytest.mark.parametrize("text", ["bill 123456 box", "mobile 9876543210 packet bhejo", "xyzabc 10001 strips",
                                  "xyzabc 0 strips"])
def test_a_count_no_line_can_hold_is_asked_about_not_a_500(client: TestClient, text: str) -> None:
    for path, kwargs in (("/api/voice/preview", {"json": {"chemist_id": "CH001", "text": text}}),
                         ("/api/orders/parse", {"data": {"chemist_id": "CH001", "text": text}})):
        r = client.post(path, **kwargs)
        assert r.status_code == 200, r.text
        assert all(1 <= ln["qty"] <= 10000 and ln["status"] != "matched" for ln in r.json()["lines"])


@needs_real_data
def test_a_sent_message_with_a_huge_count_can_still_be_opened(client: TestClient) -> None:
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH001", "text": "mobile 9876543210 packet bhejo"})
    opened = client.post("/api/orders/parse", data={"message_id": sent.json()["message_id"]})
    assert opened.status_code == 200, opened.text
    assert "out of range" in opened.json()["lines"][0]["reason"]


def test_too_large_a_count_says_so_instead_of_not_stated(real_catalogue, real_ctx) -> None:  # noqa: ANN001
    from app.parsing import parse_order

    chemist = real_ctx.ref.chemists[0]
    line = parse_order(real_ctx.gemini, real_catalogue, chemist, text="crocin 20000 patta").lines[0]
    assert line.qty == 1 and line.status == "uncertain"
    assert "Quantity 20000 is out of range" in line.reason and "not stated" not in line.reason
    # A model line with a count past the cap takes the same path.
    live = real_catalogue.validate_line(ModelOrderLine(raw_text="Dolo 650", qty=50000, confidence=0.95))
    assert live.qty == 1 and live.status == "uncertain" and "50000 is out of range" in live.reason
    assert len(real_catalogue.validate_line(ModelOrderLine(raw_text="z" * 900, qty=2)).raw_text) == MAX_RAW_TEXT


# ---------------------------------------------------------------------------- uploads


def test_only_known_media_types_are_accepted() -> None:
    for name, declared in (("x.html", "image/x"), ("x.svg", "image/svg+xml"), ("page", "image/svg+xml"),
                           ("x.html", "audio/anything")):
        with pytest.raises(Exception) as err:
            detect_mime(Upload(b"<script>alert(1)</script>", name, declared), ("audio", "image"))
        assert getattr(err.value, "status_code", None) == 400
    assert detect_mime(Upload(b"\x00\x00\x00\x18ftypM4A ", "blob", "audio/x-m4a"), ("audio",)) == "audio/mp4"


@needs_real_data
def test_an_upload_is_stored_and_served_as_its_checked_type(client: TestClient, tmp_path: Path) -> None:
    refused = client.post("/api/chemist/send", data={"chemist_id": "CH001"},
                          files={"file": ("x.html", b"<script>alert(1)</script>", "image/x")})
    assert refused.status_code == 400
    # A real photo sent under a misleading name keeps the photo's suffix and type, not the name's.
    jpeg = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"<script>alert(1)</script>"
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH001", "text": "crocin 5"},
                       files={"file": ("list.html", jpeg, "image/jpeg")})
    assert sent.status_code == 200, sent.text
    mid = sent.json()["message_id"]
    assert [p.name for p in (tmp_path / "media").iterdir()] == [f"{mid}.jpg"]
    media = client.get(f"/api/media/{mid}")
    assert media.headers["content-type"] == "image/jpeg" and media.headers["x-content-type-options"] == "nosniff"


# ------------------------------------------------------------------- clocks and dates


@needs_real_data
def test_days_to_action_runs_from_alert_shown_to_approval_on_one_clock(client: TestClient) -> None:
    alert = client.get("/api/alerts").json()[0]
    assert client.get("/api/metrics").json()["days_first_sign_to_action"] is None
    assert client.post("/api/agent/explain", json={"alert_id": alert["alert_id"]}).status_code == 200
    approved = client.post("/api/actions/approve", json={"alert_id": alert["alert_id"], "action": "officer_note",
                                                         "approved_by": "Dr Rao"})
    assert approved.status_code == 200, approved.text
    # Approved seconds after it was first shown: not the weeks between the data's dates and today's date.
    assert client.get("/api/metrics").json()["days_first_sign_to_action"] == 0.0


@needs_real_data
def test_a_live_asha_report_lands_on_the_last_day_of_the_chart(client: TestClient) -> None:
    before = client.get("/api/asha/history", params={"pin": "400022", "days": 30}).json()
    asha = next(a for a in client.get("/api/asha").json() if a["pin"] == "400022")
    loc = client.get("/api/localities", params={"pin": "400022"}).json()[0]
    posted = client.post("/api/asha/report", data={"asha_id": asha["asha_id"], "locality_id": loc["locality_id"],
                                                   "text": "visited 20 households, 4 diarrhoea cases"})
    assert posted.status_code == 200, posted.text
    after = client.get("/api/asha/history", params={"pin": "400022", "days": 30}).json()
    assert len(after) == len(before) == 30 and after[-1]["date"] == before[-1]["date"]  # no run of empty days
    assert after[-1]["reports"] == before[-1]["reports"] + 1
    assert after[-1]["diarrhoea"] == before[-1]["diarrhoea"] + 4


# --------------------------------------------------------------------- order approval


@needs_real_data
def test_an_order_is_bounded_and_approval_is_not_throttled(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path, REAL_DATA, rate_limit_per_min=3), LocalStore(tmp_path / "state.json"))
    with TestClient(app) as client:
        sku = client.get("/api/catalogue").json()[0]["sku_id"]
        line = {"raw_text": "crocin", "sku_id": sku, "qty": 2}
        body = {"chemist_id": "CH001", "approved_by": "Clerk"}
        too_many = client.post("/api/orders", json={**body, "lines": [line] * (MAX_ORDER_LINES + 1)})
        too_long = client.post("/api/orders", json={**body, "lines": [{**line, "raw_text": "a" * (MAX_RAW_TEXT + 1)}]})
        assert too_many.status_code == too_long.status_code == 422
        assert client.post("/api/orders", json={**body, "lines": [line] * MAX_ORDER_LINES}).status_code == 200
        # Approving spends no model money, so a clerk clearing a queue is never told to wait.
        assert client.post("/api/orders", json={**body, "lines": [line]}).status_code == 200


@needs_real_data
def test_order_approval_waits_for_the_write_lock(real_ctx) -> None:  # noqa: ANN001
    """The "already approved?" check and the write are one step: a second approval cannot slip in between them."""
    body = OrderCreate(chemist_id="CH001", approved_by="Clerk", message_id=real_ctx.ref.inbox[0]["id"],
                       lines=[OrderLine(raw_text="crocin", sku_id=real_ctx.ref.catalogue[0]["sku_id"], qty=2)])
    done = threading.Event()
    worker = threading.Thread(target=lambda: (real_ctx.services.create_order(body), done.set()))
    with real_ctx.services._write_lock:
        worker.start()
        assert not done.wait(0.3) and real_ctx.store.list_orders() == []  # held out while another write is running
    worker.join(5)
    assert done.is_set() and len(real_ctx.store.list_orders()) == 1
    with pytest.raises(Exception, match="already has an approved order"):
        real_ctx.services.create_order(body)


@needs_real_data
def test_an_add_on_after_billing_with_absurd_values_is_still_a_line(client: TestClient) -> None:
    sku = client.get("/api/catalogue").json()[0]["sku_id"]
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH001", "text": "crocin 5 patta"}).json()
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    lines = [ln for ln in parsed["lines"] if ln["sku_id"]] or [{"raw_text": "crocin", "sku_id": sku, "qty": 5}]
    assert client.post("/api/orders", json={"chemist_id": "CH001", "message_id": sent["message_id"],
                                            "approved_by": "Clerk", "lines": lines}).status_code == 200
    added = client.post("/api/followup/apply", json={"chemist_id": "CH001", "message_id": sent["message_id"], "changes": [
        {"op": "add", "sku_id": sku, "name": "n" * 900, "qty": 3},
        {"op": "set", "sku_id": sku, "name": "n" * 900, "qty": 10000, "qty_before": -50}]})
    assert added.status_code == 200, added.text
    assert added.json()["after_billing"] is True
    addon = app_parse(client, added.json()["message_id"])
    assert len(addon) == 2 and all(ln["qty"] <= 10000 and len(ln["raw_text"]) <= MAX_RAW_TEXT for ln in addon)


def app_parse(client: TestClient, message_id: str) -> list[dict]:
    """The stored reading of a message, as the inbox shows it."""
    return client.app.state.ctx.store.get_parse(message_id)["lines"]  # type: ignore[attr-defined]


# ------------------------------------------------------------------------ ASHA counts


def test_an_impossible_asha_count_is_capped_and_marked_unsure() -> None:
    r = rule_based_asha("99999999 ghar dekhe, 88888888 ko bukhar")
    assert (r.households_visited, r.fever) == (MAX_ASHA_HOUSEHOLDS, MAX_ASHA_CASES)
    assert {"households_visited", "fever"} <= set(r.unsure)
    ok = with_count_checks(AshaStructured(households_visited=104, fever=11, cough=23))
    assert (ok.households_visited, ok.cough, ok.unsure) == (104, 23, [])


# ------------------------------------------------------------------ prescription days


def test_zero_or_negative_days_never_reach_a_patient(client: TestClient) -> None:
    assert extract(prepare("crocin subah 0 din")).days is None
    with pytest.raises(ValueError):
        RxLine(said="x", name="Crocin", days=-5)
    line = {"said": "x", "name": "Crocin", "slots": ["morning"], "food": "after", "days": -5}
    asked = client.post("/api/patient/ask", json={"lines": [line], "question": "kitne din", "lang": "en"})
    assert asked.status_code == 422
    assert client.post("/api/counter/parse", json={"text": "crocin subah khane ke baad 0 din"}).status_code == 200


# -------------------------------------------------------------------------- rate limit


def _request(headers: dict[str, str]) -> Request:
    return Request({"type": "http", "client": ("10.1.1.1", 5000),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def test_forwarded_for_is_read_only_behind_a_trusted_proxy() -> None:
    spoofed = _request({"X-Forwarded-For": "6.6.6.6, 7.7.7.7"})
    assert client_ip(spoofed) == "10.1.1.1"
    assert client_ip(spoofed, trusted_proxy=True) == "7.7.7.7"
    assert client_ip(_request({}), trusted_proxy=True) == "10.1.1.1"


@needs_real_data
def test_a_new_forwarded_for_each_time_is_not_a_new_allowance(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, REAL_DATA, rate_limit_per_min=2)
    with TestClient(create_app(settings, LocalStore(tmp_path / "state.json"))) as client:
        codes = [client.post("/api/orders/parse", data={"chemist_id": "CH001", "text": "crocin 5"},
                             headers={"X-Forwarded-For": f"1.2.3.{i}"}).status_code for i in range(4)]
    assert codes == [200, 200, 429, 429]
    trusted = dataclasses.replace(make_settings(tmp_path / "t", REAL_DATA, rate_limit_per_min=2), trusted_proxy=True)
    with TestClient(create_app(trusted, LocalStore(tmp_path / "t" / "state.json"))) as client:
        codes = [client.post("/api/orders/parse", data={"chemist_id": "CH001", "text": "crocin 5"},
                             headers={"X-Forwarded-For": f"1.2.3.{i}"}).status_code for i in range(4)]
    assert codes == [200, 200, 200, 200]
