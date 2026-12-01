"""Small benchmark for the keyless voice path: realistic spoken orders, as a browser would transcribe them, scored
against the expected reading. Run from backend/:

    python -m tests.benchmark_orders          # prints the score
    python -m tests.benchmark_orders --write  # also writes docs/wispr/BENCHMARK.md

Each expected line is (brand starts with, quantity, "clear" or "ask"). "ask" means EarlyRx must not show the line as
settled: it has to ask the chemist (unclear item, part count, wrong strength or form). A line scores only when the
item, the count and the clear/ask flag are all right. The orders were written by the team to sound like real counter
speech; they are not recordings of real chemists.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.catalogue import Catalogue  # noqa: E402
from app.checks import model_said, part_count, strength_and_form  # noqa: E402
from app.order_reader import read_spoken_order  # noqa: E402
from app.readback import read_back  # noqa: E402
from app.store import Reference  # noqa: E402

REPO = BACKEND.parent
Expected = list[tuple[str, int, str]]


@dataclass(frozen=True)
class Case:
    said: str
    lang: str  # the language the read-back should come out in
    expected: Expected
    note: str = ""


CASES: list[Case] = [
    # Hinglish, as Chrome's hi-IN or en-IN recogniser writes it
    Case("Dolo 650 das patta, ORS paanch, Crocin ek box", "hi",
         [("Dolo 650", 10, "clear"), ("ORS", 5, "clear"), ("Crocin", 1, "ask")], "hero order"),
    Case("bhaiya Dolo 650 das patta bhejo aur Electral bees packet", "hi",
         [("Dolo 650", 10, "clear"), ("Electral", 20, "clear")]),
    Case("Azithral 500 teen patta, Augmentin 625 do patta", "hi",
         [("Azithral 500", 3, "clear"), ("Augmentin 625", 2, "clear")]),
    Case("Dolo 650 das patta nahi nahi bees patta", "hi", [("Dolo 650", 20, "clear")], "self-correction"),
    Case("Calpol 500 pachaas patta aur Crocin mat bhejo", "hi", [("Calpol 500", 50, "clear")], "take-back"),
    Case("Montair LC paanch patta, Levocet M das patta", "hi",
         [("Montair-LC", 5, "clear"), ("Levocet-M", 10, "clear")]),
    Case("um Dolo 650 umm ek darjan patta", "hi", [("Dolo 650", 12, "clear")], "darjan"),
    Case("ORS dhai darjan aur zinc bees patta", "hi",
         [("ORS", 30, "clear"), ("Zinc", 20, "clear")], "dhai darjan; count not strength"),
    Case("Electral paune do darjan", "hi", [("Electral", 21, "clear")], "paune do darjan"),
    Case("Dolo 650 dedh dabba", "hi", [("Dolo 650", 2, "ask")], "part count asked back"),
    Case("Azithral 500 saadhe teen patta", "hi", [("Azithral 500", 4, "ask")], "part count asked back"),
    Case("Calpol 500 sava do patta", "hi", [("Calpol 500", 3, "ask")], "part count asked back"),
    Case("Dolo saadhe chhe sau das patta", "hi", [("Dolo 650", 10, "clear")], "spoken strength"),
    Case("Benadryl tablet do patta", "hi", [("Benadryl", 2, "ask")], "syrup ordered as strips"),
    Case("Dolo syrup ek bottle", "hi", [("Dolo", 1, "ask")], "which syrup strength"),
    # Hindi in Devanagari (hi-IN recogniser)
    Case("डोलो 650 दस पत्ते, ओआरएस पांच पैकेट", "hi", [("Dolo 650", 10, "clear"), ("ORS", 5, "clear")]),
    Case("क्रोसिन एक बॉक्स", "hi", [("Crocin", 1, "ask")], "Devanagari unit, unclear brand"),
    Case("डोलो 650 दो पट्टी, बेनाड्रिल एक बोतल", "hi", [("Dolo 650", 2, "clear"), ("Benadryl", 1, "clear")]),
    Case("ओआरएस डेढ़ दर्जन", "hi", [("ORS", 18, "clear")], "dedh darjan"),
    # Marathi (mr-IN recogniser)
    Case("डोलो 650 दहा पट्ट्या, ORS पाच", "mr", [("Dolo 650", 10, "clear"), ("ORS", 5, "clear")]),
    Case("अझिथ्रल 500 तीन पट्ट्या पाठवा", "mr", [("Azithral 500", 3, "clear")], "Marathi brand spelling"),
    # English (en-IN recogniser)
    Case("send 10 strips of Dolo 650 and 5 ORS", "en", [("Dolo 650", 10, "clear"), ("ORS", 5, "clear")]),
    Case("Calpol 500 twenty strips, Sporlac ten sachets", "en",
         [("Calpol 500", 20, "clear"), ("Sporlac", 10, "clear")]),
    Case("dolo six fifty ten strips", "en", [("Dolo 650", 10, "clear")]),
    Case("Pan 40 fifteen strips and Ondem 4 two strips", "en", [("Pan 40", 15, "clear"), ("Ondem", 2, "clear")]),
    Case("Dolo 1000 do patta", "hi", [("Dolo", 2, "ask")], "strength not on sale"),
]


def read(catalogue: Catalogue, said: str):
    out = read_spoken_order(said, catalogue)
    lines = [strength_and_form(catalogue, part_count(catalogue.validate_line(ml), model_said(ml))) for ml in out.lines]
    return out, lines


def score(catalogue: Catalogue, case: Case) -> tuple[int, int, bool, list[str], str]:
    out, lines = read(catalogue, case.said)
    got = [((ln.brand or ln.raw_text), ln.qty, "clear" if ln.status == "matched" else "ask") for ln in lines]
    right = 0
    problems: list[str] = []
    for i, (brand, qty, flag) in enumerate(case.expected):
        if i >= len(got):
            problems.append(f"missing {brand}")
            continue
        g_brand, g_qty, g_flag = got[i]
        ok_brand = g_brand.lower().startswith(brand.lower())
        if ok_brand and g_qty == qty and g_flag == flag:
            right += 1
        else:
            problems.append(f"expected {brand} x{qty} {flag}, got {g_brand} x{g_qty} {g_flag}")
    if len(got) > len(case.expected):
        problems.append(f"{len(got) - len(case.expected)} extra line(s)")
    whole = right == len(case.expected) and len(got) == len(case.expected)
    lang_ok = out.language == case.lang
    if not lang_ok:
        problems.append(f"read-back language {out.language}, expected {case.lang}")
    return right, len(case.expected), whole and lang_ok, problems, read_back(lines, out.language, catalogue)


def run(write: bool = False) -> dict[str, float]:
    catalogue = Catalogue(Reference.load(REPO / "data").catalogue)
    started = time.perf_counter()
    rows = [(case, *score(catalogue, case)) for case in CASES]
    ms = (time.perf_counter() - started) * 1000 / len(CASES)
    lines_right = sum(r[1] for r in rows)
    lines_total = sum(r[2] for r in rows)
    orders_right = sum(1 for r in rows if r[3])
    asks = [(c, e) for c in CASES for e in c.expected if e[2] == "ask"]
    result = {"orders": orders_right / len(CASES), "lines": lines_right / lines_total, "ms_per_order": ms,
              "orders_right": orders_right, "orders_total": len(CASES), "lines_right": lines_right,
              "lines_total": lines_total, "ask_lines": len(asks)}
    print(f"Orders fully right: {orders_right}/{len(CASES)} ({result['orders']:.0%})")
    print(f"Lines right:        {lines_right}/{lines_total} ({result['lines']:.0%})")
    for case, _r, _t, ok, problems, _rb in rows:
        if not ok:
            print(f"  MISS  {case.said}: {'; '.join(problems)}")
    if write:
        _write(rows, result)
    return result


def _write(rows, result) -> None:
    out = REPO / "docs" / "wispr" / "BENCHMARK.md"
    lines = [
        "# Offline voice benchmark",
        "",
        "What this measures: the keyless path. A spoken order, as the browser's speech recogniser writes it, goes "
        "through the offline rules reader and the pharmacy checks. No Gemini key, no network.",
        "",
        f"- Orders read fully right: **{result['orders_right']} of {result['orders_total']}** "
        f"({result['orders']:.0%})",
        f"- Order lines right (item, count, and clear-or-ask): **{result['lines_right']} of {result['lines_total']}** "
        f"({result['lines']:.0%})",
        f"- Lines that must be asked back, not shown as settled: {result['ask_lines']}",
        f"- Average time per order: {result['ms_per_order']:.0f} ms on a laptop",
        "",
        "Re-run: `cd backend && python -m tests.benchmark_orders --write`. "
        "`tests/test_round2_voice.py` fails if the score drops.",
        "",
        "## How it is scored",
        "",
        "Each order has expected lines: the medicine, the count, and whether EarlyRx should show it as clear or ask "
        "the chemist. A line counts only when all three are right. \"Ask\" is the right answer for an unclear brand "
        "(\"Crocin\" could be three medicines), a part count (\"dedh dabba\" is 1.5 boxes, only whole packs go), a "
        "strength that is not on sale, or a syrup ordered as strips. An order counts when every line is right, no extra "
        "line appears, and the read-back language is right.",
        "",
        "## Honest limits",
        "",
        "- The orders were written by our team to sound like counter speech. They are not recordings of real "
        "chemists, and the expected answers are ours. Real speech will be messier.",
        "- This tests the text after speech recognition. Recognition errors (a brand heard as a different word) are "
        "not measured here; they show up as unclear lines that EarlyRx asks about.",
        "- The catalogue has 160 items. A brand outside it is never guessed; it stays a red line for the clerk.",
        "- With a Gemini key, the model reads the order and these rules read it again as a second reader. Where the "
        "two disagree on an item or a count, the line is asked. That path is not scored here.",
        "- A miss here is in the safe direction when EarlyRx asks about a line it could have shown as clear (for "
        "example a Marathi spelling of a brand it does not know well). A wrong item or count shown as clear is the "
        "miss that matters.",
        "",
        "## Keyed path, checked by hand (30 Nov 2026)",
        "",
        "Four of these orders were sent once through the Gemini path with a key, the rules running as second reader. "
        "The hero order came back with Dolo 650 and ORS clear and Crocin asked; the Marathi order read back in "
        "Marathi with both lines clear; \"dedh dabba\" was asked as a count; \"Benadryl tablet\" was asked. Model "
        "answers vary from run to run, so this is a spot check, not a score.",
        "",
        "## Cases",
        "",
        "| Said | Read back | Result |",
        "| --- | --- | --- |",
    ]
    for case, right, total, ok, problems, rb in rows:
        verdict = "right" if ok else "miss: " + "; ".join(problems)
        note = f" ({case.note})" if case.note else ""
        lines.append(f"| {case.said}{note} | {rb} | {verdict} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    run(write="--write" in sys.argv)
