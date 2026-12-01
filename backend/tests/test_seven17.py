"""7-1-7 timeliness on alerts: detect within 7 days, notify within 1, respond within 7."""

from __future__ import annotations

from datetime import date, datetime

from app.seven17 import timeliness
from fastapi.testclient import TestClient

NOW = datetime(2026, 11, 29, 12, 0)


def test_all_three_met() -> None:
    t = timeliness(date(2026, 11, 10), date(2026, 11, 15), "2026-11-29T08:00:00Z", "2026-11-29T10:00:00Z",
                   "2026-11-29T11:00:00Z", NOW)
    assert [(s.key, s.days, s.status) for s in t.steps] == [("detect", 5.0, "met"), ("notify", 0.1, "met"),
                                                            ("respond", 0.0, "met")]
    assert t.verdict == "met"


def test_running_late_and_waiting() -> None:
    t = timeliness(date(2026, 11, 1), date(2026, 11, 12), "2026-11-27T12:00:00Z", None, None, NOW)
    det, notify, respond = t.steps
    assert det.status == "missed" and det.days == 11.0
    assert notify.status == "late" and notify.days == 2.0
    assert respond.status == "waiting" and respond.days is None
    assert t.verdict == "behind"


def test_a_report_from_before_the_approval_is_not_the_response() -> None:
    t = timeliness(date(2026, 11, 10), date(2026, 11, 12), "2026-11-29T08:00:00Z", "2026-11-29T10:00:00Z",
                   "2026-11-29T09:00:00Z", NOW)
    assert t.steps[2].status == "running"


def test_detection_replays_the_history(client: TestClient) -> None:
    alerts = client.get("/api/alerts").json()
    assert alerts and all(a["timeliness"] is None for a in alerts)  # the list stays fast
    for a in alerts:
        d = client.get(f"/api/alerts/{a['alert_id']}").json()
        assert a["started"] <= d["detected"]
        assert d["timeliness"]["steps"][0]["key"] == "detect"
    seeded = client.get("/api/alerts/diarrhoea-400019").json()
    # The seeded Sion outbreak: the back-test's own daily replay first flags it on 16 Nov.
    assert seeded["detected"] == "2026-11-16" and seeded["timeliness"]["steps"][0]["status"] == "met"


def test_approval_then_asha_report_completes_notify_and_respond(client: TestClient) -> None:
    alert = client.get("/api/alerts").json()[0]
    assert client.get(f"/api/alerts/{alert['alert_id']}").json()["timeliness"]["steps"][1]["status"] == "running"
    client.post("/api/agent/explain", json={"alert_id": alert["alert_id"]})
    plan = client.post("/api/agent/explain", json={"alert_id": alert["alert_id"]}).json()
    assert client.post("/api/actions/approve", json={"alert_id": alert["alert_id"], "action": "asha_visit_list",
                                                     "approved_by": "Dr Mehta"}).status_code == 200
    t = client.get(f"/api/alerts/{alert['alert_id']}").json()["timeliness"]
    assert t["steps"][1]["status"] == "met" and t["steps"][2]["status"] == "running"
    visit = plan["actions"]["asha_visit_list"][0]
    loc = next(x for x in client.get("/api/localities").json() if x["locality_id"] == visit["locality_id"])
    asha = next(a for a in client.get("/api/asha").json() if a["pin"] == loc["pin"])
    client.post("/api/asha/report", data={"asha_id": asha["asha_id"], "locality_id": visit["locality_id"],
                                          "text": "visited 30 households, 8 diarrhoea cases"})
    t = client.get(f"/api/alerts/{alert['alert_id']}").json()["timeliness"]
    assert [s["status"] for s in t["steps"]][1:] == ["met", "met"]
