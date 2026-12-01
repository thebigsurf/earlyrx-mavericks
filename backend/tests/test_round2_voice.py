"""Round 2 keyless voice path: number idioms, read-back, yes/no/correction replies, the count question, same-family
options, strength and form checks, and the second reader that runs beside Gemini."""

from __future__ import annotations

import pytest

from app.catalogue import Catalogue
from app.checks import part_count, rules_reading, second_reader, strength_and_form
from app.models import OrderLine
from app.order_reader import read_spoken_order
from app.readback import count_words, number_words, read_back
from app.reply import ReplyRequest, understand
from app.store import Reference
from app.talkback import ClarifyRequest, clarify, options_for
from tests.conftest import REAL_DATA


@pytest.fixture(scope="module")
def cat() -> Catalogue:
    return Catalogue(Reference.load(REAL_DATA).catalogue)


def _lines(cat: Catalogue, said: str) -> list[OrderLine]:
    lines, _said = rules_reading(cat, said)
    out = read_spoken_order(said, cat)
    return [strength_and_form(cat, part_count(ln, ml._qty_said)) for ln, ml in zip(lines, out.lines)]


# ------------------------------------------------------------------ number idioms

@pytest.mark.parametrize("said,qty,part", [
    ("ORS ek darjan", 12, None),
    ("ORS darjan", 12, None),
    ("ORS do darjan", 24, None),
    ("ORS dhai darjan", 30, None),
    ("ORS paune do darjan", 21, None),
    ("ओआरएस डेढ़ दर्जन", 18, None),
    ("Dolo 650 dedh dabba", 2, 1.5),
    ("Dolo 650 dhai patta", 3, 2.5),
    ("Calpol 500 sava do patta", 3, 2.25),
    ("Azithral 500 paune teen patta", 3, 2.75),
    ("Azithral 500 saadhe teen patta", 4, 3.5),
    ("Dolo saadhe chhe sau das patta", 10, None),  # 650 is the strength, not a part count
])
def test_number_idioms(cat: Catalogue, said: str, qty: int, part: float | None) -> None:
    out = read_spoken_order(said, cat)
    assert len(out.lines) == 1
    assert out.lines[0].qty == qty
    assert out.lines[0]._qty_said == part
    assert out.unplaced == []


@pytest.mark.parametrize("said,unit", [
    ("क्रोसिन एक बॉक्स", "box"), ("डोलो 650 दो पट्टी", "strip"), ("बेनाड्रिल एक बोतल", "bottle"),
    ("बेनाड्रिल एक बाटली", "bottle"), ("ओआरएस पांच पैकेट", "sachet"), ("डोलो 650 एक डब्बा", "box"),
])
def test_devanagari_units(cat: Catalogue, said: str, unit: str) -> None:
    out = read_spoken_order(said, cat)
    assert out.lines and out.lines[0].unit == unit
    assert out.unplaced == []


def test_part_count_is_asked_not_rounded_silently(cat: Catalogue) -> None:
    (line,) = _lines(cat, "Dolo 650 dedh dabba")
    assert line.status == "uncertain"
    assert line.qty_said == 1.5
    assert "whole packs" in (line.reason or "")


# ------------------------------------------------------------------ pharmacy checks

def test_syrup_ordered_as_strips_is_asked(cat: Catalogue) -> None:
    (line,) = _lines(cat, "Benadryl tablet do patta")
    assert line.status == "uncertain"
    assert "form" in (line.reason or "")


def test_strength_not_on_the_item_is_asked(cat: Catalogue) -> None:
    sku = next(s for s in cat.skus.values() if s.brand == "Dolo 650")
    line = OrderLine(raw_text="dolo 1000", sku_id=sku.sku_id, brand=sku.brand, strength=sku.strength, form=sku.form,
                     molecule=sku.molecule, qty=2, unit="strip", confidence=0.9, status="matched")
    checked = strength_and_form(cat, line)
    assert checked.status == "uncertain"
    assert "1000" in (checked.reason or "")


def test_clear_lines_stay_clear(cat: Catalogue) -> None:
    lines = _lines(cat, "Dolo 650 das patta, ORS paanch")
    assert [ln.status for ln in lines] == ["matched", "matched"]


# ------------------------------------------------------------------ options stay in the family

def test_crocin_options_are_only_crocin(cat: Catalogue) -> None:
    for said in ("Crocin ek box", "क्रोसिन एक बॉक्स"):
        line = next(ln for ln in _lines(cat, said))
        names = [o.brand for o in options_for(cat, line)]
        assert len(names) >= 2
        assert all(n.startswith("Crocin") for n in names), names


def test_brand_and_strength_said_offers_no_other_brand(cat: Catalogue) -> None:
    (line,) = _lines(cat, "Dolo 650 das patta")
    uncertain = line.model_copy(update={"status": "uncertain"})
    names = [o.brand for o in options_for(cat, uncertain)]
    assert names == ["Dolo 650"]


# ------------------------------------------------------------------ clarify: repeat, silence, count question

@pytest.mark.parametrize("answer", ["", "   ", "umm", "samajh nahi aaya", "समझ नहीं आया", "phir se boliye"])
def test_clarify_repeats_and_never_takes_silence_as_an_answer(cat: Catalogue, answer: str) -> None:
    line = next(ln for ln in _lines(cat, "Crocin ek box"))
    first = clarify(cat, ClarifyRequest(line=line))
    again = clarify(cat, ClarifyRequest(line=line, answer=answer, options=first.options))
    assert again.outcome == "ask"
    assert first.question in again.question


def test_clarify_advance_wala(cat: Catalogue) -> None:
    line = next(ln for ln in _lines(cat, "Crocin ek box"))
    first = clarify(cat, ClarifyRequest(line=line))
    done = clarify(cat, ClarifyRequest(line=line, answer="advance wala", options=first.options))
    assert done.outcome == "resolved" and done.line and done.line.brand == "Crocin Advance"


@pytest.mark.parametrize("answer,qty", [("do", 2), ("ek", 1), ("2", 2), ("doosra", 2), ("pehla", 1)])
def test_count_question(cat: Catalogue, answer: str, qty: int) -> None:
    (line,) = _lines(cat, "Dolo 650 dedh dabba")
    ask = clarify(cat, ClarifyRequest(line=line))
    assert ask.outcome == "ask" and "ek ya do" in ask.question
    done = clarify(cat, ClarifyRequest(line=line, answer=answer))
    assert done.outcome == "resolved" and done.line is not None
    assert done.line.qty == qty and done.line.qty_said is None and done.line.status == "matched"


def test_count_question_ignores_plain_haan_and_silence(cat: Catalogue) -> None:
    (line,) = _lines(cat, "Dolo 650 dedh dabba")
    for answer in ("haan", "", "umm"):
        assert clarify(cat, ClarifyRequest(line=line, answer=answer)).outcome == "ask"


def test_item_then_count(cat: Catalogue) -> None:
    (line,) = _lines(cat, "Crocin dedh dabba")
    first = clarify(cat, ClarifyRequest(line=line))
    assert len(first.options) >= 2  # the item first
    picked = clarify(cat, ClarifyRequest(line=line, answer="advance wala", options=first.options))
    assert picked.line is not None and picked.line.status == "uncertain"  # the count is still open
    count = clarify(cat, ClarifyRequest(line=picked.line))
    assert "dedh dabba" in count.question


# ------------------------------------------------------------------ read-back

def test_read_back_in_spoken_words(cat: Catalogue) -> None:
    lines = _lines(cat, "Dolo 650 das patta, ORS paanch")
    assert read_back(lines, "hi", cat) == "Aapka order: Dolo 650, das patte. ORS Sachet, paanch packet. " \
                                          "Bhej doon? Haan ya nahi boliye."
    assert "दहा पट्ट्या" in read_back(lines, "mr", cat)
    assert "ten strips" in read_back(lines, "en", cat)


def test_read_back_names_unclear_lines_and_does_not_ask_to_send(cat: Catalogue) -> None:
    lines = _lines(cat, "Dolo 650 das patta, Crocin ek box")
    text = read_back(lines, "hi", cat)
    assert "Crocin: abhi pakka nahi" in text
    assert "Bhej doon" not in text


def test_number_words() -> None:
    assert number_words(10, "hi") == "das"
    assert number_words(12, "mr") == "बारा"
    assert number_words(23, "en") == "twenty three"
    assert number_words(137, "hi") == "137"
    assert count_words(1, "box", "hi") == "ek dabba"
    assert count_words(2, "box", "hi") == "do dabbe"


def test_preview_returns_read_back(client) -> None:
    res = client.post("/api/voice/preview", json={"chemist_id": "CH002", "text": "Dolo 650 das patta, ORS paanch"})
    assert res.status_code == 200
    assert res.json()["readback"].startswith("Aapka order: Dolo 650, das patte.")


def test_readback_endpoint(client) -> None:
    lines = client.post("/api/voice/preview", json={"chemist_id": "CH002", "text": "Dolo 650 das patta"}).json()["lines"]
    res = client.post("/api/voice/readback", json={"lines": lines, "lang": "en"})
    assert res.status_code == 200 and "ten strips" in res.json()["text"]


# ------------------------------------------------------------------ replies to the read-back

@pytest.mark.parametrize("text,intent", [
    ("haan", "yes"), ("हाँ", "yes"), ("haan bhej do", "yes"), ("ho", "yes"), ("theek hai", "yes"), ("yes", "yes"),
    ("nahi", "no"), ("mat bhejo", "no"), ("नहीं", "no"), ("ruko", "no"),
    ("galat hai", "wrong"), ("गलत है", "wrong"),
    ("samajh nahi aaya", "repeat"), ("phir se", "repeat"), ("समझ नहीं आया", "repeat"), ("kya?", "repeat"),
    ("", "none"), ("   ", "none"), ("umm", "none"), ("...", "none"), ("haan nahi", "none"), ("ek minute", "none"),
])
def test_reply_intents(cat: Catalogue, text: str, intent: str) -> None:
    lines = _lines(cat, "Dolo 650 das patta, ORS paanch")
    assert understand(cat, ReplyRequest(text=text, lines=lines)).intent == intent


@pytest.mark.parametrize("text,index,brand,qty", [
    ("ORS paanch nahi, das", 1, "ORS", 10),
    ("ORS 5 nahi 10 packet", 1, "ORS", 10),
    ("ओआरएस पांच नहीं दस", 1, "ORS", 10),
    ("Dolo 650 nahi 500", 0, "Dolo 500", 10),
    ("Dolo das nahi bees", 0, "Dolo 650", 20),
])
def test_reply_corrections_change_one_line(cat: Catalogue, text: str, index: int, brand: str, qty: int) -> None:
    lines = _lines(cat, "Dolo 650 das patta, ORS paanch")
    result = understand(cat, ReplyRequest(text=text, lines=lines))
    assert result.intent == "change" and result.line_index == index and result.line is not None
    assert result.line.brand.startswith(brand) and result.line.qty == qty
    assert "Bhej doon?" in result.reply


def test_reply_change_with_unknown_name_asks_again(cat: Catalogue) -> None:
    lines = _lines(cat, "Dolo 650 das patta, ORS paanch")
    result = understand(cat, ReplyRequest(text="ORS nahi xqzt", lines=lines))
    assert result.intent == "change" and result.line is None


def test_reply_endpoint(client) -> None:
    res = client.post("/api/voice/reply", json={"text": "", "lines": [], "lang": "hi"})
    assert res.status_code == 200 and res.json()["intent"] == "none"


# ------------------------------------------------------------------ second reader (keyed path)

def test_second_reader_flags_a_count_disagreement(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Dolo 650 das patta")
    live = [rules[0].model_copy(update={"qty": 12})]
    (checked,) = second_reader(cat, live, rules, said)
    assert checked.status == "uncertain" and "12 or 10" in (checked.reason or "")


def test_second_reader_flags_an_item_disagreement(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Dolo 650 das patta")
    other = next(s for s in cat.skus.values() if s.brand == "Dolo 500")
    live = [rules[0].model_copy(update={"sku_id": other.sku_id, "brand": other.brand, "strength": other.strength})]
    (checked,) = second_reader(cat, live, rules, said)
    assert checked.status == "uncertain"
    assert checked.alternatives[0].sku_id == rules[0].sku_id


def test_second_reader_keeps_agreeing_lines(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Dolo 650 das patta, ORS paanch")
    checked = second_reader(cat, list(rules), rules, said)
    assert [c.status for c in checked] == ["matched", "matched"]


def test_second_reader_carries_a_part_count(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Dolo 650 dedh dabba")
    live = [rules[0].model_copy(update={"qty": 1, "status": "matched", "reason": None})]
    (checked,) = second_reader(cat, live, rules, said)
    assert checked.status == "uncertain" and checked.qty_said == 1.5


# ------------------------------------------------------------------ benchmark guard

def test_benchmark_score_does_not_drop() -> None:
    from tests.benchmark_orders import run

    result = run(write=False)
    assert result["lines"] >= 0.9
    assert result["orders"] >= 0.88


def test_second_reader_agreement_clears_a_self_doubt(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Dolo 650 das patta")
    doubted = rules[0].model_copy(update={
        "status": "uncertain", "confidence": 0.75,
        "reason": "The reader noted it had to interpret this line; please confirm."})
    (checked,) = second_reader(cat, [doubted], rules, said)
    assert checked.status == "matched"


def test_second_reader_does_not_clear_a_real_doubt(cat: Catalogue) -> None:
    rules, said = rules_reading(cat, "Crocin ek box")
    (checked,) = second_reader(cat, list(rules), rules, said)
    assert checked.status == "uncertain"


def test_marathi_devanagari_reads_back_in_marathi(client) -> None:
    res = client.post("/api/voice/preview", json={"chemist_id": "CH002", "text": "डोलो 650 दहा पट्ट्या, ORS पाच"})
    assert res.json()["language"] == "mr"
    assert res.json()["readback"].startswith("तुमची ऑर्डर:")


def test_count_words_inside_a_model_line_do_not_make_it_unclear(cat: Catalogue) -> None:
    from app.models import ModelOrderLine

    sku = next(s for s in cat.skus.values() if s.brand == "Dolo 650")
    line = cat.validate_line(ModelOrderLine(raw_text="Dolo 650 das patta", sku_id=sku.sku_id, qty=10, unit="strip",
                                            confidence=0.95))
    assert line.status == "matched", line.reason
