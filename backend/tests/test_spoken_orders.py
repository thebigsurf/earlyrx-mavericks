"""Spoken orders as speech recognition gives them: fillers, number words, Marathi, corrections and take-backs.

Each case is (what was said, [(brand prefix, quantity)]). The offline reader must get every one right, because it is
what runs on stage with no network and no Gemini key.
"""

from __future__ import annotations

import pytest

from app.catalogue import Catalogue
from app.order_reader import read_spoken_order
from app.store import Reference
from tests.conftest import REAL_DATA

CASES = [
("Dolo 650 das patta, ORS paanch",[("Dolo 650",10),("ORS",5)]),
("dolo 650 ke 10 patte aur ors ke 5 packet bhej dena",[("Dolo 650",10),("ORS",5)]),
("bhaiya Dolo 650 das patta bhejo, aur Electral bees packet",[("Dolo 650",10),("Electral",20)]),
("Crocin 650 5 strip Azithral 500 3 strip",[("Crocin 650",5),("Azithral 500",3)]),
("Dolo 650 das patta nahi nahi bees patta",[("Dolo 650",20)]),
("Dolo 650 10 strip, sorry 15 strip",[("Dolo 650",15)]),
("Azithral 500 teen patta, Augmentin 625 do patta",[("Azithral 500",3),("Augmentin 625",2)]),
("send 10 strips of Dolo 650 and 5 ORS",[("Dolo 650",10),("ORS",5)]),
("I need Calpol 500 twenty strips, Sporlac ten sachets",[("Calpol 500",20),("Sporlac",10)]),
("डोलो 650 दस पत्ते, ओआरएस पांच पैकेट",[("Dolo 650",10),("ORS",5)]),
("डोलो 650 दहा पट्ट्या, ORS पाच",[("Dolo 650",10),("ORS",5)]),
("Dolo saadhe chhe sau das patta",[("Dolo 650",10)]),
("dolo six fifty ten strips",[("Dolo 650",10)]),
("um uh Dolo 650 umm das patta haan aur ORS",[("Dolo 650",10),("ORS",None)]),
("Montair LC 5 patta Levocet M 10 patta",[("Montair-LC",5),("Levocet-M",10)]),
("ondem 4 mg 2 patta, norflox tz 3 patta",[("Ondem",2),("Norflox-TZ",3)]),
("Dolo 650 ek dabba",[("Dolo 650",1)]),
("Benadryl 2 bottle",[("Benadryl",2)]),
("azithral 500 3",[("Azithral 500",3)]),
# a count said as a word right before a unit is never the strength ("zinc bees patta" is 20 strips of Zinc 20 mg)
("zinc bees patta aur ORS pachaas",[("Zinc Dispersible",20),("ORS",50)]),
("Dolo 650 das patta, zinc bees patta",[("Dolo 650",10),("Zinc Dispersible",20)]),
# brands spelled by ear from hi-IN speech
("ज़िंक बीस पत्ता",[("Zinc Dispersible",20)]),
("जिंक दस पत्ता",[("Zinc Dispersible",10)]),
("नॉरफ्लॉक्स दस पत्ता",[("Norflox",10)]),
("ग्लाइकोमेट 500 दो पत्ता",[("Glycomet 500",2)]),
("एज़ी 500 तीन पत्ता",[("Azee 500",3)]),
("10 Dolo 650",[("Dolo 650",10)]),
("pan 40 das patta",[("Pan 40",10)]),
("dolo 650 das patta pan d paanch patta",[("Dolo 650",10),("Pan-D",5)]),
("Dolo 650, 10 strips. Crocin advance, 5 strips. ORS, 20 sachets. Electral, 10.",[("Dolo 650",10),("Crocin Advance",5),("ORS",20),("Electral",10)]),
("dolo paanch sau 10 patta",[("Dolo 500",10)]),
("crocin chhe sau pachas",[("Crocin 650",None)]),
("das Dolo 650",[("Dolo 650",10)]),
("Azithral 500 teen",[("Azithral 500",3)]),
("ek ORS",[("ORS",1)]),
("Dolo 650 das patta, Crocin 650 paanch patta, Crocin mat bhejo",[("Dolo 650",10)]),
("Dolo 500 nahi nahi Dolo 650 das patta",[("Dolo 650",10)]),
("Dolo 650 das patta aur ORS paanch, aur haan Electral teen dabba",[("Dolo 650",10),("ORS",5),("Electral",3)]),
("ORS ke bees packet, Dolo 650 ke das patte, Zinc ke paanch",[("ORS",20),("Dolo 650",10),("Zinc",5)]),
("Dolo 650 das patta. Pichli baar Crocin nahi aaya tha",[("Dolo 650",10)]),
# off-script phrasings a mentor tried: a strength said after a name is never the count, and a lone "nahi" corrects
("Paracetamol 650 das strip",[("Paracetamol",10)]),
("Crocin advance 650 do dabba aur Vicks action 500 das patta",[("Crocin Advance",2),("Vicks Action",10)]),
("Dolo 650 paanch patta nahi teen",[("Dolo 650",3)]),
("Bhaiya do patta Dolo 650 aur ek Azithral 500, kal tak",[("Dolo 650",2),("Azithral 500",1)]),
("Limcee 20 strip, Allegra 120 5 strip",[("Limcee",20),("Allegra 120",5)]),
]


@pytest.fixture(scope="module")
def cat() -> Catalogue:
    return Catalogue(Reference.load(REAL_DATA).catalogue)


@pytest.mark.parametrize(("said", "expected"), CASES, ids=[c[0][:40] for c in CASES])
def test_spoken_order(cat: Catalogue, said: str, expected: list[tuple[str, int | None]]) -> None:
    lines = [cat.validate_line(ml) for ml in read_spoken_order(said, cat).lines]
    got = [((ln.brand or ""), ln.qty) for ln in lines]
    assert len(got) == len(expected), got
    for (brand, qty), (want, want_qty) in zip(got, expected, strict=True):
        assert brand.lower().startswith(want.lower()), got
        if want_qty is not None:
            assert qty == want_qty, got


def test_not_available_and_takeback_are_reported(cat: Catalogue) -> None:
    out = read_spoken_order("Dolo 650 das patta. Pichli baar Crocin nahi aaya tha", cat)
    assert out.not_available == ["crocin"]
    out = read_spoken_order("Dolo 650 das patta, Crocin 650 paanch patta, Crocin mat bhejo", cat)
    assert "crocin" in out.struck_out and len(out.lines) == 1


def test_language_and_no_invented_items(cat: Catalogue) -> None:
    assert read_spoken_order("डोलो 650 दहा पट्ट्या", cat).language == "mr"
    assert read_spoken_order("dolo 650 das patta", cat).language == "hi"
    assert read_spoken_order("send ten strips of dolo 650", cat).language == "en"
    assert read_spoken_order("um haan bhaiya send please", cat).lines == []
    assert read_spoken_order("aaj mausam accha hai", cat).lines == []


def test_offline_parse_uses_the_reader(client) -> None:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH001", "text": "bhaiya Dolo 650 das patta nahi nahi bees patta"})
    assert r.status_code == 200, r.text
    lines = r.json()["lines"]
    assert [(ln["brand"], ln["qty"]) for ln in lines] == [("Dolo 650", 20)]


def test_strength_not_sold_is_left_for_the_clerk(cat: Catalogue) -> None:
    # Crocin Advance is sold only as 500 mg, so "Crocin Advance 650" must not pass as a sure line.
    line = cat.validate_line(read_spoken_order("Crocin advance 650 do dabba", cat).lines[0])
    assert line.qty == 2 and line.status != "matched"
    line = cat.validate_line(read_spoken_order("Dolo 650 das patta", cat).lines[0])
    assert line.status == "matched"
