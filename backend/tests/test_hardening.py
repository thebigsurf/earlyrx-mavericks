"""Regression tests for inputs a stranger can send: counts no order line can hold and days that must never reach a
patient. The 1 Dec file also covered media types, order size, X-Forwarded-For, ASHA count caps, the approval lock and
add-ons after billing; this line does not have those behaviours, so those tests are not here."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.rx_counter import RxLine, extract, prepare

from .conftest import needs_real_data


@pytest.mark.parametrize("text", ["bill 123456 box", "mobile 9876543210 packet bhejo", "xyzabc 10001 strips",
                                  "xyzabc 0 strips"])
def test_a_count_no_line_can_hold_is_asked_about_not_a_500(client: TestClient, text: str) -> None:
    for path, kwargs in (("/api/voice/preview", {"json": {"chemist_id": "CH001", "text": text}}),
                         ("/api/orders/parse", {"data": {"chemist_id": "CH001", "text": text}})):
        r = client.post(path, **kwargs)
        assert r.status_code == 200, r.text
        assert all(1 <= ln["qty"] <= 10000 and ln["status"] != "matched" for ln in r.json()["lines"])


# ---------------------------------------------------------------------------- uploads


# ------------------------------------------------------------------- clocks and dates


@needs_real_data
def test_a_live_asha_report_lands_on_the_last_day_of_the_chart(client: TestClient) -> None:
    before = client.get("/api/asha/history", params={"pin": "400022", "days": 30}).json()
    asha = next(a for a in client.get("/api/asha").json() if a["pin"] == "400022")
    loc = client.get("/api/localities", params={"pin": "400022"}).json()[0]
    posted = client.post("/api/asha/report", data={"asha_id": asha["asha_id"], "locality_id": loc["locality_id"],
                                                   "text": "visited 20 households, 4 diarrhoea cases"})
    assert posted.status_code == 200, posted.text
    after = client.get("/api/asha/history", params={"pin": "400022", "days": 30}).json()
    assert len(after) == len(before) == 30 and after[-1]["date"] == before[-1]["date"]  # no run of empty days
    assert after[-1]["reports"] == before[-1]["reports"] + 1
    assert after[-1]["diarrhoea"] == before[-1]["diarrhoea"] + 4


# --------------------------------------------------------------------- order approval


def app_parse(client: TestClient, message_id: str) -> list[dict]:
    """The stored reading of a message, as the inbox shows it."""
    return client.app.state.ctx.store.get_parse(message_id)["lines"]  # type: ignore[attr-defined]


# ------------------------------------------------------------------------ ASHA counts


# ------------------------------------------------------------------ prescription days


def test_zero_or_negative_days_never_reach_a_patient(client: TestClient) -> None:
    assert extract(prepare("crocin subah 0 din")).days is None
    with pytest.raises(ValueError):
        RxLine(said="x", name="Crocin", days=-5)
    line = {"said": "x", "name": "Crocin", "slots": ["morning"], "food": "after", "days": -5}
    asked = client.post("/api/patient/ask", json={"lines": [line], "question": "kitne din", "lang": "en"})
    assert asked.status_code == 422
    assert client.post("/api/counter/parse", json={"text": "crocin subah khane ke baad 0 din"}).status_code == 200
