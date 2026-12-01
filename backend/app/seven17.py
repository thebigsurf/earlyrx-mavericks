"""7-1-7 timeliness for an alert: detect within 7 days of emergence, notify within 1 day of detection, and start the
early response within 7 days of notification (the 7-1-7 target, Frieden et al., Lancet 2021, used by WHO and many
national programmes). Our own implementation of the idea.

EarlyRx's steps:
- Emergence: the first day of the rise in orders (alert.started).
- Detection: the first day the order data, replayed day by day, would have shown this alert.
- Notification: the health officer approving the first action on it (measured from when EarlyRx first showed it).
- Early response: the first ASHA field report from the area after that approval.

Detection is counted on the order data's own dates. Notification and response are counted on the clock, because they
are people acting in the app. The two are never subtracted from each other.
"""

from __future__ import annotations

from datetime import date, datetime

from .models import Timeliness, TimeStep

TARGETS = {"detect": 7, "notify": 1, "respond": 7}


def _days(a: datetime, b: datetime) -> float:
    return max(0.0, round((b - a).total_seconds() / 86400, 1)) + 0.0  # + 0.0 turns -0.0 into 0.0


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        out = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return out.replace(tzinfo=None) if out.tzinfo else out


def _step(key: str, label: str, start: datetime | None, end: datetime | None, now: datetime,
          start_label: str, end_label: str) -> TimeStep:
    target = TARGETS[key]
    if start is None:
        return TimeStep(key=key, label=label, target_days=target, status="waiting", start=start_label, end=end_label)
    if end is None:
        elapsed = _days(start, now)
        return TimeStep(key=key, label=label, target_days=target, days=elapsed,
                        status="late" if elapsed > target else "running", start=start_label, end=end_label,
                        started_at=start.isoformat(timespec="minutes"))
    days = max(0.0, _days(start, end))
    return TimeStep(key=key, label=label, target_days=target, days=days, status="met" if days <= target else "missed",
                    start=start_label, end=end_label, started_at=start.isoformat(timespec="minutes"),
                    ended_at=end.isoformat(timespec="minutes"))


def timeliness(started: date, detected: date | None, seen_at: str | None, approved_at: str | None,
               responded_at: str | None, now: datetime) -> Timeliness:
    det = _step("detect", "Detect", datetime.combine(started, datetime.min.time()),
                datetime.combine(detected, datetime.min.time()) if detected else None,
                datetime.combine(detected or started, datetime.min.time()),
                "first rise in orders", "EarlyRx alert")
    seen, approved, responded = _parse(seen_at), _parse(approved_at), _parse(responded_at)
    notify = _step("notify", "Notify", seen, approved, now, "alert shown", "officer approved an action")
    respond = _step("respond", "Respond", approved, responded if approved and responded and responded >= approved else None,
                    now, "officer approved", "first ASHA field report")
    steps = [det, notify, respond]
    if any(s.status in {"missed", "late"} for s in steps):
        verdict = "behind"
    elif all(s.status == "met" for s in steps):
        verdict = "met"
    else:
        verdict = "on_track"
    return Timeliness(steps=steps, verdict=verdict)  # type: ignore[arg-type]
