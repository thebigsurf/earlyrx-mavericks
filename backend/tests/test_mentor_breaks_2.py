"""Second round of a mentor talking to the offline reader like a busy chemist (about 570 tries on the fixed build).
Each case showed a wrong line in green or lost an ordered line. Expected: only what was said goes out green; anything
unsure is held for the clerk, never guessed."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.catalogue import Catalogue
from app.parsing import _flag_twice, offline_text_read
from tests.conftest import needs_real_data


def _green(cat: Catalogue, text: str) -> list[tuple[str | None, int]]:
    out = offline_text_read(text, cat)
    lines = _flag_twice([cat.validate_line(ln) for ln in out.lines])  # as parse_order does
    return sorted((v.brand, v.qty) for v in lines if v.status == "matched")


def _all(cat: Catalogue, text: str) -> list[str | None]:
    out = offline_text_read(text, cat)
    return sorted((v.brand or "") for v in (cat.validate_line(ln) for ln in out.lines))


D, P = ("Dolo 650", 10), ("Pan 40", 5)

CASES = [
    # Number words a counter says: Hindi 13 to 99, English compounds; "saath" is "with" unless a unit follows.
    ("Dolo 650 chaudah patta", [("Dolo 650", 14)]),
    ("ORS pachis sachet", [("ORS Sachet (WHO formula)", 25)]),
    ("डोलो 650 चौदह पत्ता", [("Dolo 650", 14)]),
    ("Dolo 650 twenty five strips", [("Dolo 650", 25)]),
    ("Dolo 650 a hundred and twenty strips", [("Dolo 650", 120)]),
    ("Augmentin six twenty five das patta", [("Augmentin 625 Duo", 10)]),
    ("Pan 40 ke saath Dolo 650 das patta", [D]),
    # A correction that names the item shorter keeps the item: still Dolo 650, now 5, no question.
    ("Dolo 650 das patta, Pan 40 paanch patta, nahi, Dolo paanch karo", [("Dolo 650", 5), P]),
    # "hatana mat": nothing taken back, and the "Dolo" that points back is not a new line.
    ("Dolo 650 das patta, Dolo hatana mat", [D]),
    ("Dolo 650 das patta, Pan 40 teen patta, Dolo hatana", [("Pan 40", 3)]),
    # Devanagari "दो" is "give", not 2.
    ("पैन 40 भेज दो", []),
    ("डोलो 650 दे दो", []),
    ("डोलो 650 हटा दो", []),
    ("डोलो 650 दस पत्ते, पैन 40 रहने दो", [D]),
    # A cancel said before the product is about that product.
    ("Dolo 650 das patta, cancel Pan 40", [D]),
    ("Dolo 650 das patta, Pan 40 paanch patta, cancel Combiflam", [D, P]),
    ("Dolo 650 das patta, hatao Combiflam, Pan 40 paanch patta", [D, P]),
    ("Dolo 650 das patta, don't send Crocin 650", [D]),
    ("Dolo 650 das patta, mat bhejo Crocin, Pan 40 paanch", [D, P]),
    ("Dolo 650 das patta, skip Crocin this time", [D]),
    ("Dolo 650 das patta, nahi chahiye Crocin", [D]),
    # A cancel about something else takes nothing back.
    ("Dolo 650 das patta, Pan 40 paanch patta, raat ko mat bhejna, subah bhejna", [D, P]),
    ("Dolo 650 das patta, Pan 40 paanch patta, bill mat bhejna abhi", [D, P]),
    ("Dolo 650 das patta, Pan 40 paanch patta, short expiry mat bhejna", [D, P]),
    ("Dolo 650 das patta, Pan 40 paanch patta, remove the old stock", [D, P]),
    ("Dolo 650 das patta, Pan 40 paanch patta, skip karna mat", [D, P]),
    # A cancel after "wait" or "sorry" stays a cancel.
    ("Dolo 650 das patta, ruko, cancel karo Dolo 650, Pan 40 paanch patta", [P]),
    ("Dolo 650 das patta, sorry, hatao Dolo 650", []),
    # "both" and two named items.
    ("Dolo 650 das patta, Pan 40 paanch, dono cancel", []),
    ("Dolo 650 das patta, Pan 40 paanch patta, Combiflam teen patta, Dolo aur Pan hata do", [("Combiflam", 3)]),
    # Ran out: send N.
    ("Crocin 650 khatam hai, paanch patta bhej do", [("Crocin 650", 5)]),
    ("Dolo 650 short hai, das patta bhejo", [D]),
    ("Dolo 650 out of stock, send 10 strips", [D]),
    ("Dolo 650 das patta, Crocin 650 khatam ho gaya, paanch patta bhejo", [D, ("Crocin 650", 5)]),
    # "teen nahi chaar".
    ("Dolo 650 teen nahi chaar patta", [("Dolo 650", 4)]),
    ("Dolo 650 teen patta nahi chaar patta", [("Dolo 650", 4)]),
    ("Crocin 650 chhe patta, nahi, aath", [("Crocin 650", 8)]),
    ("Dolo 650 das patta, are nahi yaar, bees kar do", [("Dolo 650", 20)]),
    # "nahi 500" is a strength, never 500 strips.
    ("Dolo 650 das patta, nahi 500", [("Dolo 500", 10)]),
    ("Azithral 500 teen patta, nahi 250", [("Azithral 250", 3)]),
    ("Allegra 120 do patta, nahi 180", [("Allegra 180", 2)]),
    ("Pan 40 das patta nahi D", [("Pan-D", 10)]),
    # A number that is a price, a day, a shop number or a total is not a count.
    ("Dolo 650 tees rupaye wala das patta", [D]),
    ("Combiflam, jo 35 ka aata hai, paanch patta", [("Combiflam", 5)]),
    ("Pan 40, aapka 120 hua, Dolo 650 das patta", [D]),
    ("Dolo 650 das patta, Pan 40, teen din mein bhej dena", [D]),
    ("Dolo 650, saat number dukaan pe bhejna", []),
    ("Dolo 650 das patta, Pan 40, room number 4", [D]),
    ("Dolo 650 das patta aur Pan 40 paanch, matlab total pandrah", [D, P]),
    ("Ecosprin 75 30 din wala pack", []),
    # Set phrases with "ek".
    ("Combiflam, ek kaam karo, Pan 40 das patta bhi bhej do", [("Pan 40", 10)]),
    ("Pan 40, ek baat aur, Dolo 650 das patta", [D]),
    # A strength we don't sell, said before a count, is held.
    ("Ecosprin 175 das patta", []),
    ("Voveran 55 das patta", []),
    # The same item twice is held, even with the same count.
    ("Dolo 650 das patta, Pan 40 paanch, haan Dolo 650 das", [("Pan 40", 5)]),
    ("Pan 40 paanch patta, Pan 40 paanch", []),
    # A carton (peti, case) holds a distributor-set number of boxes, so it is held for a look.
    ("Dolo 650 ek peti", []),
    ("ORS do case", []),
    ("Dolo 650 das patta aur Crocin ek peti", [D]),
    # A line taken back by its place in the order; a place that picks no single line holds them all.
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, pehla wala hata do", [("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, last wala mat bhejo", [D, ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, doosra wala cancel karo", [D]),
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, beech wala hata do", [D]),
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, second one remove", [D]),
    ("Dolo 650 das patta, Pan 40 paanch, Crocin teen, remove the last one", [D, ("Pan 40", 5)]),
    ("Dolo 650 das patta, Pan 40 paanch, beech wala hata do", []),
    ("Dolo 650 one strip, Pan 40 one strip", [("Dolo 650", 1), ("Pan 40", 1)]),
]


@needs_real_data
@pytest.mark.parametrize(("said", "green"), CASES)
def test_only_what_was_said_goes_out_green(real_catalogue: Catalogue, said: str, green: list[tuple[str, int]]) -> None:
    assert _green(real_catalogue, said) == sorted(green), said


REPEAT_CHATTER = [
    "Dolo 650 das patta pichli baar ka bhi pending hai",
    "Dolo 650 das patta, pichli baar wala maal kharab nikla",
    "Pan 40 paanch patta, last time ka kuch return karna hai",
    "Dolo 650 das patta, pichli baar ki tarah late mat karna",
    "Dolo 650 das patta, pichle hafte wala abhi tak nahi aaya",
    "Dolo 650 das patta, pichli baar wali galti mat karna",
    "Crocin 650 last time wala hi dena, paanch patta",
    "same as last time nahi, sirf Dolo 650 das patta",
    "pichli baar wala mat bhejna, Dolo 650 das patta",
    "pichli baar wala order cancel karo",
]


@needs_real_data
@pytest.mark.parametrize("said", REPEAT_CHATTER)
def test_last_time_in_chatter_never_repeats_the_whole_last_order(client: TestClient, said: str) -> None:
    r = client.post("/api/voice/preview", json={"chemist_id": "CH020", "text": said})
    assert r.status_code == 200
    assert not any("last order" in (ln.get("reason") or "") for ln in r.json()["lines"]), said
