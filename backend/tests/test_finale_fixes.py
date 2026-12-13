"""Finale-day fixes found by an adversarial review: review commands that changed an order they were told not to,
and Ask EarlyRx answers that were confidently about something else. Offline (rules only, no network)."""

from __future__ import annotations

import pytest
from app.catalogue import Catalogue
from app.voice import VoiceLine, rule_command
from fastapi.testclient import TestClient

from tests.conftest import needs_real_data

LINES = [
    VoiceLine(index=1, raw_text="dolo 650", brand="Dolo 650", sku_id="SKU0001", qty=10),
    VoiceLine(index=2, raw_text="ors", brand="ORS Sachet (WHO formula)", sku_id="SKU0021", qty=5),
    VoiceLine(index=3, raw_text="crosin syrup", brand="Crocin DS Suspension", sku_id="SKU0007", qty=2),
]

pytestmark = needs_real_data


@pytest.mark.parametrize("said", [
    "line 2 ko 10 mat karo",
    "line 2 ko 10 nahi karo",
    "line 2 ko 10 patta mat karo",
    "लाइन 2 को 10 मत करो",
    "undo mat karo",
    "do not undo",
    "padh ke mat sunao",
])
def test_a_negated_review_command_changes_nothing(real_catalogue: Catalogue, said: str) -> None:
    cmd = rule_command(said, LINES, real_catalogue)
    assert cmd.action == "none", (said, cmd)


def test_a_taken_back_number_is_still_a_correction(real_catalogue: Catalogue) -> None:
    cmd = rule_command("line 2 ko das nahi baarah karo", LINES, real_catalogue)
    assert (cmd.action, cmd.line, cmd.qty) == ("set_qty", 2, 12), cmd


@pytest.mark.parametrize("said", ["line 9 ko 10 karo", "line 12 ko 10 patta karo", "लाइन 9 को 10 करो"])
def test_a_line_that_is_not_there_changes_no_line(real_catalogue: Catalogue, said: str) -> None:
    one = LINES[:1]
    cmd = rule_command(said, one, real_catalogue)
    assert cmd.action == "none", (said, cmd)  # was: line 1 set to 9
    cmd = rule_command(said, LINES, real_catalogue)
    assert cmd.action == "none", (said, cmd)


@pytest.mark.parametrize("said", [
    "line 2 ko -5 karo",
    "line 3 set -5 strips",
    "line 2 ko 2.5 karo",
    "line 2 set 2.5 strips",
])
def test_negative_and_fractional_counts_are_refused_not_rounded(real_catalogue: Catalogue, said: str) -> None:
    cmd = rule_command(said, LINES, real_catalogue)
    assert cmd.action == "none", (said, cmd)  # was: 5 and 2 (or 5) set by voice


@pytest.mark.parametrize("said", ["line 2 ko 10000 strips karo", "line 2 ko 10001 strips karo", "line 2 ko 10000 patta karo"])
def test_a_huge_count_with_a_unit_is_refused_never_a_removal(real_catalogue: Catalogue, said: str) -> None:
    cmd = rule_command(said, LINES, real_catalogue)
    assert cmd.action == "none", (said, cmd)  # was: remove line 2, or set it to 1
    assert "1000" in cmd.reply


@pytest.mark.parametrize("said", ["What is the weather today?", "What is the score today?", "aaj match kaun jeeta", "today's gold price"])
def test_ask_declines_a_question_that_is_not_about_its_data(client: TestClient, said: str) -> None:
    out = client.post("/api/voice/ask", json={"text": said, "lang": "en", "role": "officer"}).json()
    assert out["intent"] == "unknown", out  # was: "Send ASHAs to ..." as if it had been asked
    assert not out["links"]


@pytest.mark.parametrize(("said", "lang"), [
    ("aaj kya karna hai", "hi"), ("what should I do today", "en"), ("aaj ka update do", "hi"), ("आज काय करू", "mr"),
    ("status batao", "hi"), ("kya chal raha hai", "hi"),
])
def test_ask_still_answers_a_plain_what_now(client: TestClient, said: str, lang: str) -> None:
    out = client.post("/api/voice/ask", json={"text": said, "lang": lang, "role": "officer"}).json()
    assert out["intent"] == "visits", out


def test_ask_about_a_pin_gives_that_pins_own_ratio(client: TestClient) -> None:
    alerts = client.get("/api/alerts").json()
    found = None
    for a in alerts:
        for d in a.get("pin_details", []):
            if abs(d["ratio"] - a["ratio"]) >= 0.2:
                found = (a, d)
    if found is None:
        pytest.skip("every pin matches its alert's ratio in this data")
    alert, detail = found
    out = client.post("/api/voice/ask", json={"text": detail["pin"], "lang": "en", "role": "officer"}).json()
    assert out["intent"] == "pin", out
    assert f"{detail['ratio']:.1f}x" in out["answer"], (out["answer"], detail)
    assert f"{alert['ratio']:.1f}x" not in out["answer"], (out["answer"], alert["ratio"])


@pytest.mark.parametrize(("role", "prefix"), [("owner", "/distributor/alert/"), ("clerk", "/distributor/alert/"),
                                               ("officer", "/officer/alert/")])
def test_ask_links_open_in_the_askers_own_workspace(client: TestClient, role: str, prefix: str) -> None:
    pin = client.get("/api/alerts").json()[0]["pins"][0]
    out = client.post("/api/voice/ask", json={"text": pin, "lang": "en", "role": role}).json()
    assert out["links"], out
    assert all(link["href"].startswith(prefix) for link in out["links"]), out["links"]
