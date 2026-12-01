"""Salesman visit notes: a spoken note becomes shop, ran-out, asked-for, competitor and scheme, and feeds the radar."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.fieldnote import FieldNoteRequest, find_items, read_note
from app.store import Reference
from tests.conftest import REAL_DATA


@pytest.fixture(scope="module")
def ref() -> Reference:
    return Reference.load(REAL_DATA)


@pytest.fixture(scope="module")
def cat(ref: Reference) -> Catalogue:
    return Catalogue(ref.catalogue)


def note(ref: Reference, cat: Catalogue, text: str, **kw: object):
    return read_note(FieldNoteRequest(text=text, **kw), cat, ref.chemists, ref.area)


def brands(ms) -> list[str]:
    return [m.brand for m in ms]


def test_full_hinglish_note(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Kohinoor Medical gaya tha. Dolo 650 aur ORS khatam ho gaya hai, customers Electral maang rahe "
                       "the. Cipla agency wale 10% scheme de rahe hain")
    assert n.shop and n.shop.shop_name == "Kohinoor Medical"
    assert brands(n.ran_out) == ["Dolo 650", "ORS Sachet"]
    assert brands(n.asked_for) == ["Electral Powder"]
    assert n.competitor and "agency" in n.competitor[0]
    assert n.summary.endswith("Save karun?")


def test_verb_last_without_punctuation(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Dolo 650 khatam hai customers ORS maang rahe the")
    assert brands(n.ran_out) == ["Dolo 650"] and brands(n.asked_for) == ["ORS Sachet"]


def test_english_cue_before_items(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Gupta Medical: ran out of Calpol 650 and Sporlac, customers asking for zinc tablets", lang="en")
    assert brands(n.ran_out) == ["Calpol 650", "Sporlac"]
    assert brands(n.asked_for) == ["Zinc Dispersible Tablet"]
    assert n.summary.startswith("Gupta Medical.")


def test_quantities_and_spaced_shop_name(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Al Shifa medical, ORS ke 20 packet chahiye the, 10 Dolo 650 khatam")
    assert n.shop and n.shop.shop_name == "Al-Shifa Medical"
    assert [(m.brand, m.qty) for m in n.ran_out] == [("Dolo 650", 10)]
    assert [(m.brand, m.qty) for m in n.asked_for] == [("ORS Sachet", 20)]


def test_devanagari_note(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "रोहित मेडिकल स्टोर्स में डोलो 650 खत्म है")
    assert n.shop and n.shop.shop_name == "Rohit Medical Stores"
    assert brands(n.ran_out) == ["Dolo 650"]


def test_unclear_shop_gives_candidates_and_picked_shop_wins(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Kohinoor gaya, Dolo 650 khatam")
    assert n.shop is None and len(n.shop_candidates) >= 2
    picked = note(ref, cat, "Kohinoor gaya, Dolo 650 khatam", chemist_id=n.shop_candidates[0].chemist_id)
    assert picked.shop and picked.chemist_id == n.shop_candidates[0].chemist_id


def test_nothing_found_says_so(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Star Chemist: sab theek hai")
    assert not (n.ran_out or n.asked_for or n.competitor or n.schemes)
    assert "Phir se boliye" in n.summary


def test_scheme_and_no_invented_items(ref: Reference, cat: Catalogue) -> None:
    n = note(ref, cat, "Crocin pe 1+1 offer chal raha, baaki sab blah blah xyzzy")
    assert n.schemes
    assert all(cat.get(m.sku_id) for m in n.ran_out + n.asked_for + n.other_items)
    assert find_items(cat, "aaj mausam accha hai") == []


def test_save_feeds_stockouts_and_radar(client: TestClient) -> None:
    text = "Kohinoor Medical, Dolo 650 khatam, customers Electral maang rahe the"
    read = client.post("/api/field/read", json={"text": text}).json()
    assert read["shop"]["shop_name"] == "Kohinoor Medical"
    saved = client.post("/api/field/notes", json={"text": text, "salesman": "Imran"})
    assert saved.status_code == 200
    body = saved.json()
    assert body["stockouts_added"] == 2 and body["note_id"].startswith("fld_")
    notes = client.get("/api/field/notes").json()
    assert notes[0]["note_id"] == body["note_id"] and notes[0]["salesman"] == "Imran"
    rows = client.get("/api/stockouts").json()
    dolo = next(r for r in rows if r["brand"].startswith("Dolo 650"))
    assert dolo["pins"]


def test_save_needs_a_shop(client: TestClient) -> None:
    r = client.post("/api/field/notes", json={"text": "Dolo 650 khatam"})
    assert r.status_code == 400
    assert "shop" in r.text.lower()


def test_limits(client: TestClient) -> None:
    assert client.post("/api/field/read", json={"text": ""}).status_code == 422
    assert client.post("/api/field/read", json={"text": "x" * 1501}).status_code == 422
    weird = client.post("/api/field/read", json={"text": "🙂🙂 ॐ 12345 ,,,, ...."})
    assert weird.status_code == 200
