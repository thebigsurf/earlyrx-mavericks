"""Uploads become compact speech voice notes: Opus in Ogg, 32 kbit/s, 48 kHz mono."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from app.parsing import prepare_audio, to_voice_note

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="no ffmpeg")


def _tone(fmt: list[str], seconds: int = 4) -> bytes:
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                           f"sine=frequency=220:sample_rate=44100:duration={seconds}", "-ac", "2", *fmt, "pipe:1"],
                          capture_output=True, check=True).stdout


def _probe(data: bytes) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", "-i", "pipe:0"], input=data,
                         capture_output=True, check=True).stdout
    return json.loads(out)["streams"][0]


@needs_ffmpeg
def test_browser_webm_becomes_a_mono_48k_opus_voice_note() -> None:
    webm = _tone(["-c:a", "libopus", "-b:a", "128k", "-f", "webm"])
    data, mime = prepare_audio(webm, "audio/webm")
    assert mime == "audio/ogg" and data[:4] == b"OggS"
    s = _probe(data)
    assert (s["codec_name"], s["channels"]) == ("opus", 1)
    assert len(data) < len(webm)


@needs_ffmpeg
def test_wav_shrinks_a_lot() -> None:
    wav = _tone(["-f", "wav"], seconds=6)
    data, mime = prepare_audio(wav, "audio/wav")
    assert mime == "audio/ogg" and len(data) * 10 < len(wav)


def test_already_compact_formats_are_left_alone() -> None:
    assert prepare_audio(b"ID3fake", "audio/mpeg") == (b"ID3fake", "audio/mpeg")
    assert prepare_audio(b"OggSfake", "audio/ogg") == (b"OggSfake", "audio/ogg")


@needs_ffmpeg
def test_unreadable_audio_keeps_the_original() -> None:
    assert to_voice_note(b"not audio at all") is None
    assert prepare_audio(b"not audio at all", "audio/webm") == (b"not audio at all", "audio/webm")
