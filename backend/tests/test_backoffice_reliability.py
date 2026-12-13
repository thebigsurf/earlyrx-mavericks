"""Back-office commands must preserve the amount, refill interval and remaining stock."""
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import ledger, refill
from app.catalogue import Catalogue
from app.expiry import shelf_report
from tests.conftest import needs_real_data


@pytest.mark.parametrize("text", [
    "Rao ji ka ₹240.50 udhaar", "Rao ji ne 240.50 rupees diye", "Rao ji ka 200 nahi 2.5 hazaar",
    "Rao ji 1,5,0 udhaar", "Rao ji ka do sau aur teen sau udhaar", "Rao ji 200 rupaye aur 300 udhaar",
    "Rao ji 200 aur Mehta ji 200 udhaar", "Rao ji 2 sau aur 3 sau udhaar",
])
def test_never_take_part_of_an_amount_or_book_two_at_once(text: str) -> None:
    assert ledger.amount_in(text, ledger.mask_items(text, [])) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("Rao ji 200 nahi 3 sau", 300), ("Rao ji ne 1500 mein se 1 hazar diye", 1000),
    ("Rao ji ₹1,00,000 udhaar", 100000), ("Rao ji 200, nahi 300.", 300),
    ("Rao ji ka 2.5 mg wala 200 rupaye", 200),
])
def test_whole_amount_after_correction_or_scale(text: str, expected: int) -> None:
    amount = ledger.amount_in(text)
    assert amount and amount[0] == expected


@needs_real_data
def test_unclear_amount_never_changes_the_book(client: TestClient) -> None:
    data = {"chemist_id": "CH020"}
    book = client.get("/api/chemist/ledger", params=data).json()
    for text in ("Anil ji ₹240.50 udhaar", "Anil ji 200 aur Sunil ji 200 udhaar"):
        result = client.post("/api/chemist/ledger/voice", json={**data, "text": text}).json()
        assert result["action"] == "unclear"
        assert result["report"] == book


@pytest.mark.parametrize(("text", "days"), [
    ("roz do goli har 15 din", 15), ("two tablets a day every two weeks", 14),
    ("two tablets per day", 30), ("every twenty days", 20), ("har pandrah din", 15),
    ("every zero days", None), ("every 0 days", None), ("every 1.5 weeks", None),
])
def test_refill_interval_is_independent_of_daily_frequency(text: str, days: int | None) -> None:
    assert refill.every_from(text) == days


@needs_real_data
def test_refill_packs_cover_the_requested_interval_or_ask(client: TestClient) -> None:
    def say(text: str, check: bool = False) -> dict:
        return client.post("/api/chemist/refills/voice",
                           json={"chemist_id": "CH020", "text": text, "check": check}).json()

    text = "Anil ji Glycomet 500 roz do goli har 15 din"
    preview = say(text, check=True)
    assert preview["action"] == "check" and "2 patta" in preview["reply"] and "15 din" in preview["reply"]
    added = say(text)
    assert (added["patient"]["every_days"], added["patient"]["qty"]) == (15, 2)
    for invalid in ("Sunil ji Glycomet 500 roz 12 goli har 4 mahine", "Sunil ji Glycomet 500 roz 0 goli",
                    "Sunil ji Glycomet 500 0 patta", "Sunil ji Glycomet 500 2 patta aur Telma 40 1 patta",
                    "Sunil ji Glycomet 500 roz do goli aur subah ek goli"):
        refused = say(invalid)
        assert refused["action"] == "unclear" and refused["report"] == added["report"]


@needs_real_data
def test_stopped_medicine_does_not_redirect_a_reminder(client: TestClient) -> None:
    def say(text: str) -> dict:
        return client.post("/api/chemist/refills/voice", json={"chemist_id": "CH020", "text": text}).json()

    first = say("Anil ji Glycomet 500 do patta har mahine")["patient"]
    assert say("Anil ji Telma 40 ek patta har mahine")["action"] == "add"
    stopped = client.post("/api/chemist/refills",
                          json={"chemist_id": "CH020", "patient_id": first["patient_id"], "action": "stop"}).json()
    result = say("Anil ji Glycomet 500 yaad dila do")
    assert result["action"] == "unclear" and result["report"] == stopped


def test_returned_stock_does_not_block_sales_of_a_later_batch(fixture_catalogue: Catalogue) -> None:
    batches = pd.DataFrame([{"sku_id": "S1", "batch_no": batch, "mfg": "2026-01", "expiry": expiry}
                            for batch, expiry in [("A", "2026-11"), ("B", "2026-12")]])
    live = [{"chemist_id": "CH1", "created_at": day, "lines": [{"sku_id": "S1", "qty": qty}]}
            for day, qty in [("2026-10-30", 28), ("2026-11-19", 41)]]
    # One pack a day. Seven from A would be ahead of B, but those seven already went back.
    report = shelf_report({"chemist_id": "CH1", "pin": "400070"}, fixture_catalogue, today=date(2026, 11, 20),
                          home="D", orders=None, lines=None, batches=batches, prices={"S1": 20}, live_orders=live,
                          alerts=[], area="", claimed={("S1", "A"): 7})
    assert report.lots == [] and report.returnable_rs == 0
