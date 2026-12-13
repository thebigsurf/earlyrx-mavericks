"""No live providers: exercise quota, timeout and fallback boundaries offline."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import tts, usage
from app.errors import UpstreamError
from app.gemini import SampleIndex
from app.models import ModelOrderOut
from app.store import LocalStore
from tests.test_gemini import api_error, live_client
from tests.test_tts import _fake_response


def test_uploaded_bytes_must_match_the_sample_even_if_filename_matches(tmp_path):
    (tmp_path / "order_01.expected.json").write_text('{"transcript":"original"}')
    (tmp_path / "order_01.mp3").write_bytes(b"original")
    samples = SampleIndex(tmp_path)
    assert samples.lookup("order_01.mp3", b"unrelated recording") is None
    assert samples.lookup("renamed.mp3", b"original") == {"transcript": "original"}
    assert samples.lookup("order_01.mp3") == {"transcript": "original"}


def test_queued_request_honours_deadline_without_starting_live_work(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch)
    slots = Mock(acquire=Mock(return_value=False))
    client._slots = slots
    client._once = Mock(return_value=("{}", [], []))
    with pytest.raises(UpstreamError, match="time limit"):
        client.generate_structured(("m",), "order", ModelOrderOut, deadline_s=3)
    assert 0 < slots.acquire.call_args.kwargs["timeout"] <= 3
    client._once.assert_not_called()
    assert client.ledger.rows()[0]["error_code"] == "queue_timeout"


def test_subsecond_deadline_is_not_rounded_up_to_one_second(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch)
    call = Mock(return_value=SimpleNamespace(text="{}"))
    client._client = SimpleNamespace(models=SimpleNamespace(generate_content=call))
    client.generate_structured(("m",), "order", ModelOrderOut, deadline_s=0.5)
    assert 0 < call.call_args.kwargs["config"].http_options.timeout <= 500


@pytest.mark.parametrize("invalid", ["{", '{"lines":[{"qty":5}]}'])
def test_invalid_response_falls_back_and_only_valid_result_is_cached(tmp_path, monkeypatch, invalid):
    client = live_client(tmp_path, monkeypatch, gemini_max_attempts=1)
    client._once = Mock(side_effect=[(invalid, [], [], {"total_tokens": 11}), ("{}", [], [])])
    args = (("bad", "good"), "order", ModelOrderOut)
    assert client.generate_structured(*args).model == "good"
    assert client.generate_structured(*args).cached
    assert client._once.call_count == 2
    assert client.ledger.rows()[0]["total_tokens"] == 11


@pytest.mark.parametrize("corrupt", [b"\xff", b'{"missing":"fields"}',
                                    b'{"text":"not json","latency_ms":2,"model":"m"}'])
def test_unusable_cache_is_a_miss(tmp_path, monkeypatch, corrupt):
    client = live_client(tmp_path, monkeypatch)
    client._once = Mock(return_value=("{}", [], []))
    args = (("m",), "order", ModelOrderOut)
    client.generate_structured(*args)
    next(client.settings.cache_dir.glob("*.json")).write_bytes(corrupt)
    assert not client.generate_structured(*args).cached
    assert client.generate_structured(*args).cached


def test_grounding_cooldown_still_allows_free_cached_answers(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch)
    client._once = Mock(side_effect=[("answer", [], []), api_error(429)])
    client.generate_grounded(("m",), "known")
    with pytest.raises(UpstreamError):
        client.generate_grounded(("m",), "other")
    assert client.generate_grounded(("m",), "known").cached
    assert client._once.call_count == 2


def test_spend_and_grounding_counts_survive_history_eviction_and_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(usage, "MAX_KEPT", 2)
    monkeypatch.setattr(usage, "GROUNDING_FREE_PER_MONTH", 1)
    path = tmp_path / "state.json"
    ledger = usage.UsageLedger(LocalStore(path), budget_inr=10)
    ledger.record(job="search", model="m", grounded=True, tokens={"prompt_tokens": 1_000_000})
    for _ in range(2):
        ledger.record(job="search", model="m", disk_cache_hit=True, grounded=True)
    assert len(ledger.rows()) == 2 and ledger.over_budget()
    reloaded = usage.UsageLedger(LocalStore(path), budget_inr=10)
    assert reloaded.over_budget()
    assert reloaded.record(job="search", model="m", grounded=True)["cost_usd"] == usage.GROUNDING_USD_PER_REQUEST


def test_speech_spend_blocks_further_live_calls_but_not_warmed_lines(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch, daily_budget_inr=0.01)
    result = _fake_response(b"\0\1" * 240)
    result.usage_metadata = SimpleNamespace(candidates_token_count=1000)
    call = Mock(return_value=result)
    client._client = SimpleNamespace(models=SimpleNamespace(generate_content=call))
    audio = tts.spoken(client, "first", "hi")
    assert audio and client.ledger.over_budget()
    assert tts.spoken(client, "second", "hi") is None
    assert tts.spoken(client, "first", "hi") == audio
    assert call.call_count == 1


def test_offline_unreadable_voice_cache_falls_back_to_browser(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch)
    (client.settings.cache_dir / "tts").write_bytes(b"not a directory")
    monkeypatch.setattr(type(client), "offline", True)
    assert tts.spoken(client, "order", "hi") is None


def test_failed_paid_response_stops_retries_after_reaching_budget(tmp_path, monkeypatch):
    from app.gemini import BudgetExceeded

    client = live_client(tmp_path, monkeypatch, daily_budget_inr=0.01)
    client._once = Mock(return_value=("{", [], [], {"output_tokens": 1000}))
    with pytest.raises(BudgetExceeded):
        client.generate_structured(("m", "m2"), "order", ModelOrderOut)
    assert client._once.call_count == 1


def test_bypassing_cache_does_not_overwrite_the_warmed_answer(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch)
    client._once = Mock(side_effect=[("warm", [], []), ("fresh", [], [])])
    args = (("m",), "search")
    assert client.generate_grounded(*args).text == "warm"
    assert client.generate_grounded(*args, use_cache=False).text == "fresh"
    assert client.generate_grounded(*args).text == "warm"


def test_saturated_provider_uses_browser_speech(tmp_path, monkeypatch):
    client = live_client(tmp_path, monkeypatch, gemini_max_concurrency=1)
    client._sdk = Mock()
    with client._slots:
        assert tts.spoken(client, "order", "hi") is None
    client._sdk.assert_not_called()
