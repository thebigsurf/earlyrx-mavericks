"""Voice-first controls: spoken review commands and Ask EarlyRx, offline (rules only, no network)."""

from __future__ import annotations

import re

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


@pytest.mark.parametrize(
    ("said", "action", "line", "qty"),
    [
        ("line 3 ko 10 patta karo", "set_qty", 3, 10),
        ("line teen ko das patta karo", "set_qty", 3, 10),
        ("doosri line 12 kar do", "set_qty", 2, 12),
        ("लाइन 2 को 8 पत्ते करो", "set_qty", 2, 8),
        ("line ३ ७ बोतल", "set_qty", 3, 7),
        ("teesri line hatao", "remove", 3, None),
        ("remove line 1", "remove", 1, None),
        ("ORS hata do", "remove", 2, None),
        ("आखिरी लाइन हटाओ", "remove", 3, None),
        ("approve karo", "approve", None, None),
        ("सब ठीक है भेज दो", "approve", None, None),
        ("undo", "undo", None, None),
        ("padh ke sunao", "read_back", None, None),
    ],
)
def test_review_commands(real_catalogue: Catalogue, said: str, action: str, line: int | None, qty: int | None) -> None:
    cmd = rule_command(said, LINES, real_catalogue, "hi")
    assert cmd.action == action, (said, cmd)
    assert cmd.line == line
    if qty is not None:
        assert cmd.qty == qty
    assert cmd.reply and cmd.source == "rules"


def test_change_product_on_a_line(real_catalogue: Catalogue) -> None:
    cmd = rule_command("line 3 crocin 650 karo", LINES, real_catalogue, "hi")
    assert cmd.action == "set_product" and cmd.line == 3 and cmd.sku_id == "SKU0006"
    assert "Crocin 650" in (cmd.brand or "")


def test_add_a_line(real_catalogue: Catalogue) -> None:
    cmd = rule_command("aur 5 ORS jodo", LINES, real_catalogue, "hi")
    assert cmd.action == "add" and cmd.qty == 5 and cmd.sku_id == "SKU0021"


def test_never_invents_a_product(real_catalogue: Catalogue) -> None:
    cmd = rule_command("add zxqv tablets", LINES, real_catalogue, "en")
    assert cmd.action == "none" and cmd.sku_id is None and cmd.reply


def test_unclear_command_asks_for_the_line(real_catalogue: Catalogue) -> None:
    cmd = rule_command("10 patta", LINES, real_catalogue, "en")
    assert cmd.action == "none" and "line" in cmd.reply.lower()


def test_line_out_of_range_is_refused(real_catalogue: Catalogue) -> None:
    assert rule_command("line 9 ko 4 karo", LINES, real_catalogue, "hi").action == "none"


def test_dolo_strength_is_not_a_quantity(real_catalogue: Catalogue) -> None:
    cmd = rule_command("line 1 dolo 650", LINES, real_catalogue, "hi")
    assert cmd.qty is None


def test_voice_command_endpoint(client: TestClient) -> None:
    body = {"text": "line 2 ko 20 karo", "lang": "en", "lines": [line.model_dump() for line in LINES]}
    out = client.post("/api/voice/command", json=body).json()
    assert out["action"] == "set_qty" and out["line"] == 2 and out["qty"] == 20
    assert out["reply_lang"] == "en" and "Line 2" in out["reply"]


@pytest.mark.parametrize(
    ("said", "role", "intent"),
    [
        ("aaj ASHA ko kahan bhejna hai?", "officer", "visits"),
        ("kya stock karun?", "owner", "stock"),
        ("kitne order baaki hain?", "clerk", "inbox"),
        ("what can you do", "officer", "help"),
        ("400070 mein kya chal raha hai", "officer", "pin"),
    ],
)
def test_ask_earlyrx(client: TestClient, said: str, role: str, intent: str) -> None:
    out = client.post("/api/voice/ask", json={"text": said, "lang": "hi", "role": role}).json()
    assert out["intent"] == intent, out
    assert out["answer"] and out["answer_lang"] == "hi"
    assert "simulated" in out["source"].lower()


def test_ask_answers_only_from_data(client: TestClient) -> None:
    alerts = client.get("/api/alerts").json()
    out = client.post("/api/voice/ask", json={"text": "where should ASHAs go?", "lang": "en"}).json()
    if alerts:
        assert out["links"] and out["links"][0]["href"].startswith("/officer/alert/")
    else:
        assert "No open alerts" in out["answer"]


def test_transcribe_offline_says_so(client: TestClient) -> None:
    resp = client.post("/api/voice/transcribe", files={"file": ("a.webm", b"\x1aE\xdf\xa3" + b"0" * 64, "audio/webm")})
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "offline"


def test_preview_reads_back_without_saving(client: TestClient) -> None:
    chemist = client.get("/api/chemists").json()[0]["chemist_id"]
    before = len(client.get("/api/orders").json())
    out = client.post("/api/voice/preview", json={"chemist_id": chemist, "text": "dolo 650 10 patta, ORS 5"}).json()
    assert out["lines"], out
    assert any(line["sku_id"] == "SKU0001" for line in out["lines"])
    assert len(client.get("/api/orders").json()) == before


def test_preview_unknown_chemist(client: TestClient) -> None:
    assert client.post("/api/voice/preview", json={"chemist_id": "nope", "text": "dolo"}).status_code == 404


@pytest.mark.parametrize(("said", "action", "line", "sku"), [
    ("डोलो हटाओ", "remove", 1, None),
    ("ओआरएस हटा दो", "remove", 2, None),
    ("और 5 क्रोसिन 650 जोड़ो", "add", None, "SKU0006"),
])
def test_devanagari_brand_names(real_catalogue: Catalogue, said: str, action: str, line: int | None, sku: str | None) -> None:
    cmd = rule_command(said, LINES, real_catalogue, "hi")
    assert cmd.action == action, (said, cmd)
    assert cmd.line == line
    if sku:
        assert cmd.sku_id == sku


def test_preview_reads_devanagari_speech(client: TestClient) -> None:
    chemist = client.get("/api/chemists").json()[0]["chemist_id"]
    out = client.post("/api/voice/preview", json={"chemist_id": chemist, "text": "डोलो 650 दस पत्ते, ओआरएस पांच"}).json()
    got = {(line["sku_id"], line["qty"]) for line in out["lines"]}
    assert ("SKU0001", 10) in got and ("SKU0021", 5) in got, out


@pytest.mark.parametrize(
    ("said", "action", "line", "qty"),
    [
        # A negated command changes nothing.
        ("approve mat karo", "none", None, None),
        ("don't approve", "none", None, None),
        ("bhejo mat", "none", None, None),
        ("line 2 mat hatao", "none", None, None),
        # "mat bhejo" names the line to drop.
        ("ORS mat bhejo", "remove", 2, None),
        # Two edits at once are refused rather than half done.
        ("line 1 ko 10 karo aur line 2 hatao", "none", None, None),
        # "X nahi Y": the second value is meant.
        ("line 3 ko 5 karo nahi 6", "set_qty", 3, 6),
        ("line 2 ko das nahi baarah karo", "set_qty", 2, 12),
        # Ordinary words never become a medicine or a line.
        ("line 2 theek hai", "confirm", 2, None),
        ("line 2 sahi hai", "confirm", 2, None),
        ("sab sahi hai", "confirm", None, None),
        ("line 3 galat hai", "none", 3, None),
        ("line 2 check karo", "none", 2, None),
        ("ek second", "none", None, None),
        ("ek second ruko", "none", None, None),
        ("pehli baar 10 patta", "none", None, None),
        # Zero removes; absurd quantities are not set by voice.
        ("line 1 ko 0 karo", "remove", 1, None),
        ("line 2 ko 9999 patta", "none", None, None),
        # A quantity after "final" is an edit, not approval.
        ("final 10 patta", "none", None, None),
    ],
)
def test_review_commands_are_safe(real_catalogue: Catalogue, said: str, action: str, line: int | None,
                                  qty: int | None) -> None:
    cmd = rule_command(said, LINES, real_catalogue, "hi")
    assert cmd.action == action, (said, cmd)
    if action != "none":
        assert cmd.line == line, (said, cmd)
    if qty is not None:
        assert cmd.qty == qty, (said, cmd)


def test_spoken_brand_has_no_doubled_strength(real_catalogue: Catalogue) -> None:
    cmd = rule_command("line 1 Dolo 650", LINES, real_catalogue, "hi")
    assert cmd.action == "set_product" and "650 650" not in cmd.reply and "mg" not in cmd.reply


def test_approve_asks_for_a_yes(real_catalogue: Catalogue) -> None:
    cmd = rule_command("approve karo", LINES, real_catalogue, "hi")
    assert cmd.action == "approve" and "Haan ya nahi" in cmd.reply


def test_offline_voice_turns_are_not_rate_limited(tmp_path) -> None:
    from app.main import create_app
    from app.store import LocalStore

    from tests.conftest import REAL_DATA, make_settings

    app = create_app(make_settings(tmp_path, REAL_DATA, rate_limit_per_min=2), LocalStore(tmp_path / "s.json"))
    with TestClient(app) as c:
        for _ in range(5):
            assert c.post("/api/voice/preview", json={"chemist_id": "CH001", "text": "dolo 650 das patta"}).status_code == 200
            assert c.post("/api/voice/command", json={"text": "undo"}).status_code == 200


@pytest.mark.parametrize("said", ["400070 मध्ये काय चालू आहे?", "आशांना आज कुठे पाठवायचे?", "किती ऑर्डर बाकी आहेत?",
                                  "kya stock karun?"])
def test_ask_answers_in_marathi(client: TestClient, said: str) -> None:
    out = client.post("/api/voice/ask", json={"text": said, "lang": "mr", "role": "owner"}).json()
    assert out["answer_lang"] == "mr"
    assert re.search(r"[ऀ-ॿ]", out["answer"]), out["answer"]
    assert not re.search(r"\b(hai|hain|nahi|mein)\b", out["answer"]), out["answer"]


def test_ask_does_not_answer_what_it_cannot_know(client: TestClient) -> None:
    out = client.post("/api/voice/ask", json={"text": "what's the cricket score?", "lang": "en"}).json()
    assert out["intent"] == "unknown" and not out["links"]
    assert "only answer from EarlyRx" in out["answer"]
    general = client.post("/api/voice/ask", json={"text": "aaj kya karna hai?", "lang": "hi", "role": "owner"}).json()
    assert general["intent"] == "stock"


def test_ask_about_a_pin_outside_the_area(client: TestClient) -> None:
    out = client.post("/api/voice/ask", json={"text": "what's happening in 110001?", "lang": "en"}).json()
    assert out["intent"] == "pin" and "outside the area" in out["answer"] and not out["facts"]
    assert "normal" not in out["answer"].lower()


def test_quantity_reply_speaks_the_lines_own_unit(real_catalogue: Catalogue) -> None:
    lines = [VoiceLine(index=1, raw_text="dolo", sku_id="SKU0001", qty=10),
             VoiceLine(index=2, raw_text="mystery", sku_id=None, qty=1)]
    ors = next(s for s in real_catalogue.skus.values() if s.unit == "sachet")
    lines.append(VoiceLine(index=3, raw_text="ors", sku_id=ors.sku_id, qty=5))
    assert rule_command("line 1 ko 20 karo", lines, real_catalogue).reply == "Line 1: 20 patte kar diya."
    assert rule_command("line 3 ko 10 karo", lines, real_catalogue, "en").reply == "Line 3 set to 10 sachets."
    assert rule_command("line 2 ko 4 karo", lines, real_catalogue).reply == "Line 2: 4 kar diya."


@pytest.mark.parametrize(
    ("said", "lang", "line"),
    [("sab line pakki", "hi", None), ("line 2 pakki karo", "hi", 2), ("सगळ्या ओळी नक्की", "mr", None),
     ("ओळ 2 नक्की", "mr", 2), ("सब सही है", "hi", None)],
)
def test_confirm_words_including_the_apps_own_reply(real_catalogue: Catalogue, said: str, lang: str,
                                                   line: int | None) -> None:
    lines = [VoiceLine(index=1, raw_text="dolo", sku_id="SKU0001", qty=10), VoiceLine(index=2, raw_text="ors", qty=5),
             VoiceLine(index=3, raw_text="crocin", qty=1)]
    out = rule_command(said, lines, real_catalogue, lang)
    assert out.action == "confirm" and out.line == line, out
