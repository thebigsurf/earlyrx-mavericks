"""Dec 12 review: what a first-time user says in the first minute must get a useful answer, and a voice write must
never save something other than what was said."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.parsing import HELP_NOTE, rule_based_asha


def _preview(client: TestClient, text: str) -> dict:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("said", ["hello", "Hello, can you hear me?", "help", "what can you do", "kya kya kar sakte ho", "हेलो"])
def test_hello_and_help_say_what_to_say_instead_of_a_red_line(client: TestClient, said: str) -> None:
    out = _preview(client, said)
    assert out["lines"] == []
    assert HELP_NOTE in (out.get("notes") or "")


def test_a_greeting_with_an_order_is_still_an_order(client: TestClient) -> None:
    out = _preview(client, "hello, Dolo 650 das patta")
    assert [ln["qty"] for ln in out["lines"]] == [10]


def test_a_daily_dose_is_turned_into_strips_a_month(client: TestClient) -> None:
    r = client.post("/api/chemist/refills/voice", json={"chemist_id": "CH020", "text": "Joshi aunty Glycomet 500 roz do goli"})
    out = r.json()
    assert out["action"] == "add"
    p = out["patient"]
    assert p["every_days"] == 30
    assert p["qty"] == 3  # 2 a day for 30 days, 20 to a strip
    assert "roz 2 goli" in out["reply"]


def test_a_signed_udhaar_amount_is_asked_and_opens_no_customer(client: TestClient) -> None:
    before = {c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]}
    r = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": "Rao ji minus 100"})
    out = r.json()
    assert out["action"] == "unclear"
    assert "Rao ji" in out["reply"] and "100" in out["reply"]
    after = {c["label"] for c in out["report"]["customers"]}
    assert after == before


def test_a_medicine_swapped_by_name_keeps_its_count(client: TestClient) -> None:
    lines = [{"index": 1, "raw_text": "Pan 40", "brand": "Pan 40", "sku_id": None, "qty": 10}]
    body = {"text": "Pan 40 ko Pantop 40 kar do", "lang": "hi", "lines": lines}
    out = client.post("/api/voice/command", json=body).json()
    assert out["action"] == "set_product" and out["line"] == 1
    assert out["qty"] is None
    assert "Pantop" in (out["brand"] or "")


def test_udhaar_and_refill_are_read_back_before_anything_is_saved(client: TestClient) -> None:
    led = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": "Rao ji ka 240 udhaar likh do", "check": True}).json()
    assert led["action"] == "check" and "Rao ji" in led["reply"] and "240" in led["reply"]
    assert "Rao ji" not in {c["label"] for c in led["report"]["customers"]}
    saved = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": "Rao ji ka 240 udhaar likh do"}).json()
    assert saved["action"] == "credit"
    ref = client.post("/api/chemist/refills/voice", json={"chemist_id": "CH020", "text": "Nair ji Telma 40 roz ek goli", "check": True}).json()
    assert ref["action"] == "check" and "Nair ji" in ref["reply"]
    assert "Nair ji" not in {p["label"] for p in ref["report"]["patients"]}


def _ask(client: TestClient, text: str, role: str = "officer") -> dict:
    return client.post("/api/voice/ask", json={"text": text, "lang": "en", "role": role}).json()


def test_ask_earlyrx_greets_and_lists_what_this_role_can_ask(client: TestClient) -> None:
    out = _ask(client, "hello")
    assert out["intent"] == "help" and out["answer"].startswith("Hello!") and "ASHA" in out["answer"]
    assert "orders are pending" in _ask(client, "what is the price of Dolo", role="clerk")["answer"]


def test_ask_earlyrx_knows_areas_by_name(client: TestClient) -> None:
    assert "400070" in _ask(client, "Kurla West mein kya chal raha hai")["answer"]
    both = _ask(client, "what's happening in Kurla")["answer"]
    assert "400070" in both and "400024" in both and "Which one" in both


@pytest.mark.parametrize(("said", "want"), [
    ("बीस घर गई, पांच में दस्त, दो बच्चे", {"households_visited": 20, "diarrhoea": 5, "children_affected": 2}),
    ("visited twenty houses, six with fever, two children", {"households_visited": 20, "fever": 6, "children_affected": 2}),
    ("visited 25 households 4 loose motions 2 referred", {"households_visited": 25, "diarrhoea": 4, "referred": 2}),
    ("bukhar 8 dast 3 ghar 20", {"households_visited": 20, "fever": 8, "diarrhoea": 3}),
])
def test_typed_asha_reports_in_any_script_and_with_number_words(said: str, want: dict) -> None:
    got = rule_based_asha(said).model_dump()
    assert {k: got[k] for k in want} == want


def test_an_impossible_asha_count_is_flagged_and_an_empty_report_is_refused(client: TestClient) -> None:
    assert "diarrhoea" in rule_based_asha("30 ghar 40 mein dast").unsure
    asha = client.get("/api/asha").json()[0]
    loc = next(row for row in client.get("/api/localities").json() if row["pin"] == asha["pin"])
    r = client.post("/api/asha/report", data={"asha_id": asha["asha_id"], "locality_id": loc["locality_id"], "text": "hello"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_counts"


def test_asha_screen_example_reads_right() -> None:
    # The ASHA screen's "Fill an example" text (frontend/src/pages/Asha.tsx EXAMPLE_REPORT) must read exactly.
    out = rule_based_asha("30 ghar dekhe, 8 mein bukhar, 3 ko dast")
    assert (out.households_visited, out.fever, out.diarrhoea, out.unsure) == (30, 8, 3, [])
