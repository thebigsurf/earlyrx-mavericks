"""ASHA confirm step: counts she said vaguely, or that do not add up, are flagged for her to check (amber tiles)."""

from __future__ import annotations

from app.models import AshaStructured
from app.parsing import rule_based_asha, with_count_checks
from fastapi.testclient import TestClient


def test_vague_symptom_is_unsure_not_zero_silently() -> None:
    r = rule_based_asha("20 ghar gayi, 4 bukhar, kuch dast ke case bhi the")
    assert (r.households_visited, r.fever, r.diarrhoea) == (20, 4, 0)
    assert r.unsure == ["diarrhoea"]


def test_clear_numbers_are_not_flagged() -> None:
    r = rule_based_asha("25 ghar, 6 bukhar, 3 dast, 2 bacche, 1 refer")
    assert r.unsure == []


def test_symptoms_without_households_flag_households() -> None:
    r = rule_based_asha("5 bukhar aur 3 dast")
    assert "households_visited" in r.unsure


def test_more_children_or_referrals_than_sick_people() -> None:
    r = with_count_checks(AshaStructured(households_visited=10, fever=2, children_affected=5, referred=4))
    assert r.unsure == ["children_affected", "referred"]


def test_marathi_vague_word() -> None:
    assert "fever" in rule_based_asha("१५ घर, काही ताप आहे").unsure


def test_unsure_reaches_the_confirm_screen(client: TestClient) -> None:
    ashas = client.get("/api/asha").json()
    asha = ashas[0]
    loc = next(row for row in client.get("/api/localities").json() if row["pin"] == asha["pin"])
    r = client.post("/api/asha/report", data={"asha_id": asha["asha_id"], "locality_id": loc["locality_id"],
                                              "text": "kuch bukhar, 3 dast"})
    assert r.status_code == 200, r.text
    assert set(r.json()["unsure"]) == {"fever", "households_visited"}


def test_draft_report_is_not_saved_until_confirmed(client: TestClient) -> None:
    """QA: the read-back is a draft. Nothing is stored or counted until she says haan, so the same report can be
    sent again after walking away, and the confirmed one is counted once."""
    asha = client.get("/api/asha").json()[0]
    loc = next(row for row in client.get("/api/localities").json() if row["pin"] == asha["pin"])
    payload = {"asha_id": asha["asha_id"], "locality_id": loc["locality_id"], "text": "aaj 14 ghar gaye, 5 ghar mein dast"}
    draft = client.post("/api/asha/report", data={**payload, "draft": "true"})
    assert draft.status_code == 200, draft.text
    assert draft.json()["report_id"] == "" and draft.json()["households_visited"] == 14
    again = client.post("/api/asha/report", data={**payload, "draft": "true"})
    assert again.status_code == 200, again.text
    saved = client.post("/api/asha/report", data=payload)
    assert saved.status_code == 200 and saved.json()["report_id"]
    assert client.post("/api/asha/report", data=payload).status_code == 409
