"""Fixes from the review of the finale guards: the guards refused ordinary commands and questions. Each test holds
both sides: the ordinary sentence works again, and the doubtful one is still refused. Offline (rules only)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from app.catalogue import Catalogue
from app.voice import _REPLIES, VoiceCommandRequest, VoiceLine, parse_command, rule_command
from fastapi.testclient import TestClient

from tests.conftest import needs_real_data

LINES = [
    VoiceLine(index=1, raw_text="dolo 650", brand="Dolo 650", sku_id="SKU0001", qty=10),
    VoiceLine(index=2, raw_text="ors", brand="ORS Sachet (WHO formula)", sku_id="SKU0021", qty=5),
    VoiceLine(index=3, raw_text="crosin syrup", brand="Crocin DS Suspension", sku_id="SKU0007", qty=2),
]
NEGATED = _REPLIES["negated"]["hi"]

pytestmark = needs_real_data


def test_a_correction_or_a_polite_na_is_not_a_negation(real_catalogue: Catalogue) -> None:
    for said in ["nahi, line 2 ko 10 karo", "nahi nahi, line 2 ko 10 karo", "nahi line 2 ko 10 karo",
                 "नहीं, line 2 ko 10 karo", "line 2 ko 10 karo na", "line 2 ko 10 karo na."]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert (cmd.action, cmd.line, cmd.qty) == ("set_qty", 2, 10), (said, cmd)  # was: "nothing changed"
    assert rule_command("phir se sunao na", LINES, real_catalogue).action == "read_back"
    assert rule_command("nahi, undo karo", LINES, real_catalogue).action == "undo"
    polite = rule_command("kar do na", LINES, real_catalogue)
    assert polite.reply == rule_command("kar do", LINES, real_catalogue).reply != NEGATED, polite

    for said in ["line 2 ko 10 mat karo", "undo mat karo", "line 2 nahi hatana", "don't remove line 3",
                 "nahi hatao line 2", "nahi undo karo", "line 2 mat hatao na", "nahi", "nahi,"]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert cmd.action == "none", (said, cmd)


def test_a_spaced_dash_after_the_line_is_a_separator_not_a_minus(real_catalogue: Catalogue) -> None:
    for said in ["line 2 - 10 strips", "line 2 - 10", "line 2 – 10 patta"]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert (cmd.action, cmd.line, cmd.qty) == ("set_qty", 2, 10), (said, cmd)  # was refused as a negative count

    for said in ["line 2 ko -5 karo", "line 2 ko minus 5 karo", "line 2 -5", "line 2 ko 3-4 patta karo",
                 "line 2 ko 3 - 4 karo", "line 2 - 10 hatao", "line 2 - 2.5", "line 2 - 0", "line 2 - 3 sahi hai"]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert cmd.action == "none", (said, cmd)


def test_ask_answers_an_ordinary_today_question_and_still_declines_others(client: TestClient) -> None:
    def ask(said: str, lang: str) -> dict:
        return client.post("/api/voice/ask", json={"text": said, "lang": lang, "role": "officer"}).json()

    for said, lang in [
        ("what's happening today?", "en"), ("any alerts today?", "en"), ("today's alerts", "en"),
        ("any outbreaks today?", "en"), ("what are my priorities today", "en"), ("what should I focus on today", "en"),
        ("give me today's summary", "en"), ("aaj ka kya plan hai", "hi"), ("aaj kya dekhna hai", "hi"),
        ("mujhe aaj kya karna chahiye", "hi"),
    ]:
        out = ask(said, lang)
        assert out["intent"] == "visits", (said, out)  # was: "I can only answer from EarlyRx's own data"

    for said in ["What is the weather today?", "who won the match", "gold price today", "tell me a joke",
                 "how is the weather today", "good morning, what is the cricket score today"]:
        out = ask(said, "en")
        assert out["intent"] == "unknown" and not out["links"], (said, out)


def test_a_deliberate_refusal_never_reaches_the_model_and_a_bad_model_count_never_raises(real_catalogue: Catalogue) -> None:
    calls: list[str] = []

    def model(payload: dict):
        def generate(*args: object, **kwargs: object) -> SimpleNamespace:
            calls.append(str(args[1]))
            return SimpleNamespace(json=lambda: payload)
        return SimpleNamespace(offline=False, settings=SimpleNamespace(model_fast=("fake",)), generate_structured=generate)

    # negated, too many, a loose count, one at a time, minus, decimal: the rules declined on purpose
    for said in ["line 2 ko 10 mat karo", "undo mat karo", "line 2 ko 10000 patta karo", "line 2 ko 30 goli karo",
                 "line 1 aur line 2 ko 10 karo", "line 2 ko -5 karo", "line 2 ko 2.5 karo"]:
        for payload in ({"action": "set_qty", "line": 2, "qty": 10}, {"action": "undo"}):
            cmd = parse_command(VoiceCommandRequest(text=said, lines=LINES), real_catalogue, model(payload))
            assert (cmd.action, cmd.source) == ("none", "rules"), (said, cmd)
    assert calls == []

    # A sentence the rules could not read does go to the model; a count it cannot hold comes back as no action.
    unread = VoiceCommandRequest(text="please adjust it", lines=LINES)
    for qty in (1000, 5000, 0, -3):
        cmd = parse_command(unread, real_catalogue, model({"action": "set_qty", "line": 2, "qty": qty}))
        assert cmd.action == "none", (qty, cmd)
    cmd = parse_command(unread, real_catalogue, model({"action": "set_qty", "line": 2, "qty": 999}))
    assert (cmd.action, cmd.line, cmd.qty, cmd.source) == ("set_qty", 2, 999, "gemini")
    assert len(calls) == 5


def test_an_add_without_a_count_asks_how_many_and_never_adds_an_unsaid_count(real_catalogue: Catalogue) -> None:
    generic = _REPLIES["none"]["hi"]
    for said, brand in [("Dolo add karo", "Dolo 650"), ("Dolo 650 add karo", "Dolo 650"), ("aur ORS jodo", "ORS"),
                        ("Amlong 2.5 add karo", "Amlong 2.5"), ("add 0 ORS", "ORS")]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert cmd.action == "none" and cmd.qty is None, (said, cmd)
        assert "kitne" in cmd.reply and brand in cmd.reply and cmd.reply != generic, (said, cmd.reply)  # was: "Samajh nahi aaya"
    assert "How many Dolo 650" in rule_command("Dolo 650 add karo", LINES, real_catalogue, "en").reply
    assert "किती" in rule_command("Dolo 650 add karo", LINES, real_catalogue, "mr").reply

    # The count is asked for by the rules; a model is never asked to make one up.
    model = SimpleNamespace(offline=False, settings=SimpleNamespace(model_fast=("fake",)),
                            generate_structured=lambda *a, **kw: pytest.fail("the model was asked for a count"))
    cmd = parse_command(VoiceCommandRequest(text="Dolo 650 add karo", lines=LINES), real_catalogue, model)
    assert cmd.action == "none" and "kitne" in cmd.reply

    assert rule_command("add karo", LINES, real_catalogue).reply == generic  # nothing named: nothing to count
    assert rule_command("xyzabc add karo", LINES, real_catalogue).reply == _REPLIES["no_product"]["hi"]
    cmd = rule_command("add 5 ORS", LINES, real_catalogue)
    assert (cmd.action, cmd.qty, cmd.sku_id) == ("add", 5, "SKU0021"), cmd


def test_a_stocked_name_with_a_point_or_a_slash_is_not_an_unclear_count(real_catalogue: Catalogue) -> None:
    for said, brand, qty in [
        ("Amlong 2.5 add karo 5 patta", "Amlong 2.5", 5), ("Amlong 2.5 add karo 5", "Amlong 2.5", 5),
        ("add 3 Amlong 2.5", "Amlong 2.5", 3), ("Galvus Met 50/500 add karo 2 patta", "Galvus Met 50/500", 2),
        ("Janumet 50/500 5 patta add karo", "Janumet 50/500", 5), ("Jalra-M 50/500 add karo 3", "Jalra-M 50/500", 3),
        ("Human Mixtard 30/70 add karo 2", "Human Mixtard 30/70", 2),
    ]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert (cmd.action, cmd.brand, cmd.qty) == ("add", brand, qty), (said, cmd)  # was refused: "2.5" read as a count
    cmd = rule_command("line 2 ko Janumet 50/500 karo", LINES, real_catalogue)
    assert (cmd.action, cmd.line, cmd.brand, cmd.qty) == ("set_product", 2, "Janumet 50/500", None), cmd

    # The strength is never the count, and a decimal or fraction that is not a stocked name is still unclear.
    for said in ["Amlong 2.5 patta add karo", "Dolo 650 -5 add karo", "Dolo 2.5 patta add karo", "Amlong 2.5 add karo 2.5 patta",
                 "Amlong 2.5 add karo 1/2 patta", "Janumet 50/500/2 add karo", "line 2 ko 2.5 karo", "line 2 ko 50/500 karo"]:
        cmd = rule_command(said, LINES, real_catalogue)
        assert cmd.action == "none" and cmd.qty is None, (said, cmd)
