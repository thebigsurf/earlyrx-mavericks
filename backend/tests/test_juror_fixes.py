"""Things a jury member could catch on the running app: an outbreak alert pushing antibiotic stock, a headline ratio
that the chart beside it does not show, and an ASHA visit list that sends someone to a pin code with no ASHA."""

from __future__ import annotations

import pytest
from app.catalogue import Catalogue
from app.reorder import ALERT_TOP_UP_MOLECULES, alert_top_up_allowed
from fastapi.testclient import TestClient

from tests.conftest import needs_real_data

pytestmark = needs_real_data

SION_ALERT = "diarrhoea-400019"  # Matunga (400019, no ASHA on the roster) and Sion / Chunabhatti (400022)


# ------------------------------------------------------------- alert top-ups

@pytest.mark.parametrize("brand", ["ORS Sachet (WHO formula)", "Electral Powder", "Zinc Dispersible Tablet", "Sporlac",
                                   "Econorm", "Enterogermina", "Vizylac"])
def test_rehydration_zinc_and_probiotics_may_carry_an_alert_top_up(real_catalogue: Catalogue, brand: str) -> None:
    sku = next(s for s in real_catalogue.skus.values() if s.brand == brand)
    assert alert_top_up_allowed(sku.molecule), sku.molecule


@pytest.mark.parametrize("brand", ["Norflox 400", "Norflox-TZ", "Oflox-OZ", "Ciplox-TZ", "Metrogyl 400", "Flagyl 400",
                                   "Metrogyl Suspension", "Eldoper", "Redotil 100", "Ondem 4", "Emeset 4"])
def test_antibiotics_antimotility_and_prescription_items_never_do(real_catalogue: Catalogue, brand: str) -> None:
    sku = next(s for s in real_catalogue.skus.values() if s.brand == brand)
    assert not alert_top_up_allowed(sku.molecule), sku.molecule


def test_the_allow_list_is_the_only_thing_an_alert_tops_up_in_any_shop(client: TestClient, real_catalogue: Catalogue) -> None:
    """Every shop under an open alert: a line with extra units or an alert reason is always an allow-listed molecule."""
    alerts = client.get("/api/alerts").json()
    assert any(a["alert_id"] == SION_ALERT for a in alerts)
    pins = {p for a in alerts for p in a["pins"]}
    boosted, plain_antibiotics = 0, 0
    for c in client.get("/api/chemists").json():
        if c["pin"] not in pins:
            continue
        for ln in client.get("/api/chemist/reorder", params={"chemist_id": c["chemist_id"]}).json()["lines"]:
            molecule = real_catalogue.get(ln["sku_id"]).molecule
            if ln["boost_qty"] or ln["boost_reason"]:
                boosted += 1
                assert molecule.lower() in ALERT_TOP_UP_MOLECULES, (c["chemist_id"], ln["brand"], molecule)
            elif ln["group"] == "diarrhoea":
                plain_antibiotics += 1
                assert ln["qty"] == ln["base_qty"] and ln["boost_reason"] is None
    assert boosted, "ORS, zinc or a probiotic should still be topped up somewhere under the alert"


def test_norflox_at_unity_medical_keeps_its_own_demand_and_gets_no_alert_extra(
        client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Norflox runs out in 3 days at the shop's own rate. Without the alert extra it is an ordinary line, ranked by how
    soon it runs out, so on the 8-line slip it now sits below more urgent items (the cap is lifted here to see it)."""
    monkeypatch.setattr("app.reorder.MAX_LINES", 99)
    lines = client.get("/api/chemist/reorder", params={"chemist_id": "CH020"}).json()["lines"]
    norflox = next(ln for ln in lines if ln["brand"] == "Norflox 400")
    assert norflox["qty"] == norflox["base_qty"] == 5 and norflox["boost_qty"] == 0 and norflox["boost_reason"] is None
    assert norflox["days_left"] == 3 and "x normal" not in norflox["reason"]
    ors = next(ln for ln in lines if ln["brand"].startswith("ORS"))
    assert ors["boost_qty"] > 0 and ors["boost_reason"]
    boosted = [ln for ln in lines if ln["boost_qty"]]
    assert lines[: len(boosted)] == boosted and {ln["brand"] for ln in boosted} >= {"Electral Powder", "Econorm"}


# ---------------------------------------------------- headline ratio vs chart

def test_the_alert_says_what_its_ratio_compares_and_the_numbers_reproduce_it(client: TestClient) -> None:
    alert = client.get(f"/api/alerts/{SION_ALERT}").json()
    cells = {(c["pin"], c["group"]): c for c in client.get("/api/signal", params={"days": 30}).json()["cells"]}
    for d in alert["pin_details"]:
        cell = cells[(d["pin"], "diarrhoea")]
        assert d["window_days"] == 3
        # The headline: the last 3 days against the usual for those days, divided by the chronic-medicine factor.
        raw = (d["recent_units"] + 0.5) / (d["recent_baseline"] + 0.5)
        assert raw == pytest.approx(d["ratio_raw"], abs=0.01)
        assert raw / d["chronic_factor"] == pytest.approx(d["ratio"], abs=0.06)
        # The chart's last point: one day against that day's usual. A different number, and the alert carries both.
        assert d["today"] == cell["series"][-1]["units"]
        assert d["baseline_today"] == pytest.approx(cell["series"][-1]["baseline"], abs=0.01)
    top = max(alert["pin_details"], key=lambda d: d["ratio"])
    assert top["ratio"] == alert["ratio"]
    how = alert["reasons"][2]
    assert how.startswith(f"How {alert['ratio']:.1f}x is worked out") and "last 3 days" in how
    assert f"{top['recent_units']:.0f} units" in how and f"{top['today']:.0f} units" in how
    assert f"({top['today'] / top['baseline_today']:.1f}x)" in how and "last point on the chart" in how
    # Sion on the seed data: the chart's label rounds 26.5 to 27, and so does this sentence; the cap is said as a cap.
    assert "361 units against about 61 usual" in how and "123 units against about 27 usual (4.6x)" in how
    assert "capped at 0.9x, which gives 6.6x" in how
    assert "normal level" in alert["reasons"][1]  # the headline sentence still leads; the agent quotes it


# ----------------------------------------------- ASHA visit list vs blind spot

def test_no_drafted_visit_is_in_a_pin_code_without_an_asha(client: TestClient) -> None:
    covered = {a["pin"] for a in client.get("/api/asha").json()}
    localities = {x["locality_id"]: x for x in client.get("/api/localities").json()}
    for a in client.get("/api/alerts").json():
        detail = client.get(f"/api/alerts/{a['alert_id']}").json()
        bare = {s["pin"] for s in detail["blind_spots"]["no_asha"]}
        assert bare == {p for p in a["pins"] if p not in covered}
        visits = client.post("/api/agent/explain", json={"alert_id": a["alert_id"]}).json()["actions"]["asha_visit_list"]
        assert visits and [v["priority"] for v in visits] == list(range(1, len(visits) + 1))
        for v in visits:
            assert localities[v["locality_id"]]["pin"] in covered, (a["alert_id"], v["name"])
            assert localities[v["locality_id"]]["pin"] not in bare


def test_matunga_has_no_asha_so_the_sion_alert_drafts_sion_only_and_says_so(client: TestClient) -> None:
    detail = client.get(f"/api/alerts/{SION_ALERT}").json()
    spot = detail["blind_spots"]["no_asha"]
    assert [s["pin"] for s in spot] == ["400019"] and "visit list has no stops here" in spot[0]["why"]
    visits = client.post("/api/agent/explain", json={"alert_id": SION_ALERT}).json()["actions"]["asha_visit_list"]
    assert len(visits) == 6 and all(v["locality_id"].startswith("400022-") for v in visits)
    assert "Matunga Labour Camp" not in {v["name"] for v in visits}


def test_a_saved_explanation_with_an_unreachable_stop_is_cleaned_when_read(client: TestClient) -> None:
    ctx = client.app.state.ctx
    fresh = client.post("/api/agent/explain", json={"alert_id": SION_ALERT}).json()
    stale = {**fresh, "actions": {**fresh["actions"], "asha_visit_list": [
        {"locality_id": "400019-01", "name": "Matunga Labour Camp", "landmark": "x", "priority": 1, "reason": "old"},
        *[{**v, "priority": v["priority"] + 1} for v in fresh["actions"]["asha_visit_list"]]]}}
    ctx.store.save_explanation(SION_ALERT, stale)
    again = client.post("/api/agent/explain", json={"alert_id": SION_ALERT}).json()["actions"]["asha_visit_list"]
    assert [v["locality_id"] for v in again] == [v["locality_id"] for v in fresh["actions"]["asha_visit_list"]]
    assert [v["priority"] for v in again] == list(range(1, len(again) + 1))
