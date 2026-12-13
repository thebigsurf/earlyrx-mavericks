"""Environment-driven settings. Nothing here prints or logs the API key."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


# Time-saving assumptions for the metrics page (estimates, labelled as such in the UI).
MANUAL_MIN_PER_10_LINES = 3.0
REVIEW_MIN_PER_10_LINES = 0.5


# Default OpenRouter voice by model family; any other family gets OPENROUTER_OTHER_VOICE. ElevenLabs also allows
# george, adam, alice, bella, bill, brian, callum, charlie, chris, daniel, eric, harry, jessica, laura, liam, lily,
# matilda, river, roger and will; Google models take the Gemini voice names.
OPENROUTER_VOICES = {"google/": "Kore", "elevenlabs/": "sarah"}
OPENROUTER_OTHER_VOICE = "alloy"
OPENROUTER_TTS_MODELS = "google/gemini-3.8-flash-tts,elevenlabs/eleven-v4-turbo"


def _chain(env_name: str, default: str) -> tuple[str, ...]:
    raw = os.getenv(env_name, default)
    return tuple(m.strip() for m in raw.split(",") if m.strip()) or tuple(default.split(","))


def _flag(env_name: str, default: bool = False) -> bool:
    return os.getenv(env_name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """All runtime configuration, resolved once at start-up."""

    gemini_api_key: str = field(default="", repr=False)
    model_fast: tuple[str, ...] = ("gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite")
    model_reason: tuple[str, ...] = ("gemini-4-hydrogen", "gemini-3.5-flash", "gemini-3.1-flash-lite")
    model_tts: tuple[str, ...] = ("gemini-2.5-flash-preview-tts",)  # spoken talk-back; check the name on your key
    tts_voice: str = "Kore"
    demo_offline: bool = False
    # GEMINI_SPEECH_ONLY=1: the key is used to speak the talk-back and for nothing else. Orders, questions and reports
    # stay on EarlyRx's own rules, exactly as with no key.
    speech_only: bool = False
    # Sarvam speech (Bulbul): when SARVAM_API_KEY is set it speaks the talk-back first, Gemini speech second.
    sarvam_api_key: str = ""
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker: str = ""  # empty: the model's own default voice
    # OpenRouter speech: when OPENROUTER_API_KEY is set it speaks the talk-back first, then Sarvam, then Gemini.
    openrouter_api_key: str = field(default="", repr=False)
    # Tried in order: Gemini speech is the chosen voice, ElevenLabs Turbo answers when it fails or is slow.
    openrouter_tts_model: tuple[str, ...] = tuple(OPENROUTER_TTS_MODELS.split(","))
    openrouter_tts_voice: str = ""  # for the first model only; empty: its family's usual voice, see openrouter_voice
    openrouter_tts_rate: int = 24_000  # sample rate assumed for raw PCM when the reply does not state one
    storage: str = "local"
    signal_backend: str = "local"
    data_dir: Path = REPO_ROOT / "data"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"
    cache_dir: Path = BACKEND_DIR / ".cache"
    state_file: Path = BACKEND_DIR / ".state" / "state.json"
    gemini_timeout_s: float = 90.0
    gemini_max_attempts: int = 3
    gemini_deadline_s: float = 150.0  # total budget across the whole fallback chain for one request
    gemini_max_concurrency: int = 4
    daily_budget_inr: float = 300.0  # daily Gemini spend guard: above this, labelled cached/offline results are served
    usd_inr: float = 90.0  # assumed exchange rate for cost estimates (set USD_INR)
    rate_limit_per_min: int = 120  # per client IP (a venue shares one Wi-Fi IP), across the upload/parse/report/explain endpoints
    max_text_chars: int = 4000
    image_resolution: str = "high"  # media_resolution for photos: low (280 tok) / medium (560) / high (1120) per the docs
    bypass_cache: bool = False  # measurement only: skip the disk cache so every call is live
    parse_deadline_s: float = 25.0  # interactive parse: after this, fall back to the labelled sample and warm in background
    warm_deadline_s: float = 150.0  # background warm after a fallback may take as long as it needs
    google_cloud_project: str = "firstsign-buildathon"
    google_cloud_region: str = "asia-south1"
    bq_dataset: str = "firstsign"
    demo_as_of: str = ""  # optional ISO date override for "today"
    cover_days: int = 5   # stock radar: days of cover to suggest
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    def __post_init__(self) -> None:
        # A zero-capacity semaphore would make even the first live request wait.
        for name, value in (("GEMINI_MAX_CONCURRENCY", self.gemini_max_concurrency),
                            ("PARSE_DEADLINE_S", self.parse_deadline_s), ("WARM_DEADLINE_S", self.warm_deadline_s),
                            ("USD_INR", self.usd_inr), ("OPENROUTER_TTS_RATE", self.openrouter_tts_rate)):
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        if not math.isfinite(self.daily_budget_inr):
            raise ValueError("DAILY_GEMINI_BUDGET_INR must be finite")

    @property
    def offline(self) -> bool:
        """Mock mode: forced by DEMO_OFFLINE=1 or GEMINI_SPEECH_ONLY=1, or implied by a missing key."""
        return self.demo_offline or self.speech_only or not self.gemini_api_key

    @property
    def speech_live(self) -> bool:
        """New lines may be spoken by a speech model (OpenRouter, Sarvam or Gemini), not only played from what was
        warmed."""
        return self.openrouter_speech or self.sarvam_speech or self.gemini_speech

    @property
    def gemini_speech(self) -> bool:
        """A Gemini key is set, and either everything is live or speech alone is."""
        return bool(self.gemini_api_key) and (self.speech_only or not self.demo_offline)

    @property
    def sarvam_speech(self) -> bool:
        """A Sarvam key is set and the app may use the network. It is used for speech and nothing else."""
        return bool(self.sarvam_api_key) and not self.demo_offline

    @property
    def openrouter_speech(self) -> bool:
        """An OpenRouter key is set and the app may use the network. It is used for speech and nothing else."""
        return bool(self.openrouter_api_key) and not self.demo_offline

    def openrouter_voice(self, model: str) -> str:
        """The voice sent to OpenRouter for `model`; the endpoint answers 400 without one. OPENROUTER_TTS_VOICE applies
        to the first model of the chain only (a Gemini voice name is not valid for ElevenLabs); every other model
        gets the usual voice of its family."""
        if self.openrouter_tts_voice and self.openrouter_tts_model[:1] == (model,):
            return self.openrouter_tts_voice
        return next((voice for family, voice in OPENROUTER_VOICES.items() if model.startswith(family)),
                    OPENROUTER_OTHER_VOICE)

    @property
    def speech_engine(self) -> str:
        """The first live engine in the order the talk-back tries them."""
        if self.openrouter_speech:
            return "openrouter"
        return "sarvam" if self.sarvam_speech else "gemini" if self.gemini_speech else "browser"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(REPO_ROOT / ".env")
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            model_fast=_chain("GEMINI_MODEL_FAST", "gemini-3.5-flash,gemini-3.8-flash,gemini-3.1-flash-lite"),
            model_reason=_chain("GEMINI_MODEL_REASON", "gemini-4-hydrogen,gemini-3.5-flash,gemini-3.1-flash-lite"),
            model_tts=_chain("GEMINI_MODEL_TTS", "gemini-2.5-flash-preview-tts"),
            tts_voice=os.getenv("GEMINI_TTS_VOICE", "Kore").strip() or "Kore",
            demo_offline=_flag("DEMO_OFFLINE"),
            speech_only=_flag("GEMINI_SPEECH_ONLY"),
            sarvam_api_key=os.getenv("SARVAM_API_KEY", "").strip(),
            sarvam_tts_model=os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip() or "bulbul:v3",
            sarvam_tts_speaker=os.getenv("SARVAM_TTS_SPEAKER", "").strip(),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
            openrouter_tts_model=_chain("OPENROUTER_TTS_MODEL", OPENROUTER_TTS_MODELS),
            openrouter_tts_voice=os.getenv("OPENROUTER_TTS_VOICE", "").strip(),
            openrouter_tts_rate=int(os.getenv("OPENROUTER_TTS_RATE", "").strip() or 24_000),
            storage=os.getenv("STORAGE", "local").strip().lower(),
            signal_backend=os.getenv("SIGNAL_BACKEND", "local").strip().lower(),
            data_dir=Path(os.getenv("DATA_DIR", str(REPO_ROOT / "data"))),
            frontend_dist=Path(os.getenv("FRONTEND_DIST", str(REPO_ROOT / "frontend" / "dist"))),
            cache_dir=Path(os.getenv("CACHE_DIR", str(BACKEND_DIR / ".cache"))),
            state_file=Path(os.getenv("STATE_FILE", str(BACKEND_DIR / ".state" / "state.json"))),
            google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT", "firstsign-buildathon"),
            google_cloud_region=os.getenv("GOOGLE_CLOUD_REGION", "asia-south1"),
            bq_dataset=os.getenv("BQ_DATASET", "firstsign"),
            demo_as_of=os.getenv("DEMO_AS_OF", "").strip(),
            parse_deadline_s=float(os.getenv("PARSE_DEADLINE_S", "25")),
            warm_deadline_s=float(os.getenv("WARM_DEADLINE_S", "150")),
            cover_days=int(os.getenv("RADAR_COVER_DAYS", "5")),
            gemini_max_concurrency=int(os.getenv("GEMINI_MAX_CONCURRENCY", "4")),
            daily_budget_inr=float(os.getenv("DAILY_GEMINI_BUDGET_INR", "300")),
            usd_inr=float(os.getenv("USD_INR", "90")),
            rate_limit_per_min=int(os.getenv("RATE_LIMIT_PER_MIN", "120")),
            image_resolution=os.getenv("GEMINI_IMAGE_RESOLUTION", "high").strip().lower(),
            bypass_cache=_flag("GEMINI_BYPASS_CACHE"),
        )
