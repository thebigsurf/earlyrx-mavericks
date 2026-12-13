"""The demand signal: baselines, ratios, breadth, co-movement, alert clusters, confidence,
the ASHA confidence loop and the distributor stock radar.

Method, in plain words
----------------------
Baseline   For each (pin code, medicine group) and each day D, the baseline is the median daily
           units over the 28 days D-34 .. D-7 (so the most recent 7 days, where an outbreak would
           sit, are excluded). It is weekday-aware: the median is multiplied by a shrunk factor
           (median of the four same-weekday values / overall median, halfway to 1, clipped).
Recent     The last 3 days are compared with their baselines: ratio = (recent + 0.5) / (baseline + 0.5).
Chronic    BP and diabetes orders are the stable denominator. If a pin's chronic volume moved
           (a scheme, a holiday), the group ratio is divided by that factor (clipped 0.9-1.4).
z          Robust z: excess daily units over sigma/sqrt(3), sigma = max(1.4826*MAD, sqrt(median), 1).
Breadth    History stores how many chemists ordered a group per day (not who), so breadth is the share of
           the pin's not-yet-ordering chemists who are now ordering: (recent - normal) / (chemists - normal).
           One chemist bulk-buying gives breadth near 0, however large the volume.
Levels     alert  : ratio >= 1.7, z >= 2.5, breadth >= 0.25, >= 1 extra chemist, >= 30 recent units and a real
                    baseline (>= 15 units in the 3 baseline days; a group that is normally absent cannot alert alone)
           watch  : ratio >= 1.35, z >= 2, breadth >= 0.20, >= 15 recent units
           Co-movement: a cell with ratio >= 1.7, z >= 2.5 and chemist participation rising (breadth >= 0.05) that
           sits next to an alerting cell of the same group is promoted to alert. Believing a neighbour is how a
           weakly measured pin joins a real cluster.
           A big ratio with no wider participation is flagged "concentrated_volume" and stays normal (the ORS decoy).
Clusters   Alerting pins of the same group within 3 km of each other form one alert. Neighbouring
           watch-only pins (two or more) form a watch.
Confidence signal strength (ratio and z, capped) x breadth factor x co-movement bonus, then moved by
           ASHA reports in log-odds space: counts above the background rate raise it, near-zero counts lower it.
Status     confirmed : confidence >= 0.70, and at least two reports above the background rate from two DIFFERENT
                       ASHAs, with at least 25 households visited across those reports (one worker, however many
                       visits, never confirms an alert)
           dismissed : two or more ASHA reports near zero and none above background
           open      : otherwise
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from . import realdata
from .blindspots import blind_spots
from .catalogue import Catalogue, display_name
from .config import Settings
from .errors import NotFound
from .ewma import EwmaResult, ewma_latest
from .models import (
    Alert,
    Cell,
    EwmaCheck,
    PinDetail,
    RadarItem,
    RadarSku,
    ReportSummary,
    SeasonContext,
    SeriesPoint,
    SignalResponse,
    Suppressed,
)
from .seven17 import timeliness
from .store import Reference, Store, utc_now

SERIES_DAYS = 60
RECENT_DAYS = 3
EWMA_DAYS = 56  # enough history for the CDC EWMA's 28-day baseline, 2-day guardband and its smoothing to settle
NEIGHBOUR_KM = 3.0


@dataclass(frozen=True)
class Thresholds:
    alert_ratio: float = 1.7
    alert_z: float = 2.5
    alert_breadth: float = 0.25
    alert_extra_chemists: float = 1.0
    alert_min_units: float = 30.0
    alert_min_baseline: float = 15.0
    watch_ratio: float = 1.35
    watch_z: float = 2.0
    watch_breadth: float = 0.20
    watch_min_units: float = 15.0
    comove_breadth: float = 0.05
    chronic_clip: tuple[float, float] = (0.9, 1.4)
    chronic_min_volume: float = 6.0


T = Thresholds()

# Groups that can co-move with each other (used for the co-movement bonus and the explanation).
RELATED_GROUPS: dict[str, tuple[str, ...]] = {
    "diarrhoea": ("fever",),
    "fever": ("diarrhoea", "respiratory"),
    "respiratory": ("allergy", "fever", "tb_watch"),
    "allergy": ("respiratory",),
    "heat": ("diarrhoea",),
}
# Which ASHA-report fields speak to which alert group, and the normal share of households affected.
ASHA_FIELDS: dict[str, tuple[str, ...]] = {
    "diarrhoea": ("diarrhoea",),
    "fever": ("fever",),
    "respiratory": ("cough", "breathing"),
    "allergy": ("rash",),
    "heat": ("fever", "rash"),
    "fungal": ("rash",),
    "tb_watch": ("cough",),
}
BACKGROUND_RATE: dict[str, float] = {
    "diarrhoea": 0.02, "fever": 0.05, "respiratory": 0.06, "allergy": 0.02,
    "heat": 0.04, "fungal": 0.02, "tb_watch": 0.03,
}
NON_SIGNAL_GROUPS = {"other"}
# First-line molecules per group, used to put the obvious stock first on the radar (substring match on molecule).
FIRST_LINE_MOLECULES: dict[str, tuple[str, ...]] = {
    "diarrhoea": ("rehydration", "zinc"),
    "fever": ("paracetamol",),
    "heat": ("glucose", "dextrose", "electrolyte", "rehydration"),
    "allergy": ("cetirizine", "fexofenadine"),
    "respiratory": ("salbutamol", "levocetirizine", "ambroxol", "montelukast"),
    "fungal": ("clotrimazole", "terbinafine"),
}
RADAR_WEIGHTS = (0.4, 0.3, 0.2, 0.1)  # share of the suggested group stock given to each ranked SKU
# Alert status rule (shown in the UI):
#   confirmed  when confidence >= CONFIRM_AT and at least CONFIRM_REPORTS reports above the background rate come
#              from at least CONFIRM_ASHAS different ASHAs who visited at least CONFIRM_HOUSEHOLDS households in all
#   dismissed  when at least DISMISS_REPORTS reports are near zero and none is above background
#   open       otherwise
CONFIRM_AT = 0.70
CONFIRM_REPORTS = 2   # one visit can raise confidence but never confirms an alert alone
CONFIRM_ASHAS = 2     # ... and the raising reports must come from different ASHAs
CONFIRM_HOUSEHOLDS = 25  # ... covering at least this many households between them
DISMISS_REPORTS = 2
MAX_REPORT_DELTA = 1.0  # cap on the log-odds one report can add (about +0.2 to +0.4 in probability)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def _sigmoid(x: float) -> float:
    # Keep the exponent non-positive even after many consecutive low reports.
    e = math.exp(-abs(x))
    return 1 / (1 + e) if x >= 0 else e / (1 + e)


# ------------------------------------------------------------------------ cells


@dataclass
class CellStats:
    pin: str
    group: str
    today: float
    baseline: float
    ratio: float
    ratio_raw: float
    z: float
    breadth: float
    level: str
    recent_units: float
    recent_baseline: float
    c_recent: float
    c_base: float
    started: date
    flags: list[str] = field(default_factory=list)
    series: list[tuple[date, float, float]] = field(default_factory=list)
    ewma: EwmaResult | None = None


@dataclass
class Snapshot:
    as_of: date
    cells: dict[tuple[str, str], CellStats]
    chronic_factor: dict[str, float]


@dataclass(frozen=True)
class LiveCount:
    pin: str
    group: str
    units: float
    chemist_id: str


def _baseline_row(m: np.ndarray, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Baseline, window median and window MAD for every column on day index t."""
    lo, hi = max(0, t - 34), t - 6
    cols = m.shape[1]
    if hi <= lo:
        zeros = np.zeros(cols)
        return zeros, zeros, zeros
    win = m[lo:hi]
    med = np.median(win, axis=0)
    mad = np.median(np.abs(win - med), axis=0)
    same = [t - 7 * j for j in range(1, 5) if t - 7 * j >= 0]
    weekday_med = np.median(m[same], axis=0) if same else med
    safe = np.where(med > 0, med, 1.0)
    factor = np.clip(1 + 0.5 * (np.where(med > 0, weekday_med / safe, 1.0) - 1), 0.6, 1.5)
    base = np.where(med > 0, med * factor, win.mean(axis=0))
    return base, med, mad


class SignalEngine:
    """Computes cells from history plus live orders. Pure maths; no I/O after construction."""

    def __init__(self, ref: Reference, settings: Settings) -> None:
        self.ref = ref
        history = ref.history
        if settings.demo_as_of:
            history = history[history["date"] <= settings.demo_as_of]
        self.dates = list(pd.date_range(history["date"].min(), history["date"].max()))
        groups = sorted({g["id"] for g in ref.groups} | set(history["group"]))
        pins = sorted({p["pin"] for p in ref.pincodes} | set(history["pin"]))
        self.groups, self.pins = groups, pins
        self.columns = [(p, g) for p in pins for g in groups]
        index = {c: i for i, c in enumerate(self.columns)}
        self._index = index
        n_days = len(self.dates)
        self.units = np.zeros((n_days, len(self.columns)))
        self.chem = np.zeros((n_days, len(self.columns)))
        day_pos = {d: i for i, d in enumerate(self.dates)}
        for row in history.itertuples(index=False):
            col, day = index.get((row.pin, row.group)), day_pos.get(row.date)
            if col is not None and day is not None:
                self.units[day, col] += row.units
                self.chem[day, col] += row.chemists_ordering
        self.chemists_per_pin: dict[str, int] = {}
        for c in ref.chemists:
            self.chemists_per_pin[c["pin"]] = self.chemists_per_pin.get(c["pin"], 0) + 1
        self.neighbours = self._neighbour_map()
        self.chronic_cols = {
            p: [index[(p, g["id"])] for g in ref.groups if g.get("is_chronic") and (p, g["id"]) in index]
            for p in pins
        }

    @property
    def as_of(self) -> date:
        return self.dates[-1].date()

    def _neighbour_map(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {p["pin"]: set() for p in self.ref.pincodes}
        pins = self.ref.pincodes
        for i, a in enumerate(pins):
            for b in pins[i + 1:]:
                if a["pin"] != b["pin"] and haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) < NEIGHBOUR_KM:
                    out[a["pin"]].add(b["pin"])
                    out[b["pin"]].add(a["pin"])
        return out

    def snapshot(self, live: list[LiveCount], last: int | None = None, *, levels_only: bool = False) -> Snapshot:
        """Signal as of the last day of history (with today's live orders), or as of an earlier day `last` (an index
        into self.dates) for replaying when an alert would first have shown. Live orders only count on the last day.
        Detection replay only needs levels, so it skips chart series, EWMA and start dates."""
        final = len(self.dates) - 1
        last = final if last is None else max(0, min(last, final))
        if last != final:
            live = []
        units, chem = (self.units.copy(), self.chem.copy()) if live else (self.units, self.chem)
        live_chemists: dict[int, set[str]] = {}
        for item in live:
            col = self._index.get((item.pin, item.group))
            if col is None:
                continue
            units[last, col] += item.units
            live_chemists.setdefault(col, set()).add(item.chemist_id)
        for col, who in live_chemists.items():
            chem[last, col] += len(who)

        recent_start = max(0, last - RECENT_DAYS + 1)
        t0 = recent_start if levels_only else max(0, last - SERIES_DAYS - RECENT_DAYS)
        base_rows = {t: _baseline_row(units, t)[0] for t in range(t0, last)}
        base_t, med_t, mad_t = _baseline_row(units, last)
        base_rows[last] = base_t
        _, c_med, _ = _baseline_row(chem, last)
        win_lo = max(0, last - 34)
        c_win_max = chem[win_lo:max(win_lo + 1, last - 6)].max(axis=0)

        recent_u = units[recent_start:last + 1].sum(axis=0)
        recent_b = sum(base_rows[t] for t in range(recent_start, last + 1))
        c_recent = chem[recent_start:last + 1].mean(axis=0)

        chronic_factor: dict[str, float] = {}
        for pin, cols in self.chronic_cols.items():
            r, b = float(recent_u[cols].sum()), float(recent_b[cols].sum()) if cols else 0.0
            factor = 1.0
            if cols and b >= T.chronic_min_volume:
                factor = min(max((r + 1) / (b + 1), T.chronic_clip[0]), T.chronic_clip[1])
            chronic_factor[pin] = factor

        cells: dict[tuple[str, str], CellStats] = {}
        for (pin, group), col in self._index.items():
            factor = chronic_factor.get(pin, 1.0)
            ratio_raw = (recent_u[col] + 0.5) / (recent_b[col] + 0.5)
            ratio = ratio_raw / factor
            sigma = max(1.4826 * mad_t[col], math.sqrt(max(med_t[col], 1.0)), 1.0)
            z = ((recent_u[col] / RECENT_DAYS) / factor - recent_b[col] / RECENT_DAYS) / (sigma / math.sqrt(RECENT_DAYS))
            n_chem = self.chemists_per_pin.get(pin, 0)
            denom = max(n_chem, c_win_max[col], c_recent[col], 1.0)
            breadth = float(np.clip((c_recent[col] - c_med[col]) / max(denom - c_med[col], 1.0), 0, 1))
            level, flags = self._level(group, float(ratio), float(z), breadth, float(recent_u[col]),
                                       float(c_recent[col] - c_med[col]), float(recent_b[col]))
            cells[(pin, group)] = CellStats(
                pin=pin, group=group, today=float(units[last, col]), baseline=float(base_t[col]),
                ratio=float(ratio), ratio_raw=float(ratio_raw), z=float(z), breadth=breadth, level=level,
                recent_units=float(recent_u[col]), recent_baseline=float(recent_b[col]),
                c_recent=float(c_recent[col]), c_base=float(c_med[col]),
                started=self.dates[last].date(),
                flags=flags,
            )
        self._promote_by_comovement(cells)
        if not levels_only:
            for key, cell in cells.items():
                col = self._index[key]
                cell.series = [(self.dates[t].date(), float(units[t, col]), float(base_rows[t][col]))
                               for t in range(max(0, last - SERIES_DAYS + 1), last + 1)]
                cell.ewma = ewma_latest(units[max(0, last - EWMA_DAYS + 1):last + 1, col].tolist())
                if cell.level != "normal":
                    cell.started = self._started(units, base_rows, col, last)
        return Snapshot(as_of=self.dates[last].date(), cells=cells, chronic_factor=chronic_factor)

    def _promote_by_comovement(self, cells: dict[tuple[str, str], CellStats]) -> None:
        """Promote strong cells with rising participation that touch an alerting neighbour (same group)."""
        alerting = {k for k, c in cells.items() if c.level == "alert"}
        for (pin, group), cell in cells.items():
            if cell.level == "alert" or group in NON_SIGNAL_GROUPS or self.ref.is_chronic(group):
                continue
            strong = (cell.ratio >= T.alert_ratio and cell.z >= T.alert_z and cell.breadth >= T.comove_breadth
                      and cell.c_recent > cell.c_base and cell.recent_units >= T.alert_min_units)
            if strong and any((n, group) in alerting for n in self.neighbours.get(pin, ())):
                cell.level = "alert"
                cell.flags = ["promoted_by_neighbour"]

    def _level(self, group: str, ratio: float, z: float, breadth: float, recent: float,
               extra_chemists: float, baseline: float) -> tuple[str, list[str]]:
        if group in NON_SIGNAL_GROUPS or self.ref.is_chronic(group):
            return "normal", []
        if (ratio >= T.alert_ratio and z >= T.alert_z and breadth >= T.alert_breadth
                and extra_chemists >= T.alert_extra_chemists and recent >= T.alert_min_units
                and baseline >= T.alert_min_baseline):
            return "alert", []
        if ratio >= T.watch_ratio and z >= T.watch_z and breadth >= T.watch_breadth and recent >= T.watch_min_units:
            return "watch", []
        if ratio >= T.alert_ratio and z >= T.watch_z and breadth < T.watch_breadth and recent >= T.alert_min_units:
            return "normal", ["concentrated_volume"]
        return "normal", []

    def _started(self, units: np.ndarray, base_rows: dict[int, np.ndarray], col: int, last: int) -> date:
        """First day of the unbroken run, ending today, where the 3-day ratio is at least the watch ratio."""
        first = last
        for t in range(last, max(min(base_rows), RECENT_DAYS) - 1, -1):
            u = units[t - RECENT_DAYS + 1:t + 1, col].sum()
            b = sum(base_rows[k][col] for k in range(t - RECENT_DAYS + 1, t + 1) if k in base_rows)
            if (u + 0.5) / (b + 0.5) >= T.watch_ratio:
                first = t
            else:
                break
        return self.dates[first].date()


# ------------------------------------------------------------------ ASHA loop


def relevant_cases(group: str, report: dict[str, Any]) -> int:
    return sum(int(report.get(f, 0)) for f in ASHA_FIELDS.get(group, ()))


def _needs_check(group: str, report: dict[str, Any]) -> bool:
    """An uncertain count is neither evidence of a rise nor a verified zero."""
    unsure = report.get("unsure") or []
    return (not report.get("households_visited") or "households_visited" in unsure
            or any(field in unsure for field in ASHA_FIELDS.get(group, ())))


def report_delta(group: str, report: dict[str, Any]) -> float:
    """Change in log-odds from one ASHA report for an alert of `group`.

    Counts above the household background rate push confidence up; near-zero counts push it down.
    Reports that cannot speak to the group (for example eye infections) change nothing.
    """
    if group not in ASHA_FIELDS or _needs_check(group, report):
        return 0.0
    households = max(int(report.get("households_visited", 0)), 10)
    expected = households * BACKGROUND_RATE[group]
    cases = relevant_cases(group, report)
    delta = max(-1.5, min(MAX_REPORT_DELTA, 0.8 * math.log((cases + 0.5) / (expected + 0.5))))
    if group == "diarrhoea" and report.get("water_issue_reported") and cases > expected:
        delta += 0.4
    return round(min(delta, MAX_REPORT_DELTA), 3)


def apply_reports(base: float, group: str, reports: list[dict[str, Any]]) -> tuple[float, str, list[float]]:
    """Fold reports into a base confidence. Returns (confidence, status, per-report deltas).

    Confirmed needs confidence >= CONFIRM_AT plus at least CONFIRM_REPORTS raised reports from at least
    CONFIRM_ASHAS different ASHAs (by `asha_id`) covering at least CONFIRM_HOUSEHOLDS households. Near-zero
    reports still lower confidence.
    """
    logit, deltas = _logit(base), []
    for rep in reports:
        d = report_delta(group, rep)
        deltas.append(d)
        logit += d
    conf = min(max(_sigmoid(logit), 0.05), 0.98)
    raised_reps = [r for r, d in zip(reports, deltas, strict=True) if d > 0.2]
    raised_count = len(raised_reps)
    raised = raised_count > 0
    near_zero = sum(1 for d in deltas if d < -0.2)
    ashas = {r.get("asha_id") for r in raised_reps if r.get("asha_id")}
    households = sum(int(r.get("households_visited", 0)) for r in raised_reps)
    status = "open"
    if (raised_count >= CONFIRM_REPORTS and len(ashas) >= CONFIRM_ASHAS
            and households >= CONFIRM_HOUSEHOLDS and conf >= CONFIRM_AT):
        status = "confirmed"
    elif near_zero >= DISMISS_REPORTS and not raised:
        status = "dismissed"
    return round(conf, 3), status, deltas


# ------------------------------------------------------------------ alerts


def _chronic_reason(factor: float) -> str:
    """BP and diabetes orders are the yardstick; the factor is clipped, so only the middle of the range is "steady"."""
    if factor <= T.chronic_clip[0] + 1e-9:
        return (f"Chronic medicines (BP, diabetes) are not rising here (about {factor:.1f}x or lower), "
                "so this is not chemists ordering more of everything.")
    if factor >= 1.1:
        return (f"Chronic medicines (BP, diabetes) are up about {factor:.1f}x too, so part of this rise may be chemists "
                "ordering more of everything; the ratio above already allows for that.")
    return (f"Chronic medicines (BP, diabetes) are steady at about {factor:.1f}x, "
            "so this is not just chemists ordering more of everything.")


def _components(nodes: set[str], neighbours: dict[str, set[str]]) -> list[list[str]]:
    seen: set[str] = set()
    out: list[list[str]] = []
    for start in sorted(nodes):
        if start in seen:
            continue
        stack, comp = [start], []
        seen.add(start)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in neighbours.get(cur, set()) & nodes:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        out.append(sorted(comp))
    return out


def base_confidence(ratio: float, z: float, breadth: float, n_pins: int, related_up: int) -> float:
    """signal strength (ratio and z, capped) x breadth factor x co-movement bonus, capped at 0.9."""
    strength = 0.6 * min(max((ratio - 1) / 1.5, 0), 1) + 0.4 * min(max(z / 6, 0), 1)
    breadth_factor = 0.4 + 0.6 * min(max(breadth, 0), 1)
    bonus = 1 + 0.08 * min(max(n_pins - 1, 0), 3) + 0.05 * min(related_up, 2)
    return round(min(0.9, strength * breadth_factor * bonus), 3)


def _ewma_check(cell: CellStats) -> EwmaCheck:
    e = cell.ewma
    if e is None:
        return EwmaCheck(colour="grey", today=round(cell.today, 1), pin=cell.pin)
    return EwmaCheck(colour=e.colour, p=e.p, expected=e.expected, today=round(cell.today, 1), pin=cell.pin)


def _ewma_rank(check: EwmaCheck) -> tuple[int, float]:
    order = {"red": 0, "yellow": 1, "blue": 2, "grey": 3}
    return order[check.colour], check.p if check.p is not None else 1.0


def _ewma_reason(check: EwmaCheck, area: str) -> str:
    where = f"{area} ({check.pin})"
    if check.colour == "grey":
        return f"The CDC's EWMA method has too little history in {where} to judge (it needs 11 baseline days)."
    p = "below 0.001" if (check.p or 0) < 0.001 else f"{check.p:.3f}"
    if check.colour in ("red", "yellow"):
        return (f"The CDC's EWMA method (used in its ESSENCE system) agrees: in {where} today's {check.today:g} is "
                f"against a baseline of about {check.expected:g}, p {p} ({check.colour}).")
    return (f"The CDC's EWMA method does not flag {where} on its own (p {p}); EarlyRx's rule also weighs how many "
            f"shops are ordering, which the EWMA does not.")


def _x(value: float) -> str:
    return f"{value:.1f}x"


def _ratio_reason(cell: CellStats, area: str, factor: float) -> str:
    """Spell out the headline ratio: which days, against what, and why one day on the chart gives another number.

    The headline is the last RECENT_DAYS days together against the usual for those same days (each day's usual is the
    weekday-aware median of the 28 days ending a week earlier), then divided by the chronic-medicine factor. The chart
    plots single days, so today's units over today's usual is a different, noisier figure. Both are true."""
    def whole(v: float) -> int:
        return int(v + 0.5)  # halves round up, as the chart's own label does (26.5 reads 27 in both places)

    text = (f"How {_x(cell.ratio)} is worked out: in {area} the last {RECENT_DAYS} days had {whole(cell.recent_units)} units "
            f"against about {whole(cell.recent_baseline)} usual for those days ({_x(cell.ratio_raw)}).")
    if factor <= T.chronic_clip[0] + 1e-9:
        text += (f" Chronic medicines there were below usual over the same days; the allowance for that is capped at "
                 f"{factor:.1f}x, which gives {_x(cell.ratio)}.")
    elif abs(factor - 1.0) >= 0.005:
        text += (f" Chronic medicines there ran at about {factor:.1f}x of usual over the same days, and allowing for "
                 f"that gives {_x(cell.ratio)}.")
    if cell.baseline > 0:
        text += (f" Today alone is {whole(cell.today)} units against about {whole(cell.baseline)} usual "
                 f"({_x(cell.today / cell.baseline)}), which is the last point on the chart.")
    return text


if TYPE_CHECKING:
    from .extended import ExtendedData


class SignalService:
    """Everything the API needs from the signal: cells, alerts, radar. Recomputes when state changes."""

    def __init__(self, ref: Reference, store: Store, catalogue: Catalogue, settings: Settings,
                 extended: "ExtendedData | None" = None) -> None:
        self.ref, self.store, self.catalogue, self.settings = ref, store, catalogue, settings
        self.extended = extended
        self.engine = SignalEngine(ref, settings)
        self._lock = threading.Lock()
        self._cache_version = -1
        self._snapshot: Snapshot | None = None
        self._alerts: list[Alert] = []
        self._day_levels: dict[int, dict[tuple[str, str], str]] = {}  # replayed history; it never changes

    # ------------------------------------------------------------- live inputs

    def _live_counts(self) -> list[LiveCount]:
        out: list[LiveCount] = []
        for order in self.store.list_orders():
            # Units EarlyRx itself suggested because of an alert are left out, so its own nudge is never read as a
            # new rise in illness. Each item's prompted units come off its lines in order.
            prompted = dict(order.get("prompted") or {})
            for line in order.get("lines", []):
                if line.get("group") and line.get("sku_id"):
                    qty = float(line.get("qty", 1))
                    cut = min(qty, float(prompted.get(line["sku_id"], 0)))
                    if cut:
                        prompted[line["sku_id"]] = prompted[line["sku_id"]] - cut
                    if qty - cut > 0:
                        out.append(LiveCount(order["pin"], line["group"], qty - cut, order["chemist_id"]))
        # Parts of a split order sent to the chemist's other distributors are demand too: without them, a shortage at
        # the usual distributor would hide exactly the buying an outbreak causes.
        for order in self.store.list_external_orders():
            for line in order.get("lines", []):
                if line.get("group") and line.get("sku_id") and float(line.get("qty", 0)) > 0:
                    out.append(LiveCount(order["pin"], line["group"], float(line["qty"]), order["chemist_id"]))
        return out

    def _refresh(self) -> None:
        with self._lock:
            if self._snapshot is not None and self._cache_version == self.store.version:
                return
            version = self.store.version
            self._snapshot = self.engine.snapshot(self._live_counts())
            self._alerts = self._build_alerts(self._snapshot, self.store.list_asha_reports())
            self._record_seen(self._alerts)
            # A concurrent write may have arrived after we read the inputs. Never mark it as processed.
            # add_alert_seen does not bump the signal version.
            self._cache_version = version

    def _levels_on(self, t: int) -> dict[tuple[str, str], str]:
        if t not in self._day_levels:
            snap = self.engine.snapshot([], last=t, levels_only=True)
            self._day_levels[t] = {k: c.level for k, c in snap.cells.items()}
        return self._day_levels[t]

    def _detected(self, alert: Alert) -> date:
        """First data day, from the start of the rise, on which any of the alert's pin codes was at its level."""
        dates = [d.date() for d in self.engine.dates]
        final = len(dates) - 1
        wanted = {"alert"} if alert.level == "alert" else {"alert", "watch"}
        start = dates.index(date.fromisoformat(alert.started)) if date.fromisoformat(alert.started) in dates else final
        for t in range(start, final):
            levels = self._levels_on(t)
            if any(levels.get((p, alert.group)) in wanted for p in alert.pins):
                return dates[t]
        return dates[final]

    def _record_seen(self, alerts: list[Alert]) -> None:
        seen = {r["alert_id"] for r in self.store.list_alerts_seen()}
        for alert in alerts:
            if alert.alert_id not in seen:
                self.store.add_alert_seen({"alert_id": alert.alert_id, "at": utc_now()})

    def _with_timeliness(self, alert: Alert) -> Alert:
        """Add when the alert was detected and its 7-1-7 timeliness."""
        seen = {r["alert_id"]: r["at"] for r in self.store.list_alerts_seen()}
        approvals: dict[str, str] = {}
        for a in self.store.list_approvals():
            at = str(a.get("created_at", ""))
            if a.get("alert_id") and (a["alert_id"] not in approvals or at < approvals[a["alert_id"]]):
                approvals[a["alert_id"]] = at
        now = datetime.fromisoformat(utc_now().replace("Z", "+00:00")).replace(tzinfo=None)
        detected = self._detected(alert)
        approved = approvals.get(alert.alert_id)
        responded = next((r.created_at for r in sorted(alert.reports, key=lambda r: r.created_at)
                          if approved and r.created_at >= approved), None)
        alert.detected = detected.isoformat()
        alert.timeliness = timeliness(date.fromisoformat(alert.started), detected, seen.get(alert.alert_id), approved,
                                      responded, now)
        return alert

    @property
    def snapshot(self) -> Snapshot:
        self._refresh()
        assert self._snapshot is not None
        return self._snapshot

    # ----------------------------------------------------------------- signal

    def signal(self, days: int) -> SignalResponse:
        snap = self.snapshot
        days = max(1, min(days, SERIES_DAYS))
        cells = []
        for c in snap.cells.values():
            cells.append(Cell(
                pin=c.pin, group=c.group, today=round(c.today, 1), baseline=round(c.baseline, 2),
                ratio=round(c.ratio, 2), z=round(c.z, 2), breadth=round(c.breadth, 2), level=c.level,  # type: ignore[arg-type]
                series=[SeriesPoint(date=d.isoformat(), units=round(u, 1), baseline=round(b, 2)) for d, u, b in c.series[-days:]],
                ratio_raw=round(c.ratio_raw, 2), recent_units=round(c.recent_units, 1),
                recent_baseline=round(c.recent_baseline, 2), chemists_ordering=round(c.c_recent, 1),
                chemists_baseline=round(c.c_base, 1), flags=c.flags,
            ))
        cells.sort(key=lambda c: (-{"alert": 2, "watch": 1, "normal": 0}[c.level], -c.ratio))
        return SignalResponse(as_of=snap.as_of.isoformat(), cells=cells, suppressed=self.suppressed())

    def suppressed(self) -> list[Suppressed]:
        """Cells with a big rise but low breadth: shown so people can see the system declined to alert."""
        out = [
            Suppressed(pin=c.pin, area=self.ref.area(c.pin), group=c.group, ratio=round(c.ratio, 2),
                       breadth=round(c.breadth, 2),
                       why=f"High volume ({c.ratio:.1f}x normal) but only {round(c.breadth * 100)}% of chemists moved: "
                           "looks like one shop buying in bulk, not a wider rise. Not alerted.")
            for c in self.snapshot.cells.values() if "concentrated_volume" in c.flags
        ]
        return sorted(out, key=lambda s: -s.ratio)

    # ----------------------------------------------------------------- alerts

    def alerts(self) -> list[Alert]:
        self._refresh()
        return [a.model_copy(deep=True) for a in self._alerts]

    def alert(self, alert_id: str) -> Alert:
        for a in self.alerts():
            if a.alert_id == alert_id:
                return a
        raise NotFound("Alert", alert_id)

    def alert_detail(self, alert_id: str) -> Alert:
        """One alert with its detection day and 7-1-7 timeliness. Replaying history to find the detection day costs
        about a second the first time, so only the alert page asks for it."""
        a = self.alert(alert_id)
        with self._lock:
            a = self._with_timeliness(a)
        if self.extended is not None and self.extended.available:
            a.blind_spots = blind_spots(a.pins, self.engine.as_of, self.ref, self.extended.frame("orders"),
                                        self.extended.frame("asha_reports"), self.store.list_orders(),
                                        self.store.list_asha_reports())
        return a

    def _build_alerts(self, snap: Snapshot, reports: list[dict[str, Any]]) -> list[Alert]:
        neighbours = self.engine.neighbours
        alerts: list[Alert] = []
        for group in self.engine.groups:
            if group in NON_SIGNAL_GROUPS or self.ref.is_chronic(group):
                continue
            by_level = {"alert": set(), "watch": set()}
            for pin in self.engine.pins:
                cell = snap.cells.get((pin, group))
                if cell and cell.level in by_level:
                    by_level[cell.level].add(pin)
            for pins in _components(by_level["alert"], neighbours):
                alerts.append(self._make_alert(snap, group, pins, "alert", reports))
            for pins in _components(by_level["watch"], neighbours):
                if len(pins) >= 2:
                    alerts.append(self._make_alert(snap, group, pins, "watch", reports))
        alerts.sort(key=lambda a: (a.level != "alert", -a.confidence, -a.ratio))
        return alerts

    def _make_alert(self, snap: Snapshot, group: str, pins: list[str], level: str,
                    reports: list[dict[str, Any]]) -> Alert:
        cells = [snap.cells[(p, group)] for p in pins]
        ratio = max(c.ratio for c in cells)
        z = max(c.z for c in cells)
        breadth = sum(c.breadth for c in cells) / len(cells)
        related_up, related_flat = self._related(snap, group, pins)
        base = base_confidence(ratio, z, breadth, len(pins), len(related_up))
        if level == "watch":
            base = round(base * 0.7, 3)
        mine = sorted((r for r in reports if r.get("pin") in pins), key=lambda r: r.get("created_at", ""))
        conf, status, deltas = apply_reports(base, group, mine)

        label = self.ref.group_label(group)
        areas = ", ".join(f"{self.ref.area(p)} ({p})" for p in pins)
        reasons = [
            (f"{label} medicine orders are {_x(ratio)} their normal level in {areas}." if len(pins) == 1 else
             f"{label} medicine orders are up to {_x(ratio)} their normal level (highest in "
             f"{self.ref.area(max(cells, key=lambda c: c.ratio).pin)}) across {len(pins)} neighbouring pin codes: "
             f"{areas}."),
            f"About {round(breadth * 100)}% of the chemists in these pin codes who do not normally order this are "
            f"ordering it now, so it is not one shop (breadth {breadth:.2f}).",
            f"The rise is statistically strong: robust z-score {z:.1f} (2.5 or more is unusual).",
        ]
        top = max(cells, key=lambda c: c.ratio)  # the headline ratio is this pin code's
        reasons.insert(1, _ratio_reason(top, self.ref.area(top.pin), snap.chronic_factor.get(top.pin, 1.0)))
        if len(pins) > 1:
            reasons.append(f"Neighbouring pin codes within {NEIGHBOUR_KM:.0f} km are rising together, which points to a shared cause.")
        for rg, rpin, rratio in related_up:
            reasons.append(f"{self.ref.group_label(rg)} orders are also up {_x(rratio)} in {self.ref.area(rpin)} ({rpin}).")
        for rg in related_flat:
            reasons.append(f"{self.ref.group_label(rg)} orders are flat, which fits this pattern better than a general illness wave.")
        checks = [_ewma_check(c) for c in cells]
        strongest = min(checks, key=_ewma_rank)
        reasons.append(_ewma_reason(strongest, self.ref.area(strongest.pin)))
        season = realdata.season(self.ref.data_dir, group, snap.as_of.month)
        if season:
            reasons.append(realdata.season_reason(season, label))
        factors = [snap.chronic_factor.get(p, 1.0) for p in pins]
        reasons.append(_chronic_reason(sum(factors) / len(factors)))
        summaries: list[ReportSummary] = []
        for rep, delta in zip(mine, deltas, strict=True):
            effect = "raised" if delta > 0.2 else "lowered" if delta < -0.2 else "neutral"
            cases = relevant_cases(group, rep)
            where = rep.get("locality", rep.get("locality_id", ""))
            if _needs_check(group, rep):
                reasons.append(f"ASHA report from {where} has uncertain counts. Confidence is unchanged until corrected.")
            else:
                reasons.append(
                    f"ASHA report from {where}: {cases} relevant case{'s' if cases != 1 else ''} among "
                    f"{rep.get('households_visited', 0)} households "
                    f"(normal is about {max(int(rep.get('households_visited', 0)), 10) * BACKGROUND_RATE.get(group, 0):.1f}); "
                    f"this {effect if effect != 'neutral' else 'did not change'} the confidence."
                )
            summaries.append(ReportSummary(
                report_id=rep["report_id"], delta=delta, locality_id=rep.get("locality_id", ""), locality=str(where),
                created_at=rep.get("created_at", ""), effect=effect,  # type: ignore[arg-type]
                relevant_cases=cases, households_visited=int(rep.get("households_visited", 0)),
            ))
        raised_reps = [r for r, d in zip(mine, deltas, strict=True) if d > 0.2]
        n_ashas = len({r.get("asha_id") for r in raised_reps if r.get("asha_id")})
        hh = sum(int(r.get("households_visited", 0)) for r in raised_reps)
        if status == "confirmed":
            reasons.append(f"Confirmed on the ground: {len(raised_reps)} reports above normal from {n_ashas} different ASHAs, "
                           f"{hh} households visited.")
        elif status == "open":
            reasons.append(
                f"Not confirmed yet: it takes {CONFIRM_REPORTS} reports above normal from {CONFIRM_ASHAS} different ASHAs, "
                f"covering at least {CONFIRM_HOUSEHOLDS} households. So far {len(raised_reps)} report"
                f"{'s' if len(raised_reps) != 1 else ''} above normal from {n_ashas} ASHA{'s' if n_ashas != 1 else ''}, "
                f"{hh} households.")
        reasons.insert(0, f"Confidence {round(conf * 100)}%: {'before ASHA reports ' + str(round(base * 100)) + '%' if mine else 'from order data only, awaiting ASHA verification'}.")

        return Alert(
            alert_id=f"{group}-{pins[0]}", pins=pins, group=group, level=level,  # type: ignore[arg-type]
            ratio=round(ratio, 2), breadth=round(breadth, 2), started=min(c.started for c in cells).isoformat(),
            confidence=conf, status=status,  # type: ignore[arg-type]
            asha_reports=len(mine), reasons=reasons, group_label=label, base_confidence=base,
            pin_details=[PinDetail(pin=c.pin, area=self.ref.area(c.pin), ratio=round(c.ratio, 2),
                                   breadth=round(c.breadth, 2), level=c.level, today=round(c.today, 1),  # type: ignore[arg-type]
                                   ewma=check, window_days=RECENT_DAYS, recent_units=round(c.recent_units, 1),
                                   recent_baseline=round(c.recent_baseline, 2), ratio_raw=round(c.ratio_raw, 2),
                                   chronic_factor=round(snap.chronic_factor.get(c.pin, 1.0), 2),
                                   baseline_today=round(c.baseline, 2))
                         for c, check in zip(cells, checks, strict=True)],
            reports=summaries, z=round(z, 2), ewma=strongest,
            season=SeasonContext(month=season.month, by_month=list(season.by_month), total=season.total,
                                 years=season.years, busy=season.busy) if season else None,
        )

    def _related(self, snap: Snapshot, group: str, pins: list[str]) -> tuple[list[tuple[str, str, float]], list[str]]:
        up: list[tuple[str, str, float]] = []
        flat: list[str] = []
        for rg in RELATED_GROUPS.get(group, ()):
            ratios = [(p, snap.cells[(p, rg)]) for p in pins if (p, rg) in snap.cells]
            risers = [(p, c) for p, c in ratios if c.ratio >= 1.3 and c.level != "normal"]
            if risers:
                best = max(risers, key=lambda pc: pc[1].ratio)
                up.append((rg, best[0], best[1].ratio))
            elif ratios and group == "fever" and rg == "respiratory" and all(c.ratio < 1.15 for _, c in ratios):
                flat.append(rg)
        return up, flat

    # ------------------------------------------------------------ explain context

    def explain_context(self, alert: Alert) -> dict[str, Any]:
        """Our own numbers for the agent: series, breadth, co-moving groups, decoy check, localities."""
        snap = self.snapshot
        per_pin = []
        for pin in alert.pins:
            cell = snap.cells[(pin, alert.group)]
            per_pin.append({
                "pin": pin, "area": self.ref.area(pin), "ratio_vs_normal": round(cell.ratio, 2),
                "z": round(cell.z, 1), "breadth": round(cell.breadth, 2),
                "units_last_14_days": [round(u, 1) for _, u, _ in cell.series[-14:]],
                "normal_units_per_day": round(cell.baseline, 1),
                "chemists_ordering_now": round(cell.c_recent, 1), "chemists_ordering_normally": round(cell.c_base, 1),
            })
        _, flat = self._related(snap, alert.group, alert.pins)
        co_moving = []
        for rg in RELATED_GROUPS.get(alert.group, ()):
            for pin in alert.pins:
                c = snap.cells.get((pin, rg))
                if c:
                    co_moving.append({"group": rg, "pin": pin, "ratio": round(c.ratio, 2)})
        decoys = [
            {"pin": c.pin, "group": c.group, "ratio": round(c.ratio, 2), "breadth": round(c.breadth, 2)}
            for c in snap.cells.values() if "concentrated_volume" in c.flags
        ]
        # An approved stop reaches an ASHA only through her own pin code (Services.asha_visits), so a locality in a
        # pin code with no ASHA on the roster would be a visit nobody is asked to make. Those pin codes are left off
        # the drafted list and named in the alert's blind spots instead.
        with_asha = {a["pin"] for a in self.ref.asha}
        localities = [
            {"locality_id": x["locality_id"], "pin": x["pin"], "name": x["name"], "landmark": x["landmark"],
             "households": x["households"]}
            for x in self.ref.localities if x["pin"] in alert.pins and x["pin"] in with_asha
        ]
        return {
            "as_of": snap.as_of.isoformat(), "started": alert.started, "group": alert.group,
            "pins": per_pin, "co_moving_groups": co_moving, "related_groups_flat": flat,
            "decoy_check": {
                "concentrated_volume_cells_elsewhere": decoys,
                "this_alert_breadth": alert.breadth,
                "note": "Concentrated cells are single-shop bulk buying and were NOT alerted.",
            },
            "chronic_medicine_factor": {p: round(snap.chronic_factor.get(p, 1.0), 2) for p in alert.pins},
            "asha_reports": [r.model_dump() for r in alert.reports],
            "localities": localities,
            "pins_without_asha": [p for p in alert.pins if p not in with_asha],
        }

    # ------------------------------------------------------------------ radar

    def radar(self) -> list[RadarItem]:
        """Distributor stock radar for pins the distributor serves, from watch and alert cells."""
        snap = self.snapshot
        served = {c["pin"] for c in self.ref.chemists
                  if c["chemist_id"] in set(self.ref.distributor.get("chemist_ids", [c["chemist_id"]]))}
        live_sales = self._live_sku_volume()
        cover, asked = self._stock_context()
        alert_of: dict[tuple[str, str], str] = {}
        for a in self._alerts:
            for p in a.pins:
                alert_of[(p, a.group)] = a.alert_id
        items: list[RadarItem] = []
        for (pin, group), cell in snap.cells.items():
            if pin not in served or cell.level == "normal":
                continue
            skus = [s for s in self.catalogue.skus.values() if s.group == group]
            if not skus:
                continue
            # No per-SKU history in the data contract, so rank first-line molecules first, then live approved
            # volume, then how many spoken/written aliases chemists use for the item (a proxy for demand).
            first_line = FIRST_LINE_MOLECULES.get(group, ())
            # Stock-outs first: an item chemists here already asked for and could not get is the one to send.
            skus.sort(key=lambda s: (-asked.get((pin, s.sku_id), {}).get("chemists", 0) == 0,
                                     not any(k in s.molecule.lower() for k in first_line),
                                     -asked.get((pin, s.sku_id), {}).get("chemists", 0),
                                     -live_sales.get(s.sku_id, 0.0), -len(s.aliases)))
            top = skus[:4]
            weights = [w / sum(RADAR_WEIGHTS[: len(top)]) for w in RADAR_WEIGHTS[: len(top)]]
            recent_daily = cell.recent_units / RECENT_DAYS
            group_qty = recent_daily * self.settings.cover_days
            reason = (
                f"{self.settings.cover_days} days of cover at today's pace ({recent_daily:.0f} units a day across "
                f"the group, {_x(cell.ratio)} normal) in {self.ref.area(pin)}."
            )
            items.append(RadarItem(
                pin=pin, area=self.ref.area(pin), group=group, ratio=round(cell.ratio, 2),
                chemists_affected=max(0, int(round(cell.c_recent - cell.c_base))), level=cell.level,  # type: ignore[arg-type]
                group_label=self.ref.group_label(group), alert_id=alert_of.get((pin, group)),
                skus=[self._radar_sku(s, w, group_qty, reason, pin, cover, asked)
                      for s, w in zip(top, weights, strict=True)],
            ))
        items.sort(key=lambda i: (i.level != "alert", -i.ratio))
        return items

    def _stock_context(self) -> tuple[dict[str, float], dict[tuple[str, str], dict[str, int]]]:
        """Days of cover per SKU at the distributor and who asked for what last week (simulated log plus live mentions)."""
        if self.extended is None:
            return {}, {}
        live = [{"pin": x.get("pin"), "chemist_id": x.get("chemist_id"), "sku_id": x.get("sku_id"),
                 "qty_wanted": x.get("qty_wanted", 0)} for x in self.store.list_stockouts()]
        return self.extended.cover_by_sku(), self.extended.asked_by_sku_pin(7, live)

    def _radar_sku(self, sku: Any, weight: float, group_qty: float, reason: str, pin: str,
                   cover: dict[str, float], asked: dict[tuple[str, str], dict[str, int]]) -> RadarSku:
        """One radar line. With stock and stock-out data the quantity adds the units already missed and the reason says why."""
        qty = max(1, math.ceil(group_qty * weight))
        brand = display_name(sku)
        days = cover.get(sku.sku_id)
        ask = asked.get((pin, sku.sku_id))
        if days is None and ask is None:
            return RadarSku(sku_id=sku.sku_id, brand=brand, suggested_qty=qty, reason=reason)
        cover_days = round(days, 1) if days is not None else None
        parts = []
        if days is not None:
            parts.append(f"{days:.0f} days of cover" if days >= 1 else "0 days of cover")
        if ask:
            n = ask["chemists"]
            parts.append(f"{n} {'chemist' if n == 1 else 'chemists'} in {self.ref.area(pin)} asked last week")
            qty += ask["short"]
        lead = ", ".join(parts)
        extra = f" plus {ask['short']} units already missed" if ask and ask["short"] else ""
        return RadarSku(sku_id=sku.sku_id, brand=brand, suggested_qty=qty, days_of_cover=cover_days,
                        reason=f"{lead[0].upper()}{lead[1:]}. {qty - (ask['short'] if ask else 0)} units cover "
                               f"{self.settings.cover_days} days at today's pace{extra}.")

    def _live_sku_volume(self) -> dict[str, float]:
        volume: dict[str, float] = {}
        for order in self.store.list_orders():
            for line in order.get("lines", []):
                if line.get("sku_id"):
                    volume[line["sku_id"]] = volume.get(line["sku_id"], 0.0) + float(line.get("qty", 1))
        return volume
