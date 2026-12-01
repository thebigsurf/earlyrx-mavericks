"""Real open data beside the simulation: IDSP season context, verified medicine brands and real pin codes."""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pytest
from app import realdata
from fastapi.testclient import TestClient

from tests.conftest import REAL_DATA

REAL = REAL_DATA / "real"
needs_real = pytest.mark.skipif(not (REAL / "idsp_outbreaks_mh.csv").exists(), reason="data/real not generated")


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


@needs_real
def test_season_counts_come_from_the_idsp_file() -> None:
    d = realdata.season(REAL_DATA, "diarrhoea", 11)
    f = realdata.season(REAL_DATA, "fever", 11)
    assert d and f
    assert d.total == sum(d.by_month) > 400 and f.total > 400
    assert d.years.startswith("2009")
    # Diarrhoea outbreaks peak in the monsoon (June-July); November is quiet. Vector-borne fever is still in season.
    assert 6 in d.peak_months or 7 in d.peak_months
    assert not d.busy and f.busy
    assert "out of season" in realdata.season_reason(d, "Diarrhoea")
    assert "fits the season" in realdata.season_reason(f, "Fever")


def test_no_file_or_unmapped_group_gives_nothing(tmp_path: Path) -> None:
    assert realdata.season(tmp_path, "diarrhoea", 11) is None
    assert realdata.season(REAL_DATA, "chronic", 11) is None
    assert realdata.medicine_matches(tmp_path / "missing.csv") == {}


@needs_real
def test_alerts_carry_the_real_season(client: TestClient) -> None:
    alerts = client.get("/api/alerts").json()
    assert alerts
    for a in alerts:
        if a["group"] in realdata.IDSP_DISEASES:
            s = a["season"]
            assert s and len(s["by_month"]) == 12 and sum(s["by_month"]) == s["total"]
            assert any(r.startswith("Real IDSP record") for r in a["reasons"])


@needs_real
def test_verified_catalogue_rows(client: TestClient) -> None:
    rows = client.get("/api/catalogue").json()
    verified = [r for r in rows if r["verified"]]
    assert 60 <= len(verified) < len(rows)
    for r in verified:
        assert r["manufacturer"] and float(r["mrp_inr"]) > 0
        assert r["listed_as"].lower().split()[0] == r["brand"].lower().replace("-", "").split()[0] or \
            r["listed_as"].lower().split()[0] == r["brand"].lower().split()[0]
        assert "generic" not in r["brand"].lower()  # a generic has many makers; we never pin it to one
    assert all("manufacturer" not in r for r in rows if not r["verified"])


@needs_real
def test_every_demo_pin_is_a_real_india_post_pin_near_its_offices() -> None:
    offices: dict[str, list[tuple[float, float]]] = {}
    with (REAL / "pincode_offices.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["lat"] and r["lng"]:
                offices.setdefault(r["pin"], []).append((float(r["lat"]), float(r["lng"])))
    with (REAL_DATA / "pincodes.csv").open(encoding="utf-8") as fh:
        ours = {r["pin"]: (float(r["lat"]), float(r["lng"])) for r in csv.DictReader(fh)}
    assert ours and set(ours) <= set(offices)
    for pin, centre in ours.items():
        # India Post lists a few offices with far-off coordinates (Shivaji Nagar 400043 sits in south Mumbai), so the
        # test is that one of the pin's own post offices is within 3 km of our centroid.
        nearest = min(_km(centre, p) for p in offices[pin])
        assert nearest <= 3, (pin, round(nearest, 1))


@needs_real
def test_sources_manifest_declares_the_real_files(client: TestClient) -> None:
    files = {f["file"]: f for f in client.get("/api/data/sources").json()["files"]}
    for name in ("real/idsp_outbreaks_mh.csv", "real/medicine_match.csv", "real/pincode_offices.csv"):
        assert files[name]["kind"] == "real" and files[name]["license"]
