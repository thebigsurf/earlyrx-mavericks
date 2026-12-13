"""Rehearses the demo video's voice ordering flow, offline, with the exact lines spoken in the demo.

If a line in the script stops working, this test fails before anyone records a take with it.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

CHEMIST_SAYS = "Dolo 650 das patta, ORS paanch, Crocin ek box"
CHEMIST_ANSWERS = "advance wala"  # to "“crocin” mein kaunsa: Crocin Advance, Crocin 650 ya Crocin DS Suspension?"
CLERK_SAYS = ["line 2 ko 10 karo", "aur 3 Electral jodo", "padh ke sunao", "sab line pakki", "approve karo"]


def _by_sku(lines: list[dict]) -> dict[str, int]:
    return {line["sku_id"]: line["qty"] for line in lines if line.get("sku_id")}


def test_voice_ordering_demo_runs_offline(client: TestClient) -> None:
    chemist = client.get("/api/chemists").json()[0]["chemist_id"]

    # 1. The chemist speaks; the app reads the order back before anything is sent.
    preview = client.post("/api/voice/preview", json={"chemist_id": chemist, "text": CHEMIST_SAYS}).json()
    lines = preview["lines"]
    brands = " ".join(line.get("brand") or "" for line in lines)
    assert "Dolo 650" in brands and "ORS" in brands, preview
    dolo = next(line for line in lines if (line.get("brand") or "").startswith("Dolo 650"))
    assert dolo["qty"] == 10, dolo

    # 1b. "Crocin" could be three products, so the app asks, and the chemist answers by voice.
    crocin = next(line for line in lines if line["raw_text"].lower().startswith("crocin"))
    asked = client.post("/api/voice/clarify", json={"line": crocin, "lang": "hi"}).json()
    assert asked["outcome"] == "ask" and "Crocin Advance" in asked["question"], asked
    answered = client.post("/api/voice/clarify", json={"line": crocin, "lang": "hi", "answer": CHEMIST_ANSWERS,
                                                       "options": asked["options"]}).json()
    assert answered["outcome"] == "resolved" and answered["reply"] == "Theek hai, Crocin Advance.", answered

    # 2. "Haan": the order lands in the distributor inbox.
    sent = client.post("/api/chemist/send", data={"chemist_id": chemist, "text": CHEMIST_SAYS})
    assert sent.status_code == 200, sent.text
    message_id = sent.json()["message_id"]
    assert any(m.get("id") == message_id or m.get("message_id") == message_id for m in client.get("/api/inbox").json())

    # 3. The clerk reviews it hands-free.
    parsed = client.post("/api/orders/parse", data={"chemist_id": chemist, "message_id": message_id}).json()
    lines = [{"index": i, "raw_text": line["raw_text"], "brand": line.get("brand"), "sku_id": line.get("sku_id"),
              "qty": line["qty"]} for i, line in enumerate(parsed["lines"], start=1)]
    assert len(lines) >= 2, parsed
    for said in CLERK_SAYS:
        out = client.post("/api/voice/command", json={"text": said, "lang": "hi", "lines": lines}).json()
        assert out["action"] != "none", (said, out)
        if said.startswith("line 2"):
            assert out["action"] == "set_qty" and out["line"] == 2 and out["qty"] == 10, out
            assert out["reply"] == "Line 2: 10 packet kar diya.", out  # ORS comes in sachets, not strips
            lines[1]["qty"] = 10
        if said.startswith("aur 3"):
            assert out["action"] == "add" and out.get("qty") == 3, out
        if said == "padh ke sunao":
            assert out["action"] == "read_back" and out["reply"], out
        if said == "sab line pakki":
            assert out["action"] == "confirm" and out["line"] is None, out
        if said == "approve karo":
            assert out["action"] == "approve", out

    # 4. Owner and officer ask EarlyRx.
    stock = client.post("/api/voice/ask", json={"text": "kya stock karun?", "lang": "hi", "role": "owner"}).json()
    assert stock["intent"] == "stock" and stock["answer"]
    visits = client.post("/api/voice/ask", json={"text": "aaj ASHA ko kahan bhejna hai?", "lang": "hi",
                                                  "role": "officer"}).json()
    assert visits["intent"] == "visits" and visits["answer"]


def test_demo_alert_page_has_its_three_strips(client: TestClient) -> None:
    alerts = client.get("/api/alerts").json()
    assert alerts, "the demo needs an open alert to show"
    detail = client.get(f"/api/alerts/{alerts[0]['alert_id']}").json()
    assert detail.get("timeliness") and detail["timeliness"]["steps"]
    assert "season" in detail
    assert "blind_spots" in detail


# Round 2 script: Unity Medical's back office, by voice.
R2_ORDER = "Dolo 650 das patta, ORS pachaas, zinc bees patta"
R2_LEDGER = [("Rao ji ka Dolo 650 aur ORS, 120 rupaye udhaar likh do", "Likh diya: Rao ji, ₹120 udhaar. Kul ₹120 baaki."),
             ("Rao ji ne 50 de diye", "Rao ji ne ₹50 diye. Ab ₹70 baaki.")]


def test_round2_back_office_script_runs_offline(client: TestClient) -> None:
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": R2_ORDER}).json()
    assert [(ln["brand"], ln["qty"], ln["status"]) for ln in preview["lines"]] == [
        ("Dolo 650", 10, "matched"), ("ORS Sachet (WHO formula)", 50, "matched"), ("Zinc Dispersible Tablet", 20, "matched")]
    items = [{"sku_id": ln["sku_id"], "qty": ln["qty"]} for ln in preview["lines"]]
    plan = client.post("/api/chemist/split/plan", json={"chemist_id": "CH020", "lines": items}).json()
    assert [(p["short_name"], len(p["lines"])) for p in plan["parts"]] == [("Sai Krupa", 1), ("Mehta", 2)]
    assert plan["lines_moved_for_stock"] == 2 and not any(p["over_credit"] for p in plan["parts"])
    sent = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": R2_ORDER, "lines": items})
    assert sent.status_code == 200 and [e["distributor"] for e in sent.json()["elsewhere"]] == ["Mehta"]
    for said, reply in R2_LEDGER:
        assert client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": said}).json()["reply"] == reply
    expiry = client.get("/api/chemist/expiry", params={"chemist_id": "CH020"}).json()
    assert any(lot["batch_no"] == "PA23E114" and lot["action"] == "return" for lot in expiry["lots"])
    assert "rejected 86 of 430 expiry claims" in expiry["rejected"]


# Finale script: after the split order, the chemist repeats it by voice, and odd input
# from a mentor gets a plain answer.
FINALE_REPEAT = "pichli baar wala, bas Dolo 650 paanch patta"


def test_finale_script_runs_offline(client: TestClient) -> None:
    preview = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": R2_ORDER}).json()
    items = [{"sku_id": ln["sku_id"], "qty": ln["qty"]} for ln in preview["lines"]]
    sent = client.post("/api/chemist/split/send", json={"chemist_id": "CH020", "text": R2_ORDER, "lines": items})
    assert sent.status_code == 200, sent.text

    again = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": FINALE_REPEAT}).json()
    assert sorted((ln["brand"], ln["qty"]) for ln in again["lines"]) == [
        ("Dolo 650", 5), ("ORS Sachet (WHO formula)", 50), ("Zinc Dispersible Tablet", 20)], again
    assert again["notes"].startswith("Same as the last order")

    paracetamol = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": "Paracetamol 650 das strip"}).json()
    assert [ln["qty"] for ln in paracetamol["lines"]] == [10], paracetamol
    symptom = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": "bukhar ki dawai chahiye"}).json()
    assert symptom["lines"] == [] and "never picks a medicine" in symptom["notes"]
