"""Real open data that sits beside the simulated demo: how the alert's season compares with the IDSP record, and
which catalogue brands were checked against a real list of Indian medicines.

Both files are optional (data/real/). Without them the app behaves exactly as before and says nothing about them.
Sources and licences: data/real/SOURCES.md.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

# Which IDSP outbreak diseases speak to which EarlyRx medicine group.
IDSP_DISEASES: dict[str, frozenset[str]] = {
    "diarrhoea": frozenset({"acute diarrhoeal disease", "acute gastroenteritis", "cholera"}),
    "fever": frozenset({"dengue", "chikungunya", "malaria", "dengue and chikungunya", "suspected dengue",
                        "dengue/chikungunya", "dengue and malaria", "suspected chikungunya", "dengue fever",
                        "dengue chikungunya", "malaria (pv)", "suspected dengue and chikungunya"}),
}
IDSP_LABEL = {"diarrhoea": "diarrhoeal disease (ADD, gastroenteritis, cholera)",
              "fever": "dengue, chikungunya and malaria"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


@dataclass(frozen=True)
class Season:
    group: str
    month: int  # 1-12
    by_month: tuple[int, ...]  # outbreak reports per calendar month, January first
    total: int
    years: str  # e.g. "2009-2022"

    @property
    def share(self) -> float:
        return self.by_month[self.month - 1] / self.total if self.total else 0.0

    @property
    def busy(self) -> bool:
        return self.share >= 1.2 / 12

    @property
    def peak_months(self) -> list[int]:
        top = max(self.by_month)
        return [i + 1 for i, n in enumerate(self.by_month) if n >= 0.8 * top]


@lru_cache(maxsize=4)
def _outbreaks(path: Path) -> tuple[tuple[int, int, str], ...]:
    rows: list[tuple[int, int, str]] = []
    try:
        with path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                rows.append((int(r["year"]), int(r["month"]), r["disease"].strip().lower()))
    except (OSError, KeyError, ValueError) as exc:
        log.warning("IDSP outbreak file unreadable (%s); season context off", type(exc).__name__)
        return ()
    return tuple(rows)


def season(data_dir: Path, group: str, month: int) -> Season | None:
    """IDSP outbreak reports in Maharashtra for this group, by calendar month. None if no file or no mapping."""
    diseases = IDSP_DISEASES.get(group)
    path = data_dir / "real" / "idsp_outbreaks_mh.csv"
    if not diseases or not path.is_file():
        return None
    rows = [r for r in _outbreaks(path) if r[2] in diseases]
    if not rows:
        return None
    by_month = [0] * 12
    for _, m, _ in rows:
        if 1 <= m <= 12:
            by_month[m - 1] += 1
    years = sorted({y for y, _, _ in rows})
    return Season(group, month, tuple(by_month), sum(by_month), f"{years[0]}-{years[-1]}")


def season_reason(s: Season, label: str) -> str:
    n = s.by_month[s.month - 1]
    peak = ", ".join(MONTHS[m - 1] for m in s.peak_months)
    when = MONTHS[s.month - 1]
    what = IDSP_LABEL.get(s.group, label.lower())
    head = (f"Real IDSP record (Maharashtra, {s.years}): {n} of {s.total} {what} outbreak reports "
            f"({round(s.share * 100)}%) came in {when}; the peak is {peak}.")
    if s.busy:
        return head + " A rise now fits the season, so it is plausible but also expected."
    return head + " A rise now is out of season, which makes it more worth checking."


@lru_cache(maxsize=4)
def medicine_matches(path: Path) -> dict[str, dict[str, str]]:
    """sku_id -> maker, MRP, pack and composition from the real A-Z list, for brands that matched exactly."""
    try:
        with path.open(encoding="utf-8") as fh:
            return {r["sku_id"]: {"manufacturer": r["manufacturer"], "mrp_inr": r["mrp_inr"], "pack_real": r["pack"],
                                  "composition": r["composition"], "listed_as": r["matched_name"]}
                    for r in csv.DictReader(fh)}
    except (OSError, KeyError):
        return {}
