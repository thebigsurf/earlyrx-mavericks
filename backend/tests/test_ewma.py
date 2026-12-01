"""The CDC EWMA second opinion: correct Student-t, honest grey without history, agrees with the seeded outbreaks."""

from __future__ import annotations

import random

import pytest
from fastapi.testclient import TestClient

from app.ewma import ewma_latest, ewma_series, t_ppf, t_sf


@pytest.mark.parametrize(("q", "df", "expected"), [(0.99, 27, 2.4727), (0.95, 27, 1.7033), (0.975, 10, 2.2281),
                                                    (0.99, 10, 2.7638)])
def test_student_t_quantiles_match_tables(q: float, df: int, expected: float) -> None:
    assert t_ppf(q, df) == pytest.approx(expected, abs=1e-3)
    assert t_sf(expected, df) == pytest.approx(1 - q, abs=1e-4)


def test_grey_until_eleven_baseline_days() -> None:
    colours = [r.colour for r in ewma_series([10.0] * 14)]
    assert colours[:13] == ["grey"] * 13 and colours[13] == "blue"  # day 14: 11 days before the 2-day guardband


def test_flat_noise_rarely_alerts_and_a_sudden_rise_goes_red() -> None:
    rng = random.Random(7)
    calm = [max(0.0, rng.gauss(30, 5)) for _ in range(200)]
    reds = sum(r.colour == "red" for r in ewma_series(calm)[40:])
    assert reds <= 5  # about 1% expected
    surge = calm[:60] + [45, 60, 80]
    assert ewma_latest(surge).colour == "red"


def test_zero_counts_are_not_an_alert() -> None:
    r = ewma_latest([0.0] * 30)
    assert r.colour == "blue" and r.p == pytest.approx(0.5)


def test_every_seeded_alert_carries_the_cdc_verdict(client: TestClient) -> None:
    alerts = [a for a in client.get("/api/alerts").json() if a["level"] == "alert"]
    assert alerts
    for a in alerts:
        assert a["ewma"]["colour"] in {"red", "yellow"}, a["alert_id"]
        assert any("CDC's EWMA" in r for r in a["reasons"])
        assert all(d["ewma"]["colour"] in {"red", "yellow", "blue", "grey"} for d in a["pin_details"])
