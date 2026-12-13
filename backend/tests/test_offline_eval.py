"""Guard for tests/eval_offline.py: the offline reader on the 10 sample transcripts never shows a wrong line green."""

from __future__ import annotations

from app.catalogue import Catalogue

from tests.eval_offline import SAMPLES, noisy, score


def test_offline_reader_on_the_sample_transcripts(real_catalogue: Catalogue) -> None:
    rows = score(real_catalogue, SAMPLES.glob("order_*.expected.json"))
    assert len(rows) == 10
    assert [r["silent"] for r in rows if r["silent"]] == []  # a wrong line must never look certain
    expected = sum(r["expected"] for r in rows)
    right = sum(r["right"] for r in rows)
    assert expected == 55 and right == expected, rows


def test_a_struck_out_item_is_never_ordered(real_catalogue: Catalogue) -> None:
    from app.order_reader import read_spoken_order

    out = read_spoken_order("Limcee   10\n[struck out] Avil 25   5", real_catalogue)
    assert out.struck_out == ["Avil 25"]
    assert [(real_catalogue.validate_line(ln).brand, ln.qty) for ln in out.lines] == [("Limcee 500", 10)]
    out = read_spoken_order("Dolo 650 das patta, ~~Avil 25 5~~", real_catalogue)
    assert out.struck_out == ["Avil 25"] and len(out.lines) == 1


def test_a_count_said_before_a_unit_is_not_the_strength(real_catalogue: Catalogue) -> None:
    from app.order_reader import read_spoken_order

    out = read_spoken_order("setzin 10 patte", real_catalogue)
    assert [(real_catalogue.validate_line(ln).brand, ln.qty) for ln in out.lines] == [("Cetzine", 10)]
    out = read_spoken_order("ondem 4 10 patte", real_catalogue)
    assert [(real_catalogue.validate_line(ln).brand, ln.qty) for ln in out.lines] == [("Ondem 4", 10)]


def test_counter_noise_changes_nothing(real_catalogue: Catalogue) -> None:
    """A greeting, an aside to a customer, last week's bill, a sign-off and fillers: same lines, none wrong and green."""
    for kind, (right, _green, silent, expected) in noisy(real_catalogue, SAMPLES.glob("order_*.expected.json")).items():
        assert silent == 0, kind
        assert expected == 55 and right == expected, (kind, right)


def _read(cat: Catalogue, text: str) -> list[tuple[str | None, int]]:
    from app.parsing import offline_text_read

    return [(cat.validate_line(ln).brand, ln.qty or 0) for ln in offline_text_read(text, cat).lines]


def test_ruko_said_to_someone_else_keeps_the_order(real_catalogue: Catalogue) -> None:
    want = [("Dolo 650", 30), ("Crocin 650", 20)]
    assert _read(real_catalogue, "Dolo 650 30 strip, ruko zara, crocin 650 20") == want
    assert _read(real_catalogue, "Dolo 650 30 strip, arre ruko ek minute, crocin 650 20") == want
    assert _read(real_catalogue, "Dolo 650 30 strip, ek second, crocin 650 20") == want


def test_a_real_correction_still_replaces(real_catalogue: Catalogue) -> None:
    assert _read(real_catalogue, "Dolo 500 nahi nahi Dolo 650 das patta") == [("Dolo 650", 10)]
    assert _read(real_catalogue, "Dolo 650 30 nahi nahi Crocin 650 20") == [("Crocin 650", 20)]
    assert _read(real_catalogue, "Dolo 650 das patta, ruko, bees") == [("Dolo 650", 20)]


def test_a_spoken_change_after_the_read_back(real_catalogue: Catalogue) -> None:
    base = "Dolo 650 das patta, Crocin paanch box, ORS bees"
    assert _read(real_catalogue, f"{base}, Dolo bees karo")[0] == ("Dolo 650", 20)
    assert _read(real_catalogue, f"{base}, Dolo das nahi bees")[0] == ("Dolo 650", 20)
    assert len(_read(real_catalogue, f"{base}, ORS tees kar do")) == 3
    assert [b for b, _ in _read(real_catalogue, f"{base}, Crocin hatao")] == ["Dolo 650", "ORS Sachet (WHO formula)"]
    # a different strength is a different item, never a change
    assert ("Dolo 500", 3) in _read(real_catalogue, f"{base}, Dolo 500 paanch nahi teen")


def test_pack_letters_said_by_name(real_catalogue: Catalogue) -> None:
    """Chemists spell pack suffixes letter by letter: "el es" is LS, "tijhed" is TZ. A lone "di" stays a word."""
    assert _read(real_catalogue, "Ascoril el es paanch bottle") == [("Ascoril LS", 5)]
    assert _read(real_catalogue, "Norflox teezed paanch") == [("Norflox-TZ", 5)]
    assert _read(real_catalogue, "मॉन्टेयर एल सी बीस पत्ते") == [("Montair-LC", 20)]
    assert _read(real_catalogue, "Dolo 650 das patta de di") == [("Dolo 650", 10)]
