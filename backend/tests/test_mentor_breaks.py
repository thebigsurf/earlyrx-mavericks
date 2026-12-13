"""Breaks a mentor found by talking to the offline reader like a busy chemist. Each one showed a wrong line in green or
lost an ordered line. The rule for all of them: a line is green only if the product and the count are what was said."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.parsing import offline_text_read
from tests.conftest import needs_real_data


def _read(cat: Catalogue, text: str) -> list[tuple[str | None, int, str, str]]:
    out = offline_text_read(text, cat)
    return [(v.brand, v.qty, v.unit or "", v.status) for v in (cat.validate_line(ln) for ln in out.lines)]


def _green(cat: Catalogue, text: str) -> list[tuple[str | None, int]]:
    return [(b, q) for b, q, _u, s in _read(cat, text) if s == "matched"]


@needs_real_data
def test_a_count_for_a_brand_we_dont_stock_never_moves_to_the_next_product(real_catalogue: Catalogue) -> None:
    assert ("Pan 40", 5) not in _green(real_catalogue, "Dolo 650 das patta aur Zifi 200 paanch patta aur Pan 40 do")
    assert _green(real_catalogue, "Ecosprin 75 das, Thyronorm 25 paanch, Telma 40 teen") == [("Ecosprin 75", 10), ("Telma 40", 3)]
    assert _green(real_catalogue, "Thyronorm 50 teen patta, Dolo 650 das") == [("Dolo 650", 10)]


@needs_real_data
def test_tablets_are_counted_as_tablets_and_held(real_catalogue: Catalogue) -> None:
    for text, strips in [("Dolo 650 tees tablet", 2), ("Dolo 650 do sau goli", 14), ("Dolo 650 200 goli", 14)]:
        [(brand, qty, unit, status)] = _read(real_catalogue, text)
        assert (brand, qty, unit, status) == ("Dolo 650", strips, "strip", "uncertain"), text


@needs_real_data
def test_nahi_before_another_product_takes_the_line_back(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Dolo 650 das, nahi Dolo 500 das") == [("Dolo 500", 10)]
    assert [b for b, *_ in _read(real_catalogue, "Combiflam das, nahi Brufen")] == ["Brufen 400"]
    assert _green(real_catalogue, "Dolo 650 das ki jagah bees") == [("Dolo 650", 20)]
    # After the read-back: the line for the same brand is replaced, not the last one said.
    assert _green(real_catalogue, "Dolo 650 das patta, ORS bees, nahi Dolo 500") == [("ORS Sachet (WHO formula)", 20),
                                                                                    ("Dolo 500", 10)]


@needs_real_data
def test_sab_cancel_takes_back_the_whole_order(real_catalogue: Catalogue) -> None:
    out = offline_text_read("Dolo 650 das, Pan 40 paanch, sab cancel karo", real_catalogue)
    assert out.lines == []
    assert "taken back" in out.notes


@needs_real_data
def test_a_form_or_pack_that_doesnt_fit_is_held(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Combiflam syrup do bottle") == []
    assert _green(real_catalogue, "Digene tablet paanch patta") == []
    assert _green(real_catalogue, "Digene Gel do bottle") == [("Digene Gel", 2)]  # the brand names its own form
    assert _read(real_catalogue, "Candid cream chhe")[0][0] == "Candid Cream"


@needs_real_data
def test_numbered_lists_dozens_thousands_and_more(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "1. Dolo 650 10 2. Pan 40 5 3. ORS 20") == [
        ("Dolo 650", 10), ("Pan 40", 5), ("ORS Sachet (WHO formula)", 20)]
    assert _green(real_catalogue, "Dolo 650 10. Pan 40 5") == [("Dolo 650", 10), ("Pan 40", 5)]
    assert _green(real_catalogue, "Dolo 650 ek darjan") == [("Dolo 650", 12)]
    assert _green(real_catalogue, "Dolo 650 das hazaar patta") == []
    assert _read(real_catalogue, "Dolo 650 das patta, do aur") == [("Dolo 650", 12, "strip", "uncertain")]


@needs_real_data
def test_a_pack_code_the_item_doesnt_have_is_held(real_catalogue: Catalogue) -> None:
    assert _green(real_catalogue, "Shelcal HD das") == []
    assert _green(real_catalogue, "Pantop DSR teen") == []
    assert _green(real_catalogue, "Montair LC bees") == [("Montair-LC", 20)]
    assert _green(real_catalogue, "Augmentin 625 duo das") == [("Augmentin 625 Duo", 10)]


def test_the_same_item_twice_with_two_counts_is_held(client: TestClient) -> None:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": "Combiflam bees, combi paanch"}).json()
    assert [(ln["brand"], ln["qty"], ln["status"]) for ln in r["lines"]] == [
        ("Combiflam", 20, "uncertain"), ("Combiflam", 5, "uncertain")]
    assert "twice" in r["lines"][0]["reason"]


NAMED = [
    ("Sunita ke liye Zifi 200 paanch", "sunita"), ("Mrs Gupta wali dawai, Dolo 650 das", "gupta"),
    ("Rakesh Kumar ke liye Telma 40 das patta", "rakesh"), ("सुनीता के लिए थायरोनॉर्म 50 दस", "सुनीता"),
    ("Sharma ji ka Saridon das", "sharma"), ("Ramesh ka Dolo 650 das patta", "ramesh"),
    ("doctor Mehta ne likha hai Azithral 500 teen patta", "mehta"), ("Priya didi ke liye Crocin paanch", "priya"),
    ("sunita ke liye dolo 650 das patta", "sunita"), ("sharma ji ka saridon das", "sharma"),
]


@pytest.mark.parametrize(("text", "name"), NAMED)
def test_a_persons_name_never_reaches_a_line_or_a_note(client: TestClient, text: str, name: str) -> None:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text}).json()
    seen = " ".join([r["notes"], *(ln["raw_text"] for ln in r["lines"]), *(ln.get("reason") or "" for ln in r["lines"])])
    assert name not in seen.lower(), seen
    assert r["lines"], text  # the order itself is kept


@needs_real_data
def test_name_cues_leave_symptoms_brands_and_counts_alone(real_catalogue: Catalogue) -> None:
    assert "symptom" in offline_text_read("bukhar ke liye kuch de do", real_catalogue).notes
    assert _green(real_catalogue, "haan ji Dolo 650 das patta") == [("Dolo 650", 10)]
    assert _green(real_catalogue, "Dolo 650 das patta ji") == [("Dolo 650", 10)]
    assert _green(real_catalogue, "Dr Reddy ka Omez das") == [("Omez 20", 10)]



@needs_real_data
@pytest.mark.parametrize("said", ["Dolo 650 das patta hai kya", "Crocin ka rate kya hai", "Dolo 650 milega kya"])
def test_a_stock_or_price_question_never_goes_out_green(real_catalogue: Catalogue, said: str) -> None:
    from app.parsing import QUESTION_NOTE

    assert _read(real_catalogue, said), said
    assert _green(real_catalogue, said) == [], said
    assert QUESTION_NOTE in (offline_text_read(said, real_catalogue).notes or "")


@needs_real_data
def test_an_order_with_kya_in_it_is_not_a_question(real_catalogue: Catalogue) -> None:
    from app.parsing import QUESTION_NOTE

    said = "Dolo 650 das patta bhejo, aur kya"
    assert QUESTION_NOTE not in (offline_text_read(said, real_catalogue).notes or "")
    assert _green(real_catalogue, said) == [("Dolo 650", 10)]


@needs_real_data
def test_everyday_words_that_sound_like_brands_stay_words(real_catalogue: Catalogue) -> None:
    assert [b for b, *_ in _read(real_catalogue, "Dolo 650 das patta pan Crocin nako")] == ["Dolo 650"]
    assert [b for b, *_ in _read(real_catalogue, "body pain ke liye Combiflam paanch")] == ["Combiflam"]
    assert [b for b, *_ in _read(real_catalogue, "page refresh karo, Dolo 650 das")] == ["Dolo 650"]
    assert _green(real_catalogue, "Combiflam paanch, Pan 40 das") == [("Combiflam", 5), ("Pan 40", 10)]
    assert _green(real_catalogue, "Refresh Tears do bottle") == [("Refresh Tears", 2)]
