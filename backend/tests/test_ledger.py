"""The udhaar book: amounts and names as a chemist says them, payments clearing the oldest credit first, the settle-up
note for anyone a month behind, and the loop on the seed data, where nothing about a customer reaches the audit."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app import ledger as lb
from tests.conftest import needs_real_data

TODAY = date(2026, 11, 20)


def test_amounts_as_they_are_said() -> None:
    assert lb.amount_in("Sharma ji ka 240 udhaar") == (240, "240")
    assert lb.amount_in("₹1,200 likh do")[0] == 1200  # type: ignore[index]
    assert lb.amount_in("Dolo 650 aur ORS, 120 rupaye")[0] == 120  # type: ignore[index]
    assert lb.amount_in("do sau chalis udhaar")[0] == 240  # type: ignore[index]
    assert lb.amount_in("dedh hazaar diye")[0] == 1500  # type: ignore[index]
    assert lb.amount_in("२४० उधार")[0] == 240  # type: ignore[index]
    masked = lb.mask_items("Rao ji ka 2 Crocin 650 udhaar", ["crocin"])
    assert lb.amount_in("Rao ji ka 2 Crocin 650 udhaar", masked) is None  # a count and a strength, not rupees
    assert lb.amount_in("kuch nahi") is None and lb.amount_in("9999999") is None


def test_what_was_said_and_to_whom() -> None:
    assert lb.intent("Sharma ji ka kitna baaki hai") == "balance"
    assert lb.intent("Sharma ji ne 200 de diye") == "paid" and lb.intent("शर्मा जी ने 200 दे दिए") == "paid"
    assert lb.intent("Sharma ji ka 240 udhaar likh do") == "credit" and lb.intent("Sharma ji 240") == "credit"
    assert lb.intent("Sharma ji ko yaad dila do") == "remind" and lb.intent("namaste") == "unclear"
    assert lb.name_before("mehta aunty ka 240 udhaar", "240") == "Mehta aunty"
    text = "Mehta aunty ka Dolo 650 aur ORS, 120 rupaye"
    assert lb.name_before(text, "120 rupaye", lb.mask_items(text, ["dolo 650", "ors"])) == "Mehta aunty"
    assert lb.name_before("240 udhaar", "240") == ""
    book = lb.replay([lb.Entry("a", "Gupta ji", "credit", 100, TODAY), lb.Entry("b", "Gupta aunty", "credit", 50, TODAY),
                      lb.Entry("c", "Iyer ji", "credit", 80, TODAY)], [], "CH900")
    assert lb.find("Iyer ne 80 diye", book).label == "Iyer ji"  # type: ignore[union-attr]
    assert lb.find("Gupta ne 50 diye", book) is None  # two Guptas: ask, don't guess


def test_payments_clear_the_oldest_credit_first_and_a_month_behind_gets_a_note() -> None:
    old, new = TODAY - timedelta(days=45), TODAY - timedelta(days=10)
    entries = [lb.Entry("1", "More tai", "credit", 300, old), lb.Entry("2", "More tai", "credit", 200, new)]
    events = [{"kind": "paid", "chemist_id": "CH900", "customer": "More tai", "amount": 300, "day": "2026-11-18"},
              {"kind": "paid", "chemist_id": "OTHER", "customer": "More tai", "amount": 200, "day": "2026-11-18"}]
    shop = {"chemist_id": "CH900", "shop_name": "Test Medical"}
    before = lb.report(shop, lb.replay(entries, [], "CH900"), TODAY, [])
    [c] = before.customers
    assert (c.balance_rs, c.status, c.since, c.days_open) == (500, "overdue", old.isoformat(), 45)
    assert c.message.startswith("Namaste More tai, Test Medical mein 6 Oct se ₹500 baaki hai")
    assert "de dijiyega" in c.message and "Glycomet" not in c.message
    after = lb.report(shop, lb.replay(entries, events, "CH900"), TODAY, [("Sai Krupa", 21000.4), ("Nil", 0)])
    [c] = after.customers
    assert (c.balance_rs, c.status, c.since, c.message, c.last_paid) == (200, "open", new.isoformat(), "", "2026-11-18")
    assert (after.owed_by_you_rs, [d.name for d in after.distributors]) == (21000, ["Sai Krupa"])
    assert lb.settle_note("Mr Rao", 1250, old, "T", "en").startswith("Hello Mr Rao, a gentle reminder from T: ₹1,250")


@needs_real_data
def test_unity_medical_keeps_its_udhaar_book_by_voice(client: TestClient) -> None:
    book = client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()
    assert book["customers"] and book["owed_by_you_rs"] > 0 and book["overdue_rs"] <= book["owed_to_you_rs"]
    assert [c["status"] for c in book["customers"]] == sorted((c["status"] for c in book["customers"]),
                                                              key=["overdue", "open", "settled"].index)

    def say(text: str) -> dict[str, object]:
        r = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": text})
        assert r.status_code == 200, r.text
        return r.json()

    got = say("Rao ji ka Dolo 650 aur ORS, 120 rupaye udhaar likh do")
    assert got["action"] == "credit" and got["reply"] == "Likh diya: Rao ji, ₹120 udhaar. Kul ₹120 baaki."
    assert got["customer"]["entries"][0]["note"].startswith("Dolo 650")  # type: ignore[index]
    assert say("Rao ji ka 80 aur likh do")["reply"] == "Likh diya: Rao ji, ₹80 udhaar. Kul ₹200 baaki."
    assert say("Rao ji ne 500 de diye")["reply"] == "Rao ji ka sirf ₹200 baaki hai. Kitne diye?"  # nothing written
    assert say("Rao ji ne 150 de diye")["reply"] == "Rao ji ne ₹150 diye. Ab ₹50 baaki."
    assert say("Rao ji ka kitna baaki hai")["reply"] == "Rao ji ka ₹50 baaki hai."
    assert say("udhaar likh do")["action"] == "unclear"

    overdue = next(c for c in book["customers"] if c["status"] == "overdue")
    r = client.post("/api/chemist/ledger/remind", json={"chemist_id": "CH020", "customer_id": overdue["customer_id"]})
    assert r.status_code == 200
    assert next(c for c in r.json()["customers"] if c["customer_id"] == overdue["customer_id"])["reminded_on"]
    audit = [a for a in client.get("/api/audit").json() if a["kind"] == "ledger_reminded"]
    assert audit and overdue["label"] not in str(audit) and str(overdue["balance_rs"]) not in audit[0]["summary"]
    assert client.post("/api/chemist/ledger/remind", json={"chemist_id": "CH020", "customer_id": "nope"}).status_code == 404
    assert all("Rao" not in str(m) for m in client.get("/api/inbox").json())  # the book never reaches the distributor


# ------------------------------------------------------------------ review fixes (#1, #2, #9, #13)


def test_giving_credit_is_never_booked_as_a_payment() -> None:
    """#1: "udhaar de diya" (I gave credit) used to read as "paid", because "de diya" also means paid."""
    assert lb.intent("Sharma ji ko 200 udhaar de diya") == "credit"
    assert lb.intent("शर्मा जी को 200 उधार दे दिया") == "credit"
    assert lb.intent("Sharma ji ne 200 udhaar ke de diye") == "paid"  # the customer paid back their udhaar
    assert lb.intent("Sharma ji ne 200 jama kar diye") == "paid" and lb.intent("Sharma ji ne 200 de diye") == "paid"
    assert lb.intent("Sharma ji ka 200 udhaar likh do, unhone diya nahi") == "credit"


def test_a_count_with_its_unit_and_a_full_stop_are_read_right() -> None:
    """#9: "2 strip" used to be the amount. #13: a trailing full stop used to hide the amount."""
    for text in ("Rao ji ka 2 strip Dolo udhaar", "Rao ji ka 2 strip udhaar likh do", "Rao ji ka teen patta Crocin udhaar"):
        assert lb.amount_in(text, lb.mask_items(text, [])) is None, text  # a count, not rupees: ask "kitne rupaye?"
    text = "Rao ji ka 2 strip Dolo, 60 rupaye udhaar"
    assert lb.amount_in(text, lb.mask_items(text, []))[0] == 60  # type: ignore[index]
    assert lb.amount_in("Rao ji ne de diye 200.") == (200, "200")
    assert lb.amount_in("Sharma ji 1,200.")[0] == 1200  # type: ignore[index]
    assert lb.amount_in("Dolo 650.5 mg") is None


def test_names_match_whole_words_and_a_shared_first_name_asks() -> None:
    """#2: "Ram" used to match inside "Ramesh", and a shared first name opened a new account."""
    book = lb.replay([lb.Entry("a", "Ram ji", "credit", 100, TODAY), lb.Entry("b", "Gupta ji", "credit", 50, TODAY),
                      lb.Entry("c", "Gupta aunty", "credit", 80, TODAY)], [], "CH900")
    assert lb.find("Ramesh ne 100 diye", book) is None
    assert lb.find("Ram ji ne 100 diye", book).label == "Ram ji"  # type: ignore[union-attr]
    assert [a.label for a in lb.candidates("Gupta ne 50 diye", book)] == ["Gupta ji", "Gupta aunty"]
    assert [a.label for a in lb.candidates("Gupta aunty ne 50 diye", book)] == ["Gupta aunty"]


@needs_real_data
def test_the_book_asks_which_customer_and_never_books_a_strength(client: TestClient) -> None:
    def say(text: str) -> dict[str, object]:
        r = client.post("/api/chemist/ledger/voice", json={"chemist_id": "CH020", "text": text})
        assert r.status_code == 200, r.text
        return r.json()

    def labels() -> list[str]:
        return [c["label"] for c in client.get("/api/chemist/ledger", params={"chemist_id": "CH020"}).json()["customers"]]

    # #1: no rupees said, so nothing is written (it used to book a ₹650 payment)
    got = say("Zaveri ji ko Dolo 650 udhaar de diya")
    assert got["action"] == "unclear" and "Zaveri ji" not in labels()
    assert say("Zaveri ji ko 120 ka udhaar de diya")["reply"] == "Likh diya: Zaveri ji, ₹120 udhaar. Kul ₹120 baaki."
    assert say("Zaveri aunty ka 50 udhaar likh do")["action"] == "credit"
    # #2: two Zaveris on the book: ask which, and open no third account
    before = labels()
    asked = say("Zaveri ne 30 diye")
    assert asked["action"] == "unclear" and asked["reply"] == "Kaun se? Zaveri ji ya Zaveri aunty?"
    assert say("Zaveri ka 20 udhaar likh do")["reply"] == "Kaun se? Zaveri ji ya Zaveri aunty?"
    assert labels() == before
    assert say("Zaveri aunty ne 30 diye.")["reply"] == "Zaveri aunty ne ₹30 diye. Ab ₹20 baaki."  # #13
