"""'Same as last time' by voice: the chemist's last order comes back as the draft."""

from __future__ import annotations

import pytest
from app.repeat import asks_for_more, split_repeat
from fastapi.testclient import TestClient

from tests.conftest import needs_real_data


@pytest.mark.parametrize("said", [
    "same as last time", "Bhaiya pichli baar wala bhej do", "wahi jo pichli baar tha", "पिछली बार वाला भेजो",
    "pichla order bhejo", "magchya velesarkha", "last order repeat karo",
])
def test_repeat_phrases_ask_for_nothing_else(said: str) -> None:
    asked, rest = split_repeat(said)
    assert asked and not asks_for_more(rest)


@pytest.mark.parametrize("said", ["Dolo 650 das patta", "Crocin last time aaya tha kya", ""])
def test_ordinary_orders_are_not_repeats(said: str) -> None:
    assert split_repeat(said)[0] is False


def test_extra_items_survive_the_phrase() -> None:
    asked, rest = split_repeat("pichli baar jaisa, bas Dolo 650 paanch patta")
    assert asked and rest == "bas Dolo 650 paanch patta"


def _preview(client: TestClient, text: str, chemist: str = "CH001") -> dict:
    r = client.post("/api/voice/preview", json={"chemist_id": chemist, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


@needs_real_data
def test_repeat_uses_the_order_just_approved(client: TestClient) -> None:
    first = _preview(client, "Dolo 650 das patta aur Azithral 500 do strip")
    body = {"chemist_id": "CH001", "lines": first["lines"], "approved_by": "clerk"}
    assert client.post("/api/orders", json=body).status_code in (200, 201)

    again = _preview(client, "Bhaiya pichli baar wala bhej do")
    assert {(ln["brand"], ln["qty"]) for ln in again["lines"]} == {("Dolo 650", 10), ("Azithral 500", 2)}
    assert all(ln["status"] == "matched" and "last order" in ln["reason"] for ln in again["lines"])
    assert "Same as the last order" in again["notes"]

    changed = _preview(client, "pichli baar jaisa, bas Dolo 650 paanch patta")
    assert {(ln["brand"], ln["qty"]) for ln in changed["lines"]} == {("Dolo 650", 5), ("Azithral 500", 2)}


@needs_real_data
def test_repeat_falls_back_to_the_order_history(client: TestClient) -> None:
    out = _preview(client, "same as last time")
    assert out["lines"], out["notes"]
    assert all(ln["sku_id"] for ln in out["lines"])
    assert not any("last time" in ln["brand"].lower() for ln in out["lines"])


@needs_real_data
@pytest.mark.parametrize("said", ["pichli baar wala, bas Dolo mat bhejna", "same as last time but no Dolo",
                                  "pichli baar wala, Dolo nahi chahiye", "Dolo ke bina pichli baar wala"])
def test_repeat_leaves_out_what_they_said_to_leave_out(client: TestClient, said: str) -> None:
    whole = {ln["brand"] for ln in _preview(client, "pichli baar wala bhej do", "CH020")["lines"]}
    assert "Dolo 650" in whole
    out = _preview(client, said, "CH020")
    assert {ln["brand"] for ln in out["lines"]} == whole - {"Dolo 650"}, said
    assert "Left out as asked: Dolo 650." in out["notes"]
    assert "taken back" not in out["notes"]


@needs_real_data
def test_no_problem_after_a_repeat_takes_nothing_back(client: TestClient) -> None:
    out = _preview(client, "pichli baar wala, Pan 40 do patta, no problem", "CH020")
    assert ("Pan 40", 2) in {(ln["brand"], ln["qty"]) for ln in out["lines"]}
    assert "Dolo 650" in {ln["brand"] for ln in out["lines"]}


@needs_real_data
def test_repeat_right_after_a_phone_send_repeats_that_send(client: TestClient) -> None:
    said = "Pan 40 teen patta, Combiflam paanch"
    _preview(client, said, "CH020")
    assert client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": said}).status_code in (200, 201)
    again = _preview(client, "pichli baar wala bhej do", "CH020")
    assert {(ln["brand"], ln["qty"]) for ln in again["lines"]} == {("Pan 40", 3), ("Combiflam", 5)}
