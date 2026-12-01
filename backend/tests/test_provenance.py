"""Data provenance: every file is labelled real, derived or simulated."""

from __future__ import annotations

import json
from pathlib import Path

from app.provenance import load_sources


def test_unlisted_files_are_simulated(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text("x\n1\n")
    out = load_sources(tmp_path)
    assert out.overall == "simulated" and out.files[0].kind == "simulated"


def test_mixed_and_real(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text("x\n1\n")
    (tmp_path / "b.csv").write_text("x\n1\n")
    manifest = {"files": {"a.csv": {"kind": "real", "source": "Kaggle", "license": "CC0"}}}
    (tmp_path / "sources.json").write_text(json.dumps(manifest))
    assert load_sources(tmp_path).overall == "mixed"
    manifest["files"]["b.csv"] = {"kind": "derived", "note": "from a.csv"}
    (tmp_path / "sources.json").write_text(json.dumps(manifest))
    out = load_sources(tmp_path)
    assert out.overall == "real" and out.label == "Real open data"
    assert {f.file for f in out.files} == {"a.csv", "b.csv"}


def test_bad_manifest_falls_back(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text("x\n1\n")
    (tmp_path / "sources.json").write_text("{not json")
    assert load_sources(tmp_path).overall == "simulated"
    (tmp_path / "sources.json").write_text(json.dumps({"files": {"a.csv": {"kind": "made-up"}}}))
    assert load_sources(tmp_path).files[0].kind == "simulated"


def test_odd_manifests_never_crash(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text("x\n1\n")
    for raw in (b'{"files": [{"a.csv": "real"}]}', b'{"files": {"a.csv": "real"}}', b'{"files": {"a.csv": null}}',
                b"[1, 2]", b"\xff\xfe not utf-8", b'{"files": {"1": {"kind": "real"}}}'):
        (tmp_path / "sources.json").write_bytes(raw)
        out = load_sources(tmp_path)
        assert "a.csv" in {f.file for f in out.files}
        assert next(f for f in out.files if f.file == "a.csv").kind == "simulated"
