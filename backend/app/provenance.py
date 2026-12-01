"""Where each data file came from, so the UI can say plainly what is real and what is simulated.

A data folder (DATA_DIR) may hold `sources.json`:

    {"files": {"history.csv": {"kind": "real", "source": "Kaggle: <dataset name>",
                                "url": "https://www.kaggle.com/...", "license": "CC BY 4.0",
                                "note": "Rows 2019-2023, filtered to Maharashtra"},
               "chemists.csv": {"kind": "simulated", "note": "Fictional shops"}}}

`kind` is "real", "derived" (computed from real data) or "simulated". A file that is not listed counts as simulated,
so swapping in a real dataset is: drop the file into DATA_DIR, add its entry, restart. Nothing else changes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

Kind = Literal["real", "derived", "simulated"]
MANIFEST = "sources.json"


class FileSource(BaseModel):
    file: str
    kind: Kind = "simulated"
    source: str = ""
    url: str = ""
    license: str = ""
    note: str = ""


class DataSources(BaseModel):
    overall: Literal["real", "mixed", "simulated"]
    label: str
    files: list[FileSource] = Field(default_factory=list)


_DATA_SUFFIXES = {".csv", ".json", ".parquet", ".jsonl"}


def load_sources(data_dir: Path) -> DataSources:
    """Read `sources.json` (if any) and list every data file at the top of `data_dir` with its kind."""
    declared: dict[str, dict[str, str]] = {}
    path = data_dir / MANIFEST
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            files_raw = raw.get("files", {}) if isinstance(raw, dict) else {}
            declared = {str(k): v for k, v in files_raw.items()} if isinstance(files_raw, dict) else {}
        except (OSError, ValueError):  # unreadable, not UTF-8, or not JSON: show every file as simulated
            declared = {}
    names = sorted({p.name for p in data_dir.glob("*") if p.is_file() and p.suffix in _DATA_SUFFIXES
                    and p.name != MANIFEST} | set(declared)) if data_dir.is_dir() else sorted(declared)
    files: list[FileSource] = []
    for name in names:
        entry = declared.get(name) or {}
        if not isinstance(entry, dict):
            entry = {"note": "Unreadable entry in sources.json; treated as simulated."}
        try:
            files.append(FileSource.model_validate({**entry, "file": name}))
        except ValidationError:
            files.append(FileSource(file=name, note="Unreadable entry in sources.json; treated as simulated."))
    kinds = {f.kind for f in files}
    overall: Literal["real", "mixed", "simulated"]
    if files and kinds <= {"real", "derived"}:
        overall, label = "real", "Real open data"
    elif kinds & {"real", "derived"}:
        overall, label = "mixed", "Real open data + simulated"
    else:
        overall, label = "simulated", "Simulated data"
    return DataSources(overall=overall, label=label, files=files)
