"""Third round of a mentor trying to break EarlyRx (about 1,140 tries across lists, talk-back answers and the udhaar
book). Each case here crashed, leaked a customer's name toward the distributor, settled a talk-back on the option the
chemist ruled out, or wrote a wrong amount in the book. Expected: hold or ask, never guess."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import ledger as lb
from tests.conftest import needs_real_data

pytestmark = needs_real_data


def _preview(client: TestClient, text: str) -> dict[str, Any]:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text})
    assert r.status_code == 200, (text, r.text[:200])
    return r.json()


@pytest.mark.parametrize("said", ["Dolo 650 das patta aur Pan", "teen Pan", "3 Pan", "Pan 40 paanch patta, pan"])
def test_pan_as_the_last_word_never_crashes(client: TestClient, said: str) -> None:
    lines = _preview(client, said)["lines"]
    assert any(ln["brand"] == "Pan 40" and ln["status"] != "matched" for ln in lines if ln["raw_text"] == "pan")


@pytest.mark.parametrize("said", [
    "Neha Dolo 650 das patta", "Anil Sharma Pan 40 paanch patta", "Dolo 650 das patta, Sunita",
    "Dolo 650 das patta, Fatima begum", "Patil kakan sathi Dolo 650 daha patta",
])
def test_a_name_never_reaches_the_note(client: TestClient, said: str) -> None:
    out = _preview(client, said)
    for name in ("neha", "anil", "sharma", "sunita", "fatima", "patil", "kakan"):
        assert name not in out["notes"].lower(), out["notes"]
    assert "not placed" in out["notes"]  # still told something was left over


def test_a_title_and_surname_before_the_brand_keep_the_brand(client: TestClient) -> None:
    lines = _preview(client, "Mr Iyer's Telma 40 five strips")["lines"]
    assert [(ln["brand"], ln["qty"]) for ln in lines] == [("Telma 40", 5)]


def test_product_words_left_over_are_still_shown() -> None:
    from app.models import ModelOrderOut
    from app.parsing import _missing_line_warning

    assert "beech" in _missing_line_warning(ModelOrderOut(unplaced=["beech"]), 2)
    assert "Neha" not in _missing_line_warning(ModelOrderOut(unplaced=["Neha"]), 2)


def _ask(client: TestClient, said: str, answer: str) -> dict[str, Any]:
    line = next(ln for ln in _preview(client, said)["lines"] if ln["status"] != "matched")
    q = client.post("/api/voice/clarify", json={"line": line, "lang": "hi"}).json()
    r = client.post("/api/voice/clarify", json={"line": line, "lang": "hi", "answer": answer, "options": q["options"]})
    assert r.status_code == 200
    return r.json()


@pytest.mark.parametrize(("answer", "brand", "qty"), [
    ("Dolo 650 nahi, 500", "Dolo 500", 10),  # the one ruled out is never picked
    ("650 paanch patta", "Dolo 650", 5),  # a count said in the answer is the count
    ("500 bees patta", "Dolo 500", 20),
    ("pehla, teen patta", "Dolo 650", 3),
])
def test_talk_back_settles_on_what_was_meant(client: TestClient, answer: str, brand: str, qty: int) -> None:
    out = _ask(client, "Dolo das patta", answer)
    assert out["outcome"] == "resolved" and (out["line"]["brand"], out["line"]["qty"]) == (brand, qty)


def test_talk_back_rule_out_with_a_letter(client: TestClient) -> None:
    out = _ask(client, "Pan das patta", "Pan 40 nahi Pan D")
    assert out["outcome"] == "resolved" and out["line"]["brand"] == "Pan-D"


@pytest.mark.parametrize(("said", "answer"), [
    ("Dolo das patta", "pehla aur doosra"),  # two answers to a one-answer question
    ("Dolo das patta", "same as last time"),  # the last order is not one of the choices
    ("Dolo das patta", "Crocin 650 bhejo"),  # another brand: never picked by its number
    ("Crocin das patta", "Dolo 650 bhejo"),
    ("Crocin das patta", "Calpol 650 bhejo"),
])
def test_talk_back_asks_again_rather_than_guess(client: TestClient, said: str, answer: str) -> None:
    assert _ask(client, said, answer)["outcome"] == "ask"


@pytest.mark.parametrize("answer", ["Sunita ke liye 650 wala", "Mehta aunty wala 650", "650 mrs kapoor"])
def test_talk_back_keeps_no_name_on_the_line(client: TestClient, answer: str) -> None:
    line = _ask(client, "Dolo das patta", answer)["line"]
    kept = f"{line['chemist_answer']} {line['reason']}".lower()
    for name in ("sunita", "mehta", "kapoor"):
        assert name not in kept, kept


@pytest.mark.parametrize(("text", "amount"), [
    ("Sharma ji ka 3 tarikh ko 200 udhaar", 200),
    ("Verma ji ka 1 lakh udhaar", 100_000),
    ("Sharma ji ka 200 udhaar nahi 300", 300),
    ("Sharma ji ne 100 nahi 150 diye", 150),
    ("Iyer ji ne 730 me se 700 diye", 700),
    ("Mehta aunty ka 500 mg wala udhaar 40", 40),
    ("Mehta aunty ka 5 sau udhaar", 500),
    ("Room 12 wale ka 100 udhaar", 100),
])
def test_the_book_reads_the_amount_meant(text: str, amount: int) -> None:
    said = lb.amount_in(text, lb.mask_items(text, []))
    assert said is not None and said[0] == amount, (text, said)


@pytest.mark.parametrize("text", [
    "Sharma ji ka 200 udhaar aur Verma ji ka 300 udhaar",
    "Sharma ji ne 100 diye aur 200 udhaar",
    "Desai ji ne Dolo 650 wapas kiya, 30 kam karo",
])
def test_two_amounts_at_once_are_asked_never_guessed(text: str) -> None:
    assert lb.amount_in(text, lb.mask_items(text, [])) is None


def _book(client: TestClient, text: str) -> dict[str, Any]:
    r = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": text})
    assert r.status_code == 200
    return r.json()


def test_the_book_opens_no_account_from_a_particle_or_a_title(client: TestClient) -> None:
    before = {c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]}
    assert _book(client, "Patil kaka ne 50 udhaar liya")["customer"]["label"] == "Patil kaka"
    assert _book(client, "Patil kaka la 200 udhar dila")["customer"]["label"] == "Patil kaka"
    assert _book(client, "aunty ka 100 udhaar")["action"] == "unclear"
    after = {c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]}
    assert after == before


def test_kam_karo_lowers_the_balance_and_undo_writes_nothing(client: TestClient) -> None:
    out = _book(client, "Patil kaka ka 50 kam karo")
    assert out["action"] == "paid" and out["customer"]["label"] == "Patil kaka"
    assert _book(client, "Patil kaka ka 50 udhaar galti se likha, hata do")["action"] == "unclear"
    assert _book(client, "Sharma ji ka 200 udhaar aur Verma ji ka 300 udhaar")["action"] == "unclear"


READER = [
    # A strength we don't sell is a strength, never the count: held for the clerk.
    ("Atorva 40", []),
    ("Rosuvas 20 do", []),
    ("Foracort 400 do", []),
    ("Avil 50 do", []),
    ("Ecosprin AV 75 das patta", []),
    ("Azithral 500 das patta", [("Azithral 500", 10)]),
    # The strength changed before any count was said.
    ("Dolo 500 nahi 650 das patta", [("Dolo 650", 10)]),
    # A swap said as "ki jagah", "ke badle", "instead of" replaces the earlier line.
    ("Dolo 650 das patta, Pan 40 paanch, Dolo ki jagah Calpol 650 das", [("Calpol 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Dolo ke badle Crocin 650", [("Crocin 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, instead of Dolo, Crocin 650", [("Crocin 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Pan 40 nahi, Pan D paanch", [("Dolo 650", 10), ("Pan-D", 5)]),
    # A cancel that is taken straight back leaves the line on the order.
    ("Dolo 650 das patta, Pan 40 paanch, Dolo hata do, nahi rehne do", [("Dolo 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Pan hatao, nahi nahi rakho", [("Dolo 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Pan hata do, galti se bola", [("Dolo 650", 10), ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Pan hata do", [("Dolo 650", 10)]),
    # "ek ... do ... teen" numbering a spoken list is not a count; each item says its own.
    ("ek Dolo 650 das patta do Pan 40 paanch patta teen Azithral 500 teen patta",
     [("Dolo 650", 10), ("Pan 40", 5), ("Azithral 500", 3)]),
    ("ek: Dolo 650 das patta, do: Pan 40 paanch patta", [("Dolo 650", 10), ("Pan 40", 5)]),
    ("paanch Dolo 650", [("Dolo 650", 5)]),
    # Two counts that could belong to one line are held, never picked.
    ("paanch Dolo 650 das patta", []),
    ("do Dolo 650, teen Pan 40", []),
    # Marathi "che" is "of", not six, unless a unit follows it.
    ("Dolo 650 che das patte", [("Dolo 650", 10)]),
    ("Pan 40 che paach patte dya", [("Pan 40", 5)]),
    # A variant letter makes another medicine: never swapped for the plain one, or the plain one for it.
    ("Galvus das patta", []),
    ("Omez D paanch patta", []),
    ("Galvus Met das patta", [("Galvus Met 50/500", 10)]),
    ("Omez paanch patta", [("Omez 20", 5)]),
    ("Pan D paanch patta", [("Pan-D", 5)]),
    ("Glucon D do dabba", []),  # the flavour was not said
]


@pytest.mark.parametrize(("said", "green"), READER)
def test_reader_holds_or_replaces_as_meant(real_catalogue: Any, said: str, green: list[tuple[str, int]]) -> None:
    from app.parsing import _flag_twice, offline_text_read

    out = offline_text_read(said, real_catalogue)
    lines = _flag_twice([real_catalogue.validate_line(ln) for ln in out.lines])
    assert sorted((v.brand, v.qty) for v in lines if v.status == "matched") == sorted(green)


_LINES = [{"index": 1, "raw_text": "dolo 650", "brand": "Dolo 650", "sku_id": None, "qty": 10},
          {"index": 2, "raw_text": "pan 40", "brand": "Pan 40", "sku_id": None, "qty": 5},
          {"index": 3, "raw_text": "azithral 500", "brand": "Azithral 500", "sku_id": None, "qty": 3}]


@pytest.mark.parametrize(("said", "action", "qty"), [
    ("Dolo ko das se bees karo", "set_qty", 20),    # the count it goes to, not the one it was
    ("Dolo das se bees", "set_qty", 20),
    ("line 3 ko teen sau karo", "set_qty", 300),    # three hundred, never 3
    ("line 2 ko das hazaar karo", "none", None),    # ten thousand is refused in full, never set to 10
    ("line 2 ko 30 goli karo", "none", None),       # tablets are not strips
    ("line 2 ko teen goli karo", "none", None),
    ("line 2 ko teen strip karo", "set_qty", 3),
])
def test_review_command_reads_the_number_meant(client: TestClient, said: str, action: str, qty: int | None) -> None:
    r = client.post("/api/voice/command", json={"text": said, "lang": "hi", "lines": _LINES}).json()
    assert (r["action"], r["qty"]) == (action, qty)
    if said.endswith("hazaar karo"):
        assert "10000" in r["reply"]


def test_the_book_knows_a_customer_in_either_script_or_with_a_title(client: TestClient) -> None:
    before = {c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]}
    assert _book(client, "पाटील काका 300 उधार")["customer"]["label"] == "Patil kaka"
    assert _book(client, "खान साहब 50 उधार")["customer"]["label"] == "Khan sahab"
    assert _book(client, "Khan sahab ji 200 udhaar")["customer"]["label"] == "Khan sahab"
    assert _book(client, "kulkarni aunty ji ka 10 udhaar")["customer"]["label"] == "Kulkarni aunty"
    after = {c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]}
    assert after == before


def test_a_name_that_looks_like_a_medicine_is_still_the_customer(client: TestClient) -> None:
    r = _book(client, "Shinde 150 udhaar")  # "Shinde" ranks close to Zinc; it is a person, and 150 is rupees
    assert (r["action"], r["customer"]["label"], r["customer"]["balance_rs"]) == ("credit", "Shinde", 150)
    assert _book(client, "शिंदे 50 udhaar")["customer"]["balance_rs"] == 200


def test_review_command_refuses_a_four_digit_count_in_full(client: TestClient) -> None:
    r = client.post("/api/voice/command", json={"text": "line 2 ko 1000 karo", "lang": "hi", "lines": _LINES}).json()
    assert r["action"] == "none" and "1000" in r["reply"]
    r = client.post("/api/voice/command", json={"text": "line 1 ko 650 karo", "lang": "hi", "lines": _LINES}).json()
    assert r["action"] != "set_qty"  # 650 next to a strength is not a count
