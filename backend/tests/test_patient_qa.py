"""Patient-side Dawa Samjho: answers only from the confirmed Rx, safety gate first."""

from __future__ import annotations

import csv

import pytest

from app.catalogue import Catalogue
from app.config import REPO_ROOT
from app.patient_qa import AskRequest, ask, detect_intent
from app.rx_counter import parse_line


@pytest.fixture(scope="module")
def cat() -> Catalogue:
    with open(REPO_ROOT / "data" / "catalogue.csv", encoding="utf-8") as f:
        return Catalogue(list(csv.DictReader(f)))


@pytest.fixture(scope="module")
def lines(cat: Catalogue):
    return [parse_line("Augmentin 625 subah shaam khane ke baad paanch din", cat),
            parse_line("Dolo 650 bukhar ho to, din mein teen baar tak", cat),
            parse_line("Pan 40 subah khali pet saat din", cat)]


def q(cat, lines, text, lang="hi"):
    return ask(AskRequest(lines=lines, question=text, lang=lang), cat)


def test_emergency_first(cat, lines):
    r = q(cat, lines, "Augmentin ke baad saans nahi aa rahi")
    assert r.kind == "emergency" and "108" in r.answer


def test_emergency_beats_clinical(cat, lines):
    assert q(cat, lines, "saans nahi aa rahi, dawa band kar doon?").kind == "emergency"


@pytest.mark.parametrize("text", ["Augmentin band kar doon?", "sharab ke saath Dolo le sakta hoon?",
                                  "pregnant hoon Pan 40 le sakti hoon?"])
def test_clinical_goes_to_doctor(cat, lines, text):
    assert q(cat, lines, text).kind == "clinical"


def test_clinical_before_not_in_plan(cat, lines):
    assert q(cat, lines, "Cetzine band kar doon?").kind == "clinical"


def test_not_on_prescription(cat, lines):
    r = q(cat, lines, "Cetzine kab leni hai?")
    assert r.kind == "not_in_plan" and "Cetzine" in r.answer


def test_silence(cat, lines):
    assert q(cat, lines, "").kind == "silence"


def test_when(cat, lines):
    r = q(cat, lines, "Augmentin kab leni hai?")
    assert r.kind == "when" and "सुबह" in r.answer and "शाम" in r.answer


def test_food(cat, lines):
    r = q(cat, lines, "Augmentin khane se pehle ya baad?")
    assert r.kind == "food" and "खाने के बाद" in r.answer


def test_food_empty_stomach(cat, lines):
    assert "खाली पेट" in q(cat, lines, "Pan 40 khane se pehle?").answer


def test_days(cat, lines):
    r = q(cat, lines, "Augmentin kitne din leni hai?")
    assert r.kind == "days" and "पाँच" in r.answer


def test_days_english(cat, lines):
    r = q(cat, lines, "How many days for Pan 40?", lang="en")
    assert r.kind == "days" and "seven" in r.answer


def test_prn_max(cat, lines):
    r = q(cat, lines, "Dolo kitni baar le sakta hoon?")
    assert r.kind == "times" and "तीन" in r.answer


def test_times_scheduled(cat, lines):
    r = q(cat, lines, "Augmentin kitni baar?", lang="en")
    assert r.kind == "times" and "two" in r.answer


def test_marathi(cat, lines):
    r = q(cat, lines, "Augmentin kab?", lang="mr")
    assert "सकाळी" in r.answer


def test_which_when_ambiguous(cat, lines):
    r = q(cat, lines, "kab leni hai?")
    assert r.kind == "which" and "Augmentin" in r.answer


def test_single_line_no_name_needed(cat, lines):
    r = q(cat, lines[:1], "kitne din?", lang="en")
    assert r.kind == "days" and "five" in r.answer


def test_intent_detection():
    assert detect_intent("kitne din") == "days"
    assert detect_intent("khane se pehle ya baad") == "food"
    assert detect_intent("kab leni hai") == "when"
    assert detect_intent("hello") == "all"


def test_api_route(client):
    lines = client.post("/api/counter/parse", json={"text": "Augmentin 625 subah shaam khane ke baad paanch din"}).json()["lines"]
    r = client.post("/api/patient/ask", json={"lines": lines, "question": "Augmentin kitne din?", "lang": "en"})
    assert r.status_code == 200 and r.json()["kind"] == "days"
    assert client.post("/api/patient/ask", json={"lines": [], "question": "x"}).status_code == 400
