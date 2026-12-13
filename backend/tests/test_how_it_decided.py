"""The "How it decided" panel: every order and line says how it was decided, from what the pipeline really did."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _preview(client: TestClient, text: str) -> dict:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_an_order_says_which_reader_ran_and_that_the_catalogue_checked_it(client: TestClient) -> None:
    out = _preview(client, "Dolo 650 das patta aur Azithral 500 do patta")
    decided = " ".join(out["decided"])
    assert "own rules: no AI call" in decided
    assert "-item catalogue" in decided
    assert "2 green, 0 to check, 0 not in the catalogue" in decided
    assert "nothing was sent to any outside service" in decided


def test_a_green_line_shows_its_match_and_the_confidence_sum(client: TestClient) -> None:
    line = _preview(client, "Azithral 500 do patta")["lines"][0]
    assert line["status"] == "matched"
    assert line["how"][0] == "Exact catalogue name: Azithral 500 (match 1.00)."
    assert any(h.startswith("Next best: ") for h in line["how"])
    total = next(h for h in line["how"] if h.startswith("Confidence"))
    assert f"Confidence {line['confidence']:.2f} = 0.4 × reader" in total and "Green from 0.80" in total


def test_a_held_line_says_a_doubt_check_held_it(client: TestClient) -> None:
    line = _preview(client, "Dolo 5 patta")["lines"][0]
    assert line["status"] == "uncertain"
    assert any("Next best: Dolo 500" in h for h in line["how"])
    assert any(h.startswith("Held at 0.75") for h in line["how"])


def test_an_unstocked_brand_says_it_was_not_guessed(client: TestClient) -> None:
    lines = _preview(client, "Pantocid DSR teen strip aur Dolo 650 das patta")["lines"]
    unknown = next(ln for ln in lines if ln["status"] == "unknown")
    assert "not guessed" in unknown["how"][0] or "No catalogue name" in unknown["how"][0]
    assert any("Nothing outside the catalogue" in h for h in unknown["how"])


def test_a_symptom_ask_explains_why_nothing_was_picked(client: TestClient) -> None:
    out = _preview(client, "bukhar ki dawai chahiye")
    assert out["lines"] == []
    assert any("never picks a medicine" in s for s in out["decided"])


def test_a_repeat_says_where_the_lines_came_from(client: TestClient) -> None:
    sent = client.post("/api/chemist/split/send", json={
        "chemist_id": "CH020", "text": "Azithral 500 do patta", "lines": [{"sku_id": "SKU0053", "qty": 2}]})
    assert sent.status_code == 200, sent.text
    out = _preview(client, "same as last time")
    assert any("own last order" in s for s in out["decided"])
    assert out["lines"][0]["how"][0].startswith("Copied from this shop's own order on ")


def test_the_parse_endpoint_carries_the_panel_too(client: TestClient) -> None:
    r = client.post("/api/orders/parse", data={"chemist_id": "CH020", "text": "Azithral 500 do patta"})
    assert r.status_code == 200, r.text
    assert r.json()["decided"] and r.json()["lines"][0]["how"]
