"""The CDC's EWMA alert, run beside EarlyRx's own rule as a second opinion.

ESSENCE (the CDC's National Syndromic Surveillance Program tool) flags a daily count with an exponentially weighted
moving average tested against the mean of a 28-day baseline that ends 2 days before (the guardband), with two
smoothing weights: 0.4 for a gradual rise and 0.9 for a sudden one. The larger test statistic is compared with a
Student-t: p < 0.01 is red, p < 0.05 yellow, otherwise blue, and grey when there are fewer than 11 baseline days.

Method as described by CDCgov/pynssp's detectors/ewma.py (alert_ewma, ewma_loop; Apache-2.0) and its R parent Rnssp.
Re-implemented here from that description, with a small Student-t so the server needs no SciPy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

B, G, W1, W2 = 28, 2, 0.4, 0.9
MIN_BASELINE = 11
RED_P, YELLOW_P = 0.01, 0.05

EwmaColour = Literal["red", "yellow", "blue", "grey"]


# ----------------------------------------------------------------- Student-t (no SciPy)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularised incomplete beta (modified Lentz)."""
    tiny, eps = 1e-300, 1e-14
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_sf(t: float, df: float) -> float:
    """P(T > t) for Student's t with df degrees of freedom."""
    tail = 0.5 * _betainc(df / 2.0, 0.5, df / (df + t * t))
    return tail if t >= 0 else 1.0 - tail


@lru_cache(maxsize=256)
def t_ppf(q: float, df: float) -> float:
    """The t value with P(T <= t) = q (bisection on the survival function; q in (0.5, 1))."""
    lo, hi = 0.0, 100.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 1.0 - t_sf(mid, df) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ----------------------------------------------------------------- the detector


@dataclass(frozen=True)
class EwmaResult:
    colour: EwmaColour
    p: float | None
    statistic: float | None
    expected: float | None  # baseline mean the latest day was tested against
    smoothed: float | None  # the EWMA value (sudden-rise weight) on the latest day
    baseline_days: int


def _sd(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def ewma_series(counts: list[float], b: int = B, g: int = G, w1: float = W1, w2: float = W2) -> list[EwmaResult]:
    """Run the detector over a daily series (oldest first). One result per day; early days are grey."""
    n = len(counts)
    z1, z2 = list(counts), list(counts)
    out: list[EwmaResult] = []
    for i in range(n):
        if i > 0:
            z1[i] = w1 * counts[i] + (1 - w1) * z1[i - 1]
            z2[i] = w2 * counts[i] + (1 - w2) * z2[i - 1]
        end = i - g  # the baseline stops g days before day i (exclusive)
        start = max(0, end - b)
        base = counts[start:end] if end > 0 else []
        if len(base) < MIN_BASELINE:
            out.append(EwmaResult("grey", None, None, None, None, len(base)))
            continue
        nb = len(base)
        mu = sum(base) / nb
        sigma = _sd(base)
        dfree = nb - 1
        ucl_alert, ucl_warn = t_ppf(1 - RED_P, dfree), t_ppf(1 - YELLOW_P, dfree)
        stats: list[float] = []
        for w, z in ((w1, z1), (w2, z2)):
            corr = math.sqrt(w / (2 - w) + 1 / nb - 2 * (1 - w) ** (g + 1) * (1 - (1 - w) ** nb) / nb)
            min_sigma = (w / ucl_warn) * (1 + 0.5 * (1 - w) ** 2)
            constant = (0.1289 - (0.2414 - 0.1826 * (1 - w) ** 4) * math.log(10 * YELLOW_P)) * (w / ucl_warn)
            s = max(min_sigma, sigma * corr + constant)
            stat = (z[i] - mu) / s
            if abs(stat) > ucl_alert:  # cap so one extreme day does not swamp the following days' EWMA
                z[i] = mu + math.copysign(ucl_alert, stat) * s
            stats.append(stat)
        stat = max(stats)
        p = t_sf(stat, dfree)
        colour: EwmaColour = "red" if p < RED_P else "yellow" if p < YELLOW_P else "blue"
        out.append(EwmaResult(colour, round(p, 5), round(stat, 3), round(mu, 2), round(z2[i], 2), nb))
    return out


def ewma_latest(counts: list[float]) -> EwmaResult:
    """The detector's verdict for the last day of the series."""
    return ewma_series(counts)[-1] if counts else EwmaResult("grey", None, None, None, None, 0)
