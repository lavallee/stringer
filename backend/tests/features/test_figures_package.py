"""Kept charts end to end. A chart kept through the figures feature's commands (with a fake chart
tool) goes into a package with its rows and notes, and the package reproduces. And against the
real chart tool, when one with ``show`` is installed."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from stringer.features import figures
from stringer.logic.figures import vizier_command
from stringer.package.build import build_package
from stringer.package.collect import collect
from stringer.package.reproduce import reproduce

from features.lane_support import Rig
from features.test_figures_routes import FakeVizier

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package"))
from _pkg_support import HAS_FLIP

needs_flip = pytest.mark.skipif(not HAS_FLIP, reason="flip is not installed")
ACTOR = "human:tester"
TESTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}


def _real_vizier() -> bool:
    bin_, *pre = vizier_command(dict(os.environ))
    try:
        return shutil.which(bin_) is not None and subprocess.run([bin_, *pre, "show", "--help"], capture_output=True, check=False, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(autouse=True)
def restore():
    yield
    figures.settings.run = None
    figures.settings.configured_env = False
    figures._probe.update(show=None, explore=None)


def chart_notebook(tmp: Path):
    rig = Rig(tmp, real_flip=True)
    nb = rig.desk / "tiny"
    env = {**rig.env, "FLIP_ACTOR": ACTOR, "NO_COLOR": "1"}
    os.makedirs(env["FLIP_HOME"], exist_ok=True)

    def f(*args):
        return subprocess.run(["flip", "--notebook", str(nb), *args], cwd=nb, env=env, capture_output=True, text=True, check=True).stdout

    subprocess.run(["flip", "new", "tiny", "--kind", "data-investigation", "--title", "Tiny rates", "--dest", str(nb)], cwd=rig.desk, env=env, capture_output=True, check=True)
    (tmp / "rates.csv").write_text("area,rate,count\na,1.5,10\nb,2.5,20\nc,3.5,30\n")
    f("add-source", str(tmp / "rates.csv"), "--kind", "dataset")
    f("grade", "F1", "--independence", "independent", "--basis", "official-record", "--method", "test table", "--base-defined")
    f("claim", "add", "Rates rise from a to c.", "--source", "F1")
    (tmp / "draft.md").write_text("# Tiny rates\n\nRates rise from a to c [C1].\n")
    f("draft", "save", "--file", str(tmp / "draft.md"), "--because", "first draft")
    fig = nb / "analysis" / "figures"
    (fig / "tiny").mkdir(parents=True)
    (fig / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "tiny", "title": "Rates and counts"}]}))
    (fig / "tiny" / "figure.json").write_text(json.dumps({"title": "Rates and counts", "geography": "Test areas", "regionLabel": "Group", "method": "Copied from F1.", "sources": ["F1"],
                                                          "metrics": [{"id": "rate", "label": "Rate", "unit": "%", "period": "2025", "digits": 1}, {"id": "count", "label": "Count", "unit": "people", "period": "2025", "digits": 0}], "parts": ["rows.json"]}))
    (fig / "tiny" / "rows.json").write_text(json.dumps([{"id": "a", "label": "A", "region": "g", "values": {"rate": 1.5, "count": 10}}, {"id": "b", "label": "B", "region": "g", "values": {"rate": 2.5, "count": 20}},
                                                        {"id": "c", "label": "C", "region": "g", "values": {"rate": 3.5, "count": None}}]))
    return rig, nb


def keep_through_commands(tmp: Path):
    rig, nb = chart_notebook(tmp)
    figures.configure(run=FakeVizier().run, env={"STRINGER_VIZIER": "vizier"})
    with rig.client(dev=False) as c:
        send = c.as_(TESTER)
        job = send("figures-suggest", {"slug": "tiny", "table": "figure:tiny", "for": "Rates rise from a to c."}).json()
        run = c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=TESTER).json())["state"] == "done" and j)["result"]
        kept = send("figures-keep", {"slug": "tiny", "key": run["key"], "rank": 1, "claims": ["C1"], "title": "Rates rise"})
        assert kept.status_code == 200, kept.text
    return nb, kept.json()


@needs_flip
def test_a_kept_chart_goes_into_the_package_with_its_rows_and_notes_and_the_package_reproduces(tmp_path):
    nb, kept = keep_through_commands(tmp_path)
    assert kept["id"] == "rates-rise"
    plan = collect(str(nb))
    pf = next(f for f in plan["figures"] if f["id"] == "rates-rise")
    assert pf["kind"] == "chart" and not pf.get("error"), pf.get("error")
    out = tmp_path / "pkg"
    listed = [x["path"] for x in build_package(plan, out=str(out), draft=True, actor=ACTOR)["manifest"]["files"]]
    for p in ["figures/rates-rise/chart.svg", "figures/rates-rise/rows.csv", "figures/rates-rise/chart.json", "figures/rates-rise/README.md", "data/figure-rates-rise/rows.csv",
              "data/figure-rates-rise/datapackage.json", "figures/tiny/scatter.svg"]:
        assert p in listed, p
    readme = (out / "figures/rates-rise/README.md").read_text()
    assert "What a reader could misread" in readme and "Moving together is not cause" in readme and "supports C1" in readme
    index = (out / "index.html").read_text()
    assert "figures/rates-rise/chart.svg" in index and "figures/rates-rise/chart.json" in index
    r = reproduce(str(out))
    assert not any(x["result"] in ("MISMATCH", "HASH FAIL") for x in r["rows"]), json.dumps([x for x in r["rows"] if x["result"] != "verified"])


@pytest.mark.skipif(not _real_vizier(), reason="set STRINGER_VIZIER to a chart tool with `show` to run this")
def test_against_the_real_chart_tool_suggest_render_explore_keep(tmp_path):
    from features.test_figures_routes import STATE, notebook_files

    rig = Rig(tmp_path, STATE)
    notebook_files(rig.root)
    figures.configure(env=dict(os.environ))
    with rig.client() as c:
        t = c.get("/api/nb/pipes/figures/tables").json()
        assert t["role"]["ready"] is True, t["role"]["detail"]
        job = c.post("figures-suggest", {"slug": "pipes", "table": "figure:rates", "for": STATE["claims"][0]["text"]}).json()
        done = c.wait_for(lambda: (j := c.get(f"/api/jobs/{job['id']}").json())["state"] != "running" and j, timeout=180)
        assert done["state"] == "done", done
        drawn = next(o for o in done["result"]["spec"]["options"] if o["urls"].get("svg"))
        svg = c.get(drawn["urls"]["svg"])
        assert svg.status_code == 200 and "<svg" in svg.text
        job = c.post("figures-explore", {"slug": "pipes", "table": "figure:rates"}).json()
        ex = c.wait_for(lambda: (j := c.get(f"/api/jobs/{job['id']}").json())["state"] != "running" and j, timeout=180)
        assert ex["state"] == "done", ex
        assert ex["result"]["explore"]["fields"]
        kept = c.post("figures-keep", {"slug": "pipes", "key": done["result"]["key"], "rank": drawn["rank"], "claims": ["C1"]})
        assert kept.status_code == 200, kept.text
        assert (rig.root / "analysis" / "figures" / kept.json()["id"] / "chart.svg").exists()
