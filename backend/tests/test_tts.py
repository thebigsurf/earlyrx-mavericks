"""Spoken talk-back: Gemini speech when live, kept on disk, played offline once warmed, browser voice otherwise."""

from __future__ import annotations

import io
import wave
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import tts
from app.gemini import GeminiClient
from tests.test_gemini import live_client


class _Blob:
    def __init__(self, data: bytes) -> None:
        self.data, self.mime_type = data, "audio/L16;codec=pcm;rate=24000"


def _fake_response(pcm: bytes) -> Any:
    part = type("P", (), {"inline_data": _Blob(pcm)})()
    content = type("C", (), {"parts": [part]})()
    return type("R", (), {"candidates": [type("Cand", (), {"content": content})()]})()


def _sdk_counting(calls: list[dict[str, Any]], pcm: bytes = b"\x00\x01" * 2400) -> Any:
    def generate_content(**kw: Any) -> Any:
        calls.append(kw)
        return _fake_response(pcm)

    return type("SDK", (), {"models": type("M", (), {"generate_content": staticmethod(generate_content)})()})()


def test_live_speech_is_wav_in_the_right_language_and_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = live_client(tmp_path, monkeypatch)
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: _sdk_counting(calls))
    audio = tts.spoken(gemini, "Dolo 650 ya Dolo 500?", "mr")
    assert audio is not None and audio[:4] == b"RIFF"
    with wave.open(io.BytesIO(audio)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24_000, 1, 2)
    assert calls[0]["config"].speech_config.language_code == "mr-IN"
    assert calls[0]["config"].response_modalities == ["AUDIO"]
    assert tts.spoken(gemini, "Dolo 650  ya Dolo 500?", "mr") == audio  # same words, from disk
    assert len(calls) == 1


def test_offline_plays_only_what_was_warmed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = live_client(tmp_path, monkeypatch)
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: _sdk_counting([]))
    warmed = tts.spoken(gemini, "Order approve kar doon?", "hi")
    offline = GeminiClient(type(gemini.settings)(**{**gemini.settings.__dict__, "demo_offline": True}))
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: pytest.fail("offline must not call the model"))
    assert tts.spoken(offline, "Order approve kar doon?", "hi") == warmed
    assert tts.spoken(offline, "Kuch aur?", "hi") is None


def test_model_failure_means_browser_voice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = live_client(tmp_path, monkeypatch)

    def boom(**_kw: Any) -> Any:
        raise RuntimeError("503")

    sdk = type("SDK", (), {"models": type("M", (), {"generate_content": staticmethod(boom)})()})()
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: sdk)
    assert tts.spoken(gemini, "Dolo 650 ya Dolo 500?", "hi") is None
    assert tts.spoken(gemini, "", "hi") is None and tts.spoken(gemini, "x", "ta") is None


def test_speak_endpoint_offline_says_use_the_browser(client: TestClient) -> None:
    r = client.post("/api/voice/speak", json={"text": "Dolo 650 ya Dolo 500?", "lang": "hi"})
    assert r.status_code == 204 and not r.content
    assert client.post("/api/voice/speak", json={"text": "x" * 401, "lang": "hi"}).status_code == 422
    assert client.post("/api/voice/speak", json={"text": "x", "lang": "ta"}).status_code == 422
