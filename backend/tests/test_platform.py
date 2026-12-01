"""Platform: the app starts with no keys, reports providers in plain words, and tolerates a blank .env copy."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app, provider_status
from app.store import LocalStore

from .conftest import FIXTURES, make_settings

ENV_NAMES = ("GEMINI_API_KEY", "GEMINI_MODEL_FAST", "GEMINI_MODEL_REASON", "GEMINI_MODEL_TTS", "GEMINI_TTS_VOICE",
             "DEMO_OFFLINE", "STORAGE", "SIGNAL_BACKEND", "DATA_DIR", "FRONTEND_DIST", "CACHE_DIR", "STATE_FILE",
             "BQ_DATASET", "PARSE_DEADLINE_S", "RADAR_COVER_DAYS", "RATE_LIMIT_PER_MIN", "USD_INR")


def test_blank_env_values_fall_back_to_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.setenv(name, "")  # what a copied, unfilled .env.example produces
    s = Settings.from_env()
    d = Settings()
    assert s.offline and s.gemini_api_key == ""
    assert s.model_fast == d.model_fast and s.model_tts == d.model_tts and s.tts_voice == d.tts_voice
    assert s.storage == "local" and s.data_dir == d.data_dir and s.state_file == d.state_file
    assert s.cover_days == d.cover_days and s.rate_limit_per_min == d.rate_limit_per_min


def test_bad_number_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "lots")
    assert Settings.from_env().rate_limit_per_min == 20


def test_status_keyless(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path, FIXTURES), LocalStore(tmp_path / "state.json"))
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        body = client.get("/api/status").json()
    assert body["mode"] == "offline" and body["ready"] is True
    states = {p["name"]: p["state"] for p in body["providers"]}
    assert states == {"Speech-to-text": "active", "Understanding": "key not set", "Voice reply": "key not set"}


def test_status_never_shows_the_key(tmp_path: Path) -> None:
    live = dataclasses.replace(make_settings(tmp_path, FIXTURES), gemini_api_key="secret-test-value", demo_offline=False)
    body = provider_status(live)
    assert body["mode"] == "live" and "secret-test-value" not in str(body)
    assert all(p["state"] == "active" for p in body["providers"])
    forced = dataclasses.replace(live, demo_offline=True)
    assert {p["state"] for p in provider_status(forced)["providers"]} >= {"offline mode"}
