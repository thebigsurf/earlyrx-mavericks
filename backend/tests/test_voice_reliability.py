"""Regression tests for spoken counts across preview, clarification and clerk review."""

from types import SimpleNamespace

import pytest

from app.parsing import offline_text_read, rule_based_asha, rule_based_lines
from app.talkback import ClarifyRequest, clarify
from app.voice import VoiceCommandRequest, VoiceLine, parse_command, rule_command
from tests.conftest import needs_real_data

pytestmark = needs_real_data
LINES = [VoiceLine(index=1, brand="Dolo 650", sku_id="SKU0001", qty=10)]


@pytest.mark.parametrize("answer,expected", [("yes", True), ("no", False)])
def test_asha_correction_preserves_water_answer(answer, expected):
    text = ("Corrected figures: homes visited 25, fever 5, diarrhoea 2, cough 3, breathing 1, rash 0, "
            f"children affected 2, referred 1, water problem {answer}.")
    assert rule_based_asha(text).water_issue_reported is expected


@pytest.mark.parametrize("text", [
    "ORS -5 sachets", "ORS minus five sachets", "ORS 3 ya 4 sachets", "ORS five or six sachets",
    "Dolo 650 पाँच या छह पत्ते", "Dolo 650 1/2 strip",
])
def test_ambiguous_quantity_does_not_turn_green(real_catalogue, text):
    lines = offline_text_read(text, real_catalogue).lines
    assert lines and all(real_catalogue.validate_line(line).status != "matched" for line in lines)


@pytest.mark.parametrize("text,qty", [
    ("line 1 ko twenty five karo", 25), ("line 1 set to twenty-one strips", 21),
    ("line 1 two hundred and fifty strips", 250), ("line 1 10 nahi, 12 karo", 12),
    ("line 1 10 se 20 karo", 20), ("line 1 to 5 strips", 5), ("line 1 ko teen sau karo", 300),
    ("line 1 ko teen sau bees karo", 320), ("line 1 two hundred and fifty", 250),
])
def test_review_sets_full_count(real_catalogue, text, qty):
    cmd = rule_command(text, LINES, real_catalogue)
    assert (cmd.action, cmd.line, cmd.qty) == ("set_qty", 1, qty)


def _model(payload):
    return SimpleNamespace(offline=False, settings=SimpleNamespace(model_fast=("fake",)),
                           generate_structured=lambda *args, **kwargs: SimpleNamespace(json=lambda: payload))


@pytest.mark.parametrize("text", [
    "line 1 ko 10000 patta", "line 1 ko 10005 strips", "line 1 ko 1,000 patta", "line 1 ko -5 strips",
    "line 1 ko 1.5 strips", "line 1 0.5 karo", "line 1 3-4 patta", "line 1 ko 5 mat karo",
    "line 1 3 ya 4 karo", "line 1 ko 5 nahi karo", "line 1 30 goli", "line 1 ko das hazaar karo",
    "line 2 hatao", "line 99 ko 5 karo", "line 0 ko 5 karo", "add 0 ORS", "do not undo",
    "line 1.5 hatao", "line 1 or 2 hatao", "add Pan 40", "line 1 5 ko 10 karo",
])
def test_refusals_hold_even_with_a_configured_model(real_catalogue, text):
    req = VoiceCommandRequest(text=text, lines=LINES)
    for model in (None, _model({"action": "remove", "line": 1})):
        cmd = parse_command(req, real_catalogue, model)
        assert cmd.action == "none" and cmd.reply


def test_removing_a_shared_brand_requires_a_unique_line(real_catalogue):
    lines = [*LINES, VoiceLine(index=2, brand="Dolo 500", qty=3)]
    assert rule_command("Dolo hatao", lines, real_catalogue).action == "none"
    cmd = rule_command("Dolo 500 hatao", lines, real_catalogue)
    assert (cmd.action, cmd.line) == ("remove", 2)


@pytest.mark.parametrize("text,action", [("Pan 40 ko 5 karo", "set_qty"), ("add Pan 40 5", "add")])
def test_short_strength_is_not_a_quantity(real_catalogue, text, action):
    lines = [VoiceLine(index=1, brand="Pan 40", qty=2)]
    cmd = rule_command(text, lines, real_catalogue)
    assert (cmd.action, cmd.qty) == (action, 5)


@pytest.mark.parametrize("payload", [
    {"action": "set_qty", "line": 1, "qty": 1000}, {"action": "set_qty", "line": 1, "qty": -1},
    {"action": "set_qty", "qty": 5}, {"action": "set_qty", "line": 1}, {"action": "remove"},
    {"action": "set_product", "brand": "Dolo 650"}, {"action": "remove", "line": 2}, {"action": "add", "brand": "ORS"},
])
def test_invalid_model_edits_return_no_action(real_catalogue, payload):
    req = VoiceCommandRequest(text="please adjust it", lines=LINES)
    assert parse_command(req, real_catalogue, _model(payload)).action == "none"


def test_valid_model_edit_can_still_resolve_an_unclear_request(real_catalogue):
    req = VoiceCommandRequest(text="please adjust it", lines=LINES)
    cmd = parse_command(req, real_catalogue, _model({"action": "set_qty", "line": 1, "qty": 4}))
    assert (cmd.action, cmd.qty, cmd.source) == ("set_qty", 4, "gemini")


@pytest.fixture()
def ambiguous_line(real_catalogue):
    return real_catalogue.validate_line(rule_based_lines("dolo 10 patta").lines[0])


@pytest.mark.parametrize("answer", [
    "650 nahi", "not 650", "Dolo 650 nahi", "650 0 patta", "650 1000 patta",
    "650 5 goli", "650 8 tablets", "650 -5 patta", "650 1.5 patta", "650 5 patta ya 6 patta",
])
def test_unclear_clarifications_ask_again(real_catalogue, ambiguous_line, answer):
    out = clarify(real_catalogue, ClarifyRequest(line=ambiguous_line, answer=answer))
    assert out.outcome == "ask" and out.line is None and out.question


@pytest.mark.parametrize("answer,brand", [("650 10 patta nahi 500 5 patta", "Dolo 500"), ("650 ५ पट्ट्या", "Dolo 650")])
def test_clarification_keeps_the_new_count(real_catalogue, ambiguous_line, answer, brand):
    out = clarify(real_catalogue, ClarifyRequest(line=ambiguous_line, answer=answer))
    assert out.outcome == "resolved" and (out.line.brand, out.line.qty) == (brand, 5)
