"""Counts in the chemist's talk-back: a count nobody said is never shown as certain.

Two bugs an older fork fixed on 2 Dec, checked against this code through the same two endpoints SpeakOrder calls
(/voice/preview and /voice/clarify):
1. the Hindi verb "do" ("bhej do", "de do", "भेज दो") read as the number 2;
2. an item named again with no count ("aur ORS", "ORS bhi") changing the count already on the slip.

This code has no "kitne?" question: a line held only for its count is not asked about (SpeakOrder `heldForCount`), and
a count said after the read-back goes back through the reader as a change ("paanch" -> "..., paanch karo").
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.main import create_app
from app.models import OrderLine, ParsedOrder
from app.store import LocalStore
from app.talkback import Clarification, ClarifyRequest, apply_clarifications, clarify
from tests.conftest import REAL_DATA, make_settings, needs_real_data

pytestmark = needs_real_data

# The verb "do" (give) and its cousins: send it, give it, do it, write it. None of these is a count.
SEND_WORDS = ["bhej do", "haan bhej do", "theek hai de do", "भेज दो", "de do", "kar do", "likh do"]


@pytest.fixture(scope="module")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    tmp: Path = tmp_path_factory.mktemp("talkback_counts")
    app = create_app(make_settings(tmp, REAL_DATA), LocalStore(tmp / "state.json"))
    with TestClient(app) as c:
        yield c


def preview(api: TestClient, text: str) -> list[dict[str, Any]]:
    r = api.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text})
    assert r.status_code == 200, r.text
    return r.json()["lines"]


def ask(api: TestClient, line: dict[str, Any], answer: str | None = None,
        options: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"line": line, "lang": "hi"}
    if answer is not None:
        body |= {"answer": answer, "options": options}
    r = api.post("/api/voice/clarify", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def answer_to(api: TestClient, first: str, answer: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Say `first` as an order, hear the question about its one line, answer it. Returns (line, question, result)."""
    (line,) = preview(api, first)
    assert line["status"] != "matched", line
    question = ask(api, line)
    return line, question, ask(api, line, answer, question["options"])


# ----------------------------------------------------------------------------- "do" the verb, at a question

@pytest.mark.parametrize("first", ["dolo", "dolo 10 patta", "crocin", "ORS bhej do"])
@pytest.mark.parametrize("said", SEND_WORDS)
def test_send_words_at_a_which_one_question_pick_nothing_and_set_no_count(api: TestClient, first: str,
                                                                          said: str) -> None:
    line, question, out = answer_to(api, first, said)
    assert len(question["options"]) >= 2
    assert out["outcome"] == "ask" and out["line"] is None, out  # not the second option, not a count of 2
    assert [o["sku_id"] for o in out["options"]] == [o["sku_id"] for o in question["options"]]


@pytest.mark.parametrize("said", SEND_WORDS)
def test_send_words_at_a_yes_no_question_never_make_the_count_two(api: TestClient, said: str) -> None:
    # "Combiflam" with no count: "matlab Combiflam, sahi?". "haan bhej do" may confirm the name; nothing sets a count.
    line, question, out = answer_to(api, "Combiflam", said)
    assert len(question["options"]) == 1 and line["qty"] == 1
    if out["line"] is not None:
        assert out["line"]["qty"] == 1 and out["line"]["status"] != "matched", out["line"]


class _PicksSecond:
    """A live model that would always choose the second option, to prove it is never asked."""

    offline = False

    def __init__(self) -> None:
        self.calls = 0
        self.settings = type("S", (), {"model_fast": ("m",)})()

    def generate_structured(self, models: Any, prompt: str, schema: Any, **kw: Any) -> Any:
        self.calls += 1
        second = schema.model_json_schema()["properties"]["choice"]["enum"][1]
        return type("R", (), {"json": lambda _self: {"choice": second}})()


@pytest.mark.parametrize("said", [*SEND_WORDS, "हो पाठवा", "haan ji bhej dijiye"])
def test_send_words_are_never_handed_to_the_model_to_guess_an_option(api: TestClient, real_catalogue: Catalogue,
                                                                     said: str) -> None:
    line = OrderLine.model_validate(preview(api, "dolo 10 patta")[0])
    first = clarify(real_catalogue, ClarifyRequest(line=line))
    model = _PicksSecond()
    out = clarify(real_catalogue, ClarifyRequest(line=line, answer=said, options=first.options), model)  # type: ignore[arg-type]
    assert out.outcome == "ask" and out.line is None and model.calls == 0


# ----------------------------------------------------------------------------- real counts, at a question

@pytest.mark.parametrize(("said", "qty"), [("650 wala do patta", 2), ("pehla, paanch patta", 5),
                                           ("Dolo 650 दो पत्ते", 2), ("650 wala das patta bhej do", 10)])
def test_a_count_with_its_unit_in_the_answer_is_the_count(api: TestClient, said: str, qty: int) -> None:
    _, _, out = answer_to(api, "dolo", said)
    assert out["outcome"] == "resolved"
    assert (out["line"]["brand"], out["line"]["qty"], out["line"]["status"]) == ("Dolo 650", qty, "matched")


@pytest.mark.parametrize("said", ["do", "do patta", "paanch", "paanch bhej do"])
def test_a_bare_count_at_a_which_one_question_is_asked_again_not_guessed(api: TestClient, said: str) -> None:
    _, _, out = answer_to(api, "dolo", said)
    assert out["outcome"] == "ask" and out["line"] is None


@pytest.mark.xfail(strict=True, reason="No count question exists here: a bare count answers nothing at a name question. "
                                       "The count is taken after the read-back instead (next test).")
@pytest.mark.parametrize(("said", "qty"), [("do", 2), ("do patta", 2), ("paanch", 5), ("paanch bhej do", 5)])
def test_a_bare_count_answers_a_count_question(api: TestClient, said: str, qty: int) -> None:
    _, _, out = answer_to(api, "Combiflam", said)
    assert out["line"] is not None and out["line"]["qty"] == qty


def follow_up(api: TestClient, slip: str, said: str) -> list[dict[str, Any]]:
    """What SpeakOrder sends for words said while the slip waits for "haan" (lib/edit.ts `followUpText`)."""
    return preview(api, f"{slip}, {said} karo")


@pytest.mark.parametrize(("said", "qty"), [("do patta", 2), ("paanch", 5), ("paanch patta", 5), ("paanch bhej do", 5),
                                           ("do patta bhej do", 2)])
def test_a_count_said_after_the_read_back_sets_the_count_less_line(api: TestClient, said: str, qty: int) -> None:
    lines = follow_up(api, "Dolo 650 das patta, Combiflam", said)
    assert [(ln["brand"], ln["qty"], ln["status"]) for ln in lines] == [("Dolo 650", 10, "matched"),
                                                                       ("Combiflam", qty, "matched")]


@pytest.mark.parametrize("said", ["do", "bhej do", "de do", "kar do", "likh do", "भेज दो"])
def test_send_words_after_the_read_back_change_no_count(api: TestClient, said: str) -> None:
    before = preview(api, "Dolo 650 das patta, Combiflam")
    after = follow_up(api, "Dolo 650 das patta, Combiflam", said)
    assert [(ln["sku_id"], ln["qty"], ln["status"]) for ln in after] == [(ln["sku_id"], ln["qty"], ln["status"])
                                                                        for ln in before]
    assert after[1]["qty"] == 1 and after[1]["status"] == "uncertain"


# ----------------------------------------------------------------------------- the first sentence

@pytest.mark.parametrize("said", ["Dolo 650 bhej do", "Dolo 650 de do", "Dolo 650 kar do", "Dolo 650 likh do",
                                  "डोलो 650 भेज दो", "Dolo 650 do"])
def test_an_order_with_no_count_is_held_at_one_never_two(api: TestClient, said: str) -> None:
    (line,) = preview(api, said)
    assert (line["brand"], line["qty"], line["status"]) == ("Dolo 650", 1, "uncertain")
    assert "Quantity was not stated" in line["reason"]


@pytest.mark.parametrize(("said", "qty"), [("Dolo 650 das patta bhej do", 10), ("Dolo 650 do patta bhej do", 2)])
def test_an_order_with_a_count_and_bhej_do_keeps_its_count(api: TestClient, said: str, qty: int) -> None:
    (line,) = preview(api, said)
    assert (line["brand"], line["qty"], line["status"]) == ("Dolo 650", qty, "matched")


# ----------------------------------------------------------------------------- an unsaid count never turns green

@pytest.mark.parametrize("said", ["650 wala", "pehla", "Dolo 650", "650 wala bhej do"])
def test_naming_the_item_does_not_confirm_a_count_nobody_said(api: TestClient, said: str) -> None:
    _, _, out = answer_to(api, "dolo", said)
    line = out["line"]
    assert out["outcome"] == "resolved" and line["brand"] == "Dolo 650"  # the name is settled
    assert line["qty"] == 1 and line["status"] == "uncertain"            # the assumed 1 is still held
    assert "Quantity was not stated" in line["reason"] and "confirmed by voice" in line["reason"]


def test_naming_the_item_confirms_a_count_that_was_said(api: TestClient) -> None:
    _, _, out = answer_to(api, "dolo 10 patta", "650 wala")
    assert (out["line"]["brand"], out["line"]["qty"], out["line"]["status"]) == ("Dolo 650", 10, "matched")


def test_the_clerk_also_sees_the_unsaid_count_as_held(api: TestClient, real_catalogue: Catalogue) -> None:
    # On send, the distributor's own read of the same words gets the chemist's answers applied: same rule there.
    line, _, out = answer_to(api, "dolo", "650 wala")
    parsed = ParsedOrder(chemist_id="CH020", lines=[OrderLine.model_validate(line)])
    answers = [Clarification(raw_text="dolo", sku_id=out["line"]["sku_id"], answer="650 wala")]
    (seen,) = apply_clarifications(real_catalogue, parsed, answers).lines
    assert (seen.brand, seen.qty, seen.status) == ("Dolo 650", 1, "uncertain")


# ----------------------------------------------------------------------------- an item named again with no count

@pytest.mark.parametrize("slip", ["ORS pachas", "Dolo 650 das patta, ORS pachas packet"])
@pytest.mark.parametrize("said", ["aur ORS", "ORS bhi"])
def test_naming_an_item_again_with_no_count_never_changes_or_confirms_a_count(api: TestClient, slip: str,
                                                                              said: str) -> None:
    # SpeakOrder appends both to the waiting order's words ("aur ..." adds; "... bhi" is a follow-up left as said).
    lines = preview(api, f"{slip}, {said}")
    ors = [ln for ln in lines if (ln["brand"] or "").startswith("ORS")]
    assert 50 in [ln["qty"] for ln in ors]                          # the 50 is still on the slip
    assert all(ln["status"] != "matched" for ln in ors)             # and nothing about ORS is certain until asked
    # Then SpeakOrder asks about each held line; the chemist names the item ("pehla") both times.
    settled = []
    for ln in ors:
        question = ask(api, ln)
        out = ask(api, ln, "pehla", question["options"])
        settled.append(out["line"] if out["line"] is not None else ln)
    assert sorted(ln["qty"] for ln in settled) == [1, 50]
    assert [ln["qty"] for ln in settled if ln["status"] == "matched"] == [50]  # the 1 nobody said stays held


@pytest.mark.parametrize("said", ["ORS, aur ORS", "ORS, ORS bhi"])
def test_naming_an_item_twice_with_no_count_at_all_stays_held(api: TestClient, said: str) -> None:
    for ln in preview(api, said):
        out = ask(api, ln, "pehla", ask(api, ln)["options"])
        assert out["line"]["qty"] == 1 and out["line"]["status"] == "uncertain"
