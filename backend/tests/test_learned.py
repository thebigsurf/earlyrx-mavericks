"""A clerk's correction teaches the shop's own word for a medicine; it never overrides the catalogue."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.learned import spoken_product

CROCIN_650 = "Crocin 650"


def _send_parse(client: TestClient, chemist: str, text: str) -> tuple[str, dict[str, Any]]:
    sent = client.post("/api/chemist/send", data={"chemist_id": chemist, "text": text}).json()
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    return sent["message_id"], parsed


def _sku(client: TestClient, brand: str) -> str:
    return next(r["sku_id"] for r in client.get("/api/catalogue").json() if r["brand"] == brand)


def _approve_as(client: TestClient, chemist: str, message_id: str, parsed: dict[str, Any], sku_id: str) -> None:
    line = {**parsed["lines"][0], "sku_id": sku_id}
    r = client.post("/api/orders", json={"chemist_id": chemist, "message_id": message_id, "lines": [line],
                                         "approved_by": "Aman"})
    assert r.status_code == 200, r.text


def test_spoken_product_drops_qty_and_units() -> None:
    assert spoken_product("Crosin 650 das patta", 10) == "crosin 650"
    assert spoken_product("bhaiya crosin 10 patta", 10) == "crosin"
    assert spoken_product("Dolo 650 650 patta", 650) == "dolo 650"


def test_a_correction_turns_the_shops_word_green_next_time(client: TestClient) -> None:
    crocin = _sku(client, CROCIN_650)
    mid, first = _send_parse(client, "CH001", "crosin 10 patta")
    assert first["lines"][0]["status"] != "matched" and first["lines"][0]["sku_id"] != crocin
    _approve_as(client, "CH001", mid, first, crocin)

    _, again = _send_parse(client, "CH001", "crosin 5 patta")
    line = again["lines"][0]
    assert (line["sku_id"], line["status"], line["qty"]) == (crocin, "matched", 5)
    assert line["learned"] and "Learned" in line["reason"]
    assert any(a["kind"] == "alias_learned" for a in client.get("/api/audit").json())


def test_one_shops_lesson_is_not_green_for_another_shop(client: TestClient) -> None:
    crocin = _sku(client, CROCIN_650)
    mid, first = _send_parse(client, "CH001", "crosin 10 patta")
    _approve_as(client, "CH001", mid, first, crocin)
    _, other = _send_parse(client, "CH002", "crosin 10 patta")
    assert other["lines"][0]["sku_id"] != crocin or other["lines"][0]["status"] != "matched"

    mid2, second = _send_parse(client, "CH002", "crosin 10 patta")
    _approve_as(client, "CH002", mid2, second, crocin)
    _, third = _send_parse(client, "CH003", "crosin 2 patta")
    line = third["lines"][0]
    assert (line["sku_id"], line["status"]) == (crocin, "uncertain")  # pre-selected, still for the clerk to check


def test_accepting_as_read_teaches_nothing_and_newest_correction_wins(client: TestClient) -> None:
    mid, first = _send_parse(client, "CH001", "crosin 10 patta")
    _approve_as(client, "CH001", mid, first, first["lines"][0]["sku_id"])
    _, again = _send_parse(client, "CH001", "crosin 10 patta")
    assert again["lines"][0]["status"] != "matched"

    crocin, calpol = _sku(client, CROCIN_650), _sku(client, "Calpol 500")
    for target in (crocin, calpol):
        mid, p = _send_parse(client, "CH001", "crosin 10 patta")
        _approve_as(client, "CH001", mid, p, target)
    _, last = _send_parse(client, "CH001", "crosin 10 patta")
    assert last["lines"][0]["sku_id"] == calpol


def test_a_word_that_names_another_item_is_never_learned(client: TestClient) -> None:
    calpol = _sku(client, "Calpol 500")
    mid, first = _send_parse(client, "CH001", "dolo 500 10 patta")
    _approve_as(client, "CH001", mid, first, calpol)  # a slip: "dolo 500" is Dolo 500's own name
    _, again = _send_parse(client, "CH001", "dolo 500 10 patta")
    assert again["lines"][0]["sku_id"] != calpol
