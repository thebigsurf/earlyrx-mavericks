"""An adversarial review ran about 200 new sentences through the offline reader and found 60 lines shown green with
the wrong product or the wrong count. Each class is here with the exact sentences from the review. Expected: a line is
green only with the reading that was meant; anything the reader cannot settle is held for the clerk, never guessed."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.parsing import _flag_interpreted, _flag_twice, offline_text_read
from tests.conftest import needs_real_data

pytestmark = needs_real_data

D, P, ORS, SYRUP = "Dolo 650", "Pan 40", "ORS Sachet (WHO formula)", "Dolo 120 Suspension"


def _read(cat: Catalogue, text: str) -> tuple[Any, list[Any]]:
    out = offline_text_read(text, cat)
    lines = _flag_twice(_flag_interpreted([cat.validate_line(ln) for ln in out.lines], out.notes))  # as parse_order
    return out, lines


def _green(cat: Catalogue, text: str) -> list[tuple[str | None, int]]:
    return sorted((v.brand, v.qty) for v in _read(cat, text)[1] if v.status == "matched")


def _held(cat: Catalogue, text: str, brand: str) -> Any:
    """The line for `brand`, which must be there and must be held with a reason."""
    lines = [v for v in _read(cat, text)[1] if v.brand == brand]
    assert lines, f"{brand} is missing from: {text}"
    assert all(v.status == "uncertain" and v.reason for v in lines), (text, [(v.qty, v.status) for v in lines])
    return lines[0]


# ---------------------------------------------------------------- a strength we don't sell is never a count
@pytest.mark.parametrize(("said", "brand"), [
    ("Atorva 80", "Atorva 10"),
    ("Atorva 80mg", "Atorva 10"),
    ("Cilacar 20", "Cilacar 10"),
    ("Cilacar 20mg", "Cilacar 10"),
    ("Budecort 1.0 chhe box", "Budecort Respules"),
    ("Duolin 1.5 ml chhe box", "Duolin Respules"),
    ("Telma H 40 25.0 chhe patta", "Telma-H"),
])
def test_a_strength_we_dont_sell_holds_the_line(real_catalogue: Catalogue, said: str, brand: str) -> None:
    assert _green(real_catalogue, said) == []
    _held(real_catalogue, said, brand)


@pytest.mark.parametrize("said", ["Atorva 80mg", "Cilacar 20mg", "Avil 50 mg das patta"])
def test_a_number_said_with_mg_is_never_the_count(real_catalogue: Catalogue, said: str) -> None:
    for v in _read(real_catalogue, said)[1]:
        assert v.qty not in (80, 20, 50) and v.status != "matched", (said, v.brand, v.qty, v.status)


def test_a_strength_we_do_sell_said_with_mg_stays_green(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Dolo 650mg das patta") == [(D, 10)]
    assert _green(real_catalogue, "Dolo 650 mg das patta") == [(D, 10)]
    assert _green(real_catalogue, "Atorva 10 mg paanch patta") == [("Atorva 10", 5)]


# ---------------------------------------------------------------- "60 ml" is the bottle, not the count
@pytest.mark.parametrize(("said", "green"), [
    ("Dolo 120 syrup 60 ml chhe bottle", [(SYRUP, 6)]),
    ("डोलो 120 सिरप 60 एमएल छह बोतल", [(SYRUP, 6)]),
    ("Dolo 120 syrup 60ml paanch bottle aur ORS saat packet", [(ORS, 7), (SYRUP, 5)]),
])
def test_a_volume_is_never_the_count(real_catalogue: Catalogue, said: str, green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == sorted(green)


# ---------------------------------------------------------------- money, dates, times, phone and pin numbers
@pytest.mark.parametrize(("said", "green"), [
    ("Dolo 650, pachaas rupay wala, saat patta", [(D, 7)]),
    ("Dolo 650, cash 500 dunga, saat patta", [(D, 7)]),
    ("Dolo 650, date chaudah December, saat patta", [(D, 7)]),
    ("Dolo 650, subah 10:30 baje, saat patta", [(D, 7)]),
    ("Dolo 650 1 box mein 10 strip wala, saat box", [(D, 7)]),
])
def test_a_price_a_date_or_a_time_is_not_the_count(real_catalogue: Catalogue, said: str,
                                                   green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == green


@pytest.mark.parametrize("said", [
    "Dolo 650, kal 14 December ko bhejna",
    "Dolo 650, 14/12 ko bhejna",
    "Dolo 650, phone 98 76 54 32 10 pe call karna",
    "Dolo 650, 400 070 pin code",
    "Dolo 650, dukaan 12 pe dena",
    "Dolo 650, 3:30 baje tak dena",
    "Dolo 650, expiry 06/2027 wala",
])
def test_no_count_said_is_held_not_taken_from_a_date_or_a_phone(real_catalogue: Catalogue, said: str) -> None:
    assert _green(real_catalogue, said) == []
    _held(real_catalogue, said, D)


# ---------------------------------------------------------------- fractions and ranges
@pytest.mark.parametrize(("said", "qty"), [
    ("ORS saadhe do sau packet", 250),
    ("ओआरएस साढ़े दो सौ पैकेट", 250),
    ("ORS paune do sau packet", 175),
    ("ORS sawa do sau packet", 225),
])
def test_fraction_hundreds_are_read_whole(real_catalogue: Catalogue, said: str, qty: int) -> None:
    assert _green(real_catalogue, said) == [(ORS, qty)]


@pytest.mark.parametrize(("said", "brand"), [
    ("Dolo 650 saadhe teen patta", D),
    ("डोलो 650 साढ़े तीन पत्ते", D),
    ("Dolo 650 saade chaar patta", D),
    ("ORS saadhe bees packet", ORS),
    ("Dolo 650 one and a half boxes", D),
    ("Dolo 650 two and a half boxes", D),
    ("Pan 40 three point five boxes", P),
    ("dolo 650 sade teen dabbe dya", D),
    ("Dolo 650 teen se chaar patta", D),
    ("Dolo 650 teen ya chaar patta", D),
])
def test_a_fraction_or_a_range_is_held(real_catalogue: Catalogue, said: str, brand: str) -> None:
    assert _green(real_catalogue, said) == []
    _held(real_catalogue, said, brand)


# ---------------------------------------------------------------- a medicine we don't stock keeps its own numbers
@pytest.mark.parametrize(("said", "green"), [
    ("ziffy 200 chhe patta Pan 40", []),
    ("Dolo 650 nau patta ziffy 200 chhe patta Pan 40", [(D, 9)]),
    ("Dolo 650 ziffy 200 chhe patta", []),
    ("Dolo 650 aur ziffy 200 chhe patta", []),
    ("ziffy 200 chhe patta Pan 40 aath patta", [(P, 8)]),
    ("Dolo 650 nau patta ziffy 200 chhe patta Pan 40 aath patta", [(D, 9), (P, 8)]),
])
def test_an_unknown_medicines_numbers_never_move_to_a_neighbour(real_catalogue: Catalogue, said: str,
                                                                green: list[tuple[str, int]]) -> None:
    got = _green(real_catalogue, said)
    assert set(got) <= set(green), (said, got)  # nothing green that was not said; a held line is fine
    lines = _read(real_catalogue, said)[1]
    assert not any(v.brand == P and v.qty == 6 for v in lines), said  # the 6 was ziffy's, never Pan's
    assert not any(v.brand == D and v.qty == 200 for v in lines), said  # the 200 was ziffy's strength


# ---------------------------------------------------------------- the whole order taken back
@pytest.mark.parametrize("said", [
    "Dolo 650 nau patta, Pan 40 aath patta, order rehne do",
    "Dolo 650 nau patta, Pan 40 aath patta, kuch bhi mat bhejna",
    "डोलो 650 नौ पत्ता पैन 40 आठ पत्ता कुछ भी मत भेजना",
    "Dolo 650 nau patta, Pan 40 aath patta, sab kuch mat bhejna",
    "Pan 40 saat patta, saara order radd kar do",
])
def test_the_whole_order_taken_back_leaves_no_line(real_catalogue: Catalogue, said: str) -> None:
    out, lines = _read(real_catalogue, said)
    assert lines == [], (said, [(v.brand, v.qty, v.status) for v in lines])
    assert out.struck_out


# ---------------------------------------------------------------- a change said after the line
@pytest.mark.parametrize(("said", "green"), [
    ("Dolo 650 ten strips make that twenty", [(D, 20)]),
    ("Dolo 650 ten strips, make it fifteen", [(D, 15)]),
    ("Dolo 650 ten strips, increase to twenty", [(D, 20)]),
    ("Dolo 650 ten strips, reduce to five", [(D, 5)]),
    ("dolo 650 daha pattya nako vees pattya dya", [(D, 20)]),
    ("Pan 40 five strips but no Crocin 650", [(P, 5)]),
    ("Dolo 650 ten strips, cancel that", []),
])
def test_a_plain_change_is_applied(real_catalogue: Catalogue, said: str, green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == green
    assert not any(v.status == "unknown" for v in _read(real_catalogue, said)[1]), said  # no "make that x20" line


@pytest.mark.parametrize(("said", "old"), [
    ("Dolo 650 nau patta, teen patta aur daal do", [(D, 9)]),
    ("Dolo 650 nau patta, teen patta kam kar do", [(D, 9)]),
    ("Dolo 650 nau patta, usme se teen nikaal do", [(D, 9)]),
    ("Dolo 650 saat patta, do darjan aur", [(D, 7)]),
    ("Dolo 650 ten strips, add another five", [(D, 10)]),
    ("Dolo 650 ten strips, Pan 40 five strips, scratch that", [(P, 5)]),
    ("Dolo 650 nau patta, Pan 40 aath patta, pehle wale ko saat karo", [(D, 9)]),
    ("Dolo 650 nau patta, Pan 40 aath patta, dono saat saat karo", [(D, 9), (P, 8)]),
    ("Dolo 650 nau patta, Pan 40 aath patta, dusra nahi pehla hatao", [(D, 9)]),
])
def test_an_edit_never_leaves_the_old_count_green(real_catalogue: Catalogue, said: str,
                                                  old: list[tuple[str, int]]) -> None:
    got = _green(real_catalogue, said)
    assert not set(got) & set(old), (said, got)


def test_a_second_lot_asked_for_is_held_not_dropped(real_catalogue: Catalogue) -> None:
    said = "Dolo 650 nau patta, Dolo 650 nau patta aur chahiye"
    assert _green(real_catalogue, said) == []
    _held(real_catalogue, said, D)


def test_the_same_line_said_twice_for_emphasis_is_still_one_line(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Dolo 650 das patta, haan Dolo 650 das patta") == [(D, 10)]


# ---------------------------------------------------------------- a question or a complaint is not an order
@pytest.mark.parametrize("said", [
    "Dolo 650 nau patta, waise Pan 40 nau patta ka rate batao",
    "पैन 40 छह पत्ते का रेट बताओ",
    "Dolo 650 nau patta, Pan 40 nahi mila tha kal chhe patta",
    "Dolo 650 nau patta, kal Pan 40 chhe patta nahi aaya tha",
])
def test_a_price_question_or_a_complaint_is_never_a_green_order(real_catalogue: Catalogue, said: str) -> None:
    assert not any(v.brand == P and v.status == "matched" for v in _read(real_catalogue, said)[1]), said


def test_ran_out_send_some_is_still_an_order(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Crocin 650 khatam hai, paanch patta bhej do") == [("Crocin 650", 5)]
    assert _green(real_catalogue, "Pan 40 nahi mila tha, chhe patta bhej do") == [(P, 6)]


# ---------------------------------------------------------------- a salt name with its strength and a bare count
@pytest.mark.parametrize("said", ["Azithromycin 500 das", "amoxicillin 500 das", "ciprofloxacin 500 das"])
def test_a_count_after_a_salt_and_strength_is_the_count(real_catalogue: Catalogue, said: str) -> None:
    out, lines = _read(real_catalogue, said)
    assert [ln.qty for ln in out.lines] == [10] and "10" not in out.lines[0].raw_text.split()
    assert [(v.qty, v.status != "matched") for v in lines] == [(10, True)]  # ten, and still for the clerk to pick


def test_a_line_we_cannot_match_with_no_count_says_so(real_catalogue: Catalogue) -> None:
    line = _read(real_catalogue, "amoxicillin 500")[1][0]
    assert line.status == "unknown" and "Quantity was not stated" in (line.reason or "")


# ---------------------------------------------------------------- as the judges will type it: the preview endpoint
@pytest.mark.parametrize(("said", "green", "never"), [
    ("Dolo 120 syrup 60 ml chhe bottle", [(SYRUP, 6)], (SYRUP, 60)),
    ("Atorva 80", [], ("Atorva 10", 80)),
    ("Dolo 650 teen se chaar patta", [], (D, 3)),
    ("Dolo 650, pachaas rupay wala, saat patta", [(D, 7)], (D, 50)),
    ("Dolo 650, 3:30 baje tak dena", [], (D, 3)),
    ("Dolo 650 saadhe teen patta", [], (D, 3)),
    ("Dolo 650 nau patta, Pan 40 aath patta, kuch bhi mat bhejna", [], (D, 9)),
    ("Dolo 650 nau patta, teen patta kam kar do", [], (D, 9)),
    ("ziffy 200 chhe patta Pan 40", [], (P, 6)),
])
def test_the_nine_reproduced_on_the_running_app(client: TestClient, said: str, green: list[tuple[str, int]],
                                                never: tuple[str, int]) -> None:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": said})
    assert r.status_code == 200, r.text[:200]
    lines = r.json()["lines"]
    assert sorted((ln["brand"], ln["qty"]) for ln in lines if ln["status"] == "matched") == sorted(green), lines
    assert not any((ln["brand"], ln["qty"]) == never and ln["status"] == "matched" for ln in lines)
    assert all(ln["reason"] for ln in lines if ln["status"] != "matched"), lines  # every held line says why


# ---------------------------------------------------------------- a count no order line can hold
@pytest.mark.parametrize("said", ["xyzol 10001 strips", "abcd 99999 patta", "foo x 20000", "line 2 ko 10001 strips karo",
                                  "Dolo 650 10001 strips"])
def test_an_absurd_count_is_held_never_a_server_error(client: TestClient, said: str) -> None:
    for call in (lambda: client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": said}),
                 lambda: client.post("/api/orders/parse", data={"chemist_id": "CH020", "text": said})):
        r = call()
        assert r.status_code == 200, (said, r.text[:200])
        assert not any(ln["status"] == "matched" or ln["qty"] > 999 for ln in r.json()["lines"]), r.json()["lines"]


# ---------------------------------------------------------------- the same classes, in words the review did not use
@pytest.mark.parametrize(("said", "green"), [
    ("Dolo 650 ten strips actually make it a dozen", [(D, 12)]),
    ("Dolo 650 das patta, ise hata do", []),
    ("Dolo 650 das patta, Pan 40 paanch patta, kuch nahi bhejna", []),
    ("Dolo 650 ten strips, remove five", []),  # five come off: shown as 5, held
    ("Dolo 650 das patta, paanch hatao", []),
    ("Dolo 650 das patta, double kar do", []),
    ("Dolo 650 das patta, Pan 40 paanch patta, never mind", []),
    ("Dolo 650 das patta, Pan 40 paanch patta, forget it", []),
    ("Dolo 650 das patta milega?", []),
    ("Dolo 650 das patta ka kitna lagega", []),
    ("Dolo 650 das patta pichli baar nahi aaya", []),
    ("Dolo 650 das patta wapas karna hai", []),
    ("Dolo 650 das patta expire ho gaya", []),
    ("Dolo 650 das barah patta", []),
    ("Dolo 650 10-12 patta", []),
    ("Dolo 650 dedh patta", []),
    ("Telma 80 paanch patta", []),
    ("Dolo 250 syrup 100 ml do bottle", []),  # we sell the 60 ml bottle
])
def test_other_wordings_of_the_same_breaks(real_catalogue: Catalogue, said: str, green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == green
    assert all(v.reason for v in _read(real_catalogue, said)[1] if v.status != "matched"), said


def test_a_cancelled_order_is_never_brought_back_by_leftover_words(real_catalogue: Catalogue) -> None:
    # "das hatao" takes the line back and leaves "10" over; the plain reader must not read the sentence again.
    out, lines = _read(real_catalogue, "Dolo 650 paanch patta, das hatao")
    assert lines == [] and out.struck_out == ["dolo 650"]


# ---------------------------------------------------------------- ordinary orders stay green
@pytest.mark.parametrize(("said", "green"), [
    ("Dolo 650 das patta, Pan 40 paanch patta", [(D, 10), (P, 5)]),
    ("Dolo 650 das patta aur ORS pachaas packet", [(D, 10), (ORS, 50)]),
    ("bhaiya Dolo 650 das patta bhej do, aur Pan 40 paanch patta, jaldi bhejna", [(D, 10), (P, 5)]),
    ("Dolo 650 das patta, 5 baje tak bhejna", [(D, 10)]),
    ("Dolo 650 tees rupaye wala das patta", [(D, 10)]),
    ("Amlong 2.5 das patta", [("Amlong 2.5", 10)]),
    ("Galvus Met 50/500 das patta", [("Galvus Met 50/500", 10)]),
    ("add Dolo 650 ten strips, also add Pan 40 five strips", [(D, 10), (P, 5)]),
    ("pehle Dolo 650 das patta bhejo, phir Pan 40 paanch patta", [(D, 10), (P, 5)]),
    ("Dolo 650 das patta aur Pantocid DSR teen strip", [(D, 10)]),
    ("Dolo 650 das patta, aur pichle hafte wala bill abhi tak nahi aaya.", [(D, 10)]),
    ("Dolo 650 das patta, Pan 40 paanch patta, short expiry mat bhejna", [(D, 10), (P, 5)]),
    ("Dolo 650 das patta jaldi bhejo stock khatam hai", [(D, 10)]),
    ("Dolo 650 das patta, Pan 40 paanch patta, Pan 40 hata do", [(D, 10)]),
    ("Dolo 650 das patta, Pan 40 paanch patta, Pan wala das kar do", [(D, 10), (P, 10)]),
    ("ek dozen Dolo 650", [(D, 12)]),
    ("Dolo 650 das patta mera number 9876543210", [(D, 10)]),
    ("Dolo 650 das patta, 15 tarikh tak bhejna", [(D, 10)]),
    ("Zinc 20mg bees patta", [("Zinc Dispersible Tablet", 20)]),
])
def test_guards_do_not_turn_ordinary_orders_yellow(real_catalogue: Catalogue, said: str,
                                                   green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == sorted(green)


# ---------------------------------------------------------------- a learned name settles the name, nothing else
def _send_parse(client: TestClient, text: str) -> tuple[str, dict[str, Any]]:
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": text}).json()
    return sent["message_id"], client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()


def test_a_learned_name_never_turns_a_count_or_pack_doubt_green(client: TestClient) -> None:
    dolo_500 = next(r["sku_id"] for r in client.get("/api/catalogue").json() if r["brand"] == "Dolo 500")
    mid, first = _send_parse(client, "dollo aath patta dena")
    line = {**first["lines"][0], "sku_id": dolo_500}
    r = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": mid, "lines": [line],
                                         "approved_by": "Aman"})
    assert r.status_code == 200, r.text

    _, taught = _send_parse(client, "dollo paanch patta")  # the lesson itself still works
    assert (taught["lines"][0]["sku_id"], taught["lines"][0]["status"], taught["lines"][0]["qty"]) == (
        dolo_500, "matched", 5)
    for said in ["dollo chahiye", "dollo nau peti", "dollo nau goli"]:
        _, again = _send_parse(client, said)
        got = again["lines"][0]
        assert got["status"] != "matched" and got["reason"], (said, got["qty"], got["status"], got["reason"])
