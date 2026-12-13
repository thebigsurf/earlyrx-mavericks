"""Chemist follow-ups after sending: add-on by voice and order status by voice (app/followup.py). Offline, real data."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.followup import classify, merge_lines, rule_words, rupees_words, yes_no

from .conftest import REAL_DATA, make_settings, needs_real_data

pytestmark = needs_real_data

SHOP = "CH020"  # Unity Medical, Rakesh (Hindi)
ORDER = "Dolo 650 das patta, ORS paanch, Augmentin 625 do patta, Azithral 500 teen patta"


def send(client: TestClient, text: str = ORDER) -> str:
    r = client.post("/api/chemist/send", data={"chemist_id": SHOP, "text": text})
    assert r.status_code == 200, r.text
    return r.json()["message_id"]


def said(client: TestClient, text: str, **extra: Any) -> dict[str, Any]:
    r = client.post("/api/followup/understand", json={"chemist_id": SHOP, "text": text, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(client: TestClient, result: dict[str, Any], text: str = "") -> dict[str, Any]:
    r = client.post("/api/followup/apply", json={"chemist_id": SHOP, "changes": result["changes"], "said": text})
    assert r.status_code == 200, r.text
    return r.json()


def inbox_item(client: TestClient, message_id: str) -> dict[str, Any]:
    return next(m for m in client.get("/api/inbox").json() if m["id"] == message_id)


def clerk_opens(client: TestClient, message_id: str) -> None:
    assert client.post("/api/orders/parse", data={"message_id": message_id}).status_code == 200


def clerk_approves(client: TestClient, message_id: str) -> None:
    item = inbox_item(client, message_id)
    lines = [ln for ln in item["parsed"]["lines"] if ln.get("sku_id")]
    r = client.post("/api/orders", json={"chemist_id": item["chemist_id"], "message_id": message_id, "lines": lines,
                                         "approved_by": "Rohan"})
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------------------------------- pure word rules


@pytest.mark.parametrize("text", ["mera order kahan hai", "aaj ka order aayega kya", "kitna bill hua",
                                  "order kab tak aayega bhaiya", "मेरा ऑर्डर कहाँ है", "bill kitne ka bana",
                                  "where is my order"])
def test_status_questions_are_status(text: str) -> None:
    assert classify(text) == "status"


@pytest.mark.parametrize("text", ["ek aur add karo, Dolo 650 do patta", "usme Pan D bhi daal do", "Azithral nikaal do",
                                  "Augmentin 2 ki jagah 3 kar do", "ORS teen kar do"])
def test_changes_are_addons(text: str) -> None:
    assert classify(text) == "addon"


def test_yes_no_never_reads_silence_as_yes() -> None:
    assert yes_no("haan jod do") == "yes"
    assert yes_no("हाँ") == "yes"
    assert yes_no("nahi rehne do") == "no"
    assert yes_no("") is None
    assert yes_no("Dolo 650") is None


def test_rupees_as_a_chemist_says_them() -> None:
    assert rupees_words(1240) == "baarah sau chaalees"
    assert rupees_words(2350) == "do hazaar teen sau pachaas"
    assert rupees_words(1059.4) == "ek hazaar unsath"
    assert rupees_words(85) == "pachaasi"
    assert rupees_words(1240, "en") == "1,240"


def test_delivery_rule_in_hindi() -> None:
    assert rule_words("today, by 4 pm", "hi") == "aaj, 4 baje tak"
    assert rule_words("tomorrow morning", "hi") == "kal subah"


def test_merge_marks_every_change() -> None:
    lines = [{"raw_text": "dolo", "sku_id": "A", "qty": 10}, {"raw_text": "ors", "sku_id": "B", "qty": 5},
             {"raw_text": "azi", "sku_id": "C", "qty": 3}]
    out, removed = merge_lines(lines, [
        {"op": "add", "sku_id": "A", "name": "Dolo", "qty": 2},
        {"op": "set", "sku_id": "B", "name": "ORS", "qty": 8},
        {"op": "remove", "sku_id": "C", "name": "Azi", "qty": 0},
        {"op": "add", "sku_id": "D", "name": "Pan-D", "qty": 1, "status": "matched"},
    ])
    by = {ln["sku_id"]: ln for ln in out}
    assert by["A"]["qty"] == 12 and by["A"]["change"] == "count changed" and by["A"]["qty_before"] == 10
    assert by["B"]["qty"] == 8 and by["B"]["qty_before"] == 5
    assert by["D"]["change"] == "added"
    assert "C" not in by and removed[0]["sku_id"] == "C"


# ------------------------------------------------------------------------------------- reading the add-on


def test_add_one_more_reads_back_and_waits(client: TestClient) -> None:
    mid = send(client)
    r = said(client, "ek aur add karo, Dolo 650 do patta")
    assert r["intent"] == "addon" and r["needs_confirm"] is True and r["after_billing"] is False
    [ch] = r["changes"]
    assert (ch["op"], ch["name"], ch["qty"], ch["unit"]) == ("add", "Dolo 650", 2, "strip")
    assert "jod doon" in r["reply"] and "do patte" in r["reply"]
    # nothing stored before haan
    assert inbox_item(client, mid).get("addons") is None


def test_usme_bhi_daal_do_adds_pan_d(client: TestClient) -> None:
    send(client)
    r = said(client, "usme Pan D bhi daal do")
    [ch] = r["changes"]
    assert ch["op"] == "add" and ch["name"].lower().startswith("pan")


def test_nikaal_do_removes_from_order(client: TestClient) -> None:
    send(client)
    r = said(client, "Azithral nikaal do")
    [ch] = r["changes"]
    assert (ch["op"], ch["name"], ch["qty_before"]) == ("remove", "Azithral 500", 3)
    assert "badlav" in r["reply"]


def test_ki_jagah_sets_new_count(client: TestClient) -> None:
    send(client)
    r = said(client, "Augmentin 2 ki jagah 3 kar do")
    [ch] = r["changes"]
    assert (ch["op"], ch["qty_before"], ch["qty"]) == ("set", 2, 3)
    assert ch["name"].startswith("Augmentin")


def test_count_kar_do_on_a_line_already_there(client: TestClient) -> None:
    send(client)
    [ch] = said(client, "ORS teen kar do")["changes"]
    assert (ch["op"], ch["qty_before"], ch["qty"]) == ("set", 5, 3)


def test_devanagari_addon(client: TestClient) -> None:
    send(client)
    r = said(client, "डोलो 650 दो पत्ता और जोड़ दो")
    assert r["changes"] and r["changes"][0]["name"] == "Dolo 650" and r["changes"][0]["qty"] == 2


def test_removing_something_not_in_the_order_says_so(client: TestClient) -> None:
    send(client)
    r = said(client, "Crocin nikaal do")
    assert r["changes"] == [] and "nahi hai" in r["reply"]


def test_no_order_yet(client: TestClient) -> None:
    r = client.post("/api/followup/understand", json={"chemist_id": "CH001", "text": "Dolo 650 do patta add karo"}).json()
    assert r["changes"] == [] and r["order"] is None


# ---------------------------------------------------------------------------------- applying before billing


def test_addon_before_billing_shows_on_the_original_order(client: TestClient) -> None:
    mid = send(client)
    confirm(client, said(client, "usme Pan D bhi daal do"), "usme Pan D bhi daal do")
    confirm(client, said(client, "Azithral nikaal do"))
    clerk_opens(client, mid)
    item = inbox_item(client, mid)
    assert item["changed_by_chemist"] is True and len(item["addons"]) == 2
    names = {ln.get("brand"): ln for ln in item["parsed"]["lines"]}
    assert any(ln.get("change") == "added" for ln in names.values())
    assert "Azithral 500" not in names
    assert item["parsed"]["removed_lines"][0]["brand"] == "Azithral 500"
    # the add-on is folded in, not a separate inbox row
    assert not any(m.get("source") == "chemist_addon" for m in client.get("/api/inbox").json())


def test_clerk_approves_merged_order_the_same_way(client: TestClient) -> None:
    mid = send(client)
    confirm(client, said(client, "Augmentin 2 ki jagah 3 kar do"))
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    order = client.get("/api/orders").json()[0]
    aug = next(ln for ln in order["lines"] if ln["brand"].startswith("Augmentin"))
    assert aug["qty"] == 3


# ----------------------------------------------------------------------------------- applying after billing


def test_addon_after_billing_is_a_linked_mini_order(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    r = said(client, "ek aur add karo, Crocin Advance ek patta")
    assert r["after_billing"] is True and "bill ho chuka" in r["reply"]
    done = confirm(client, r)
    assert done["after_billing"] is True and done["order_message_id"] == mid
    mini = inbox_item(client, done["message_id"])
    assert mini["source"] == "chemist_addon" and mini["after_billing"] is True and mini["addon_of"] == mid
    assert mini["status"] == "parsed" and mini["parsed"]["notes"].startswith("Added after billing")
    assert inbox_item(client, mid)["later_orders"] == [done["message_id"]]
    clerk_approves(client, done["message_id"])  # the clerk approves it the same way as an order
    assert inbox_item(client, done["message_id"])["status"] == "approved"


def test_raise_count_after_billing_bills_only_the_extra(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    done = confirm(client, said(client, "Augmentin 2 ki jagah 3 kar do"))
    mini = inbox_item(client, done["message_id"])
    [ln] = mini["parsed"]["lines"]
    assert ln["qty"] == 1 and "2 to 3" in ln["reason"]


def test_remove_after_billing_goes_to_clerk_as_a_request(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    done = confirm(client, said(client, "Azithral nikaal do"))
    mini = inbox_item(client, done["message_id"])
    assert mini["parsed"]["lines"] == [] and "take Azithral 500 off" in mini["parsed"]["notes"]


def test_apply_rejects_items_not_on_the_list(client: TestClient) -> None:
    send(client)
    r = client.post("/api/followup/apply", json={"chemist_id": SHOP, "changes": [
        {"op": "add", "sku_id": "SKU9999", "name": "Made up", "qty": 1}]})
    assert r.status_code == 400


# ------------------------------------------------------------------------------------------------ status


def _todays_rule() -> str:
    """Sai Krupa's 'today, by 4 pm' as it should be spoken right now (it becomes 'kal subah' after 4 pm IST)."""
    from datetime import datetime

    from app.followup import delivery_rule, rule_words

    return rule_words(delivery_rule("today, by 4 pm", datetime.now().astimezone().isoformat()), "hi")


def test_status_received_not_opened(client: TestClient) -> None:
    send(client)
    r = said(client, "mera order kahan hai")
    assert r["intent"] == "status" and r["order"]["stage"] == "received"
    assert "Abhi khola nahi gaya" in r["reply"] and _todays_rule() in r["reply"]


def test_status_being_checked_with_estimate(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    r = said(client, "kitna bill hua")
    assert r["order"]["stage"] == "checking" and r["order"]["total_is_estimate"] is True
    assert "Bill abhi bana nahi" in r["reply"] and "rupaye" in r["reply"]


def test_status_billed_speaks_total_and_delivery_rule(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    r = said(client, "aaj ka order aayega kya")
    assert r["order"]["stage"] == "billed" and r["order"]["stage_label"] == "Approved and billed"
    assert "pass ho gaya" in r["reply"] and _todays_rule() in r["reply"]
    bill = said(client, "kitna bill hua")
    assert bill["order"]["total_rs"] > 0 and "Bill lagbhag" in bill["reply"]
    # never an invented state
    assert "out for delivery" not in bill["reply"].lower() and "nikal gaya" not in bill["reply"]


def test_status_counts_waiting_addons(client: TestClient) -> None:
    send(client)
    confirm(client, said(client, "usme Pan D bhi daal do"))
    r = said(client, "mera order kahan hai")
    assert r["order"]["addons_waiting"] == 1 and "jodi hui" in r["reply"]


def test_clerk_screen_gets_plain_words(client: TestClient) -> None:
    mid = send(client)
    confirm(client, said(client, "Augmentin 2 ki jagah 3 kar do"))  # applied while the order is still unopened
    item = inbox_item(client, mid)
    assert item["status"] == "parsed"  # read on apply so the change shows merged into the lines
    follow = item["parsed"]["followup"]["changes"][0]
    assert follow["changes"] == ["Augmentin 625 Duo: 2 to 3"]
    line = next(ln for ln in item["parsed"]["lines"] if ln.get("change"))
    assert (line["qty"], line["qty_before"], line["change"]) == (3, 2, "count changed")


def test_after_billing_mini_order_says_so_in_the_list(client: TestClient) -> None:
    mid = send(client)
    clerk_opens(client, mid)
    clerk_approves(client, mid)
    done = confirm(client, said(client, "usme Pan D bhi daal do"), "usme Pan D bhi daal do")
    mini = inbox_item(client, done["message_id"])
    assert mini["text"] == "Added after billing: usme Pan D bhi daal do"
    assert mini["parsed"]["followup"]["after_billing"] is True


def test_delivery_rule_respects_the_cut_off_in_ist():
    from app.followup import _when, delivery_rule

    # 10:10 pm IST, stored as UTC: spoken in the chemist's clock, and past the 4 pm cut-off.
    assert _when("2026-12-01T16:40:00+00:00", "hi") == "10:10 baje"
    assert delivery_rule("today, by 4 pm", "2026-12-01T16:40:00+00:00") == "tomorrow morning"
    assert delivery_rule("today, by 4 pm", "2026-12-01T10:30:00+05:30") == "today, by 4 pm"
    assert delivery_rule("tomorrow morning", "2026-12-01T22:00:00+05:30") == "tomorrow morning"
    assert delivery_rule("today, by 4 pm", "") == "today, by 4 pm"


@needs_real_data
def test_storing_a_change_is_throttled_like_sending_an_order(tmp_path) -> None:  # noqa: ANN001
    """/followup/apply writes to the order, so it sits behind the same per-IP window as /chemist/send."""
    from app.main import create_app
    from app.store import LocalStore

    app = create_app(make_settings(tmp_path, REAL_DATA, rate_limit_per_min=1), LocalStore(tmp_path / "state.json"))
    body = {"chemist_id": "CH001", "changes": [{"action": "add", "name": "Dolo 650", "qty": 1}]}
    with TestClient(app) as client:
        first = client.post("/api/followup/apply", json=body)
        second = client.post("/api/followup/apply", json=body)
    assert first.status_code != 429 and second.status_code == 429
