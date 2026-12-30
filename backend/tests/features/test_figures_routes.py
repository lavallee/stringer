"""The figures feature: its routes against a fake chart tool that answers like
``vizier show`` and ``vizier explore``. A note or question
from a view records how it was found, and a kept chart carries its dataset's caveats."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sys

import pytest
from stringer.features import figures
from stringer.features.map import read_figures as map_figures
from stringer.logic.figures import check_chart, view_reference
from stringer.package.collect import read_figures as package_figures
from support import FAKES

from features.lane_support import Rig

READER = {"x-authentik-uid": "human:rae", "x-authentik-groups": "stringer"}
REPORTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


STATE = {
    "sources": [{"id": "F1", "title": "Charger rates", "local": "sources/raw/F1.csv"}, {"id": "F2", "title": "A memo", "local": "sources/raw/F2.pdf"},
                {"id": "F3", "title": "A results page", "local": "sources/raw/F3.json"}],
    "claims": [{"id": "C1", "text": "Failure rates rise from north to south.", "status": "asserted"}],
    "questions": [{"id": "Q1", "text": "Do chargers fail more in the south?", "status": "open"}],
}

# The core fake flip, plus ``question note``.
FLIP_PLUS = f'''#!{sys.executable}
import json, os, runpy, sys
core = runpy.run_path({str(FAKES / "fake_flip_core.py")!r})
argv = sys.argv[1:]
root = actor = None
rest = list(argv)
while rest and rest[0] in ("--notebook", "--actor"):
    if rest[0] == "--notebook":
        root = rest[1]
    else:
        actor = rest[1]
    rest = rest[2:]
if root and rest[:2] == ["question", "note"]:
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({{"argv": rest, "actor": actor}}) + "\\n")
    print("noted")
    sys.exit(0)
sys.exit(core["main"](argv))
'''


def notebook_files(root) -> None:
    figs = root / "analysis" / "figures"
    (figs / "rates").mkdir(parents=True)
    (figs / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "rates", "title": "Rates by area"}]}))
    (figs / "rates" / "figure.json").write_text(json.dumps({"title": "Rates by area", "geography": "Test areas", "regionLabel": "County", "width": 0, "height": 0, "method": "Test method.", "sources": ["F1"], "parts": ["rows.json"],
                                                            "metrics": [{"id": "rate", "label": "Failure rate", "unit": "%", "period": "2025", "digits": 1}, {"id": "count", "label": "Chargers", "unit": "chargers", "period": "2025", "digits": 0}]}))
    (figs / "rates" / "rows.json").write_text(json.dumps([{"id": "a", "label": "Alpha", "region": "North", "values": {"rate": 1.5, "count": 10}}, {"id": "b", "label": "Beta", "region": "South", "values": {"rate": 2.5, "count": None}},
                                                          {"id": "c", "label": "Gamma", "region": "South", "values": {"rate": 3.5, "count": 30}}]))
    raw = root / "sources" / "raw"
    raw.mkdir(parents=True)
    (raw / "F1.csv").write_text("area,rate,count\na,1.5,10\nb,2.5,20\nc,3.5,30\n")
    (raw / "F2.pdf").write_text("%PDF not a table")
    (raw / "F3.json").write_text(json.dumps({"not": "a table"}))
    pins = root / "story" / "pins"
    pins.mkdir(parents=True)
    rel = root / "data" / "store" / "datasets" / "good" / "releases" / "r1"
    rel.mkdir(parents=True)
    data = "year,visits\n2024,100\n2025,120\n"
    (rel / "data.csv").write_text(data)
    (rel / "issues.json").write_text(json.dumps({"issues": [{"id": "I1", "title": "2025 is provisional", "effect": "The 2025 count may rise.", "misuse": "Reading the change as final", "instead": "Say it is provisional"}]}))
    (pins / "good.json").write_text(json.dumps({"pallet_pin": 1, "dataset_id": "good", "release_id": "r1", "manifest_sha256": "a" * 64, "title": "Visits", "artifacts": [{"path": "data.csv", "sha256": sha(data), "bytes": len(data)}]}))
    (pins / "bad.json").write_text('{"pallet_pin": 1, "dataset_id": ')
    (pins / "gone.json").write_text(json.dumps({"pallet_pin": 1, "dataset_id": "gone", "release_id": "r9", "artifacts": [{"path": "data.csv", "sha256": "b" * 64}]}))


def opt(rank, form, file, **extra):
    o = {"form": form, "title": form, "score": 100 - rank, "rank": rank, "reason": f"Reason {rank}.", "roles": {"x": "area", "y": "rate"}, "shows": "Shows.", "hides": "Hides.",
         "mistakes": ["A mistake."], "drawable": True, "is_chart": True, "rendered": bool(file), "datawrapper": {"type": "d3-bars", "why": "maps"},
         "words": {"title": f"Title {rank}", "subtitle": "Sub.", "x_label": "", "y_label": "", "source": "Test", "notes": ["1 row missing."], "annotations": {}},
         "notes": [{"check": "missing-not-plotted", "severity": "warn", "misread": "Rows left off.", "fix": "Counted.", "applied": True, "detail": "1 row"},
                   {"check": "correlation-not-cause", "severity": "info", "misread": "Moving together is not cause.", "fix": "Say so.", "applied": False, "detail": ""}]}
    if file:
        o["files"] = {"svg": file}
    o.update(extra)
    return o


class FakeVizier:
    """A fake chart tool. ``has`` sets which commands exist; ``fail``, ``timeout`` and ``missing``
    make it misbehave. ``calls`` records every argv."""

    def __init__(self, has=("show", "explore"), fail=None, timeout=False, missing=False, title_flag=False) -> None:
        self.has, self.fail, self.timeout, self.missing, self.title_flag = has, fail, timeout, missing, title_flag
        self.calls: list[list[str]] = []

    async def run(self, args, *, timeout=None, cwd=None, env=None):
        self.calls.append(list(args))
        if self.missing:
            return {"code": None, "stdout": "", "stderr": "spawn vizier ENOENT", "missing": True, "timedOut": False}
        cmd = args[0]
        if "--help" in args:
            return {"code": 0, "stdout": "Usage" + ("\n  --title TEXT  Override the figure title." if self.title_flag else ""), "stderr": "", "missing": False, "timedOut": False} if cmd in self.has else \
                {"code": 2, "stdout": "", "stderr": f"Error: No such command '{cmd}'.", "missing": False, "timedOut": False}
        if self.timeout:
            return {"code": None, "stdout": "", "stderr": "", "missing": False, "timedOut": True}
        if self.fail:
            return {"code": 1, "stdout": "", "stderr": f"Traceback\n{self.fail}", "missing": False, "timedOut": False}
        out = next(a[6:] for a in args if a.startswith("--out="))
        os.makedirs(out, exist_ok=True)
        if cmd == "show":
            title = next((a[8:] for a in args if a.startswith("--title=")), "")
            # The bytes stay those of the default fake unless a title is passed.
            open(os.path.join(out, "01-scatterplot.svg"), "w").write(f'<svg xmlns="http://www.w3.org/2000/svg">{f"<title>{title}</title>" if title else ""}<circle r="1"/></svg>')
            open(os.path.join(out, "02-sentence.txt"), "w").write("Rates run from 1.5 to 3.5.")
            open(os.path.join(out, "index.html"), "w").write("<p>page</p>")
            options = [opt(1, "scatterplot", "01-scatterplot.svg"), {**opt(2, "sentence", None), "is_chart": False, "text": "Rates run from 1.5 to 3.5.", "files": {"text": "02-sentence.txt"}},
                       opt(3, "histogram", None), {**opt(4, "choropleth", None), "drawable": False, "needs": "Outlines to draw."}]
            if "--format=datawrapper" in args:
                return {"code": 0, "stdout": json.dumps({"schema": "vizier/show-spec/v1", "chosen": 1, "options": options, "datawrapper": {
                    "form": "scatterplot", "type": "d3-scatter-plot", "why": "maps", "skipped": [], "requests": [{"method": "POST", "path": "/charts", "content_type": "application/json", "body": {"title": "T"}}],
                    "sent": False, "dry_run": True, "message": "DATAWRAPPER_API_TOKEN is not set, so nothing was sent."}}), "stderr": "", "missing": False, "timedOut": False}
            return {"code": 0, "stdout": json.dumps({"schema": "vizier/show-spec/v1", "vizier_version": "0.4.0", "source": {"path": "/private/cache/x.csv", "name": "x", "rows": 3, "datapackage": True},
                                                     "claim": None, "fields": {"measures": ["rate"], "dimensions": ["county"]},
                                                     "profile": {"columns": [{"name": "area", "label": "Area", "kind": "identifier", "role": "label", "n": 3, "n_missing": 0, "n_distinct": 3},
                                                                             {"name": "rate", "label": "Failure rate", "kind": "number", "role": "measure", "n": 3, "n_missing": 0, "n_distinct": 3, "unit": "%", "min": 1.5, "max": 3.5, "median": 2.5, "mean": 2.5}]},
                                                     "chosen": 1, "options": options, "caveats": [], "out_dir": out}), "stderr": "", "missing": False, "timedOut": False}
        if cmd == "explore":
            open(os.path.join(out, "rel-rate-count.svg"), "w").write('<svg xmlns="http://www.w3.org/2000/svg"/>')
            open(os.path.join(out, "dist-rate.svg"), "w").write('<svg xmlns="http://www.w3.org/2000/svg"/>')
            focus = next((a[8:] for a in args if a.startswith("--focus=")), None)
            return {"code": 0, "stdout": json.dumps({
                "schema": "vizier/explore/v1", "vizier_version": "0.5.0", "source": {"path": "/private/cache/x.csv", "name": "x", "rows": 3, "datapackage": True},
                "subset": {"focus": focus, "by": None, "where": [a[8:] for a in args if a.startswith("--where=")]},
                "fields": [{"name": "rate", "role": "measure", "type": "number", "unit": "%", "n": 3, "missing": 0, "distinct": 3, "summary": {"min": 1.5, "max": 3.5, "median": 2.5, "q1": 2, "q3": 3, "mean": 2.5}, "oddities": ["three rows only"]},
                           {"name": "county", "role": "dimension", "type": "category", "n": 3, "missing": 0, "distinct": 2, "top": [{"value": "South", "n": 2}, {"value": "North", "n": 1}], "oddities": []}],
                "views": [{"id": "rel-rate-count", "kind": "relationship", "title": "Rate against chargers", "what": "Whether they move together.", "fields": ["rate", "count"], "form": "scatterplot", "file": "rel-rate-count.svg", "n": 2,
                           "stat": {"name": "spearman", "value": 1, "n": 2, "without_top_rows": {"dropped": 1, "value": None}}, "caution": "Two points.", "show_args": {"x": "count", "y": "rate"}},
                          {"id": "dist-rate", "kind": "distribution", "title": "Rate", "what": "How rate is spread.", "fields": ["rate"], "form": "histogram", "file": "dist-rate.svg", "n": 3, "show_args": {"x": "rate"}},
                          {"id": "../evil", "kind": "relationship", "title": "bad", "file": "../../etc/passwd"}],
                "comparisons_examined": {"pairs": 3, "breakdowns": 2}, "notes": ["Small table: every pattern is fragile."]}), "stderr": "", "missing": False, "timedOut": False}
        return {"code": 2, "stdout": "", "stderr": "unknown", "missing": False, "timedOut": False}


class F:
    def __init__(self, tmp_path, env=None, **tool) -> None:
        self.rig = Rig(tmp_path, STATE)
        self.rig.flip.write_text(FLIP_PLUS)
        self.root = self.rig.root
        notebook_files(self.root)
        self.tool = FakeVizier(**tool)
        figures.configure(run=self.tool.run, env={"STRINGER_VIZIER": "vizier", **(env or {})})

    def snap(self):
        return {**STATE}

    def flip_calls(self, sub):
        p = self.root / "calls.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
        return [r for r in rows if r["argv"][: len(sub)] == sub]


@pytest.fixture(autouse=True)
def restore():
    yield
    figures.settings.run = None
    figures.settings.timeout = None
    figures.settings.configured_env = False
    figures._probe.update(show=None, explore=None)


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def run_job(c, name, body):
    job = ok(c.post(name, {"slug": "pipes", **body}))
    done = c.wait_for(lambda: (j := c.get(f"/api/jobs/{job['id']}").json())["state"] != "running" and j)
    return done


def result(c, name, body):
    done = run_job(c, name, body)
    assert done["state"] == "done", done
    return done["result"]


# ---- the runner, the role ------------------------------------------------------------------


def test_with_the_role_missing_commands_refuse_with_409_and_the_fix_and_the_table_list_says_so(tmp_path):
    f = F(tmp_path, missing=True)
    with f.rig.client() as c:
        r = c.post("figures-suggest", {"slug": "pipes", "table": "figure:rates"})
        assert r.status_code == 409 and "vizier show --help" in r.json()["error"]
        assert c.post("figures-explore", {"slug": "pipes", "table": "figure:rates"}).status_code == 409
        t = ok(c.get("/api/nb/pipes/figures/tables"))
        assert t["role"]["ready"] is False and "not installed" in t["role"]["detail"]


def test_a_tool_without_show_is_not_ready_and_one_that_fails_or_hangs_is_refused_plainly(tmp_path):
    f = F(tmp_path / "a", has=())
    with f.rig.client() as c:
        assert c.post("figures-suggest", {"slug": "pipes", "table": "figure:rates"}).status_code == 409
    figures._probe.update(show=None, explore=None)
    f = F(tmp_path / "b", fail="ValueError: column rate has no values")
    with f.rig.client() as c:
        r = run_job(c, "figures-suggest", {"table": "figure:rates"})
        assert r["state"] == "failed" and re.search(r"could not show this table: Traceback\nValueError: column rate has no values", r["error"])
    figures._probe.update(show=None, explore=None)
    f = F(tmp_path / "c", timeout=True)
    with f.rig.client() as c:
        r = run_job(c, "figures-suggest", {"table": "figure:rates"})
        assert r["state"] == "failed" and "longer than" in r["error"]


def test_the_real_runner_runs_the_configured_command_as_argv_and_reports_a_missing_program():
    async def go():
        run = figures.vizier_runner({**os.environ, "STRINGER_VIZIER": f'{sys.executable} -c "import json,sys; print(json.dumps(sys.argv[1:]))"'})
        r = await run(["show", "a b.csv", "--for=x; rm -rf /"])
        assert r["code"] == 0 and json.loads(r["stdout"]) == ["show", "a b.csv", "--for=x; rm -rf /"]
        gone = await figures.vizier_runner({**os.environ, "STRINGER_VIZIER": "no-such-program-here"})(["show"])
        assert gone["missing"] is True
        slow = await figures.vizier_runner({**os.environ, "STRINGER_VIZIER": f'{sys.executable} -c "import time; time.sleep(5)"'})([], timeout=0.2)
        assert slow["timedOut"] is True
    asyncio.run(go())


# ---- what can be shown ---------------------------------------------------------------------


def test_tables_figure_rows_flattened_with_units_a_held_csv_and_pins_read_defensively(tmp_path):
    f = F(tmp_path)
    with f.rig.client() as c:
        t = ok(c.get("/api/nb/pipes/figures/tables"))
        assert t["role"]["ready"] is True and t["explore"] is True
        assert [x["id"] for x in t["tables"]] == ["figure:rates", "source:F1", "pin:good"]
        fig = t["tables"][0]
        assert fig["rows"] == 3
        assert [x["name"] for x in fig["columns"]] == ["area", "place", "county", "rate", "count"]
        assert next(x for x in fig["columns"] if x["name"] == "rate")["unit"] == "%"
        assert t["tables"][2]["caveats"] == 1
        why = {s["id"]: s["why"] for s in t["skipped"]}
        assert "not readable JSON" in why["pin:bad"]
        assert "not in this notebook's store" in why["pin:gone"]
        assert "not a list of records" in why["source:F3"]
        assert "source:F2" not in why, "a PDF is not listed as a skipped table"
    m = figures.materialise(str(f.root), STATE, "figure:rates")
    rate = next(x for x in m["datapackage"]["resources"][0]["schema"]["fields"] if x["name"] == "rate")
    assert [rate["title"], rate["unit"], rate["description"]] == ["Failure rate", "%", "2025"]
    assert m["csv"].decode().startswith("area,place,county,rate,count\na,Alpha,North,1.5,10\nb,Beta,South,2.5,\n")
    assert re.search(r"F1 Charger rates", m["datapackage"]["sources"][0]["title"])
    pin = figures.materialise(str(f.root), STATE, "pin:good")
    assert pin["caveats"] == [{"effect": "The 2025 count may rise.", "misuse": "Reading the change as final", "instead": "Say it is provisional"}]
    assert pin["dataset"]["release_id"] == "r1"


def test_suggest_runs_show_with_the_table_its_caveats_and_caches_by_bytes_and_arguments(tmp_path):
    f = F(tmp_path)
    with f.rig.client() as c:
        a = result(c, "figures-suggest", {"table": "pin:good", "for": "Visits rose"})
        argv = next(x for x in f.tool.calls if x[0] == "show" and "--help" not in x)
        assert "--for=Visits rose" in argv and any(x.startswith("--caveats=") for x in argv) and "--json" in argv
        assert a["spec"]["options"][0]["urls"]["svg"] == f"/api/nb/pipes/figures/render/{a['key']}/01-scatterplot.svg"
        assert "/private/cache" not in json.dumps(a)
        n = len(f.tool.calls)
        b = result(c, "figures-suggest", {"table": "pin:good", "for": "Visits rose"})
        assert b["key"] == a["key"] and len(f.tool.calls) == n, "the second ask is served from the cache"
        assert result(c, "figures-suggest", {"table": "pin:good", "for": "Visits fell"})["key"] != a["key"]
        assert c.post("figures-suggest", {"slug": "pipes", "table": "pin:good", "x": "nope"}).status_code == 400
        assert c.post("figures-suggest", {"slug": "pipes", "table": "figure:none"}).status_code == 404


def test_the_render_route_serves_only_files_the_run_produced(tmp_path):
    f = F(tmp_path)
    with f.rig.client() as c:
        run = result(c, "figures-suggest", {"table": "figure:rates"})
        good = c.get(f"/api/nb/pipes/figures/render/{run['key']}/01-scatterplot.svg")
        assert good.status_code == 200 and good.headers["content-type"] == "image/svg+xml"
        assert "default-src 'none'" in good.headers["content-security-policy"]
        assert "<svg" in good.text
        for bad in ["index.html", "result.json", "input.csv", "..%2Fresult.json", "%2E%2E%2F%2E%2E%2Ftoken", "nope.svg", ".hidden.svg"]:
            assert c.get(f"/api/nb/pipes/figures/render/{run['key']}/{bad}").status_code == 404, bad
        assert c.get(f"/api/nb/pipes/figures/render/{'0' * 32}/01-scatterplot.svg").status_code == 404
        assert c.get("/api/nb/pipes/figures/render/../01-scatterplot.svg").status_code == 404


# ---- keeping one ---------------------------------------------------------------------------


def test_keep_writes_a_chart_beside_the_explorer_figure_which_still_reads_as_before(tmp_path):
    f = F(tmp_path)
    before = (f.root / "analysis" / "figures" / "rates" / "figure.json").read_text()
    with f.rig.client(dev=False) as c:
        ana, rae = c.as_(REPORTER), c.as_(READER)
        job = ana("figures-suggest", {"slug": "pipes", "table": "figure:rates", "for": "Failure rates rise from north to south."}).json()
        run = c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=REPORTER).json())["state"] == "done" and j)["result"]
        assert rae("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": ["C1"]}).status_code == 403
        assert ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 3, "claims": []}).status_code == 409, "an undrawn option is drawn first"
        assert ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": ["C9"]}).status_code == 400
        kept = ok(ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": ["C1"], "title": "Rates rise southward", "serves": {"claim": "C1"}}))
        assert kept["id"] == "rates-rise-southward"
        d = f.root / "analysis" / "figures" / kept["id"]
        for name in ["chart.json", "chart.svg", "rows.csv"]:
            assert (d / name).exists(), name
        index = json.loads((f.root / "analysis" / "figures" / "index.json").read_text())
        assert index == {"version": 1, "figures": [{"id": "rates", "title": "Rates by area"}, {"id": "rates-rise-southward", "title": "Rates rise southward", "kind": "chart"}]}
        assert (f.root / "analysis" / "figures" / "rates" / "figure.json").read_text() == before
        chart = check_chart(json.loads((d / "chart.json").read_text()))
        assert [chart["form"], chart["claims"], chart["sources"], chart["kept_by"], chart["serves"]["claim"]] == ["scatterplot", ["C1"], ["F1"], "human:ana", "C1"]
        assert (d / "rows.csv").read_bytes() == figures.materialise(str(f.root), STATE, "figure:rates")["csv"]
        got = c.http.get(f"/api/nb/pipes/figures/kept/{kept['id']}", headers=REPORTER)
        assert got.json()["title"] == "Rates rise southward" and got.json()["dataset_caveats"] == []
        assert c.http.get(f"/api/nb/pipes/figures/kept/{kept['id']}/rows.csv", headers=REPORTER).status_code == 200
        assert c.http.get(f"/api/nb/pipes/figures/kept/{kept['id']}/index.json", headers=REPORTER).status_code == 404
        assert c.http.get("/api/nb/pipes/figures/kept/rates", headers=REPORTER).status_code == 404, "an explorer figure is not a kept chart"
        assert figures.picture(str(f.root), None)["charts"] == [{"id": kept["id"], "title": "Rates rise southward", "form": "scatterplot", "claims": ["C1"]}]
        rows = f.rig.rows(f.root / "story" / "journal.jsonl")
        assert rows[-1]["event"] == "figure.kept" and rows[-1]["by"] == "human:ana"
        assert next(x for x in map_figures(str(f.root))[0] if x["id"] == kept["id"])["sources"] == ["F1"]
        plan = package_figures(str(f.root), {})
        assert [(x["id"], x.get("kind") or "explorer", bool(x.get("error"))) for x in plan] == [("rates", "explorer", False), (kept["id"], "chart", False)]
        sentence = ok(ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 2, "claims": []}))
        s = check_chart(json.loads((f.root / "analysis" / "figures" / sentence["id"] / "chart.json").read_text()))
        assert s["rendering"] is None and s["text"] == "Rates run from 1.5 to 3.5."


def test_a_kept_chart_carries_the_persons_title_in_its_drawing_when_the_tool_takes_one(tmp_path):
    f = F(tmp_path, title_flag=True)
    with f.rig.client(dev=False) as c:
        ana = c.as_(REPORTER)
        job = ana("figures-suggest", {"slug": "pipes", "table": "figure:rates", "for": "Failure rates rise from north to south."}).json()
        run = c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=REPORTER).json())["state"] == "done" and j)["result"]
        kept = ok(ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": [], "title": "South fails more"}))
        assert kept["title_in_chart"] == {"in_chart": "yours", "tool_title": "Title 1"}
        assert "--title=South fails more" in f.tool.calls[-1]
        assert "<title>South fails more</title>" in (f.root / "analysis" / "figures" / kept["id"] / "chart.svg").read_text()
        same = ok(ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": [], "title": "Title 1"}))
        assert "title_in_chart" not in same, "the tool's own title needs no redraw"


def test_without_a_title_option_the_kept_chart_says_its_drawing_keeps_the_tools_title(tmp_path):
    f = F(tmp_path)
    with f.rig.client(dev=False) as c:
        ana = c.as_(REPORTER)
        job = ana("figures-suggest", {"slug": "pipes", "table": "figure:rates"}).json()
        run = c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=REPORTER).json())["state"] == "done" and j)["result"]
        kept = ok(ana("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": [], "title": "Short"}))
        assert kept["title_in_chart"]["in_chart"] == "tool's" and kept["title_in_chart"]["tool_title"] == "Title 1"
        assert "does not take a title" in kept["title_in_chart"]["why"]
        assert not any(a.startswith("--title=") for call in f.tool.calls for a in call)


def test_datawrapper_without_a_token_is_a_dry_run_that_says_nothing_was_sent(tmp_path):
    f = F(tmp_path)
    with f.rig.client(dev=False) as c:
        assert c.as_(READER)("figures-datawrapper", {"slug": "pipes", "table": "figure:rates"}).status_code == 403
        r = ok(c.as_(REPORTER)("figures-datawrapper", {"slug": "pipes", "table": "figure:rates", "confirm": True}))
        assert r["sent"] is False and "Nothing was sent" in r["message"]
        assert "--dry-run" in f.tool.calls[-1] and r["type"] == "d3-scatter-plot"
    figures._probe.update(show=None, explore=None)
    g = F(tmp_path / "token", env={"DATAWRAPPER_API_TOKEN": "secret"})
    with g.rig.client() as c:
        assert c.post("figures-datawrapper", {"slug": "pipes", "table": "figure:rates"}).status_code == 400, "sending needs a confirmation"


# ---- exploring -----------------------------------------------------------------------------


def test_explore_with_the_explore_command_fields_views_with_their_n_and_statistic_and_the_honesty_counts(tmp_path):
    f = F(tmp_path)
    with f.rig.client() as c:
        r = result(c, "figures-explore", {"table": "figure:rates", "focus": "rate", "where": [{"column": "county", "value": "South"}]})
        argv = next(x for x in f.tool.calls if x[0] == "explore" and "--help" not in x)
        assert "--focus=rate" in argv and "--where=county=South" in argv and "--json" in argv
        assert r["explore"]["mode"] == "explore"
        assert r["explore"]["comparisons_examined"] == {"pairs": 3, "breakdowns": 2}
        assert [v["id"] for v in r["explore"]["views"]] == ["rel-rate-count", "dist-rate"], "a view with a bad id or path is dropped"
        rel = r["explore"]["views"][0]
        assert [rel["n"], rel["stat"]["name"], rel["stat"]["value"], rel["caution"]] == [2, "spearman", 1, "Two points."]
        assert rel["show_args"] == {"x": "count", "y": "rate"}
        assert rel["url"] == f"/api/nb/pipes/figures/render/{r['key']}/rel-rate-count.svg"
        assert c.get(f"/api/nb/pipes/figures/render/{r['key']}/rel-rate-count.svg").status_code == 200
        assert r["explore"]["fields"][0]["oddities"] == ["three rows only"]
        assert r["pair"] is None and "/private/cache" not in json.dumps(r)
        p = result(c, "figures-explore", {"table": "figure:rates", "x": "count", "y": "rate"})
        assert p["pair"]["explore"]["views"]
        assert not any(x[0] == "show" and any(a.startswith("--for=") for a in x) for x in f.tool.calls)
        assert c.post("figures-explore", {"slug": "pipes", "table": "figure:rates", "focus": "nope"}).status_code == 400


def test_without_explore_a_reduced_look_from_show_the_profile_as_fields_drawn_options_as_views(tmp_path):
    f = F(tmp_path, has=("show",))
    with f.rig.client() as c:
        assert ok(c.get("/api/nb/pipes/figures/tables"))["explore"] is False
        r = result(c, "figures-explore", {"table": "figure:rates", "by": "county", "where": [{"column": "county", "value": "South"}]})
        assert r["explore"]["mode"] == "reduced"
        assert [(x["name"], x["role"]) for x in r["explore"]["fields"]] == [("area", "label"), ("rate", "measure")]
        assert r["explore"]["fields"][1]["summary"]["median"] == 2.5
        assert [(v["id"], v["kind"]) for v in r["explore"]["views"]] == [("show-1-scatterplot", "relationship")]
        assert r["explore"]["comparisons_examined"]["pairs"] is None
        assert "no explore command" in r["explore"]["notes"][0]
        argv = next(x for x in f.tool.calls if x[0] == "show" and "--help" not in x)
        assert "--series=county" in argv and not any(a.startswith("--for=") for a in argv)
        assert r["table"]["rows"] == 2, "the filter is applied to the rows before drawing"
        bad = run_job(c, "figures-explore", {"table": "figure:rates", "where": [{"column": "county", "value": "East"}]})
        assert bad["state"] == "failed" and "No rows match" in bad["error"]


def test_the_exploration_log_records_views_opened_and_acted_on_and_counts_them(tmp_path):
    f = F(tmp_path)
    with f.rig.client() as c:
        r = result(c, "figures-explore", {"table": "figure:rates"})
        log = lambda **b: c.post("figures-log", {"slug": "pipes", "key": r["key"], **b})  # noqa: E731
        ok(log(view="rel-rate-count", act="opened"))
        ok(log(view="dist-rate", act="opened"))
        ok(log(view="rel-rate-count", act="asked"))
        assert log(view="nope", act="opened").status_code == 404
        assert log(view="dist-rate", act="drew").status_code == 400
        got = ok(c.get("/api/nb/pipes/figures/explorations"))
        assert got["counts"] == {"rows": 3, "views": 2, "tables": 1, "noted": 0, "questions": 0}
        row = got["rows"][0]
        assert [row["by"], row["event"], row["table"], row["view"]["id"], row["view"]["stat"]["name"], row["examined"]["pairs"]] == ["human:dev", "opened", "figure:rates", "rel-rate-count", "spearman", 3]
        assert (f.root / "story" / "explorations.jsonl").exists()
        assert figures.picture(str(f.root), None)["explorations"]["views"] == 2


def test_note_what_i_see_is_a_question_note_citing_the_view_and_how_it_was_found_never_a_claim(tmp_path):
    f = F(tmp_path)
    with f.rig.client(dev=False) as c:
        ana, rae = c.as_(REPORTER), c.as_(READER)
        job = ana("figures-explore", {"slug": "pipes", "table": "figure:rates", "focus": "rate"}).json()
        r = c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=REPORTER).json())["state"] == "done" and j)["result"]
        assert rae("figures-note", {"slug": "pipes", "key": r["key"], "view": "rel-rate-count", "question": "Q1", "text": "Rate tracks chargers."}).status_code == 403
        assert ana("figures-note", {"slug": "pipes", "key": r["key"], "view": "rel-rate-count", "question": "Q7", "text": "x"}).status_code == 400
        n = ok(ana("figures-note", {"slug": "pipes", "key": r["key"], "view": "rel-rate-count", "question": "Q1", "text": "Rate tracks chargers."}))
        [note] = f.flip_calls(["question", "note"])
        assert note["actor"] == "human:ana" and note["argv"][2] == "Q1"
        text = note["argv"][3]
        assert text.startswith("Rate tracks chargers. [seen in Visuals, Look at the data: table figure:rates · view rel-rate-count · focus=rate · n=2 · spearman 1 (n=2)] ")
        # The design change: how it was found travels with the note.
        assert "[how it was found: one of 3 pairs and 2 breakdowns examined in this exploration; spearman 1 on n=2; without its 1 most extreme row the spearman is not computable]" in text
        assert text.endswith("A lead from looking at the data, not a checked finding.")
        assert n["text"] == text
        q = ok(ana("figures-question", {"slug": "pipes", "key": r["key"], "view": "dist-rate", "text": "Why is the south higher?"}))
        assert q["recorded"].startswith("Why is the south higher? [seen in Visuals") and "one of 3 pairs and 2 breakdowns examined" in q["recorded"] and "n=3" in q["recorded"]
        state = json.loads((f.root / "state.json").read_text())
        assert state["questions"][-1]["text"] == q["recorded"]
        assert not [x for x in (f.root / "calls.jsonl").read_text().splitlines() if '"claim"' in x]
        log = ok(c.http.get("/api/nb/pipes/figures/explorations", headers=REPORTER))
        assert [x["event"] for x in log["rows"]] == ["noted", "question"]
        assert log["rows"][0]["how_found"].startswith("[how it was found: one of 3 pairs")
    assert view_reference({"table": "t", "view": None}) == "[seen in Visuals, Look at the data: table t]"


def test_how_it_was_found_says_when_comparisons_were_not_counted():
    reduced = {"kind": "explore", "explore": {"comparisons_examined": {"pairs": None, "breakdowns": None}}}
    assert figures.how_found(reduced, {"kind": "relationship", "n": 3, "stat": None}) == "[how it was found: comparisons examined were not counted (a reduced look); n=3]"
    shown = {"kind": "show"}
    assert "not in an exploration" in figures.how_found(shown, None)
    cond = {"kind": "explore", "explore": {"comparisons_examined": {"pairs": 1, "breakdowns": None}}}
    assert figures.how_found(cond, {"kind": "conditioned", "title": "Rate within county", "n": 4, "stat": {"name": "spearman", "value": 0.4, "n": 4, "without_top_rows": {"dropped": 2, "value": 0.1}}}) == \
        "[how it was found: one of 1 pair examined in this exploration; a conditioned view (Rate within county); spearman 0.4 on n=4; without its 2 most extreme rows the spearman is 0.1]"


def test_a_kept_chart_from_a_pinned_dataset_carries_its_known_issues_and_prohibited_uses(tmp_path):
    f = F(tmp_path)
    rel = f.root / "data" / "store" / "datasets" / "good" / "releases" / "r1"
    (rel / "datapackage.json").write_text(json.dumps({"title": "Visits", "resources": [{"schema": {"fields": [{"name": "year", "type": "integer"}, {"name": "visits", "type": "integer"}]}}],
                                                      "pallet": {"row_count": 2, "rights": {"redistribution": "allowed", "prohibited_uses": ["Do not present visits as people."]},
                                                                 "issues": [{"id": "I1", "title": "2025 is provisional", "effect": "The 2025 count may rise."}]}}))
    with f.rig.client() as c:
        run = result(c, "figures-suggest", {"table": "pin:good", "for": "Visits rose"})
        kept = ok(c.post("figures-keep", {"slug": "pipes", "key": run["key"], "rank": 1, "claims": []}))
        [cav] = kept["chart"]["dataset_caveats"]
        assert cav["id"] == "good" and cav["known"] is True and cav["prohibited"] == ["Do not present visits as people."]
        assert cav["issues"][0]["title"] == "2025 is provisional"
        saved = json.loads((f.root / "analysis" / "figures" / kept["id"] / "chart.json").read_text())
        assert saved["dataset_caveats"] == kept["chart"]["dataset_caveats"]
        assert saved["dataset"]["id"] == "good"
        assert c.get(f"/api/nb/pipes/figures/kept/{kept['id']}").json()["dataset_caveats"][0]["prohibited"] == ["Do not present visits as people."]
