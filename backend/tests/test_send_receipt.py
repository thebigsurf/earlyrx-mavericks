"""A send is billed once, as the chemist heard it: a retried send gets the first receipt back, and the distributor's
read holds anything the chemist did not hear and confirm on the read-back."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from tests.conftest import needs_real_data

SAID = "Dolo 650 das patta, Pan 40 paanch patta"


def _skus(client: TestClient, chemist: str = "CH020") -> dict[str, str]:
    r = client.post("/api/voice/preview", json={"chemist_id": chemist, "text": SAID})
    return {ln["brand"]: ln["sku_id"] for ln in r.json()["lines"]}


def _send(client: TestClient, **form: str) -> dict:
    r = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": SAID, **form})
    assert r.status_code == 200, r.text
    return r.json()


def _inbox_count(client: TestClient) -> int:
    return len(client.get("/api/inbox").json())


@needs_real_data
def test_a_retried_send_returns_the_first_receipt_and_orders_once(client: TestClient) -> None:
    before = _inbox_count(client)
    first = _send(client, send_key="b1712345abcd")
    again = _send(client, send_key="b1712345abcd")
    assert first["status"] == "new" and again["status"] == "already_sent"
    assert again["message_id"] == first["message_id"]
    assert again["receipt"] == first["receipt"]
    assert {(ln["name"], ln["qty"]) for ln in first["receipt"]} == {("Dolo 650", 10), ("Pan 40", 5)}
    assert _inbox_count(client) == before + 1


@needs_real_data
def test_without_a_key_or_with_a_new_key_each_send_is_its_own_order(client: TestClient) -> None:
    before = _inbox_count(client)
    a = _send(client, send_key="keyAAAAAA1")
    b = _send(client, send_key="keyBBBBBB2")
    c = _send(client)
    assert len({a["message_id"], b["message_id"], c["message_id"]}) == 3
    assert _inbox_count(client) == before + 3


@needs_real_data
def test_a_key_belongs_to_one_shop(client: TestClient) -> None:
    first = _send(client, send_key="sharedkey01")
    r = client.post("/api/chemist/send", data={"chemist_id": "CH001", "text": SAID, "send_key": "sharedkey01"})
    assert r.json()["message_id"] != first["message_id"]


def test_a_bad_key_is_refused(client: TestClient) -> None:
    r = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": SAID, "send_key": "no spaces!"})
    assert r.status_code == 422


@needs_real_data
def test_the_read_back_that_was_heard_is_what_is_billed(client: TestClient) -> None:
    sku = _skus(client)
    heard = [{"sku_id": sku["Dolo 650"], "qty": 10}, {"sku_id": sku["Pan 40"], "qty": 5}]
    sent = _send(client, heard=json.dumps(heard))
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    assert all(ln["status"] == "matched" for ln in parsed["lines"])
    assert "read-back" not in parsed["notes"]


@needs_real_data
def test_a_line_the_chemist_did_not_hear_is_held(client: TestClient) -> None:
    sku = _skus(client)
    heard = [{"sku_id": sku["Dolo 650"], "qty": 5}]  # they confirmed 5 Dolo and no Pan
    sent = _send(client, heard=json.dumps(heard))
    assert sent["receipt"] == [{"sku_id": sku["Dolo 650"], "name": "Dolo 650", "qty": 5}]
    parsed = client.post("/api/orders/parse", data={"message_id": sent["message_id"]}).json()
    held = {ln["brand"]: ln for ln in parsed["lines"]}
    assert held["Dolo 650"]["status"] == "uncertain" and "read-back" in held["Dolo 650"]["reason"]
    assert held["Pan 40"]["status"] == "uncertain"
    assert "Dolo 650 × 5" in parsed["notes"]


def test_heard_must_be_a_list_of_lines(client: TestClient) -> None:
    r = client.post("/api/chemist/send", data={"chemist_id": "CH020", "text": SAID, "heard": "[{\"qty\": 0}]"})
    assert r.status_code == 400


@needs_real_data
def test_corrected_order_survives_retry_approval_and_audit(client: TestClient) -> None:
    """Follow one revision from spoken preview to the saved order, then place a new identical order."""
    shop = "CH020"
    original = "Dolo 650 das patta"
    corrected = f"{original}, Dolo 650 paanch patta karo"

    def preview(text: str) -> list[dict]:
        result = client.post("/api/voice/preview", json={"chemist_id": shop, "text": text})
        assert result.status_code == 200, result.text
        return [{"sku_id": line["sku_id"], "qty": line["qty"]} for line in result.json()["lines"]]

    before, after = preview(original), preview(corrected)
    assert before == [{"sku_id": "SKU0001", "qty": 10}]
    assert after == [{"sku_id": "SKU0001", "qty": 5}]
    payload = {"text": corrected, "heard": json.dumps(after), "send_key": "revision-2"}
    first = _send(client, **payload)
    retry = _send(client, **payload)
    assert retry["status"] == "already_sent"
    assert retry["message_id"] == first["message_id"]
    assert retry["receipt"] == first["receipt"] == [{**after[0], "name": "Dolo 650"}]
    stale = client.post("/api/chemist/send", data={
        **payload, "chemist_id": shop, "heard": json.dumps(before), "text": original,
    })
    assert stale.status_code == 409
    mid = first["message_id"]
    parsed = client.post("/api/orders/parse", data={"message_id": mid}).json()
    assert [(ln["sku_id"], ln["qty"], ln["status"]) for ln in parsed["lines"]] == [("SKU0001", 5, "matched")]
    body = {"message_id": mid, "chemist_id": shop, "lines": parsed["lines"], "approved_by": "clerk"}
    approved = client.post("/api/orders", json=body)
    assert approved.status_code == 200, approved.text
    assert client.post("/api/orders", json=body).status_code == 409
    another = _send(client, **{**payload, "send_key": "next-order"})
    assert another["message_id"] != mid
    orders = [o for o in client.get("/api/orders").json() if o["message_id"] == mid]
    assert len(orders) == 1 and orders[0]["chemist_id"] == shop
    assert [(line["sku_id"], line["qty"]) for line in orders[0]["lines"]] == [("SKU0001", 5)]
    order_id = approved.json()["order_id"]
    assert orders[0]["order_id"] == order_id
    entries = [e["detail"] for e in client.get("/api/audit").json()
               if e["kind"] == "order_approved" and e["ref_id"] == order_id]
    assert [(e["chemist_id"], e["message_id"], e["units"]) for e in entries] == [(shop, mid, 5)]
