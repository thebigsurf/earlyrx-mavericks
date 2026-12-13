"""Spoken talk-back: a speech model when live (OpenRouter, Sarvam, Gemini), kept on disk, played offline once
warmed, browser voice otherwise."""

from __future__ import annotations

import dataclasses
import io
import wave
from pathlib import Path
from typing import Any

import httpx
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


def test_speech_only_speaks_with_the_key_and_reads_orders_by_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GEMINI_SPEECH_ONLY=1: a natural voice for the talk-back, while everything else behaves as with no key."""
    live = live_client(tmp_path, monkeypatch)
    only = GeminiClient(type(live.settings)(**{**live.settings.__dict__, "speech_only": True}))
    assert only.offline is True  # orders, questions and reports stay on EarlyRx's own rules
    assert only.settings.speech_live is True
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: _sdk_counting(calls))
    audio = tts.spoken(only, "Aapka order: Dolo 650, 10 patte.", "hi")
    assert audio is not None and audio[:4] == b"RIFF" and len(calls) == 1
    # Speech-only wins over DEMO_OFFLINE when both are set; DEMO_OFFLINE alone still plays only what was warmed.
    both = GeminiClient(type(live.settings)(**{**live.settings.__dict__, "speech_only": True, "demo_offline": True}))
    assert both.settings.speech_live is True and both.offline is True
    quiet = GeminiClient(type(live.settings)(**{**live.settings.__dict__, "demo_offline": True}))
    assert quiet.settings.speech_live is False
    no_key = GeminiClient(type(live.settings)(**{**live.settings.__dict__, "gemini_api_key": "", "speech_only": True}))
    assert no_key.settings.speech_live is False and tts.spoken(no_key, "Kuch aur?", "hi") is None


def test_health_says_which_voice_speaks(client: TestClient) -> None:
    assert client.get("/api/health").json()["speech"] == "browser"  # no key in tests


class _SarvamReply:
    def __init__(self, audio: bytes) -> None:
        self._audio = audio

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        import base64

        return {"request_id": "r1", "audios": [base64.b64encode(self._audio).decode()]}


def test_sarvam_speaks_first_when_it_has_a_key_and_its_audio_is_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = live_client(tmp_path, monkeypatch)
    wav = tts.pcm_to_wav(b"\x00\x01" * 2400)
    # No Gemini key at all: a Sarvam key alone is enough for a natural voice, and orders stay on the rules.
    settings = type(live.settings)(**{**live.settings.__dict__, "gemini_api_key": "", "sarvam_api_key": "sarvam-test",
                                      "sarvam_tts_speaker": "ritu"})
    gemini = GeminiClient(settings)
    assert gemini.offline is True and settings.speech_engine == "sarvam"
    sent: list[dict[str, Any]] = []

    def post(url: str, **kw: Any) -> _SarvamReply:
        sent.append({"url": url, **kw})
        return _SarvamReply(wav)

    monkeypatch.setattr("httpx.post", post)
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: pytest.fail("Gemini must not be called"))
    audio = tts.spoken(gemini, "Aapka order: Dolo 650, 10 patte.", "mr")
    assert audio == wav
    assert sent[0]["url"] == tts.SARVAM_URL
    assert sent[0]["headers"] == {"api-subscription-key": "sarvam-test"}
    assert sent[0]["json"]["language_code"] == "mr-IN" and sent[0]["json"]["model"] == "bulbul:v3"
    assert sent[0]["json"]["speaker"] == "ritu" and sent[0]["json"]["text"] == "Aapka order: Dolo 650, 10 patte."
    assert tts.spoken(gemini, "Aapka order: Dolo 650, 10 patte.", "mr") == wav and len(sent) == 1  # from disk
    # DEMO_OFFLINE: no call, but what Sarvam spoken before still plays.
    quiet = GeminiClient(type(settings)(**{**settings.__dict__, "demo_offline": True}))
    assert quiet.settings.speech_engine == "browser"
    assert tts.spoken(quiet, "Aapka order: Dolo 650, 10 patte.", "mr") == wav
    assert tts.spoken(quiet, "Kuch aur?", "hi") is None and len(sent) == 1


def test_sarvam_failing_falls_back_to_gemini_speech(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = live_client(tmp_path, monkeypatch)
    gemini = GeminiClient(type(live.settings)(**{**live.settings.__dict__, "sarvam_api_key": "sarvam-test"}))

    def post(url: str, **kw: Any) -> _SarvamReply:
        raise RuntimeError("sarvam is down")

    monkeypatch.setattr("httpx.post", post)
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: _sdk_counting(calls))
    audio = tts.spoken(gemini, "Order approve kar doon?", "hi")
    assert audio is not None and audio[:4] == b"RIFF" and len(calls) == 1



PCM = b"\x00\x01" * 2400
LINE = "Aapka order: Dolo 650, 10 patte."
GEMINI_TTS, TURBO = "google/gemini-3.8-flash-tts", "elevenlabs/eleven-v4-turbo"
OPENROUTER_PCM = "audio/pcm;rate=24000;channels=1"  # what an ElevenLabs model answers with when asked for pcm


def _openrouter_reply(content: bytes, content_type: str | None = OPENROUTER_PCM, status: int = 200) -> httpx.Response:
    """A real httpx response, so the status check and the header lookup behave as they do on the wire."""
    headers = {"content-type": content_type} if content_type else {}
    return httpx.Response(status, content=content, headers=headers, request=httpx.Request("POST", tts.OPENROUTER_URL))


def _with(live: GeminiClient, **changes: Any) -> GeminiClient:
    return GeminiClient(dataclasses.replace(live.settings, **changes))


def _openrouter_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> GeminiClient:
    """No Gemini and no Sarvam key: OpenRouter is the only speech engine."""
    return _with(live_client(tmp_path, monkeypatch), gemini_api_key="", openrouter_api_key="or-test", **changes)


def _posting(monkeypatch: pytest.MonkeyPatch, replies: dict[str, Any]) -> list[dict[str, Any]]:
    """Replace httpx.post with one fake reply per URL: a value, or a function of the request body that makes or
    raises one."""
    sent: list[dict[str, Any]] = []

    def post(url: str, **kw: Any) -> Any:
        sent.append({"url": url, **kw})
        reply = replies[url]
        return reply(kw["json"]) if callable(reply) else reply

    monkeypatch.setattr("httpx.post", post)
    return sent


def _frames(audio: bytes | None) -> tuple[int, int, int, bytes]:
    with wave.open(io.BytesIO(audio or b"")) as w:
        return w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())


def _kept(gemini: GeminiClient) -> set[str]:
    folder = gemini.settings.cache_dir / "tts"
    return {path.name for path in folder.iterdir()} if folder.exists() else set()


def test_openrouter_speaks_first_with_only_its_key_and_its_audio_is_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch)
    assert gemini.offline is True and gemini.settings.speech_live is True
    assert gemini.settings.speech_engine == "openrouter"
    assert gemini.settings.openrouter_tts_model == (GEMINI_TTS, TURBO)
    assert "or-test" not in repr(gemini.settings)
    wav = tts.pcm_to_wav(PCM)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(wav, "audio/wav")})
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: pytest.fail("Gemini must not be called"))
    audio = tts.spoken(gemini, LINE, "mr")
    assert audio == wav and _frames(audio) == (24_000, 1, 2, PCM)  # a Google model's WAV is passed through as it is
    assert sent[0]["url"] == "https://openrouter.ai/api/v1/audio/speech"
    assert sent[0]["headers"] == {"Authorization": "Bearer or-test"} and sent[0]["timeout"] == 6.0
    assert sent[0]["json"] == {"model": GEMINI_TTS, "input": LINE, "voice": "Kore", "response_format": "wav"}
    assert tts.spoken(gemini, LINE, "mr") == wav and len(sent) == 1  # from disk


def test_openrouter_pcm_is_wrapped_as_wav_at_the_rate_of_the_reply_or_the_setting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch, openrouter_tts_model=(TURBO,), openrouter_tts_rate=22_050)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM)})
    audio = tts.spoken(gemini, LINE, "hi")
    assert audio is not None and audio[:4] == b"RIFF" and _frames(audio) == (24_000, 1, 2, PCM)
    assert sent[0]["json"] == {"model": TURBO, "input": LINE, "voice": "sarah", "response_format": "pcm"}
    assert tts.spoken(gemini, LINE, "hi") == audio and len(sent) == 1  # from disk
    _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM, "audio/pcm;rate=16000")})
    assert _frames(tts.spoken(gemini, "Order approve kar doon?", "hi"))[0] == 16_000
    _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM + b"\x07", None)})
    rate, _channels, _width, frames = _frames(tts.spoken(gemini, "Kuch aur?", "hi"))
    assert rate == 22_050 and frames == PCM  # no rate stated: OPENROUTER_TTS_RATE; a stray odd byte is dropped


@pytest.mark.parametrize(("model", "voice", "wanted"), [
    (TURBO, "sarah", "pcm"), ("elevenlabs/eleven-v4", "sarah", "pcm"),
    (GEMINI_TTS, "Kore", "wav"), ("google/gemini-3.8-flash-lite-tts", "Kore", "wav"),
    ("other/model", "alloy", "pcm"),
])
def test_openrouter_always_sends_a_voice_the_family_default_unless_one_is_set(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: str, voice: str, wanted: str) -> None:
    """OpenRouter answers 400 "An explicit voice is required" when the body has no voice."""
    gemini = _openrouter_only(tmp_path, monkeypatch, openrouter_tts_model=(model,))  # a single model still works
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM)})
    assert tts.spoken(gemini, LINE, "hi") is not None
    assert sent[0]["json"] == {"model": model, "input": LINE, "voice": voice, "response_format": wanted}
    # The cache key is made from the voice that spoke, not from the empty setting.
    default_file = f"{tts._key(tts.OPENROUTER + model, voice, 'hi', LINE)}.wav"
    assert _kept(gemini) == {default_file}
    # OPENROUTER_TTS_VOICE wins over the family default, and its audio is kept apart from the default voice's.
    chosen = _with(gemini, openrouter_tts_voice="matilda")
    assert tts.spoken(chosen, LINE, "hi") is not None and len(sent) == 2
    assert sent[1]["json"]["voice"] == "matilda"
    assert _kept(gemini) == {default_file, f"{tts._key(tts.OPENROUTER + model, 'matilda', 'hi', LINE)}.wav"}


def test_openrouter_speaks_english_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch)
    wav = tts.pcm_to_wav(PCM)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(wav, "audio/wav")})
    assert tts.spoken(gemini, "Your order: Dolo 650, 10 strips.", "en") == wav
    # The endpoint has no language field: the words themselves carry the language.
    assert sent[0]["json"] == {"model": GEMINI_TTS, "input": "Your order: Dolo 650, 10 strips.", "voice": "Kore",
                               "response_format": "wav"}
    assert tts.cached(gemini, "Your order: Dolo 650, 10 strips.", "en") == wav
    assert tts.cached(gemini, "Your order: Dolo 650, 10 strips.", "hi") is None  # kept per language


def _first_model_answers_500(_body: dict[str, Any]) -> httpx.Response:
    return _openrouter_reply(b'{"error": {"message": "Internal Server Error"}}', "application/json", status=500)


def _first_model_times_out(_body: dict[str, Any]) -> httpx.Response:
    raise httpx.ReadTimeout("timed out")


def _first_model_answers_mp3(_body: dict[str, Any]) -> httpx.Response:
    return _openrouter_reply(b"\x00" * 4800, "audio/mpeg")


@pytest.mark.parametrize("first", [_first_model_answers_500, _first_model_times_out, _first_model_answers_mp3])
def test_openrouter_first_model_failing_falls_back_to_the_turbo_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                      first: Any) -> None:
    # A Gemini voice name is set: it goes to the first model only, since ElevenLabs would refuse it.
    gemini = _openrouter_only(tmp_path, monkeypatch, sarvam_api_key="sarvam-test", openrouter_tts_voice="Puck")
    wav = tts.pcm_to_wav(b"\x04\x05" * 2400)
    working = [False]

    def reply(body: dict[str, Any]) -> httpx.Response:
        if body["model"] == TURBO:
            return _openrouter_reply(PCM)
        return _openrouter_reply(wav, "audio/wav") if working[0] else first(body)

    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: reply})  # Sarvam has no reply here: reaching it would fail
    audio = tts.spoken(gemini, LINE, "hi")
    assert _frames(audio) == (24_000, 1, 2, PCM)
    assert [s["json"] for s in sent] == [
        {"model": GEMINI_TTS, "input": LINE, "voice": "Puck", "response_format": "wav"},
        {"model": TURBO, "input": LINE, "voice": "sarah", "response_format": "pcm"},
    ]
    assert all(s["timeout"] == 6.0 for s in sent)
    assert _kept(gemini) == {f"{tts._key(tts.OPENROUTER + TURBO, 'sarah', 'hi', LINE)}.wav"}
    # What either model spoke is found again, online and offline.
    working[0] = True
    assert tts.spoken(gemini, "Kuch aur?", "hi") == wav and len(sent) == 3
    quiet = _with(gemini, demo_offline=True)
    assert tts.cached(quiet, LINE, "hi") == audio and tts.cached(quiet, "Kuch aur?", "hi") == wav
    assert tts.spoken(gemini, LINE, "hi") == audio and len(sent) == 3


def test_openrouter_wav_reply_is_passed_through_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch, openrouter_tts_model=(TURBO,))
    wav = tts.pcm_to_wav(PCM, 16_000)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(wav, "audio/wav")})
    assert tts.spoken(gemini, LINE, "hi") == wav
    assert tts.spoken(gemini, LINE, "hi") == wav and len(sent) == 1  # the cached file is the same WAV


def test_openrouter_mp3_is_refused_and_the_next_engine_speaks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch, sarvam_api_key="sarvam-test")
    assert gemini.settings.speech_engine == "openrouter"
    wav = tts.pcm_to_wav(PCM)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(b"\x00" * 4800, "audio/mpeg"),
                                  tts.SARVAM_URL: _SarvamReply(wav)})
    assert tts.spoken(gemini, LINE, "hi") == wav
    assert [s["url"] for s in sent] == [tts.OPENROUTER_URL, tts.OPENROUTER_URL, tts.SARVAM_URL]  # both models, then Sarvam
    # mp3 is never kept under a .wav name: the only file on disk is Sarvam's.
    assert _kept(gemini) == {f"{tts._key(tts.SARVAM + 'bulbul:v3', '', 'hi', LINE)}.wav"}


@pytest.mark.parametrize(("content", "content_type"), [
    (b"\x00" * 4800, "audio/mpeg"),
    (b"ID3\x04\x00" + b"\x00" * 4800, "application/octet-stream"),
    (b"\xff\xfb\x90\x64" + b"\x00" * 4800, None),  # MPEG 1 Layer III, 128 kbit/s, 44.1 kHz
    (b"\xff\xf3\x84\xc4" + b"\x00" * 4800, "application/octet-stream"),  # MPEG 2 Layer III
    (b"\xff\xfb\x90\x64" + b"\x00" * 4800, "audio/pcm;rate=24000"),  # mp3 bytes under a PCM label are still mp3
    (b"ID3\x04\x00" + b"\x00" * 4800, "audio/pcm"),
    (b'{"error": {"message": "' + b"x" * 300 + b'"}}', "application/json"),
    (b"<html>" + b"x" * 300, "text/html; charset=utf-8"),
    (b"\x00\x01" * 2400, "audio/pcm;rate=24000;channels=2"),  # mono is all pcm_to_wav writes
    (b"", "audio/pcm"),
    (b"\x00\x01" * 99, "audio/pcm"),
])
def test_openrouter_refuses_what_cannot_be_played_as_wav(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         content: bytes, content_type: str | None) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch)
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(content, content_type)})
    for model in (GEMINI_TTS, TURBO):
        with pytest.raises(ValueError):
            tts._call_openrouter(gemini.settings, model, LINE, "hi")
    assert tts.spoken(gemini, LINE, "hi") is None and len(sent) == 4  # no other engine: the browser speaks
    assert not _kept(gemini)


@pytest.mark.parametrize(("head", "content_type"), [
    (b"\xff\xff\xfe\xff", None),  # quiet PCM that begins at -1: looks like a frame sync, is not mp3
    (b"\xff\xff\xff\xff", OPENROUTER_PCM),
    (b"\xff\xfb\xf0\x00", None),  # Layer III bits with an impossible bitrate: PCM
])
def test_openrouter_does_not_mistake_pcm_for_mp3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, head: bytes,
                                                 content_type: str | None) -> None:
    gemini = _openrouter_only(tmp_path, monkeypatch, openrouter_tts_model=(TURBO,))
    _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(head + PCM, content_type)})
    assert _frames(tts.spoken(gemini, LINE, "hi")) == (24_000, 1, 2, head + PCM)


def test_openrouter_failing_falls_back_to_sarvam_then_to_gemini_speech(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _with(live_client(tmp_path, monkeypatch), openrouter_api_key="or-test", sarvam_api_key="sarvam-test")
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: _sdk_counting(calls))
    wav = tts.pcm_to_wav(b"\x02\x03" * 2400)
    down = _openrouter_reply(b"upstream error", "text/plain", status=503)
    after_both_models = [tts.OPENROUTER_URL, tts.OPENROUTER_URL, tts.SARVAM_URL]
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: down, tts.SARVAM_URL: _SarvamReply(wav)})
    assert tts.spoken(gemini, "Order approve kar doon?", "hi") == wav
    assert [s["url"] for s in sent] == after_both_models and not calls
    assert [s["json"]["model"] for s in sent[:2]] == [GEMINI_TTS, TURBO]

    def sarvam_down(_body: dict[str, Any]) -> Any:
        raise RuntimeError("sarvam is down")

    # A new line, so nothing is on disk: with Sarvam down as well, Gemini speaks it.
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: down, tts.SARVAM_URL: sarvam_down})
    audio = tts.spoken(gemini, "Kuch aur?", "hi")
    assert audio is not None and audio[:4] == b"RIFF" and len(calls) == 1
    assert [s["url"] for s in sent] == after_both_models


def test_openrouter_is_not_held_back_by_the_gemini_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _with(live_client(tmp_path, monkeypatch), openrouter_api_key="or-test")
    monkeypatch.setattr(type(gemini.ledger), "over_budget", lambda _self: True)
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: pytest.fail("Gemini must not be called"))
    sent = _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM)})
    audio = tts.spoken(gemini, LINE, "hi")
    assert audio is not None and audio[:4] == b"RIFF" and len(sent) == 1


def test_demo_offline_calls_nothing_but_plays_cached_openrouter_audio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemini = _with(live_client(tmp_path, monkeypatch), openrouter_api_key="or-test", sarvam_api_key="sarvam-test")
    _posting(monkeypatch, {tts.OPENROUTER_URL: _openrouter_reply(PCM)})
    warmed = tts.spoken(gemini, LINE, "mr")
    assert warmed is not None
    quiet = _with(gemini, demo_offline=True)
    assert quiet.settings.speech_live is False and quiet.settings.speech_engine == "browser"
    monkeypatch.setattr("httpx.post", lambda *_a, **_kw: pytest.fail("offline must not call a speech service"))
    monkeypatch.setattr(GeminiClient, "_sdk", lambda _self: pytest.fail("offline must not call the model"))
    assert tts.spoken(quiet, LINE, "mr") == warmed
    assert tts.cached(quiet, LINE, "mr") == warmed
    assert tts.spoken(quiet, "Kuch aur?", "hi") is None


def test_openrouter_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import Settings

    monkeypatch.setattr("app.config.load_dotenv", lambda *_a, **_kw: None)
    for name in ("OPENROUTER_TTS_MODEL", "OPENROUTER_TTS_VOICE", "OPENROUTER_TTS_RATE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", " or-test ")
    settings = Settings.from_env()
    assert settings.openrouter_api_key == "or-test" and settings.openrouter_tts_rate == 24_000
    # The default is a chain of two: the chosen Gemini voice, then ElevenLabs Turbo, each with its family's voice.
    assert settings.openrouter_tts_model == (GEMINI_TTS, TURBO) == Settings().openrouter_tts_model
    assert tts._voices(settings)[:2] == [(tts.OPENROUTER + GEMINI_TTS, "Kore"), (tts.OPENROUTER + TURBO, "sarah")]
    # OPENROUTER_TTS_VOICE is for the first model only: a Gemini voice name is not valid for ElevenLabs.
    monkeypatch.setenv("OPENROUTER_TTS_VOICE", "Puck")
    assert tts._voices(Settings.from_env())[:2] == [(tts.OPENROUTER + GEMINI_TTS, "Puck"), (tts.OPENROUTER + TURBO, "sarah")]
    # A single model still works, with spaces and a stray comma forgiven; an empty value means the default chain.
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", " elevenlabs/eleven-v4 , ")
    single = Settings.from_env()
    assert single.openrouter_tts_model == ("elevenlabs/eleven-v4",) and single.openrouter_voice("elevenlabs/eleven-v4") == "Puck"
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "")
    assert Settings.from_env().openrouter_tts_model == (GEMINI_TTS, TURBO)
