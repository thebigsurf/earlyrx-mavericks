"""Launch audit, Dec 12: refills and same-salt swaps must never claim more than is true. A stopped patient isn't
reminded, a reminder is logged once a day, a patient said twice is one row, Hindi said in Devanagari is read, an
odd refill gap is asked about rather than guessed; a swap never counts the same packs twice and never offers a
narrow-margin drug, insulin, a TB combination or a modified-release tablet for a plain one."""

from __future__ import annotations

from collections import Counter

from fastapi.testclient import TestClient

from app import refill as rf
from app.catalogue import Catalogue
from app.split import HOME, Account, Offer
from app.swap import plan_swaps, same_salt
from tests.conftest import needs_real_data


def _say(client: TestClient, text: str, cid: str = "CH020") -> dict:
    r = client.post("/api/chemist/refills/voice", json={"chemist_id": cid, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _act(client: TestClient, pid: str, action: str, cid: str = "CH020"):
    return client.post("/api/chemist/refills", json={"chemist_id": cid, "patient_id": pid, "action": action})


def test_a_stopped_patient_is_not_reminded_and_a_reminder_is_logged_once(client: TestClient) -> None:
    pid = _say(client, "Mehta aunty, Glycomet 500, do patta har mahine")["patient"]["patient_id"]
    assert _act(client, pid, "remind").status_code == 200
    assert _act(client, pid, "remind").status_code == 200
    audit = [a for a in client.get("/api/audit").json() if a["kind"] == "refill_reminded" and a["ref_id"] == pid]
    assert len(audit) == 1
    assert _act(client, pid, "stop").status_code == 200
    assert _act(client, pid, "remind").status_code == 409
    back = _act(client, pid, "resume").json()
    assert next(p for p in back["patients"] if p["patient_id"] == pid)["status"] != "stopped"


def test_a_patient_said_twice_stays_one_row(client: TestClient) -> None:
    first = _say(client, "Verma ji, Telma 40, ek patta har mahine")
    again = _say(client, "Verma ji, Telma 40, ek patta har mahine")
    assert first["action"] == "add" and again["action"] == "already"
    rows = [p for p in again["report"]["patients"] if p["label"] == "Verma ji"]
    assert len(rows) == 1 and "pehle se" in again["reply"]


def test_devanagari_is_read_and_odd_gaps_are_asked(client: TestClient) -> None:
    added = _say(client, "वर्मा जी, टेल्मा 40, एक पत्ता हर महीने")
    assert added["action"] == "add" and added["patient"]["every_days"] == 30
    assert _say(client, "वर्मा जी ने ले लिया")["action"] == "bought"
    assert _say(client, "Iqbal bhai, Telma 40, ek patta 0 din")["action"] == "unclear"
    assert rf.every_from("har 2 hafte") == 14 and rf.every_from("har teen mahine") == 90
    assert rf.every_from("-5 din") is None and rf.every_from("two strips every 2 weeks") == 14


def test_the_message_leaves_out_the_condition_and_promises_nothing() -> None:
    p = rf.Patient("x", "Mrs Rita Sen diabetes wali", "SKU0123", 1, 30, rf.date(2026, 11, 1), "en")
    msg = rf.reminder(p, "Glycomet 500", "strip", "Test Medical", "due", rf.date(2026, 12, 1), rf.date(2026, 11, 30))
    assert msg.startswith("Hello Mrs Rita Sen, ") and "diabetes" not in msg and "kept aside" not in msg
    assert "really sent" in rf.reply("remind", "en", p)


def _home(offers: dict[str, Offer]) -> Account:
    return Account(HOME, "Sai Krupa Pharma Distributors", "Sai Krupa", "today", 1e6, 0, offers)


@needs_real_data
def test_two_lines_never_take_the_same_packs(real_catalogue: Catalogue) -> None:
    dolo, pacimol = "SKU0001", "SKU0012"
    assert real_catalogue.get(pacimol) in same_salt(real_catalogue, real_catalogue.get(dolo))  # type: ignore[arg-type]
    home = _home({dolo: Offer(30.0, 0), pacimol: Offer(28.0, 1236)})
    two = plan_swaps([(1, dolo, 1000), (2, dolo, 1000)], home, real_catalogue, {}, {}, Counter())
    assert [s.ref for s in two.swaps] == [1]
    on_top = plan_swaps([(1, dolo, 900), (2, pacimol, 900)], home, real_catalogue, {}, {}, Counter())
    assert on_top.swaps == []


@needs_real_data
def test_risky_drugs_and_modified_release_are_never_swapped(real_catalogue: Catalogue) -> None:
    by_brand = {s.brand: s for s in real_catalogue.skus.values()}
    for brand in ("AKT-4", "Forecox", "Deriphyllin Retard 150", "Human Mixtard 30/70"):
        assert same_salt(real_catalogue, by_brand[brand]) == [], brand
    for s in real_catalogue.skus.values():
        for other in same_salt(real_catalogue, s):
            assert ("XL" in s.brand.split()) == ("XL" in other.brand.split()), (s.brand, other.brand)
            assert ("SR" in s.brand.split()) == ("SR" in other.brand.split()), (s.brand, other.brand)


def test_the_officers_reordered_visit_list_is_what_ashas_get(client: TestClient) -> None:
    alert = next(a for a in client.get("/api/alerts").json() if a["group"] == "diarrhoea" and "400070" in a["pins"])
    plan = client.post("/api/agent/explain", json={"alert_id": alert["alert_id"]}).json()
    drafted = plan["actions"]["asha_visit_list"]
    assert len(drafted) >= 2
    edited = list(reversed(drafted))
    ok = client.post("/api/actions/approve", json={"alert_id": alert["alert_id"], "action": "asha_visit_list",
                                                   "approved_by": "Dr Mehta", "visit_list": edited})
    assert ok.status_code == 200, ok.text
    got = ok.json()["visit_list"]
    assert [v["locality_id"] for v in got] == [v["locality_id"] for v in edited]
    assert [v["priority"] for v in got] == list(range(1, len(got) + 1))
    stray = client.post("/api/actions/approve", json={"alert_id": alert["alert_id"], "action": "asha_visit_list",
                                                      "approved_by": "Dr Mehta",
                                                      "visit_list": [{"locality_id": "nowhere"}]})
    assert stray.status_code == 400


def test_radar_counts_only_the_extra_chemists_and_shows_cover(client: TestClient) -> None:
    radar = client.get("/api/radar").json()
    for item in radar:
        assert item["chemists_affected"] >= 0
    sion = next(i for i in radar if i["group"] == "diarrhoea" and i["area"].startswith("Sion"))
    assert sion["chemists_affected"] <= 4  # 4.7 ordering now against a usual 1.5: about 3 extra, not 5
    assert any(s.get("days_of_cover") is not None for i in radar for s in i["skus"])
    reasons = " ".join(r for a in client.get("/api/alerts").json() for r in a["reasons"])
    assert "3 or more is unusual" not in reasons


def test_a_sent_reorder_is_not_suggested_again(client: TestClient) -> None:
    cid = next(c for c in ("CH001", "CH020", "CH005", "CH010")
               if client.get(f"/api/chemist/reorder?chemist_id={c}").json()["lines"])
    before = client.get(f"/api/chemist/reorder?chemist_id={cid}").json()["lines"]
    send = [{"sku_id": ln["sku_id"], "qty": ln["qty"], "boost_qty": ln["boost_qty"]} for ln in before]
    assert client.post("/api/chemist/reorder", json={"chemist_id": cid, "lines": send}).status_code == 200
    after = {ln["sku_id"] for ln in client.get(f"/api/chemist/reorder?chemist_id={cid}").json()["lines"]}
    assert not after & {ln["sku_id"] for ln in before}
