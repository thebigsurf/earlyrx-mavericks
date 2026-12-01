"""Spoken talk-back in Hindi and Marathi through Gemini's speech model.

Browser voices for hi-IN are uneven and most phones have no mr-IN voice at all, so a Marathi question read by the
browser comes out in a Hindi or English accent. With a key, the question is spoken by Gemini (24 kHz mono PCM,
wrapped here as WAV) and kept on disk, so a repeated question costs nothing and a pre-warmed demo plays offline.
Without a key and with nothing cached, the caller gets None and the browser's own voice reads it instead.

The call sets response_modalities to AUDIO and a SpeechConfig with the language code, and takes the audio from the
first inline_data part.
"""

from __future__ import annotations

import hashlib
import io
import logging
import threading
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .gemini import GeminiClient

log = logging.getLogger(__name__)

SAMPLE_RATE = 24_000
LANG_CODES = {"hi": "hi-IN", "mr": "mr-IN", "en": "en-IN"}
MAX_CHARS = 400
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _key(model: str, voice: str, lang: str, text: str) -> str:
    return hashlib.sha256("\x00".join((model, voice, lang, " ".join(text.split()))).encode("utf-8")).hexdigest()


def _dir(gemini: GeminiClient) -> Path:
    path = gemini.settings.cache_dir / "tts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """16-bit little-endian mono PCM to a playable WAV file."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _rate_of(mime: str) -> int:
    for part in mime.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "rate" and value.isdigit():
            return int(value)
    return SAMPLE_RATE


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
    response: Any = gemini._sdk().models.generate_content(model=model, contents=text, config=config)
    for cand in response.candidates or []:
        for part in getattr(cand.content, "parts", None) or []:
            blob = getattr(part, "inline_data", None)
            if blob is not None and blob.data:
                data = bytes(blob.data)
                mime = blob.mime_type or ""
                return data if data[:4] == b"RIFF" else pcm_to_wav(data, _rate_of(mime))
    raise ValueError("no audio in the speech response")


def _clean(text: str) -> str:
    return " ".join(text.split())[:MAX_CHARS]


def cached(gemini: GeminiClient, text: str, lang: str) -> bytes | None:
    """Audio for this exact line if it was spoken before (works offline, so a pre-warmed demo needs no key)."""
    text = _clean(text)
    if not text or lang not in LANG_CODES:
        return None
    folder = _dir(gemini)
    for model in gemini.settings.model_tts:
        hit = folder / f"{_key(model, gemini.settings.tts_voice, lang, text)}.wav"
        if hit.is_file():
            return hit.read_bytes()
    return None


def spoken(gemini: GeminiClient, text: str, lang: str) -> bytes | None:
    """WAV audio of `text` in `lang`, from disk if this exact line was spoken before, else from Gemini when live.
    None means: let the browser speak it."""
    hit = cached(gemini, text, lang)
    if hit is not None:
        return hit
    text = _clean(text)
    if not text or lang not in LANG_CODES or gemini.offline or gemini.ledger.over_budget():
        return None
    models = gemini.settings.model_tts
    folder = _dir(gemini)
    for model in models:
        key = _key(model, gemini.settings.tts_voice, lang, text)
        with _locks_guard:
            lock = _locks.setdefault(key, threading.Lock())
        with lock:  # two tabs asking the same question make one call
            path = folder / f"{key}.wav"
            if path.is_file():
                return path.read_bytes()
            try:
                audio = _call(gemini, model, text, lang)
            except Exception as exc:  # noqa: BLE001 - any failure falls back to the browser voice
                log.warning("speech model %s failed: %s", model, type(exc).__name__)
                continue
            tmp = path.with_suffix(".tmp")
            try:
                tmp.write_bytes(audio)
                tmp.replace(path)
            except OSError:
                log.warning("could not cache spoken audio")
            return audio
    return None


def main() -> None:
    """Pre-warm the demo: one "lang<TAB>text" per line on stdin, spoken once and kept on disk.
    Usage: python -m app.tts < demo_lines.tsv   (needs GEMINI_API_KEY)."""
    import sys

    from .config import Settings
    from .gemini import GeminiClient

    gemini = GeminiClient(Settings.from_env())
    if gemini.offline:
        sys.exit("Set GEMINI_API_KEY (and not DEMO_OFFLINE) to warm spoken audio.")
    done = 0
    for raw in sys.stdin:
        lang, _, text = raw.rstrip("\n").partition("\t")
        if text and spoken(gemini, text, lang.strip()) is not None:
            done += 1
    print(f"{done} lines ready to play offline")


if __name__ == "__main__":
    main()
