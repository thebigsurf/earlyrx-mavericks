"""Environment-driven settings. Nothing here prints or logs the API key."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


# Time-saving assumptions for the metrics page (estimates, labelled as such in the UI).
MANUAL_MIN_PER_10_LINES = 3.0
REVIEW_MIN_PER_10_LINES = 0.5


def _env(env_name: str, default: str) -> str:
    """The variable's value, or the default when it is unset OR empty (a copied .env.example leaves blanks)."""
    raw = os.getenv(env_name, "").strip()
    return raw or default


def _num(env_name: str, default: float, cast: type = float):  # type: ignore[no-untyped-def]
    """A number from the environment; a blank or unreadable value falls back to the default instead of crashing."""
    try:
        return cast(_env(env_name, str(default)))
    except ValueError:
        return cast(default)


def _chain(env_name: str, default: str) -> tuple[str, ...]:
    chain = tuple(m.strip() for m in _env(env_name, default).split(",") if m.strip())
    return chain or tuple(m.strip() for m in default.split(",") if m.strip())


def _flag(env_name: str, default: bool = False) -> bool:
    return _env(env_name, "1" if default else "0").lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """All runtime configuration, resolved once at start-up."""

    gemini_api_key: str = field(default="", repr=False)
    model_fast: tuple[str, ...] = ("gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite")
    model_reason: tuple[str, ...] = ("gemini-4-hydrogen", "gemini-3.5-flash", "gemini-3.1-flash-lite")
    model_tts: tuple[str, ...] = ("gemini-2.5-flash-preview-tts",)  # spoken talk-back; check the name on your key
    tts_voice: str = "Kore"
    demo_offline: bool = False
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
    rate_limit_per_min: int = 20  # per client IP, across the upload/parse/report/explain endpoints
    trusted_proxy: bool = False  # read the client IP from X-Forwarded-For (only true behind a proxy that sets it)
    max_text_chars: int = 4000
    image_resolution: str = "high"  # media_resolution for photos: low (280 tok) / medium (560) / high (1120) per the docs
    bypass_cache: bool = False  # measurement only: skip the disk cache so every call is live
    parse_deadline_s: float = 25.0  # interactive parse: after this, fall back to the labelled sample and warm in background
    warm_deadline_s: float = 150.0  # background warm after a fallback may take as long as it needs
    google_cloud_project: str = ""
    google_cloud_region: str = "asia-south1"
    bq_dataset: str = "earlyrx"
    demo_as_of: str = ""  # optional ISO date override for "today"
    cover_days: int = 5   # stock radar: days of cover to suggest
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    @property
    def offline(self) -> bool:
        """Mock mode: forced by DEMO_OFFLINE=1 or implied by a missing key."""
        return self.demo_offline or not self.gemini_api_key

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(REPO_ROOT / ".env")
        return cls(
            gemini_api_key=_env("GEMINI_API_KEY", ""),
            model_fast=_chain("GEMINI_MODEL_FAST", "gemini-3.5-flash,gemini-3.8-flash,gemini-3.1-flash-lite"),
            model_reason=_chain("GEMINI_MODEL_REASON", "gemini-4-hydrogen,gemini-3.5-flash,gemini-3.1-flash-lite"),
            model_tts=_chain("GEMINI_MODEL_TTS", "gemini-2.5-flash-preview-tts"),
            tts_voice=_env("GEMINI_TTS_VOICE", "Kore"),
            demo_offline=_flag("DEMO_OFFLINE"),
            storage=_env("STORAGE", "local").lower(),
            signal_backend=_env("SIGNAL_BACKEND", "local").lower(),
            data_dir=Path(_env("DATA_DIR", str(REPO_ROOT / "data"))),
            frontend_dist=Path(_env("FRONTEND_DIST", str(REPO_ROOT / "frontend" / "dist"))),
            cache_dir=Path(_env("CACHE_DIR", str(BACKEND_DIR / ".cache"))),
            state_file=Path(_env("STATE_FILE", str(BACKEND_DIR / ".state" / "state.json"))),
            google_cloud_project=_env("GOOGLE_CLOUD_PROJECT", ""),
            google_cloud_region=_env("GOOGLE_CLOUD_REGION", "asia-south1"),
            bq_dataset=_env("BQ_DATASET", "earlyrx"),
            demo_as_of=_env("DEMO_AS_OF", ""),
            parse_deadline_s=_num("PARSE_DEADLINE_S", 25),
            warm_deadline_s=_num("WARM_DEADLINE_S", 150),
            cover_days=_num("RADAR_COVER_DAYS", 5, int),
            gemini_max_concurrency=_num("GEMINI_MAX_CONCURRENCY", 4, int),
            daily_budget_inr=_num("DAILY_GEMINI_BUDGET_INR", 300),
            usd_inr=_num("USD_INR", 90),
            rate_limit_per_min=_num("RATE_LIMIT_PER_MIN", 20, int),
            trusted_proxy=_flag("TRUSTED_PROXY") or bool(os.getenv("K_SERVICE")),  # K_SERVICE: set by Cloud Run
            image_resolution=_env("GEMINI_IMAGE_RESOLUTION", "high").lower(),
            bypass_cache=_flag("GEMINI_BYPASS_CACHE"),
        )
