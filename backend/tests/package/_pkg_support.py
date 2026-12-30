"""Helpers for the package tests: which tools are installed, a small flip notebook, and the command
line run as a separate process."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
BACKEND = REPO / "backend"
FLIP = os.environ.get("STRINGER_FLIP", "flip")
PALLET = os.environ.get("STRINGER_PALLET", "pallet")
ACTOR = "human:tester"


def _runs(cmd: list[str]) -> bool:
    try:
        return subprocess.run(cmd, capture_output=True, check=False, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


HAS_FLIP = _runs([FLIP, "--version"])
HAS_PALLET = _runs([PALLET, "--version"])

needs_flip = pytest.mark.skipif(not HAS_FLIP, reason="flip is not installed")
needs_pallet = pytest.mark.skipif(not HAS_PALLET, reason="pallet is not installed")


def flip_env() -> dict[str, str]:
    return {**os.environ, "FLIP_ACTOR": ACTOR, "NO_COLOR": "1"}


def fixture(tmp: Path) -> tuple[Path, Path, object]:
    """A real flip notebook with a cleared-to-be table, a
    private file, three claims, a figure, a recorded derivation and a draft."""
    nb = tmp / "nb"
    env = flip_env()

    def f(*args: str) -> str:
        return subprocess.run([FLIP, "--notebook", str(nb), *args], cwd=nb, env=env, capture_output=True, text=True, check=True).stdout

    subprocess.run([FLIP, "new", "tiny", "--kind", "data-investigation", "--title", "Tiny rates", "--dest", str(nb)], cwd=tmp, env=env, capture_output=True, check=True)
    (tmp / "rates.csv").write_text("area,rate,count\na,1.5,10\nb,2.5,20\nc,3.5,30\n")
    (tmp / "private.txt").write_text("UNCLEARED-BYTES-7f3a\n")
    f("add-source", str(tmp / "rates.csv"), "--kind", "dataset")
    f("add-source", str(tmp / "private.txt"), "--kind", "file")
    f("grade", "F1", "--independence", "independent", "--basis", "official-record", "--method", "test table", "--base-defined")
    f("grade", "F2", "--independence", "independent", "--basis", "official-record", "--method", "test memo", "--base-defined")
    f("claim", "add", "The median rate across the three areas is 2.5.", "--source", "F1", "--value", "2.5", "--unit", "percent")
    f("claim", "add", "Area counts sum to 60.", "--source", "F1", "--source", "F2")
    f("claim", "add", "An unverified aside of 7 widgets.", "--source", "F2")
    f("claim", "status", "C1", "verified")
    f("claim", "status", "C2", "verified")
    fig = nb / "analysis" / "figures"
    (fig / "tiny").mkdir(parents=True)
    (fig / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "tiny", "title": "Rates and counts"}]}))
    (fig / "tiny" / "figure.json").write_text(json.dumps({"title": "Rates and counts", "geography": "Test areas", "regionLabel": "Group", "method": "Copied from F1.", "sources": ["F1"], "metrics": [{"id": "rate", "label": "Rate", "unit": "%", "period": "2025", "digits": 1}, {"id": "count", "label": "Count", "unit": "people", "period": "2025", "digits": 0}], "parts": ["rows.json"]}))
    (fig / "tiny" / "rows.json").write_text(json.dumps([{"id": "a", "label": "A", "region": "g", "values": {"rate": 1.5, "count": 10}}, {"id": "b", "label": "B", "region": "g", "values": {"rate": 2.5, "count": 20}}, {"id": "c", "label": "C", "region": "g", "values": {"rate": 3.5, "count": None}}]))
    (nb / "story").mkdir(exist_ok=True)
    (nb / "story" / "derivations.json").write_text(json.dumps({"derivations": {"C1": {"from": "figure:tiny", "op": "median", "metric": "rate", "by": ACTOR, "at": "2026-11-22T00:00:00Z"}}}))
    (tmp / "draft.md").write_text("# Tiny rates\n\nThe median rate is 2.5% [C1]. Counts sum to 60 [C2], from the table [F1].\n")
    f("draft", "save", "--file", str(tmp / "draft.md"), "--because", "first draft")
    return tmp, nb, f


def files(d: Path) -> list[str]:
    return sorted(str(p.relative_to(d)).replace(os.sep, "/") for p in d.rglob("*") if p.is_file())


def cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """``python -m stringer.package.cli …`` in its own process."""
    e = {**os.environ, **(env or {}), "PYTHONPATH": str(BACKEND)}
    return subprocess.run([sys.executable, "-m", "stringer.package.cli", *args], capture_output=True, check=False, text=True, env=e)
