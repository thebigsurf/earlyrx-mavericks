"""Spoken talk-back in Hindi and Marathi through a speech model: OpenRouter's when its key is set, then Sarvam's
Bulbul, then Gemini's.

Browser voices for hi-IN are uneven and most phones have no mr-IN voice at all, so a Marathi question read by the
browser comes out in a Hindi or English accent. With a key, the question is spoken by Gemini (24 kHz mono PCM,
wrapped here as WAV) and kept on disk, so a repeated question costs nothing and a pre-warmed demo plays offline.
Without a key and with nothing cached, the caller gets None and the browser's own voice reads it instead.

Approach after pipecat's GeminiTTSService (BSD-2-Clause): response_modalities AUDIO, a SpeechConfig with the
language code, the audio taken from the first inline_data part. Written here, not copied.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import threading
import time
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Any
from weakref import WeakValueDictionary

from .usage import token_usage

if TYPE_CHECKING:
    from .config import Settings
    from .gemini import GeminiClient

log = logging.getLogger(__name__)

SAMPLE_RATE = 24_000
SARVAM_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM = "sarvam/"  # prefix of a Sarvam model in the list of voices and in the cache key
OPENROUTER_URL = "https://openrouter.ai/api/v1/audio/speech"
OPENROUTER = "openrouter/"  # the same, for a model spoken through OpenRouter
_MP3_LAYER3 = frozenset({0xE2, 0xE3, 0xF2, 0xF3, 0xFA, 0xFB})  # second byte of an MPEG 1, 2 or 2.5 Layer III frame
LANG_CODES = {"hi": "hi-IN", "mr": "mr-IN", "en": "en-IN"}
MAX_CHARS = 400
_locks: WeakValueDictionary[str, threading.Lock] = WeakValueDictionary()
_locks_guard = threading.Lock()


def _key(model: str, voice: str, lang: str, text: str) -> str:
    return hashlib.sha256("\x00".join((model, voice, lang, " ".join(text.split()))).encode("utf-8")).hexdigest()


def _read(path: Path) -> bytes | None:
    try:
        audio = path.read_bytes()
    except OSError:
        return None
    return audio if audio.startswith(b"RIFF") and audio[8:12] == b"WAVE" and len(audio) > 44 else None


def pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """16-bit little-endian mono PCM to a playable WAV file."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _param_of(mime: str, wanted: str, default: int) -> int:
    for part in mime.split(";"):
        name, _, value = part.strip().partition("=")
        if name == wanted and value.isdigit() and int(value) > 0:
            return int(value)
    return default


def _rate_of(mime: str, default: int = SAMPLE_RATE) -> int:
    return _param_of(mime, "rate", default)


def _call(gemini: GeminiClient, model: str, text: str, lang: str) -> bytes:
    from google.genai import types

    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            language_code=LANG_CODES[lang],
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=gemini.settings.tts_voice)),
        ),
        http_options=types.HttpOptions(timeout=12_000),
    )
    started = time.perf_counter()
    response: Any = gemini._sdk().models.generate_content(model=model, contents=text, config=config)
    first = gemini.settings.model_tts[0]
    gemini.ledger.record(job="tts", model=model, requested_model=first, tokens=token_usage(response),
                         latency_ms=int((time.perf_counter() - started) * 1000), fallback=model != first)
    for cand in response.candidates or []:
        for part in getattr(cand.content, "parts", None) or []:
            blob = getattr(part, "inline_data", None)
            if blob is not None and blob.data:
                data = bytes(blob.data)
                mime = blob.mime_type or ""
                return data if data[:4] == b"RIFF" else pcm_to_wav(data, _rate_of(mime))
    raise ValueError("no audio in the speech response")


def _call_sarvam(settings: Settings, model: str, text: str, lang: str) -> bytes:
    """One line spoken by Sarvam's text-to-speech REST API. The key travels in a header and is never logged."""
    import httpx

    body: dict[str, Any] = {
        "text": text, "language_code": LANG_CODES[lang], "model": model,
        "speech_sample_rate": SAMPLE_RATE, "enable_preprocessing": True,  # numbers and English words read as words
    }
    if settings.sarvam_tts_speaker:
        body["speaker"] = settings.sarvam_tts_speaker
    response = httpx.post(SARVAM_URL, json=body, timeout=12.0,
                          headers={"api-subscription-key": settings.sarvam_api_key})
    response.raise_for_status()
    audios = response.json().get("audios") or []
    if not audios:
        raise ValueError("no audio in the speech response")
    return base64.b64decode(audios[0])


def _looks_like_mp3(data: bytes) -> bool:
    """An ID3 tag, or a Layer III frame header with a real bitrate and sample rate. A plain test for the frame sync
    (0xFF then 0xE0 or above) would also refuse honest PCM whose first sample is -1 (0xFF 0xFF), so it is not used."""
    if data[:3] == b"ID3":
        return True
    return (len(data) > 2 and data[0] == 0xFF and data[1] in _MP3_LAYER3
            and data[2] >> 4 not in (0x0, 0xF) and (data[2] >> 2) & 0x3 != 0x3)


def _call_openrouter(settings: Settings, model: str, text: str, lang: str) -> bytes:
    """One line spoken through OpenRouter's speech endpoint (the OpenAI-compatible shape). The key travels in a header
    and is never logged. The request has no language field, so `lang` only takes part in the cache key.

    A Google model is asked for WAV (it gives wav or pcm, never mp3) and answers `audio/wav`, 24 kHz mono, returned
    as it is. Every other family is asked for PCM (ElevenLabs gives pcm or mp3, never wav) and answers
    `audio/pcm;rate=24000;channels=1`, raw 16-bit little-endian mono, wrapped here at the rate the content-type
    states, else at OPENROUTER_TTS_RATE. mp3, JSON, text and stereo are refused, because whatever is returned here
    is kept and played as audio/wav.

    The endpoint refuses a request with no voice. The call is given 6 s, so that when the first model hangs the
    next one still has time to answer."""
    import httpx

    body: dict[str, Any] = {"model": model, "input": text, "voice": settings.openrouter_voice(model),
                            "response_format": "wav" if model.startswith("google/") else "pcm"}
    response = httpx.post(OPENROUTER_URL, json=body, timeout=6.0,
                          headers={"Authorization": f"Bearer {settings.openrouter_api_key}"})
    response.raise_for_status()
    data = bytes(response.content)
    mime = (response.headers.get("content-type") or "").lower()
    if len(data) < 200:
        raise ValueError("no audio in the speech response")
    if data[:4] == b"RIFF":
        return data
    if "mpeg" in mime or "mp3" in mime or _looks_like_mp3(data):  # the bytes are checked whatever the header says
        raise ValueError("unexpected mp3 audio")
    if "json" in mime or mime.startswith("text/"):
        raise ValueError("the speech response is not audio")
    if _param_of(mime, "channels", 1) != 1:
        raise ValueError("unexpected stereo audio")
    return pcm_to_wav(data[:len(data) - len(data) % 2], _rate_of(mime, settings.openrouter_tts_rate))


def _voices(settings: Settings, *, live_only: bool = False) -> list[tuple[str, str]]:
    """(model, voice) pairs in the order they are tried: OpenRouter's models first when it has a key, then Sarvam when
    it has one, then the Gemini chain.
    With live_only, only those that may be called now; without, every one whose audio may be on disk."""
    out: list[tuple[str, str]] = []
    if settings.openrouter_api_key and (settings.openrouter_speech or not live_only):
        out.extend((OPENROUTER + model, settings.openrouter_voice(model)) for model in settings.openrouter_tts_model)
    if settings.sarvam_api_key and (settings.sarvam_speech or not live_only):
        out.append((SARVAM + settings.sarvam_tts_model, settings.sarvam_tts_speaker))
    if settings.gemini_speech or not live_only:
        out.extend((model, settings.tts_voice) for model in settings.model_tts)
    return out


def _clean(text: str) -> str:
    return " ".join(text.split())[:MAX_CHARS]


def cached(gemini: GeminiClient, text: str, lang: str) -> bytes | None:
    """Audio for this exact line if it was spoken before (works offline, so a pre-warmed demo needs no key)."""
    text = _clean(text)
    if not text or lang not in LANG_CODES:
        return None
    folder = gemini.settings.cache_dir / "tts"
    for model, voice in _voices(gemini.settings):
        hit = _read(folder / f"{_key(model, voice, lang, text)}.wav")
        if hit is not None:
            return hit
    return None


def spoken(gemini: GeminiClient, text: str, lang: str) -> bytes | None:
    """WAV audio of `text` in `lang`, from disk if this exact line was spoken before, else from the first live speech
    engine that answers.
    None means: let the browser speak it."""
    hit = cached(gemini, text, lang)
    if hit is not None:
        return hit
    text = _clean(text)
    if not text or lang not in LANG_CODES or not gemini.settings.speech_live:
        return None
    folder = gemini.settings.cache_dir / "tts"
    for model, voice in _voices(gemini.settings, live_only=True):
        sarvam, openrouter = model.startswith(SARVAM), model.startswith(OPENROUTER)
        key = _key(model, voice, lang, text)
        with _locks_guard:
            lock = _locks.setdefault(key, threading.Lock())
        with lock:  # two tabs asking the same question make one call
            path = folder / f"{key}.wav"
            hit = _read(path)
            if hit is not None:
                return hit
            # A saturated provider should let the browser speak instead of queueing behind long parses.
            # The Gemini budget guards Gemini spend only: OpenRouter and Sarvam are not held back by it.
            over_budget = not (sarvam or openrouter) and gemini.ledger.over_budget()
            if over_budget or not gemini._slots.acquire(blocking=False):
                return None
            try:
                if openrouter:
                    audio = _call_openrouter(gemini.settings, model.removeprefix(OPENROUTER), text, lang)
                elif sarvam:
                    audio = _call_sarvam(gemini.settings, model.removeprefix(SARVAM), text, lang)
                else:
                    audio = _call(gemini, model, text, lang)
            except Exception as exc:  # noqa: BLE001 - any failure falls back to the browser voice
                log.warning("speech model %s failed: %s", model, type(exc).__name__)
                continue
            finally:
                gemini._slots.release()
            tmp = path.with_suffix(".tmp")
            try:
                folder.mkdir(parents=True, exist_ok=True)
                tmp.write_bytes(audio)
                tmp.replace(path)
            except OSError:
                log.warning("could not cache spoken audio")
            return audio
    return None


def main() -> None:
    """Pre-warm the demo: one "lang<TAB>text" per line on stdin, spoken once and kept on disk.
    Usage: python -m app.tts < demo_lines.tsv   (needs OPENROUTER_API_KEY, SARVAM_API_KEY or GEMINI_API_KEY)."""
    import sys

    from .config import Settings
    from .gemini import GeminiClient

    gemini = GeminiClient(Settings.from_env())
    if not gemini.settings.speech_live:
        sys.exit("Set OPENROUTER_API_KEY or SARVAM_API_KEY, or GEMINI_API_KEY (with GEMINI_SPEECH_ONLY=1 or without "
                 "DEMO_OFFLINE), to warm spoken audio.")
    done = 0
    for raw in sys.stdin:
        lang, _, text = raw.rstrip("\n").partition("\t")
        if text and spoken(gemini, text, lang.strip()) is not None:
            done += 1
    print(f"{done} lines ready to play offline")


if __name__ == "__main__":
    main()
