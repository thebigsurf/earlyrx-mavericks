"""Signal and analytics regressions under concurrent writes, uncertain counts and replay."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from app.blindspots import blind_spots
from app.context import AppContext
from app.extended import ExtendedData
from app.seven17 import timeliness
from app.signal import SignalEngine, apply_reports, report_delta
from tests.conftest import FIXTURES, make_settings


def test_refresh_does_not_mark_a_racing_order_as_processed(fixture_ctx: AppContext, monkeypatch: pytest.MonkeyPatch):
    signal = fixture_ctx.signal
    key = ("400004", "fever")
    before = signal.engine.snapshot([]).cells[key].today
    build = signal.engine.snapshot

    def racing_build(live):
        # The inputs were just collected. Simulate a write while the CPU-heavy snapshot runs.
        monkeypatch.setattr(signal.engine, "snapshot", build)
        fixture_ctx.store.add_order({"pin": key[0], "chemist_id": "C30",
                                     "lines": [{"sku_id": "S1", "group": key[1], "qty": 7}]})
        return build(live)

    monkeypatch.setattr(signal.engine, "snapshot", racing_build)
    signal.alerts()
    assert signal.snapshot.cells[key].today == before + 7
    assert signal.snapshot is signal.snapshot


@pytest.mark.parametrize("cases, unsure", [(0, "diarrhoea"), (40, "diarrhoea"), (6, "households_visited")])
def test_uncertain_counts_cannot_dismiss_or_confirm(cases: int, unsure: str):
    visits = [{"asha_id": worker, "households_visited": 30, "diarrhoea": cases, "unsure": [unsure]}
              for worker in ("A1", "A2")]
    assert apply_reports(0.7, "diarrhoea", visits) == (0.7, "open", [0.0, 0.0])
    assert report_delta("diarrhoea", {**visits[0], "diarrhoea": 6, "unsure": ["rash"]}) > 0


def test_many_low_reports_reach_the_confidence_floor_without_overflow():
    confidence, status, _ = apply_reports(0.7, "diarrhoea", [{"households_visited": 60, "diarrhoea": 0}] * 1000)
    assert confidence == 0.05 and status == "dismissed"


def test_vague_report_stays_neutral_until_corrected(fixture_ctx: AppContext):
    ctx = fixture_ctx
    before = ctx.signal.alert("diarrhoea-400001")
    posted = ctx.services.asha_report("A1", "400001-01", None, "20 ghar gayi, 4 bukhar, kuch dast ke case bhi the")
    waiting = ctx.signal.alert(before.alert_id)
    assert waiting.confidence == before.confidence and waiting.reports[0].effect == "neutral"
    assert any("uncertain" in reason.lower() for reason in waiting.reasons)
    ctx.services.asha_report("A1", "400001-01", None, "20 ghar, 4 bukhar, 5 dast", replaces=posted.report_id)
    corrected = ctx.signal.alert(before.alert_id)
    assert corrected.confidence > before.confidence and corrected.asha_reports == 1


def test_history_places_live_activity_on_demo_day_and_keeps_requested_window(tmp_path: Path):
    data = ExtendedData(make_settings(tmp_path, FIXTURES, demo_as_of="2026-11-18"))
    live = [{"pin": "400001", "created_at": "2026-12-13T10:00:00Z", "fever": 4},
            {"pin": "400002", "created_at": "2026-12-13T10:00:00Z", "fever": 6}]
    rows, _ = data.asha_history("400001", 3, live)
    assert [r["date"] for r in rows] == ["2026-11-16", "2026-11-17", "2026-11-18"]
    assert rows[-1]["fever"] == 4 and rows[-1]["reports"] == 1


def test_stock_uses_only_snapshots_available_on_replay_date(tmp_path: Path):
    folder = tmp_path / "extended"
    folder.mkdir()
    (folder / "distributor_stock.csv").write_text("date,sku_id,days_of_cover\n2026-11-15,S1,3\n2026-11-19,S1,0\n")
    assert ExtendedData(make_settings(tmp_path, tmp_path, demo_as_of="2026-11-18")).cover_by_sku() == {"S1": 3}
    assert ExtendedData(make_settings(tmp_path, tmp_path, demo_as_of="2026-11-14")).cover_by_sku() == {}


def test_blind_spot_window_includes_today_and_27_prior_days(fixture_ctx: AppContext):
    day = date(2026, 11, 18)
    shop = fixture_ctx.ref.chemists[0]
    for age in (27, 28):
        orders = pd.DataFrame([{"chemist_id": shop["chemist_id"], "received_at": (day - timedelta(days=age)).isoformat()}])
        result = blind_spots([shop["pin"]], day, fixture_ctx.ref, orders, None, [], [])
        assert (shop["chemist_id"] in {c.id for c in result.not_customers}) == (age == 28)


def test_deadline_uses_elapsed_time_before_display_rounding():
    day = date(2026, 11, 18)
    seen = "2026-11-18T05:30:00+05:30"
    now = datetime(2026, 11, 19, 0, 0, 1, tzinfo=UTC)
    assert timeliness(day, day, seen, None, None, now).steps[1].status == "late"
    assert timeliness(day, day, seen, "2026-11-19T00:00:00Z", None, now).steps[1].status == "met"
    result = timeliness(day, day, seen, now.isoformat(), "2026-11-26T00:00:02Z", now + timedelta(days=8))
    assert [s.status for s in result.steps] == ["met", "missed", "missed"]


def test_replay_levels_match_full_snapshot_without_ewma(fixture_ctx: AppContext, monkeypatch: pytest.MonkeyPatch):
    signal = fixture_ctx.signal
    t = len(signal.engine.dates) - 2
    expected = {k: v.level for k, v in signal.engine.snapshot([], last=t).cells.items()}
    monkeypatch.setattr("app.signal.ewma_latest", lambda _: pytest.fail("EWMA is display-only"))
    assert signal._levels_on(t) == expected


def test_first_history_day_replays_without_future_data(fixture_ctx: AppContext, tmp_path: Path):
    first = fixture_ctx.ref.history["date"].min().date()
    settings = make_settings(tmp_path, FIXTURES, demo_as_of=first.isoformat())
    engine = SignalEngine(fixture_ctx.ref, settings)
    snap = engine.snapshot([])
    assert snap.as_of == first
    assert snap.cells[("400001", "fever")].recent_units == 28
    assert fixture_ctx.signal.engine.snapshot([], last=0).as_of == first
