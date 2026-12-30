"""The base install has no dependencies: `stringer package` and `stringer reproduce` must run with
nothing but the standard library. A fresh interpreter (``-I -S``: no site-packages, no
PYTHONPATH, no user site) with ``sys.path`` cut down to ``backend/`` and the standard library
imports every module of the package lane, then builds and reproduces a package."""

from __future__ import annotations

import json
import subprocess
import sys
import sysconfig
from pathlib import Path

from _pkg_support import ACTOR, BACKEND, fixture, needs_flip
from stringer.package.records import decide_source

CLEAN = r"""
import json, os, pkgutil, sys
backend, stdlib, platstdlib = sys.argv[1:4]
sys.path[:] = [backend, stdlib, platstdlib, os.path.join(platstdlib, "lib-dynload")]
import stringer.package
names = sorted(m.name for m in pkgutil.iter_modules(stringer.package.__path__, "stringer.package."))
for n in names:
    __import__(n)
allowed = (backend, stdlib, platstdlib)
foreign = sorted(
    k for k, m in sys.modules.items()
    if getattr(m, "__file__", None) and not os.path.abspath(m.__file__).startswith(allowed)
)
from stringer.package import cli
codes = {}
args = json.loads(sys.argv[4])
for name, argv in args:
    codes[name] = cli.run(argv[0], argv[1:])
print(json.dumps({"modules": names, "foreign": foreign, "codes": codes, "loaded": sorted(k for k in sys.modules if k.startswith("stringer"))}))
"""


def _clean(runs: list[tuple[str, list[str]]], env: dict[str, str] | None = None) -> dict:
    paths = sysconfig.get_paths()
    p = subprocess.run(
        [sys.executable, "-I", "-S", "-c", CLEAN, str(BACKEND), paths["stdlib"], paths["platstdlib"], json.dumps(runs)],
        capture_output=True, check=False, text=True, env=env,
    )
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.strip().splitlines()[-1])


def test_the_package_lane_imports_with_the_standard_library_alone():
    got = _clean([("help", ["reproduce", "--help"]), ("missing", ["reproduce", "/nonexistent-package-dir"]), ("usage", ["package"])])
    assert got["foreign"] == [], f"modules from outside backend/ and the standard library: {got['foreign']}"
    for m in ["cli", "build", "collect", "reproduce", "charts", "html", "pinned", "pins", "records", "svg", "tables"]:
        assert f"stringer.package.{m}" in got["modules"]
    assert got["codes"] == {"help": 0, "missing": 1, "usage": 2}
    # Nothing of the server came along.
    assert not [k for k in got["loaded"] if k.startswith(("stringer.app", "stringer.hub", "stringer.services", "stringer.agent", "stringer.features"))]


@needs_flip
def test_a_clean_interpreter_builds_and_reproduces_a_package(tmp_path):
    import os

    d, nb, _ = fixture(tmp_path)
    decide_source(str(nb), ACTOR, {"source": "F1", "redistribute": True, "licence": "CC0", "basis": "Made for this test."})
    out = Path(d) / "pkg"
    got = _clean([("package", ["package", str(nb), "--out", str(out)]), ("reproduce", ["reproduce", str(out)])], env={**os.environ, "STRINGER_ACTOR": ACTOR})
    assert got["foreign"] == []
    assert got["codes"] == {"package": 0, "reproduce": 0}
    assert (out / "package.json").exists()
