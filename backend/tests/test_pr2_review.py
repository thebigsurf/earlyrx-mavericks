"""Three regressions an independent review confirmed after two lines of work were merged.

1. A typed list writes "Dolo 650 - 10 patta". The rule that holds "-5" and "10-12" for review also held that dash.
2. An unreadable local state file stopped the server from starting.
5. In the talk-back question a brand with a decimal or a slash in its name could not be chosen by its name.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest

from app.catalogue import Catalogue
from app.models import Alternative, OrderLine
from app.order_reader import read_spoken_order
from app.store import COLLECTIONS, LocalStore
from app.talkback import ClarifyRequest, ClarifyResult, clarify, spoken_name
from tests.conftest import needs_real_data


def _read(cat: Catalogue, typed: str) -> list[tuple[str | None, int, str]]:
    lines = [cat.validate_line(line) for line in read_spoken_order(typed, cat).lines]
    return [(line.brand, line.qty, line.status) for line in lines]


# ----------------------------------------------------------------------------- 1: a spaced dash before the count

@needs_real_data
@pytest.mark.parametrize(("typed", "expected"), [
    ("Dolo 650 - 10 patta", [("Dolo 650", 10, "matched")]),
    ("Telma 40 - 15 strips", [("Telma 40", 15, "matched")]),
    ("Glycomet 500 - 30", [("Glycomet 500", 30, "matched")]),
    ("1. Dolo 650 - 10", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 - 10\nPan 40 - 5\nORS - 20",
     [("Dolo 650", 10, "matched"), ("Pan 40", 5, "matched"), ("ORS Sachet (WHO formula)", 20, "matched")]),
    ("Dolo 650 - 10, Pan 40 - 5", [("Dolo 650", 10, "matched"), ("Pan 40", 5, "matched")]),
    ("Combiflam - 10 strips", [("Combiflam", 10, "matched")]),
    ("Pan-D - 5", [("Pan-D", 5, "matched")]),  # the brand's own hyphen stays, the spaced dash goes
    ("Dolo 650mg - 10", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 mg - 10 patta", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 - das patta", [("Dolo 650", 10, "matched")]),
    ("डोलो 650 - 10 पत्ते", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 – 10 patta", [("Dolo 650", 10, "matched")]),  # en dash
    ("Dolo 650 — 10", [("Dolo 650", 10, "matched")]),  # em dash
    ("Dolo 650 − 10", [("Dolo 650", 10, "matched")]),  # minus sign, spaced
    ("Dolo 650: 10 patta", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 x 10", [("Dolo 650", 10, "matched")]),
    ("Dolo 650 × 10", [("Dolo 650", 10, "matched")]),
])
def test_a_typed_list_reads_green_with_its_count(real_catalogue: Catalogue, typed: str,
                                                 expected: list[tuple[str, int, str]]) -> None:
    assert _read(real_catalogue, typed) == expected


@needs_real_data
@pytest.mark.parametrize(("dashed", "plain"), [
    ("Crocin - 5", "Crocin 5"),  # a bare "Crocin" is still asked about, but the count is 5, not an assumed 1
    ("Crocin – 5", "Crocin 5"),
    ("Dolo 650 - 10 patta", "Dolo 650 10 patta"),
    ("Telma 40 - 15 strips", "Telma 40 15 strips"),
    ("Glycomet 500 - 30", "Glycomet 500 30"),
    ("1. Dolo 650 - 10", "1. Dolo 650 10"),
    ("Dolo 650 - 10\nPan 40 - 5\nORS - 20", "Dolo 650 10\nPan 40 5\nORS 20"),
])
def test_a_spaced_dash_reads_like_the_same_line_without_it(real_catalogue: Catalogue, dashed: str, plain: str) -> None:
    assert _read(real_catalogue, dashed) == _read(real_catalogue, plain)


@needs_real_data
def test_a_bare_name_with_a_dash_keeps_the_count_that_was_typed(real_catalogue: Catalogue) -> None:
    assert _read(real_catalogue, "Crocin - 5") == [("Crocin Advance", 5, "uncertain")]


@needs_real_data
@pytest.mark.parametrize("typed", [
    "Dolo 650 -5 patta",  # a minus sign
    "Dolo 650 minus 5",
    "Dolo 650 10-12 patta",  # a range
    "Dolo 650 10 - 12 patta",  # a number stands before the left number: still a range
    "Dolo 650 10 ya 12 patta",
    "Dolo 650 1,000",
    "Dolo 650 - -5",  # the separator goes, the minus sign behind it stays
    "Dolo 650 - minus 5",
    "Dolo 650 - 10 - 12",
    "Dolo 650 - 10-12",
    "Dolo 650 - 10 ya 12",
    "Dolo 650 - 1,000",
    "Dolo 650 patta 10 - 12",  # a unit, not a product, stands to the left
    "Dolo 650 do - teen patta",  # a number said as a word stands to the left: two to three
    "Dolo 650 - ek - do",
    "Dolo 650 teen - 10",
])
def test_a_minus_or_a_range_is_still_held(real_catalogue: Catalogue, typed: str) -> None:
    # Exactly what each of these read before the fix: the product is kept, the count is not taken.
    assert _read(real_catalogue, typed) == [("Dolo 650", 1, "uncertain")]


@needs_real_data
@pytest.mark.parametrize("typed", [
    "D'Cold Total 2 - 3 patta", "D'Cold Total 40 - 50", "Cyclopam 20 - 30 patta", "Cheston Cold 2 - 3 patta",
    "Cetzine 10 - 12 patta", "Calpol 120 Suspension 5 - 10",  # the number is not written in the stocked name
    "Crocin 10 - 12 patta", "Dolo 10 - 12 patta", "ORS 10 - 12", "Crocin 7 - 12", "Dolo 650 10 patta - 12",
    "Dollo 650 - 10",  # a misspelt name is not a stocked name: held, never guessed
    "Galvus Met 50/500 - 10", "Amlong 2.5 - 10",
])
def test_a_dash_after_a_number_that_is_not_in_the_stocked_name_never_reads_green(real_catalogue: Catalogue,
                                                                                 typed: str) -> None:
    assert all(status != "matched" for _, _, status in _read(real_catalogue, typed))


@needs_real_data
def test_no_brand_reads_a_range_typed_after_it_as_a_count(real_catalogue: Catalogue) -> None:
    """ "Cyclopam 20 - 30 patta" may be twenty to thirty strips. Only a number written in the stocked name ("Telma 40",
    "Atorva 10") is taken as part of the name, with the dash after it as the separator."""
    green: list[str] = []
    for sku in real_catalogue.skus.values():
        own = {int(n) for n in re.findall(r"\d+", sku.brand)}
        for low in (2, 5, 10, 20, 40, 500):
            if low in own:
                continue
            typed = f"{sku.brand} {low} - {low + 5} patta"
            if any(status == "matched" for _, _, status in _read(real_catalogue, typed)):
                green.append(typed)
    assert not green, green


@needs_real_data
def test_a_number_written_in_the_stocked_name_is_the_name(real_catalogue: Catalogue) -> None:
    # The one reading that stays open by design: "Atorva 10" is a stocked name, so the 12 after the dash is the count.
    assert _read(real_catalogue, "Atorva 10 - 12 patta") == [("Atorva 10", 12, "matched")]
    assert _read(real_catalogue, "Augmentin 625 - 10") == [("Augmentin 625 Duo", 10, "matched")]


# ----------------------------------------------------------------------------- 5: choosing a brand by its name

def _offer(cat: Catalogue, *sku_ids: str) -> list[Alternative]:
    return [Alternative(sku_id=k, brand=spoken_name(cat, k), score=0.9) for k in sku_ids]


def _answer(cat: Catalogue, options: list[Alternative], answer: str, **line: object) -> ClarifyResult:
    # The line's own words are neutral, so an answer is never taken for a repeat of what was first said.
    asked = OrderLine(raw_text="woh dawai", status="uncertain", **{"qty": 3, **line})
    return clarify(cat, ClarifyRequest(line=asked, answer=answer, options=options))


@needs_real_data
def test_every_brand_can_be_chosen_by_saying_its_name(real_catalogue: Catalogue) -> None:
    cat = real_catalogue
    skus = list(cat.skus.values())
    wrong: list[tuple[str, list[str], str]] = []
    asked = 0
    for sku in skus:
        first = sku.brand.lower().split()[0]
        # The real question is between near names ("Amlong 5 ya Amlong 2.5"); a brand with no sibling gets any other.
        siblings = [s for s in skus if s.sku_id != sku.sku_id and s.brand.lower().split()[0] == first]
        for other in siblings or [next(s for s in skus if s.brand.lower().split()[0] != first)]:
            for pair in ((sku.sku_id, other.sku_id), (other.sku_id, sku.sku_id)):
                options = _offer(cat, *pair)
                for said in {spoken_name(cat, sku.sku_id), sku.brand}:  # the label that is tapped, and the full name
                    asked += 1
                    out = _answer(cat, options, said)
                    if not (out.outcome == "resolved" and out.line and out.line.sku_id == sku.sku_id
                            and out.line.status == "matched" and out.line.qty == 3):
                        wrong.append((said, [o.brand for o in options], out.outcome))
    assert asked >= 2 * len(skus)
    assert not wrong, wrong


@needs_real_data
@pytest.mark.parametrize("brand", ["Amlong 2.5", "Galvus Met 50/500", "Janumet 50/500", "Jalra-M 50/500",
                                   "Human Mixtard 30/70"])
def test_the_five_brands_the_review_named(real_catalogue: Catalogue, brand: str) -> None:
    cat = real_catalogue
    by_brand = {s.brand: s.sku_id for s in cat.skus.values()}
    other = "Amlong 5" if brand.startswith("Amlong") else "Dolo 650"
    options = _offer(cat, by_brand[other], by_brand[brand])
    for said in (brand, brand.lower(), f"{brand} wala", brand.replace("/", " / ")):
        out = _answer(cat, options, said)
        assert out.outcome == "resolved" and out.line and out.line.brand == brand, (said, out)
    with_count = _answer(cat, options, f"{brand} paanch patta", unit="strip")
    assert with_count.outcome == "resolved" and with_count.line and with_count.line.brand == brand
    assert with_count.line.qty == 5


@needs_real_data
def test_a_name_that_ends_in_a_number_and_a_unit_is_not_a_count(real_catalogue: Catalogue) -> None:
    cat = real_catalogue
    by_brand = {s.brand: s.sku_id for s in cat.skus.values()}
    options = _offer(cat, by_brand["Redotil 10 Sachet"], by_brand["Redotil 100"])
    out = _answer(cat, options, "Redotil 10 Sachet")
    assert out.outcome == "resolved" and out.line and out.line.brand == "Redotil 10 Sachet"
    assert out.line.qty == 3  # "10 Sachet" is the name, not ten sachets
    held_unit = _answer(cat, options, "Redotil 10 Sachet", unit="strip")  # used to ask again for ever
    assert held_unit.outcome == "resolved" and held_unit.line and held_unit.line.qty == 3
    counted = _answer(cat, options, "Redotil 10 Sachet, 5 sachet", unit="sachet")
    assert counted.outcome == "resolved" and counted.line and counted.line.qty == 5


@needs_real_data
@pytest.mark.parametrize("said", ["2.5 patta", "Amlong 2.5-10", "Amlong 2.5 10-12 patta",
                                  "Amlong 2.5 -5 patta", "Amlong 2.5 5 ya 10 patta", "Amlong 2.5 1,000 patta"])
def test_an_unclear_count_beside_the_name_still_asks_again(real_catalogue: Catalogue, said: str) -> None:
    cat = real_catalogue
    by_brand = {s.brand: s.sku_id for s in cat.skus.values()}
    out = _answer(cat, _offer(cat, by_brand["Amlong 5"], by_brand["Amlong 2.5"]), said, unit="strip")
    assert out.outcome == "ask", (said, out)


@needs_real_data
def test_the_name_and_a_bare_unit_picks_it_and_keeps_the_count(real_catalogue: Catalogue) -> None:
    cat = real_catalogue
    by_brand = {s.brand: s.sku_id for s in cat.skus.values()}
    out = _answer(cat, _offer(cat, by_brand["Amlong 5"], by_brand["Amlong 2.5"]), "Amlong 2.5 patta", unit="strip")
    assert out.outcome == "resolved" and out.line
    assert (out.line.brand, out.line.qty) == ("Amlong 2.5", 3)  # never two and a half strips, never two


@pytest.fixture()
def dolo(real_catalogue: Catalogue) -> OrderLine:
    from app.parsing import rule_based_lines

    line = real_catalogue.validate_line(rule_based_lines("dolo 10 patta").lines[0])
    assert line.status != "matched"
    return line


def _ask_dolo(cat: Catalogue, line: OrderLine, answer: str) -> ClarifyResult:
    first = clarify(cat, ClarifyRequest(line=line))
    assert [o.brand for o in first.options][:2] == ["Dolo 650", "Dolo 500"]
    return clarify(cat, ClarifyRequest(line=line, answer=answer, options=first.options))


@needs_real_data
@pytest.mark.parametrize("answer", ["650 nahi", "pehla 20 goli"])
def test_these_answers_still_ask_again(real_catalogue: Catalogue, dolo: OrderLine, answer: str) -> None:
    assert _ask_dolo(real_catalogue, dolo, answer).outcome == "ask"


@needs_real_data
@pytest.mark.parametrize(("answer", "brand", "qty"), [
    ("650", "Dolo 650", 10), ("pehla", "Dolo 650", 10), ("doosra", "Dolo 500", 10),
    ("650 wala paanch patta", "Dolo 650", 5), ("500 nahi 650", "Dolo 650", 10), ("Dolo 650", "Dolo 650", 10),
])
def test_these_answers_still_pick(real_catalogue: Catalogue, dolo: OrderLine, answer: str, brand: str,
                                  qty: int) -> None:
    out = _ask_dolo(real_catalogue, dolo, answer)
    assert out.outcome == "resolved" and out.line, out
    assert (out.line.brand, out.line.qty, out.line.status) == (brand, qty, "matched")


# ----------------------------------------------------------------------------- 2: an unreadable state file

def _valid_state() -> dict[str, dict[str, object]]:
    state: dict[str, dict[str, object]] = {name: {"list": [], "map": {}} for name in COLLECTIONS}
    state["orders"]["list"] = [{"order_id": "o1", "chemist_id": "c1"}]
    return state


def _set_aside(path: Path) -> list[Path]:
    return sorted(path.parent.glob(path.name + ".corrupt-*"))


_LATER_COLLECTION_BAD = json.dumps({**_valid_state(), "ledger": {"list": "oops"}}).encode()


@pytest.mark.parametrize("bad", [
    b"",  # zero bytes
    b'{"orders": {"list": [{"order_id": "o1"',  # cut short while writing
    b"null",
    b"[]",
    json.dumps({**_valid_state(), "orders": [{"order_id": "o1"}]}).encode(),  # a collection that is a list
    _LATER_COLLECTION_BAD,  # the first collections are fine, a later one is not: nothing is half loaded
    b"\xff\xfe\x00",  # not text at all
    b"[" * 100_000,  # nested too deeply to parse
], ids=["empty", "truncated", "null", "list", "collection-is-a-list", "later-collection-bad", "not-text", "too-deep"])
def test_an_unreadable_state_file_is_set_aside_and_the_store_starts_empty(tmp_path: Path, bad: bytes,
                                                                          caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(bad)
    with caplog.at_level(logging.WARNING, logger="earlyrx.store"):
        store = LocalStore(path)
    assert all(store._list(name) == [] for name in COLLECTIONS)
    assert all(store._maps[name] == {} for name in COLLECTIONS)
    kept = _set_aside(path)
    assert len(kept) == 1 and kept[0].read_bytes() == bad  # nothing is lost
    assert not path.exists()
    assert len([r for r in caplog.records if r.name == "earlyrx.store"]) == 1

    store.add_order({"order_id": "o2"})  # the store works, and writing does not touch the copy that was kept
    assert [o["order_id"] for o in LocalStore(path).list_orders()] == ["o2"]
    assert _set_aside(path) == kept and kept[0].read_bytes() == bad


def test_a_state_file_saved_with_a_byte_order_mark_loads(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    written = b"\xef\xbb\xbf" + json.dumps(_valid_state()).encode()
    path.write_bytes(written)
    store = LocalStore(path)
    assert [o["order_id"] for o in store.list_orders()] == ["o1"]
    assert path.read_bytes() == written and _set_aside(path) == []


def test_a_valid_state_file_loads_untouched(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "state.json"
    written = json.dumps(_valid_state()).encode()
    path.write_bytes(written)
    with caplog.at_level(logging.WARNING, logger="earlyrx.store"):
        store = LocalStore(path)
    assert [o["order_id"] for o in store.list_orders()] == ["o1"]
    assert path.read_bytes() == written and _set_aside(path) == []
    assert not caplog.records


def test_a_missing_state_file_is_an_empty_store(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    assert LocalStore(path).list_orders() == []
    assert not path.exists() and _set_aside(path) == []


def test_the_store_still_starts_when_the_file_cannot_be_moved_aside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                    caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(b"null")

    def refuse(self: Path, target: object) -> Path:
        raise PermissionError("read-only folder")

    monkeypatch.setattr(Path, "rename", refuse)
    with caplog.at_level(logging.WARNING, logger="earlyrx.store"):
        store = LocalStore(path)
    assert store.list_orders() == []
    assert path.read_bytes() == b"null" and _set_aside(path) == []
    assert len(caplog.records) == 1 and caplog.records[0].levelno == logging.ERROR


def test_two_bad_starts_keep_two_copies(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    for bad in (b"first", b"second"):
        path.write_bytes(bad)
        LocalStore(path)
    assert sorted(p.read_bytes() for p in _set_aside(path)) == [b"first", b"second"]
