"""Talk-back: EarlyRx asks the chemist about an unsure line by voice, and the answer travels with the order."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.models import OrderLine
from app.talkback import ClarifyRequest, clarify, options_for, spoken_name
from tests.conftest import needs_real_data


def _sku(cat: Catalogue, brand: str) -> str:
    return next(s.sku_id for s in cat.skus.values() if s.brand == brand)


@pytest.fixture()
def dolo(real_catalogue: Catalogue) -> OrderLine:
    from app.parsing import rule_based_lines

    model_line = rule_based_lines("dolo 10 patta").lines[0]
    line = real_catalogue.validate_line(model_line)
    assert line.status != "matched"  # a bare "dolo" is ambiguous: 650, 500 or a suspension
    return line


def ask(cat: Catalogue, line: OrderLine, answer: str | None = None, lang: str = "hi"):
    first = clarify(cat, ClarifyRequest(line=line, lang=lang))
    if answer is None:
        return first
    return clarify(cat, ClarifyRequest(line=line, lang=lang, answer=answer, options=first.options))


def test_spoken_names_are_short_and_unique(real_catalogue: Catalogue) -> None:
    names = [spoken_name(real_catalogue, k) for k in real_catalogue.skus]
    assert len(names) == len(set(names))
    assert spoken_name(real_catalogue, _sku(real_catalogue, "Dolo 650")) == "Dolo 650"
    assert all("(" not in n for n in names)


def test_question_offers_the_close_choices(real_catalogue: Catalogue, dolo: OrderLine) -> None:
    out = ask(real_catalogue, dolo)
    assert out.outcome == "ask"
    assert 2 <= len(out.options) <= 3
    assert out.options[0].brand == "Dolo 650"
    assert "Dolo 650" in out.question and " ya " in out.question


@pytest.mark.parametrize(
    ("answer", "brand"),
    [("650 wala", "Dolo 650"), ("pehla", "Dolo 650"), ("doosra", "Dolo 500"), ("chhe sau pachas", "Dolo 650"),
     ("डोलो 650", "Dolo 650"), ("Dolo 500 dena", "Dolo 500"), ("nahi, crocin 650", "Crocin 650")],
)
def test_answers_resolve_to_one_item(real_catalogue: Catalogue, dolo: OrderLine, answer: str, brand: str) -> None:
    out = ask(real_catalogue, dolo, answer)
    assert out.outcome == "resolved", out
    assert out.line is not None and out.line.brand == brand
    assert out.line.status == "matched" and out.line.chemist_answer
    assert out.line.qty == dolo.qty  # the quantity said first is kept
    assert "by voice" in (out.line.reason or "")


def test_bare_yes_to_a_multiple_choice_asks_again(real_catalogue: Catalogue, dolo: OrderLine) -> None:
    out = ask(real_catalogue, dolo, "haan")
    assert out.outcome == "ask" and out.options


def test_skip_leaves_it_to_the_distributor(real_catalogue: Catalogue, dolo: OrderLine) -> None:
    out = ask(real_catalogue, dolo, "chhodo")
    assert out.outcome == "skipped" and out.line is None


def test_single_option_takes_yes_and_no(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="digene", sku_id=_sku(real_catalogue, "Digene Gel"), status="uncertain", qty=2)
    first = ask(real_catalogue, line)
    assert len(first.options) == 1 and "Haan ya nahi" in first.question
    assert ask(real_catalogue, line, "haan").outcome == "resolved"
    no = ask(real_catalogue, line, "nahi")
    assert no.outcome == "ask" and no.options == []


def test_a_number_alone_does_not_invent_a_product(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="digene", sku_id=_sku(real_catalogue, "Digene Gel"), status="uncertain")
    out = ask(real_catalogue, line, "chhe sau pachas")
    assert out.outcome == "ask"
    assert [o.brand for o in out.options] == ["Digene Gel"]


def test_unknown_line_asks_for_the_name(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="woh wali goli", status="unknown")
    out = ask(real_catalogue, line, lang="en")
    assert out.options == [] and "Say the medicine's name again" in out.question
    named = ask(real_catalogue, line, "Azithral 500")
    assert named.outcome == "resolved" and named.line and named.line.brand == "Azithral 500"
    gibberish = ask(real_catalogue, line, "xyzzy plugh")
    assert gibberish.outcome == "ask" and gibberish.line is None


def test_client_cannot_relabel_options(real_catalogue: Catalogue, dolo: OrderLine) -> None:
    first = ask(real_catalogue, dolo)
    forged = [o.model_copy(update={"brand": "Free iPhone"}) for o in first.options]
    out = clarify(real_catalogue, ClarifyRequest(line=dolo, options=forged))
    assert all(o.brand != "Free iPhone" for o in out.options)
    assert "iPhone" not in out.question


def test_options_skip_weak_alternatives(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="azee", sku_id=_sku(real_catalogue, "Azee 500"), status="uncertain",
                     alternatives=[{"sku_id": _sku(real_catalogue, "Dolo 650"), "brand": "x", "score": 0.5}])
    assert [o.brand for o in options_for(real_catalogue, line)] == ["Azee 500"]


def test_clarify_endpoint(client: TestClient) -> None:
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH002", "text": "dolo 10 patta, ORS 5"}).json()
    unsure = next(ln for ln in preview["lines"] if ln["status"] != "matched")
    q = client.post("/api/voice/clarify", json={"line": unsure, "lang": "hi"}).json()
    assert q["outcome"] == "ask" and q["options"]
    r = client.post("/api/voice/clarify", json={"line": unsure, "lang": "hi", "answer": "650 wala", "options": q["options"]})
    assert r.status_code == 200 and r.json()["line"]["brand"] == "Dolo 650"


def test_answers_travel_with_the_order_to_the_clerk(client: TestClient) -> None:
    text = "dolo 10 patta, ORS 5"
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH002", "text": text}).json()
    unsure = next(ln for ln in preview["lines"] if ln["status"] != "matched")
    resolved = client.post("/api/voice/clarify", json={"line": unsure, "answer": "doosra"}).json()["line"]
    answers = [{"raw_text": unsure["raw_text"], "sku_id": resolved["sku_id"], "answer": "doosra"}]
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH002", "text": text,
                                                  "clarifications": json.dumps(answers)}).json()
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    line = next(ln for ln in parsed["lines"] if ln["raw_text"] == unsure["raw_text"])
    assert line["sku_id"] == resolved["sku_id"] and line["status"] == "matched"
    assert line["chemist_answer"] == "doosra"
    inbox = client.get("/api/inbox").json()
    assert any(m["id"] == sent["message_id"] and m.get("clarifications") for m in inbox)


def test_bad_clarifications_are_rejected_or_dropped(client: TestClient) -> None:
    bad = client.post("/api/chemist/send", data={"chemist_id": "CH002", "text": "dolo", "clarifications": "not json"})
    assert bad.status_code == 400
    unknown_sku = json.dumps([{"raw_text": "dolo", "sku_id": "NOPE", "answer": "x"}])
    sent = client.post("/api/chemist/send", data={"chemist_id": "CH002", "text": "dolo 2 patta",
                                                  "clarifications": unknown_sku}).json()
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    assert all(ln.get("chemist_answer") is None for ln in parsed["lines"])


@pytest.mark.parametrize(
    ("answer", "outcome", "brand"),
    [
        ("pehla nahi, doosra", "resolved", "Dolo 500"),
        ("पाचशे", "resolved", "Dolo 500"),
        ("dono", "ask", None),
        ("dolo", "ask", None),
    ],
)
def test_review_findings_on_dolo_choice(real_catalogue: Catalogue, dolo: OrderLine, answer: str, outcome: str,
                                        brand: str | None) -> None:
    first = ask(real_catalogue, dolo)
    assert [o.brand for o in first.options][:2] == ["Dolo 650", "Dolo 500"]
    r = ask(real_catalogue, dolo, answer)
    assert r.outcome == outcome, r
    if brand:
        assert r.line and r.line.brand and r.line.brand.startswith(brand)


@pytest.mark.parametrize("answer", ["नाही हो", "nako", "nahi"])
def test_marathi_no_is_never_a_yes(real_catalogue: Catalogue, answer: str) -> None:
    line = OrderLine(raw_text="digene", sku_id=_sku(real_catalogue, "Digene Gel"), status="uncertain", qty=2)
    r = ask(real_catalogue, line, answer)
    assert r.outcome == "ask" and r.options == []


class _FakeGemini:
    """Stands in for a live Gemini: returns a fixed choice and records the schema it was given."""

    offline = False

    def __init__(self, choice: str) -> None:
        self.choice = choice
        self.schema: object = None
        self.settings = type("S", (), {"model_fast": ("m",)})()

    def generate_structured(self, models, prompt, schema, **kw):
        self.schema = schema
        choice = self.choice
        return type("R", (), {"json": lambda _self: {"choice": choice}})()


def test_model_reads_an_answer_the_rules_could_not_but_only_among_options(real_catalogue: Catalogue,
                                                                          dolo: OrderLine) -> None:
    first = ask(real_catalogue, dolo)
    second = first.options[1]
    fake = _FakeGemini(second.sku_id)
    r = clarify(real_catalogue, ClarifyRequest(line=dolo, answer="woh jo kal liya tha", options=first.options), fake)
    assert r.outcome == "resolved" and r.line and r.line.sku_id == second.sku_id
    enum = fake.schema.model_json_schema()["properties"]["choice"]["enum"]  # type: ignore[attr-defined]
    assert set(enum) == {o.sku_id for o in first.options} | {"unclear"}


@pytest.mark.parametrize("choice", ["unclear", "SKU9999"])
def test_model_unclear_or_invented_choice_asks_again(real_catalogue: Catalogue, dolo: OrderLine, choice: str) -> None:
    first = ask(real_catalogue, dolo)
    r = clarify(real_catalogue, ClarifyRequest(line=dolo, answer="woh jo kal liya tha", options=first.options),
                _FakeGemini(choice))
    assert r.outcome == "ask"


@pytest.mark.parametrize(
    ("answer", "brand"),
    [("advance wala", "Crocin Advance"), ("एडवांस वाला", "Crocin Advance"), ("haan advance", "Crocin Advance"),
     ("सस्पेंशन वाला", "Crocin DS Suspension"), ("advance nahi, 650", "Crocin 650")],
)
def test_a_word_only_one_option_has_picks_it(real_catalogue: Catalogue, answer: str, brand: str) -> None:
    line = OrderLine(raw_text="crocin", sku_id=_sku(real_catalogue, "Crocin Advance"), brand="Crocin Advance", qty=1,
                     status="uncertain", alternatives=[])
    options = options_for(real_catalogue, line)
    extra = [_sku(real_catalogue, b) for b in ("Crocin 650", "Crocin DS Suspension")]
    from app.talkback import _option
    options = [options[0], *[_option(real_catalogue, s, 0.9) for s in extra]]
    out = clarify(real_catalogue, ClarifyRequest(line=line, lang="hi", answer=answer, options=options))
    assert out.outcome == "resolved" and out.line and out.line.brand == brand, out


def test_a_shared_word_or_a_ruled_out_one_picks_nothing(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="crocin", sku_id=_sku(real_catalogue, "Crocin Advance"), brand="Crocin Advance", qty=1,
                     status="uncertain", alternatives=[])
    from app.talkback import _option
    options = [_option(real_catalogue, _sku(real_catalogue, b), 0.9) for b in ("Crocin Advance", "Crocin 650")]
    for answer in ("crocin wala", "advance nahi"):
        req = ClarifyRequest(line=line, lang="hi", answer=answer, options=options)
        out = clarify(real_catalogue, req)
        assert out.outcome != "resolved" or (out.line and out.line.brand != "Crocin Advance"), (answer, out)


def test_an_answer_that_adds_to_the_order_does_not_replace_the_line(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="dolo", sku_id=_sku(real_catalogue, "Dolo 650"), status="uncertain")
    out = ask(real_catalogue, line, "Pan 40 bhi das")
    assert out.outcome == "ask" and out.line is None
    assert "Pan 40" not in [o.brand for o in out.options]


def test_another_brand_than_the_one_asked_about_needs_a_yes(real_catalogue: Catalogue) -> None:
    line = OrderLine(raw_text="dolo", sku_id=_sku(real_catalogue, "Dolo 650"), status="uncertain")
    out = ask(real_catalogue, line, "Crocin 650", lang="en")
    assert out.outcome == "ask" and [o.brand for o in out.options] == ["Crocin 650"] and "dolo" in out.question
    yes = clarify(real_catalogue, ClarifyRequest(line=line, lang="en", answer="haan", options=out.options))
    assert yes.outcome == "resolved" and yes.line and yes.line.brand == "Crocin 650"
    switched = ask(real_catalogue, line, "nahi, Crocin 650")
    assert switched.outcome == "resolved" and switched.line and switched.line.brand == "Crocin 650"



@needs_real_data
@pytest.mark.parametrize("said", ["Dolo mat bhejna", "isko hatao", "nahi chahiye", "cancel", "मत भेजो"])
def test_an_answer_that_takes_the_line_off_removes_it_and_never_confirms(real_catalogue: Catalogue, dolo: OrderLine,
                                                                          said: str) -> None:
    out = ask(real_catalogue, dolo, said)
    assert out.outcome == "removed", said
    assert out.line is None
