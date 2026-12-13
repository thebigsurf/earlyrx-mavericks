"""Dawa Samjho: prescription line parser, fixed templates, teach-back scoring and the safety gate."""

from __future__ import annotations

import csv

import pytest

from app.catalogue import Catalogue
from app.config import REPO_ROOT
from app.rx_counter import (
    answer_question,
    best_of,
    extract,
    gate,
    parse_line,
    prepare,
    score_teachback,
)
from app.rx_templates import LANGS, PHRASES, chemist_readback, render_card


@pytest.fixture(scope="module")
def cat() -> Catalogue:
    with open(REPO_ROOT / "data" / "catalogue.csv", encoding="utf-8") as f:
        return Catalogue(list(csv.DictReader(f)))


# ----------------------------------------------------------------------------- 15+ realistic spoken lines

# (spoken line, brand, slots, food, days, as_needed, max_per_day)
SPOKEN = [
    ("Augmentin 625 subah shaam khane ke baad paanch din", "Augmentin 625 Duo", ["morning", "evening"], "after", 5, False, None),
    ("Dolo 650 bukhar ho to, din mein teen baar tak", "Dolo 650", [], None, None, True, 3),
    ("Pan 40 subah khali pet saat din", "Pan 40", ["morning"], "empty", 7, False, None),
    ("Montair LC raat ko sone se pehle das din", "Montair-LC", ["bedtime"], None, 10, False, None),
    ("Glycomet 500 1-0-1 khane ke baad ek mahina", "Glycomet 500", ["morning", "night"], "after", 30, False, None),
    ("ऑगमेंटिन 625 सुबह शाम खाने के बाद पांच दिन", "Augmentin 625 Duo", ["morning", "evening"], "after", 5, False, None),
    ("डोलो 650 बुखार हो तो दिन में तीन बार तक", "Dolo 650", [], None, None, True, 3),
    ("Cetzine raat ko ek goli paanch din", "Cetzine", ["night"], None, 5, False, None),
    ("Ascoril LS syrup 5 ml teen baar 5 din", "Ascoril LS", ["morning", "afternoon", "night"], None, 5, False, None),
    ("Shelcal 500 dopahar khane ke baad ek hafta", "Shelcal 500", ["afternoon"], "after", 7, False, None),
    ("Pantop D subah nashte se pehle 14 din", "Pantop-D", ["morning"], "before", 14, False, None),
    ("Augmentin 625 subah raat 5 din nahi 7 din", "Augmentin 625 Duo", ["morning", "night"], None, 7, False, None),
    ("Ondem 4 ulti ho to din mein do baar tak", "Ondem 4", [], None, None, True, 2),
    ("Glycomet sakali ani ratri jevananantar 30 divas", "Glycomet 500", ["morning", "night"], "after", 30, False, None),
    ("ग्लायकोमेट 500 सकाळी आणि रात्री जेवणानंतर तीस दिवस", "Glycomet 500", ["morning", "night"], "after", 30, False, None),
    ("Pan D twice daily before breakfast for 2 weeks", "Pan-D", ["morning", "night"], "before", 14, False, None),
    ("Azithral 500 din mein ek baar khane se pehle teen din", "Azithral 500", [], "before", 3, False, None),
]


@pytest.mark.parametrize("said,brand,slots,food,days,prn,max_day", SPOKEN)
def test_spoken_rx_lines(cat, said, brand, slots, food, days, prn, max_day):
    line = parse_line(said, cat)
    assert line.name == brand
    assert line.match == "sure"
    assert line.slots == slots
    assert line.food == food
    assert line.days == days
    assert line.as_needed is prn
    assert line.max_per_day == max_day


def test_once_a_day_without_a_time_is_asked_back(cat):
    line = parse_line("Azithral 500 din mein ek baar khane se pehle teen din", cat)
    assert [q.field for q in line.questions] == ["when"]
    fixed = answer_question(line, "when", "morning", cat)
    assert fixed.slots == ["morning"] and not fixed.questions


def test_unknown_name_is_not_guessed(cat):
    line = parse_line("Xyzolin 10 subah 5 din", cat)
    assert line.match == "unknown" and line.sku_id is None
    assert line.questions[0].field == "name"
    kept = answer_question(line, "name", "keep:Xyzolin 10", cat)
    assert kept.name == "Xyzolin 10" and kept.purpose is None and not kept.questions


def test_missing_days_and_syrup_amount_are_asked(cat):
    line = parse_line("Ascoril LS syrup subah shaam", cat)
    assert {q.field for q in line.questions} == {"days", "amount"}
    line = answer_question(line, "days", "paanch", cat)
    line = answer_question(line, "amount", "5 ml", cat)
    assert line.days == 5 and line.amount == 5 and not line.questions


def test_unwritten_days_are_spoken_as_missing(cat):
    line = answer_question(parse_line("Cetzine raat ko", cat), "days", "unknown", cat)
    assert not line.questions
    card = render_card(line, 1, "hi")
    assert any(r.key == "missing" for r in card.rows)


def test_look_alike_pairs_show_both_names(cat):
    line = parse_line("Pan 40 subah khali pet saat din", cat)
    assert line.lasa == ["Pan-D"]
    card = render_card(line, 1, "hi")
    lasa = [r.text for r in card.rows if r.key == "lasa"]
    assert lasa and "Pan 40" in lasa[0] and "Pan-D" in lasa[0]


def test_strength_number_is_not_read_as_days(cat):
    line = parse_line("Azithral 500 din mein ek baar 3 din", cat)
    assert line.days == 3


def test_food_words_win_over_bedtime(cat):
    sched = extract(prepare("raat ko sone se pehle"))
    assert sched.slots == ["bedtime"] and sched.food is None


# ----------------------------------------------------------------------------- templates


def test_templates_use_number_words_and_prescription_values(cat):
    line = parse_line("Augmentin 625 subah shaam khane ke baad paanch din", cat)
    hi = render_card(line, 1, "hi")
    assert "पाँच दिन" in hi.speech and "खाने के बाद" in hi.speech and "सुबह और शाम" in hi.speech
    mr = render_card(line, 1, "mr")
    assert "पाच दिवस" in mr.speech and "जेवणानंतर" in mr.speech
    en = render_card(line, 1, "en")
    assert "five days" in en.speech.lower() and "after food" in en.speech.lower()


def test_purpose_only_when_reviewed(cat):
    known = render_card(parse_line("Augmentin 625 subah shaam 5 din", cat), 1, "en")
    assert any(r.key == "purpose" for r in known.rows)
    unknown = render_card(parse_line("Shelcal 500 dopahar 7 din", cat), 1, "en")
    assert not any(r.key == "purpose" for r in unknown.rows)


def test_as_needed_card_states_the_daily_limit(cat):
    card = render_card(parse_line("Dolo 650 bukhar ho to, din mein teen baar tak", cat), 2, "hi")
    when = next(r.text for r in card.rows if r.key == "when")
    assert "बुखार" in when and "तीन बार से ज़्यादा नहीं" in when


def test_every_phrase_exists_in_every_language():
    for key, by_lang in PHRASES.items():
        assert set(by_lang) == set(LANGS), key


def test_chemist_readback_flags_assumed_amount(cat):
    text = chemist_readback([parse_line("Augmentin 625 subah shaam khane ke baad paanch din", cat)], "en")
    assert "(assumed)" in text and text.endswith("Say yes.")


# ----------------------------------------------------------------------------- teach-back scoring


@pytest.fixture()
def aug(cat):
    return parse_line("Augmentin 625 subah shaam khane ke baad paanch din", cat)


@pytest.mark.parametrize("said,verdict", [
    ("subah aur shaam ko khana khane ke baad, paanch din", "correct"),
    ("सुबह शाम खाने के बाद पांच दिन", "correct"),
    ("सकाळी संध्याकाळी जेवणानंतर पाच दिवस", "correct"),
    ("din mein do baar khane ke baad paanch din", "correct"),
    ("subah raat khane ke baad 5 din", "correct"),  # shaam and raat are the same evening dose
    ("subah shaam", "partial"),
    ("dopahar ko khane se pehle", "wrong"),
    ("kuch nahi pata", "unclear"),
])
def test_teachback_verdicts(aug, said, verdict):
    assert score_teachback(aug, extract(prepare(said))).verdict == verdict


def test_teachback_shows_which_part_was_missed(aug):
    score = score_teachback(aug, extract(prepare("subah khane ke baad paanch din")))
    states = {p.key: p.state for p in score.parts}
    assert states == {"morning": "ok", "evening": "wrong", "food": "ok", "days": "ok"}


def test_misheard_number_is_read_back_before_it_counts(aug):
    score = score_teachback(aug, extract(prepare("subah shaam khane ke baad saat din")))
    assert score.days_needs_check and score.said_days == 7
    confirmed = score_teachback(aug, extract(prepare("subah shaam khane ke baad saat din")), confirmed_days=7)
    assert not confirmed.days_needs_check and confirmed.verdict == "partial"


def test_two_food_answers_are_unclear_not_wrong(aug):
    score = score_teachback(aug, extract(prepare("subah shaam khane se pehle ya khane ke baad paanch din")))
    assert {p.key: p.state for p in score.parts}["food"] == "missing"


def test_best_alternative_passes_without_a_question(aug):
    heard, score = best_of(aug, ["subah sham khane ke baad saat din", "subah sham khane ke baad paanch din"])
    assert score.verdict == "correct" and "paanch" in heard


def test_as_needed_teachback(cat):
    dolo = parse_line("Dolo 650 bukhar ho to, din mein teen baar tak", cat)
    assert score_teachback(dolo, extract(prepare("jab bukhar ho tab lena hai"))).verdict == "correct"
    assert score_teachback(dolo, extract(prepare("subah shaam"))).verdict == "wrong"


# ----------------------------------------------------------------------------- safety gate


@pytest.fixture()
def plan(cat):
    return {parse_line("Augmentin 625 subah shaam 5 din", cat).sku_id, parse_line("Dolo 650 bukhar ho to", cat).sku_id}


@pytest.mark.parametrize("said", [
    "saans nahi aa rahi", "seene mein dard ho raha hai", "behosh ho gaye", "chest pain hai",
    "सीने में दर्द है", "श्वास घेता येत नाही", "बेहोश हो गए",
    "seene mein dard hai, kya dawa band kar doon",  # emergency wins over the clinical question
])
def test_emergency_always_wins(cat, plan, said):
    assert gate(said, plan, cat).kind == "emergency"


@pytest.mark.parametrize("said", [
    "kya main dawa band kar doon", "ek goli bhool gaya to?", "do goli ek saath le loon?", "kya sharab pi sakta hoon",
    "main pregnant hoon", "iska side effect kya hai", "dusri dawa ke saath le sakte hain", "शराब पी सकते हैं",
    "can I stop it early", "iski jagah sasti wali de do",
])
def test_clinical_questions_are_referred(cat, plan, said):
    assert gate(said, plan, cat).kind == "clinical"


def test_medicine_not_on_prescription(cat, plan):
    res = gate("Azithral bhi le loon?", plan, cat)
    assert res.kind == "not_in_plan" and res.medicine == "Azithral 500"


@pytest.mark.parametrize("said,kind", [
    ("", "silence"), ("haan", "only_yes"), ("theek hai samajh gaya", "only_yes"), ("samajh nahi aaya", "confused"),
    ("समझ नहीं आया", "confused"),
])
def test_gate_small_talk(cat, plan, said, kind):
    assert gate(said, plan, cat).kind == kind


@pytest.mark.parametrize("said", [
    "raat ko kaun si dawa lena hai", "subah shaam khane ke baad paanch din", "paanch din ke baad band karna hai",
    "Augmentin subah shaam",
])
def test_normal_answers_pass_the_gate(cat, plan, said):
    assert gate(said, plan, cat) is None


# ----------------------------------------------------------------------------- HTTP


def test_counter_api_round_trip(client):
    res = client.post("/api/counter/parse", json={"text": "Augmentin 625 subah shaam khane ke baad paanch din\n"
                                                         "Dolo 650 bukhar ho to, din mein teen baar tak"})
    assert res.status_code == 200
    lines = res.json()["lines"]
    assert [ln["name"] for ln in lines] == ["Augmentin 625 Duo", "Dolo 650"]
    cards = client.post("/api/counter/cards", json={"lines": lines, "lang": "hi"}).json()
    assert len(cards["cards"]) == 2 and cards["phrases"]["correct"]
    heard = client.post("/api/counter/hear", json={"lines": lines, "index": 0, "lang": "hi",
                                                   "said": "subah shaam khane ke baad paanch din"}).json()
    assert heard["kind"] == "score" and heard["verdict"] == "correct"
    sos = client.post("/api/counter/hear", json={"lines": lines, "index": 0, "lang": "mr", "said": "saans nahi aa rahi"}).json()
    assert sos["kind"] == "emergency" and "108" in sos["reply"]
    tapped = client.post("/api/counter/hear", json={"lines": lines, "index": 0, "lang": "en",
                                                    "tapped": {"slots": ["morning"], "food": "after", "days": 5}}).json()
    assert tapped["verdict"] == "partial"


def test_cards_refuse_unanswered_lines(client):
    lines = client.post("/api/counter/parse", json={"text": "Cetzine raat ko"}).json()["lines"]
    assert client.post("/api/counter/cards", json={"lines": lines}).status_code == 400


def test_counter_routes_refuse_oversized_input(client):
    """These routes need no sign-in, so a line, a guess or a list far beyond a prescription is refused, not matched."""
    line = client.post("/api/counter/parse", json={"text": "Augmentin 625 subah shaam khane ke baad paanch din"}).json()["lines"][0]
    huge = {**line, "name": "a" * 20000}
    assert client.post("/api/counter/cards", json={"lines": [huge]}).status_code == 400
    assert client.post("/api/counter/hear", json={"lines": [huge], "index": 0, "said": "subah shaam"}).status_code == 400
    assert client.post("/api/counter/answer", json={"line": huge, "field": "days", "value": "5"}).status_code == 400
    assert client.post("/api/patient/ask", json={"lines": [huge], "question": "kab leni hai"}).status_code == 400
    assert client.post("/api/counter/hear", json={"lines": [line], "index": 0, "said": "subah shaam",
                                                  "alternatives": ["x" * 601]}).status_code == 422
    assert client.post("/api/counter/hear", json={"lines": [line] * 51, "index": 0, "said": "subah shaam"}).status_code == 422
    assert client.post("/api/counter/hear", json={"lines": [line], "index": 0, "said": "subah shaam",
                                                  "alternatives": ["subah aur shaam"]}).status_code == 200
