"""Mentors will type and say anything at the finale. Odd input must get a plain answer, never a server error."""

from __future__ import annotations

import pytest
from app.catalogue import Catalogue
from app.order_reader import read_spoken_order
from fastapi.testclient import TestClient

from tests.conftest import needs_real_data

ODD = [
    " ", "...", "0", "-5", "999999999999999999999", "Dolo 650 -3 patta", "Dolo 650 0 patta", "Dolo 650 10000000 patta",
    "🙂🙂💊", "<script>alert(1)</script>", "'; DROP TABLE orders; --", "\x00\x01", "dolo" * 500,
    "Dolo 650 das patta " * 100, "डोलो ६५० दस पत्ता", "ডোলো ৬৫০", "டோலோ 650 பத்து", "DOLO SIX FIFTY TEN STRIPS",
    "nahi nahi nahi", "pichli baar wala nahi", "line 0 ko 5 karo", "line 99 hatao", "Rao ji ne -50 de diye",
    "Ｄｏｌｏ ６５０", "Dolo​650", "bukhar ki dawai chahiye", "\n\n\t",
]


@needs_real_data
@pytest.mark.parametrize("text", ODD)
def test_no_server_error_on_odd_input(client: TestClient, text: str) -> None:
    lines = [{"index": 1, "brand": "Dolo 650", "qty": 10}, {"index": 2, "brand": "ORS", "qty": 5}]
    calls = {
        "preview": lambda: client.post("/api/voice/preview", json={"chemist_id": "CH001", "text": text}),
        "command": lambda: client.post("/api/voice/command", json={"text": text, "lines": lines}),
        "ask": lambda: client.post("/api/voice/ask", json={"text": text}),
        "ledger": lambda: client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH001", "text": text}),
        "refill": lambda: client.post("/api/chemist/refills/voice", json={"chemist_id": "CH001", "text": text}),
        "field": lambda: client.post("/api/field/read", json={"text": text}),
        "parse": lambda: client.post("/api/orders/parse", data={"chemist_id": "CH001", "text": text}),
        "asha": lambda: client.post("/api/asha/report", data={"asha_id": "ASHA01", "locality_id": "400070-01", "text": text}),
    }
    for name, call in calls.items():
        assert call().status_code < 500, name


def test_unusable_count_is_flagged_not_guessed(real_catalogue: Catalogue) -> None:
    out = read_spoken_order("Dolo 650 0 patta", real_catalogue)
    assert out.lines[0].qty is None and "count of 0" in out.notes
    line = real_catalogue.validate_line(out.lines[0])
    assert line.status == "uncertain" and "Quantity was not stated" in (line.reason or "")
    assert "count of 10000000" in read_spoken_order("Dolo 650 10000000 patta", real_catalogue).notes


def test_full_width_keyboard_input(real_catalogue: Catalogue) -> None:
    line = real_catalogue.validate_line(read_spoken_order("Ｄｏｌｏ ６５０ das patta", real_catalogue).lines[0])
    assert (line.brand, line.qty, line.status) == ("Dolo 650", 10, "matched")


@needs_real_data
@pytest.mark.parametrize("text", ["bukhar ki dawai chahiye", "बुखार की दवा दो", "sar dard ke liye kuch"])
def test_symptom_never_becomes_a_medicine(client: TestClient, text: str) -> None:
    out = client.post("/api/voice/preview", json={"chemist_id": "CH001", "text": text}).json()
    assert out["lines"] == [] and "never picks a medicine" in out["notes"]


@needs_real_data
@pytest.mark.parametrize("text", ["Dolo 650 das patta aur Pantocid DSR teen strip",
                                  "Pantocid DSR teen strip aur Dolo 650 das patta"])
def test_a_brand_we_dont_stock_keeps_its_own_count(client: TestClient, text: str) -> None:
    # The unknown name becomes a line the clerk can fix, and its count never moves onto the next product.
    lines = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()["lines"]
    assert sorted((ln["brand"] or ln["raw_text"].lower(), ln["qty"], ln["status"]) for ln in lines) == [
        ("Dolo 650", 10, "matched"), ("pantocid dsr", 3, "unknown")]


def test_a_clock_time_is_not_a_count(real_catalogue: Catalogue) -> None:
    for text in ["kal 3 baje tak Dolo 650 das patta", "Dolo 650 das patta, 5 baje tak bhejna"]:
        out = read_spoken_order(text, real_catalogue)
        assert [ln.qty for ln in out.lines] == [10] and not out.unplaced, text


def test_fraction_counts_are_read_whole(client: TestClient) -> None:
    for text, qty in [("ORS dhai sau sachet", 250), ("Dolo 650 dedh sau patta", 150), ("ORS saadhe teen sau sachet", 350),
                      ("ORS sawa sau", 125), ("ORS ढाई सौ", 250), ("ORS डेढ़ सौ पाउच", 150)]:
        lines = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()["lines"]
        assert [ln["qty"] for ln in lines] == [qty], (text, lines)


def test_marathi_with_accents_and_ani(client: TestClient) -> None:
    lines = client.post("/api/voice/preview", json={"chemist_id": "CH020",
                                                    "text": "Dolo 650 dahā patti ani ORS pannas"}).json()["lines"]
    assert sorted((ln["brand"], ln["qty"]) for ln in lines) == [("Dolo 650", 10), ("ORS Sachet (WHO formula)", 50)]


def test_filler_and_mic_checks_make_no_line(client: TestClient) -> None:
    # A mic check or a bare "haan" now gets the how-to-order help; plain filler still says no medicine was heard.
    for text, note in [("um", "Nothing that sounds like a medicine"), ("hello hello mic check", "Say the medicine and how many"),
                       ("haan haan", "Say the medicine and how many")]:
        out = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()
        assert out["lines"] == [], (text, out["lines"])
        assert note in out["notes"], (text, out["notes"])


def test_a_salt_name_never_picks_a_brand_silently(client: TestClient) -> None:
    for text, brands in [("Azithromycin 500 do patta", {"Azee 500", "Azithral 500"}),
                         ("Pantoprazole 40 das patta", {"Pan 40", "Pantop 40"})]:
        line = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()["lines"][0]
        assert line["status"] == "uncertain", (text, line)
        assert {line["brand"], *(a["brand"].rsplit(" ", 2)[0] for a in line["alternatives"])} >= brands
        assert line["reason"].startswith("A salt name was said")


def test_a_brand_said_by_name_is_still_an_ordinary_match(client: TestClient) -> None:
    line = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": "Pan 40 das patta"}).json()["lines"][0]
    assert (line["brand"], line["status"], line["qty"]) == ("Pan 40", "matched", 10)


def test_last_weeks_bill_is_not_a_repeat_order():
    from app.repeat import split_repeat

    assert split_repeat("woh pichle hafte wala bill abhi tak nahi aaya")[0] is False
    assert split_repeat("pichli baar ka hisaab bhejo")[0] is False
    asked, rest = split_repeat("pichli baar wala, bas Dolo paanch patta")
    assert asked and "Dolo" in rest


def test_talk_to_a_customer_is_not_an_order_line(client):
    r = client.post("/api/voice/preview", json={
        "chemist_id": "CH020", "text": "Dolo 650 das patta... arre Sharma ji baithiye ek minute... aur Pan 40 teen patta"})
    body = r.json()
    brands = [ln["brand"] for ln in body["lines"]]
    assert brands == ["Dolo 650", "Pan 40"]
    assert "Sharma" not in body["notes"] and "sharma" not in body["notes"].lower()
    assert "left out" in body["notes"]
