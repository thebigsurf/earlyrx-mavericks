"""The pre-deploy key check: which configured Gemini models a key can use, without printing the key."""

from __future__ import annotations

import dataclasses

from app import keycheck
from app.config import Settings


def _settings(**kw: object) -> Settings:
    return dataclasses.replace(Settings.from_env(), **kw)


def test_picks_first_available_model_in_each_chain() -> None:
    s = _settings(model_fast=("a-fast", "b-fast"), model_reason=("r1",), model_tts=("t1", "t2"))
    checks = keycheck.check_chains(s, ["models/b-fast", "models/r1", "models/t2", "models/other"])
    by_env = {c.env: c for c in checks}
    assert by_env["GEMINI_MODEL_FAST"].available == ("b-fast",)
    assert by_env["GEMINI_MODEL_TTS"].available == ("t2",)
    assert all(c.ok for c in checks)


def test_missing_chain_fails_and_lists_speech_models() -> None:
    s = _settings(model_fast=("x",), model_reason=("x",), model_tts=("old-tts",))
    offered = ["models/x", "models/new-flash-tts", "models/pro-tts"]
    checks = keycheck.check_chains(s, offered)
    assert not next(c for c in checks if c.env == "GEMINI_MODEL_TTS").ok
    text = keycheck.report(checks, keycheck.speech_models(offered))
    assert "NO  GEMINI_MODEL_TTS" in text and "new-flash-tts, pro-tts" in text


def test_no_key_exits_2_without_calling(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(keycheck, "_list_models", lambda s: (_ for _ in ()).throw(AssertionError("called")))
    assert keycheck.main() == 2


def test_key_never_printed(monkeypatch, capsys) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-123")
    monkeypatch.setattr(keycheck, "_list_models", lambda s: (_ for _ in ()).throw(RuntimeError("secret-key-123")))
    assert keycheck.main() == 2
    assert "secret-key-123" not in capsys.readouterr().out
