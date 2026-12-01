"""Check a Gemini key before the deploy: which configured models it can use, and which speech models it offers.

    cd backend && GEMINI_API_KEY=... python -m app.keycheck

Prints model names only, never the key. Exit code 0 when every model chain has at least one model the key can use,
1 when a chain has none (set GEMINI_MODEL_FAST, GEMINI_MODEL_REASON or GEMINI_MODEL_TTS to one it lists), 2 when
no key is set or the model list can't be read.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class ChainCheck:
    env: str
    configured: tuple[str, ...]
    available: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return bool(self.available)


def _bare(name: str) -> str:
    return name.removeprefix("models/")


def check_chains(settings: Settings, offered: Iterable[str]) -> list[ChainCheck]:
    have = {_bare(n) for n in offered}
    chains = (
        ("GEMINI_MODEL_FAST", settings.model_fast),
        ("GEMINI_MODEL_REASON", settings.model_reason),
        ("GEMINI_MODEL_TTS", settings.model_tts),
    )
    return [ChainCheck(env, tuple(models), tuple(m for m in models if m in have)) for env, models in chains]


def speech_models(offered: Iterable[str]) -> list[str]:
    return sorted({_bare(n) for n in offered if "tts" in _bare(n).lower()})


def report(checks: list[ChainCheck], speech: list[str]) -> str:
    lines = []
    for c in checks:
        mark = "OK " if c.ok else "NO "
        first = c.available[0] if c.available else "none of these"
        lines.append(f"{mark} {c.env}: will use {first} (configured: {', '.join(c.configured)})")
    lines.append("Speech models this key offers: " + (", ".join(speech) if speech else "none found"))
    return "\n".join(lines)


def _list_models(settings: Settings) -> list[str]:
    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key)
    return [m.name for m in client.models.list()]


def main() -> int:
    settings = Settings.from_env()
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is not set.")
        return 2
    try:
        offered = _list_models(settings)
    except Exception as exc:  # noqa: BLE001 - any SDK or network failure is reported the same way
        print(f"Could not list models with this key: {type(exc).__name__}")
        return 2
    checks = check_chains(settings, offered)
    print(report(checks, speech_models(offered)))
    return 0 if all(c.ok for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
