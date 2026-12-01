"""Spoken numbers and positions, with no domain knowledge (app/spoken.py)."""

from __future__ import annotations

import pytest

from app.spoken import LAST, norm, number_word, ordinal, tokens


@pytest.mark.parametrize(("word", "value"), [("das", 10), ("दस", 10), ("दहा", 10), ("12", 12), ("१२", 12),
                                             ("paanch", 5), ("पाच", 5), ("twenty", 20), ("do", None), ("dolo", None)])
def test_number_word(word: str, value: int | None) -> None:
    assert number_word(word) == value


def test_ordinals() -> None:
    assert ordinal("teesri") == 3 and ordinal("तीसरी") == 3 and ordinal("तिसरी") == 3
    assert ordinal("aakhri") == LAST and ordinal("aakhri", 4) == 4 and ordinal("last", 0) is None
    assert ordinal("hello") is None


def test_norm_and_tokens() -> None:
    assert norm("लाइन   ३") == "लाइन 3"
    assert tokens("Line 3 को दस!") == ["line", "3", "को", "दस"]


def test_words_to_digits() -> None:
    from app.spoken import words_to_digits

    assert words_to_digits("Dolo 650 das patta, ORS paanch") == "Dolo 650 10 patta, ORS 5"
    assert words_to_digits("crocin do patta bhej do") == "crocin 2 patta bhej do"
    assert words_to_digits("डोलो दहा पट्ट्या") == "डोलो 10 पट्ट्या"


@pytest.mark.parametrize(("dev", "latin"), [("डोलो 650", "dolo 650"), ("दस पत्ते", "das patte"),
                                           ("क्रोसिन", "krosin"), ("पैन डी", "pain d"), ("Dolo", "Dolo"),
                                           ("ओआरएस", "ors")])
def test_to_latin(dev: str, latin: str) -> None:
    from app.spoken import to_latin

    assert to_latin(dev) == latin
