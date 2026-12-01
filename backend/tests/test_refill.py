"""Refill reminders: the register seeded from a shop's chronic ordering, who is due, the reminder in the patient's
language, the spoken commands, and the loop on the seed data: a patient added and marked by voice, a reminder whose
audit never names the patient, and the week's refill stock, where only lapsed patients' units are kept out of the
outbreak signal's chronic yardstick."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app import refill as rf
from app.catalogue import Catalogue
from app.expiry import Lot
from tests.conftest import needs_real_data

TODAY = date(2026, 11, 20)
SHOP = {"chemist_id": "CH900", "shop_name": "Test Medical", "language": "hi"}


def _p(label: str, last: date, sku: str = "SKU0123", every: int = 30, **kw: object) -> rf.Patient:
    return rf.Patient(f"{label}-{sku}", label, sku, 2, every, last, "hi", **kw)  # type: ignore[arg-type]


@needs_real_data
def test_seeded_register_is_steady_chronic_items_only_and_the_same_every_time(real_catalogue: Catalogue) -> None:
    weekly = [Lot(TODAY - timedelta(days=7 * k), 8) for k in range(12, 0, -1)]
    delivered = {"SKU0123": weekly, "SKU0001": weekly, "SKU0124": weekly[:2]}  # Glycomet; Dolo (fever); too few
    chronic = {"chronic_diabetes", "chronic_bp"}
    a = rf.seed(SHOP, real_catalogue, delivered, TODAY, lambda g: g in chronic)
    b = rf.seed(SHOP, real_catalogue, delivered, TODAY, lambda g: g in chronic)
    assert a == b and {p.sku_id for p in a} == {"SKU0123"} and 1 <= len(a) <= 3
    assert len({p.label for p in a}) == len(a) and all(p.simulated and p.label in rf.LABELS for p in a)


def test_due_lapsed_and_what_the_chemist_marked() -> None:
    assert rf.status(_p("A", TODAY - timedelta(days=29)), TODAY)[0] == "due"
    assert rf.status(_p("A", TODAY - timedelta(days=25)), TODAY)[0] == "soon"
    assert rf.status(_p("A", TODAY - timedelta(days=10)), TODAY)[0] == "ok"
    assert rf.status(_p("A", TODAY - timedelta(days=38)), TODAY)[:3:2] == ("lapsed", -8)
    seeded = [_p("Sharma ji", TODAY - timedelta(days=40))]
    events = [
        {"kind": "remind", "chemist_id": "CH900", "patient_id": "Sharma ji-SKU0123", "day": "2026-11-19"},
        {"kind": "bought", "chemist_id": "CH900", "patient_id": "Sharma ji-SKU0123", "day": "2026-11-20"},
        {"kind": "add", "chemist_id": "CH900", "patient_id": "pt1", "day": "2026-11-20", "label": "Mehta aunty",
         "sku_id": "SKU0130", "qty": 3, "every_days": 7, "lang": "hi"},
        {"kind": "stop", "chemist_id": "OTHER", "patient_id": "pt1", "day": "2026-11-20"},
    ]
    sharma, mehta = rf.replay(seeded, events, "CH900")
    assert sharma.last_bought == TODAY and sharma.reminded_on is None
    assert (mehta.label, mehta.every_days, mehta.simulated, mehta.stopped) == ("Mehta aunty", 7, False, False)


def test_reminders_speak_the_patients_language_and_never_tell_them_to_stop() -> None:
    lapsed = _p("Sharma ji", TODAY - timedelta(days=40))
    st, due, _ = rf.status(lapsed, TODAY)
    hi = rf.reminder(lapsed, "Glycomet 500", "strip", "Test Medical", st, due, TODAY)
    assert hi.startswith("Namaste Sharma ji") and "Doctor ne dawai badli" in hi and "10 Nov ko" in hi
    en = rf.reminder(rf.Patient("x", "Mr Rao", "SKU0123", 1, 30, TODAY - timedelta(days=28), "en"), "Glycomet 500",
                     "strip", "Test Medical", "due", TODAY + timedelta(days=2), TODAY)
    assert en == "Hello Mr Rao, your Glycomet 500 (1 strip) runs out on 22 Nov. It's kept aside for you at Test Medical."
    mr = rf.reminder(rf.Patient("y", "Patil kaka", "SKU0123", 2, 30, TODAY, "mr"), "Glycomet 500", "strip", "T",
                     "ok", TODAY + timedelta(days=30), TODAY)
    assert mr.startswith("Namaskar Patil kaka") and "(2 patta)" in mr


def test_spoken_commands() -> None:
    assert rf.intent("Sharma ji ne le liya") == "bought" and rf.intent("शर्मा जी आ गए") == "bought"
    assert rf.intent("Iyer ji ko yaad dila do") == "remind" and rf.intent("Gupta ji ka band kar do") == "stop"
    assert rf.intent("Sharma ji, Glycomet 500, do patta") == "add"
    assert rf.every_from("har hafte ek patta") == 7 and rf.every_from("15 din mein") == 15 and rf.every_from("x") == 30
    assert rf.label_before("Sharma ji, Glycomet 500, do patta", "Glycomet 500") == "Sharma ji"
    assert rf.label_before("mehta aunty ka Telma 40 teen", "Telma 40 teen") == "Mehta aunty"
    assert rf.label_before("Glycomet 500 do patta", "Glycomet 500") == ""
    people = [_p("Sharma ji", TODAY - timedelta(days=5)), _p("Sharma ji", TODAY - timedelta(days=29), "SKU0130"),
              _p("Gupta ji", TODAY), _p("Gupta aunty", TODAY)]
    due_first = rf.find_patient("sharma ji ne le liya", people)
    assert due_first is not None and due_first.sku_id == "SKU0130"  # the one due soonest
    brands = {"SKU0123": "Glycomet 500", "SKU0130": "Telma 40"}
    found = rf.narrow(rf.find_patient("Sharma ji ki Glycomet 500 aa gayi", people), people,
                      "Sharma ji ki Glycomet 500 aa gayi", brands.__getitem__)
    assert found is not None and found.sku_id == "SKU0123"
    assert rf.find_patient("Gupta ne le liya", people) is None  # two Guptas: ask, don't guess
    assert rf.find_patient("koi aaya", people) is None


@needs_real_data
def test_unity_medical_keeps_its_register_by_voice(client: TestClient) -> None:
    report = client.get("/api/chemist/refills", params={"chemist_id": "CH020"}).json()
    statuses = [p["status"] for p in report["patients"]]
    assert statuses == sorted(statuses, key=["lapsed", "due", "soon", "ok", "stopped"].index)
    assert {p["group"] for p in report["patients"]} <= {"chronic_bp", "chronic_diabetes"}

    def say(text: str) -> dict[str, object]:
        r = client.post("/api/chemist/refills/voice", json={"chemist_id": "CH020", "text": text})
        assert r.status_code == 200, r.text
        return r.json()

    added = say("Mehta aunty, Glycomet 500, do patta har mahine")
    pat = added["patient"]
    assert added["action"] == "add" and added["reply"] == "Jod diya: Mehta aunty, Glycomet 500, 2 patta har mahine."
    assert pat["label"] == "Mehta aunty" and pat["qty"] == 2 and pat["status"] == "ok" and not pat["simulated"]
    bought = say("Mehta aunty ne le liya")
    assert bought["action"] == "bought" and "20 Dec" in bought["reply"]
    assert say("kuch nahi")["action"] == "unclear"

    rem = client.post("/api/chemist/refills", json={"chemist_id": "CH020", "patient_id": pat["patient_id"],
                                                    "action": "remind"}).json()
    assert next(p for p in rem["patients"] if p["patient_id"] == pat["patient_id"])["reminded_on"] == "2026-11-20"
    audit = [a for a in client.get("/api/audit").json() if a["kind"] == "refill_reminded"]
    assert audit and "Glycomet" in audit[0]["summary"] and "Mehta" not in str(audit[0])  # never the patient
    stop = client.post("/api/chemist/refills", json={"chemist_id": "CH020", "patient_id": pat["patient_id"],
                                                     "action": "stop"}).json()
    assert next(p for p in stop["patients"] if p["patient_id"] == pat["patient_id"])["status"] == "stopped"
    assert client.post("/api/chemist/refills", json={"chemist_id": "CH020", "patient_id": "nope",
                                                     "action": "stop"}).status_code == 404


@needs_real_data
def test_refill_stock_order_keeps_lapsed_patients_out_of_the_chronic_yardstick(client: TestClient) -> None:
    stock = client.get("/api/chemist/refills", params={"chemist_id": "CH020"}).json()["stock"]
    lapsed = sum(s["lapsed_qty"] for s in stock)
    assert stock and lapsed > 0
    sent = client.post("/api/chemist/refills/stock", json={"chemist_id": "CH020"})
    assert sent.status_code == 200, sent.text
    assert sent.json()["prompted_units"] == lapsed
    msg_id = sent.json()["message_id"]
    msg = next(m for m in client.get("/api/inbox").json() if m["id"] == msg_id)
    assert msg["source"] == "refill" and "aunty" not in msg["text"] and " ji" not in msg["text"]

    signal = client.app.state.ctx.signal  # type: ignore[attr-defined]
    before = sum(c.units for c in signal._live_counts())
    ok = client.post("/api/orders", json={"chemist_id": "CH020", "message_id": msg_id, "lines": msg["parsed"]["lines"],
                                          "approved_by": "Aman"})
    assert ok.status_code == 200, ok.text
    after = sum(c.units for c in signal._live_counts())
    assert after - before == sum(s["qty"] for s in stock) - lapsed


# ------------------------------------------------------------------ review fixes (#2, #10)


def test_patients_match_whole_words_and_the_longest_label_said() -> None:
    """#2: "Ram" used to be found inside "Ramesh", and a short label could hide a longer one."""
    people = [_p("Ram ji", TODAY), _p("Mehta", TODAY - timedelta(days=3)), _p("Mehta ji", TODAY, "SKU0130")]
    assert rf.find_patient("Ramesh ne le liya", people) is None
    assert rf.find_patient("Ram ji ne le liya", people).label == "Ram ji"  # type: ignore[union-attr]
    assert rf.find_patient("Mehta ji ne le liya", people).label == "Mehta ji"  # type: ignore[union-attr]


@needs_real_data
def test_refill_stock_is_ordered_once_a_day(client: TestClient) -> None:
    """#10: a second tap or a reload used to order the same week's stock again."""
    first = client.post("/api/chemist/refills/stock", json={"chemist_id": "CH020"})
    assert first.status_code == 200, first.text
    inbox = len(client.get("/api/inbox").json())
    again = client.post("/api/chemist/refills/stock", json={"chemist_id": "CH020"})
    assert again.status_code == 409
    assert len(client.get("/api/inbox").json()) == inbox
    report = client.get("/api/chemist/refills", params={"chemist_id": "CH020"}).json()
    assert report["stock_ordered_on"] == report["today"]
