"""Blind spots beside an alert: quiet regular shops, shops we cannot see, quiet ASHAs, pin codes with no ASHA."""

from __future__ import annotations

from datetime import date

import pandas as pd
from app.blindspots import blind_spots
from app.store import Reference
from fastapi.testclient import TestClient

from tests.conftest import REAL_DATA

AS_OF = date(2026, 11, 19)


def _orders(rows: list[tuple[str, str]]) -> pd.DataFrame:
    return pd.DataFrame([{"chemist_id": c, "received_at": f"{d}T10:00:00+05:30"} for c, d in rows])


def _reports(rows: list[tuple[str, str]]) -> pd.DataFrame:
    return pd.DataFrame([{"asha_id": a, "date": d} for a, d in rows])


def test_regular_shop_gone_quiet_is_flagged_and_weekly_shop_is_not() -> None:
    ref = Reference.load(REAL_DATA)
    pin = "400022"
    shops = [c["chemist_id"] for c in ref.chemists if c["pin"] == pin]
    daily, weekly, *rest = shops
    rows = [(daily, f"2026-11-{d:02d}") for d in range(1, 16)]  # every day, then nothing for 4 days
    rows += [(weekly, f"2026-11-{d:02d}") for d in (1, 8, 15)]  # weekly: 4 days quiet is normal for it
    rows += [(c, f"2026-11-{d:02d}") for c in rest for d in range(1, 20)]
    b = blind_spots([pin], AS_OF, ref, _orders(rows), _reports([]), [], [])
    assert [s.id for s in b.silent_chemists] == [daily]
    assert b.silent_chemists[0].days_quiet == 4
    assert not b.not_customers


def test_live_order_or_report_counts_as_today() -> None:
    ref = Reference.load(REAL_DATA)
    pin = "400022"
    shops = [c["chemist_id"] for c in ref.chemists if c["pin"] == pin]
    asha = next(a["asha_id"] for a in ref.asha if a["pin"] == pin)
    b = blind_spots([pin], AS_OF, ref, _orders([]), _reports([]), [{"chemist_id": shops[0]}], [{"asha_id": asha}])
    assert shops[0] not in {s.id for s in b.not_customers}
    assert asha not in {s.id for s in b.silent_ashas}


def test_pin_with_no_asha_and_quiet_asha() -> None:
    ref = Reference.load(REAL_DATA)
    covered = next(a for a in ref.asha)
    bare = next(p["pin"] for p in ref.pincodes if all(a["pin"] != p["pin"] for a in ref.asha))
    b = blind_spots([covered["pin"], bare], AS_OF, ref, _orders([]),
                    _reports([(covered["asha_id"], "2026-11-14")]), [], [])
    assert [s.pin for s in b.no_asha] == [bare]
    quiet = next(s for s in b.silent_ashas if s.id == covered["asha_id"])
    assert quiet.days_quiet == 5
    assert "bigger than the orders show" in b.summary


def test_alert_page_lists_blind_spots(client: TestClient) -> None:
    detail = client.get("/api/alerts/diarrhoea-400024").json()
    b = detail["blind_spots"]
    assert b and b["summary"]
    assert any(s["kind"] == "silent_asha" and s["days_quiet"] >= 2 for s in b["silent_ashas"])
    assert client.get("/api/alerts").json()[0].get("blind_spots") is None
