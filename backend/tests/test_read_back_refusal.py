"""Finale read-back refusals must survive the live model fallback."""

from types import SimpleNamespace

import pytest

from app.voice import VoiceCommandRequest, VoiceLine, parse_command


@pytest.mark.parametrize("text", ["padh ke mat sunao", "do not read back"])
def test_negated_read_back_never_calls_a_model(fixture_catalogue, text):
    model = SimpleNamespace(offline=False, settings=SimpleNamespace(model_fast=("fake",)),
                            generate_structured=lambda *a, **kw: pytest.fail("Refusal reached the model"))
    request = VoiceCommandRequest(text=text, lines=[VoiceLine(index=1, brand="Dolo 650", qty=10)])
    command = parse_command(request, fixture_catalogue, model)
    assert command.action == "none" and command.source == "rules"
