"""Offline reader eval: EarlyRx's own rules (no AI) on the transcripts of the 10 bundled order samples.

Run from backend/:   python -m tests.eval_offline [--noise]

The transcripts are the words in each sample (typed lists, or what the voice note says); the offline reader gets
only the text. Scores, per sample and in total:
  * right      : expected lines found with the right product AND count (green or yellow)
  * green      : of those, the ones shown green, needing no check
  * silent     : lines shown green ("matched") that are wrong (must be zero: a wrong line must never look certain)
  * held       : expected lines shown yellow or red for a person to check (safe, but not automatic)
Samples we wrote ourselves; a pilot gives the real number.

With --noise, each transcript is also run with five kinds of counter noise added (a greeting, an aside to a customer,
a remark about last week's bill, a sign-off, "umm" fillers) and the same scores are given for all of them together.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.catalogue import Catalogue  # noqa: E402
from app.parsing import offline_text_read  # noqa: E402

SAMPLES = BACKEND.parent / "data" / "samples"


def _expected(path: Path) -> tuple[str, list[tuple[str, int]]]:
    j = json.loads(path.read_text(encoding="utf-8"))
    lines = [(ln["sku_id"], int(ln["qty"])) for ln in j.get("lines", []) if ln.get("sku_id")]
    return j.get("transcript", ""), lines


def score(catalogue: Catalogue, paths: Iterable[Path], noise: Callable[[str], str] | None = None) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(paths):
        text, want = _expected(path)
        out = offline_text_read(noise(text) if noise else text, catalogue)
        got = [catalogue.validate_line(ln) for ln in out.lines]
        # Match each expected occurrence once. A duplicate green line is a silent error, even if the first is right.
        remaining = Counter(want)
        right = green = 0
        silent = []
        for ln in sorted(got, key=lambda line: line.status != "matched"):
            key = (ln.sku_id, ln.qty)
            if remaining[key]:
                remaining[key] -= 1
                right += 1
                green += int(ln.status == "matched")
            elif ln.status == "matched":
                silent.append(f"{ln.brand} {ln.qty}")
        rows.append({"sample": path.name.split(".")[0], "expected": len(want), "right": right, "green": green, "silent": silent,
                     "held": sum(1 for ln in got if ln.status != "matched")})
    return rows


_DEV = re.compile(r"[ऀ-ॿ]")


def _first_break(text: str) -> int:
    hits = [i for i in (text.find(","), text.find("\n"), text.find("।"), text.find(".")) if i > 0]
    return min(hits) + 1 if hits else len(text)


def _variants(text: str) -> dict[str, str]:
    dev = bool(_DEV.search(text))
    greet, aside, bill, bye, umm = (
        ("हाँ भैया नमस्ते, ", " अरे रुको एक मिनट, ", " और पिछले हफ्ते वाला बिल अभी तक नहीं आया।", " चलो रखता हूँ।", " अं,")
        if dev else
        ("haan bhaiya namaste, ", " arre ruko ek minute, ", " aur pichle hafte wala bill abhi tak nahi aaya.",
         " chalo rakhta hoon, kal baat karte hain.", " umm,"))
    cut = _first_break(text)
    return {
        "greeting": greet + text,
        "aside": text[:cut] + aside + text[cut:],
        "bill": text + bill,
        "sign-off": text + bye,
        "fillers": re.sub(r"([,\n])", r"\1" + umm, text),
    }


def noisy(catalogue: Catalogue, paths: Iterable[Path]) -> dict[str, tuple[int, int, int, int]]:
    """Per kind of noise: (right, green, silent, expected) over all samples."""
    out: dict[str, tuple[int, int, int, int]] = {}
    paths = sorted(paths)
    for kind in ("greeting", "aside", "bill", "sign-off", "fillers"):
        rows = score(catalogue, paths, noise=lambda t, k=kind: _variants(t)[k])
        out[kind] = (sum(r["right"] for r in rows), sum(r["green"] for r in rows),
                     sum(len(r["silent"]) for r in rows), sum(r["expected"] for r in rows))
    return out


def main() -> int:
    from app.store import Reference

    catalogue = Catalogue(Reference.load(BACKEND.parent / "data").catalogue)
    rows = score(catalogue, SAMPLES.glob("order_*.expected.json"))
    for r in rows:
        print(f"{r['sample']}: {r['right']}/{r['expected']} right ({r['green']} green), {r['held']} held, "
              f"silent errors: {r['silent'] or 0}")
    exp = sum(r["expected"] for r in rows)
    right = sum(r["right"] for r in rows)
    green = sum(r["green"] for r in rows)
    silent = sum(len(r["silent"]) for r in rows)
    print(f"TOTAL: {right}/{exp} lines right ({right / exp:.0%}), {green} of them green; {silent} silent errors; "
          f"{len(rows)} samples")
    if "--noise" in sys.argv:
        tot = [0, 0, 0, 0]
        for kind, (right, green, silent, exp) in noisy(catalogue, SAMPLES.glob("order_*.expected.json")).items():
            print(f"  with {kind}: {right}/{exp} right, {green} green, {silent} silent errors")
            tot = [a + b for a, b in zip(tot, (right, green, silent, exp))]
        print(f"NOISE TOTAL: {tot[0]}/{tot[3]} lines right ({tot[0] / tot[3]:.0%}), {tot[1]} green; {tot[2]} silent errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
