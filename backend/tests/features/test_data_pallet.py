"""The data feature against the real pallet and flip command lines: datasets are brought in through
the feature's own commands, then packaged and reproduced. Skipped when pallet or flip is missing."""
from __future__ import annotations

import http.server
import json
import os
import re
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from stringer.features import data
from stringer.package.build import build_package
from stringer.package.collect import collect
from stringer.package.reproduce import reproduce

from features.lane_support import Rig

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package"))
from _pkg_support import HAS_FLIP, HAS_PALLET, files

needs = pytest.mark.skipif(not (HAS_PALLET and HAS_FLIP), reason="pallet and flip are needed")

ACTOR = "human:tester"
TESTER = {"x-authentik-uid": ACTOR, "x-authentik-groups": "stringer-reporters"}
CSV = "county,visits,rate\nA,12,1.5\nB,*,2.5\nC,30,NC\nD,40,4.0\n"
NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def real_pallet():
    data.settings.run = None
    data.settings.available = lambda: {"ready": True, "detail": "test", "fix": ""}
    data._state["default"] = None
    yield
    data.settings.available = None
    data._state["default"] = None


def review(form, redistribution="allowed", label="2024"):
    """Review a draft as a person would: say what it is, choose the rights, label the edition."""
    form.update(title="County visits", description="One row per county.", publisher="A county health office", cadence="one-off")
    form["rights"].update(license="CC0-1.0", redistribution=redistribution, prohibited_uses=["Do not present visits as a count of people."])
    form["source"]["editions"][0]["label"] = label
    next(f for f in form["shape"]["fields"] if f["name"] == "visits")["unit"] = "visits"
    return form


def one_decision(redistribution="allowed", label="2024"):
    """The same review as one decision: the rights, and the facts the record could not supply."""
    return {"rights": {"redistribution": redistribution, "license": "CC0-1.0", "prohibited_uses": ["Do not present visits as a count of people."]},
            "set": {"title": "County visits", "description": "One row per county.", "publisher": "A county health office", "cadence": "one-off",
                    "source.editions.0.label": label, "shape.fields.visits.unit": "visits"}}


class Desk:
    """A scratch desk on the real flip, driven as one person (``human:tester``) through the app."""

    def __init__(self, tmp: Path, slug: str, title: str) -> None:
        self.rig = Rig(tmp, real_flip=True)
        self.slug = slug
        self.nb = self.rig.desk / slug
        self.env = {**self.rig.env, "FLIP_ACTOR": ACTOR, "NO_COLOR": "1"}
        os.makedirs(self.env["FLIP_HOME"], exist_ok=True)
        subprocess.run(["flip", "new", slug, "--kind", "data-investigation", "--title", title, "--dest", str(self.nb)], cwd=self.rig.desk, env=self.env, capture_output=True, check=True)

    def f(self, *args: str) -> str:
        return subprocess.run(["flip", "--notebook", str(self.nb), *args], cwd=self.nb, env=self.env, capture_output=True, text=True, check=True).stdout


def send_as(c):
    post = c.as_(TESTER)

    def call(name, body):
        return post(name, body)
    return call


def ok(r, what=""):
    assert r.status_code == 200, f"{what}: {r.status_code} {r.text}"
    return r.json()


def wait(c, job):
    return c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=TESTER).json())["state"] != "running" and j, timeout=120)


def bring_in(c, call, slug, body, *, redistribution="allowed", label="2024", single=False):
    if single:
        out = ok(call("data-adopt", {"slug": slug, **body, **one_decision(redistribution, label), "acquire": True}), "adopt")
        done = wait(c, out["job"])
        assert done["state"] == "done" and done["result"]["ok"], done
        return done["result"]["pin"]
    adopted = ok(call("data-adopt", {"slug": slug, **body}), "adopt")
    form = review(adopted["form"], redistribution, label)
    assert form["shape"]["missing"]["suppressed"] == ["*"], "pallet saw the suppression marker"
    ok(call("data-describe", {"slug": slug, "spec": form}), "describe")
    done = wait(c, ok(call("data-acquire", {"slug": slug, "id": form["id"]}), "acquire"))
    assert done["result"]["ok"] is True, done
    assert [s["step"] for s in done["result"]["steps"]] == ["capture", "shape", "release"]
    return ok(call("data-pin", {"slug": slug, "id": form["id"]}), "pin")["pin"]


class Serve:
    def __init__(self, files: dict[str, str]) -> None:
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = files.get(self.path)
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("content-type", "text/csv")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


# ---- adopt ---------------------------------------------------------


@needs
def test_adopt_describe_acquire_and_pin_against_the_real_pallet(tmp_path):
    rig = Rig(tmp_path, {"sources": [{"id": "F1", "title": "Visits", "local": "sources/raw/F1/visits.csv"}],
                         "claims": [{"id": "C1", "status": "asserted", "text": "Reported visits total 82; one county is suppressed."}]})
    (rig.root / "sources" / "raw" / "F1").mkdir(parents=True)
    (rig.root / "sources" / "raw" / "F1" / "visits.csv").write_text(CSV)
    with rig.client(dev=False) as c:
        call = send_as(c)
        pin = bring_in(c, call, "pipes", {"source": "F1", "id": "visits"})
        assert pin["dataset_id"] == "visits"
        assert (rig.root / "data" / "store" / "pallet-store.json").exists(), "the store lives in the notebook"
        assert json.loads((rig.root / "story" / "pins" / "visits.json").read_text()) == pin
        d = ok(c.http.get("/api/nb/pipes/data", headers=TESTER))["datasets"][0]
        assert d["rows"] == 4 and d["redistribution"] == "allowed" and d["pinned_by"] == ACTOR
        assert d["prohibited_uses"] == ["Do not present visits as a count of people."]
        visits = next(f for f in d["fields"] if f["name"] == "visits")
        assert visits["missing"] == {"suppressed": ["*"], "not_collected": ["NC"]} and visits["states"]["suppressed"] == 1
        ok(call("data-issue", {"slug": "pipes", "id": "visits", "title": "B is suppressed", "effect": "The total leaves out one county.",
                               "misuse": "Reading the total as every county.", "instead": "Say one county is withheld."}), "issue")
        assert ok(c.http.get("/api/nb/pipes/data", headers=TESTER))["datasets"][0]["issues"][0]["title"] == "B is suppressed"
        v = ok(call("data-verify", {"slug": "pipes"}))
        assert v["results"][0]["ok"] is True, v
        # A real refusal: adopting the same id again is a precondition pallet reports.
        assert call("data-adopt", {"slug": "pipes", "source": "F1", "id": "visits"}).status_code == 409
        rec = ok(call("derivation-record", {"slug": "pipes", "claim": "C1", "number": "82", "from": "dataset:visits", "op": "sum", "metric": "visits"}))
        assert rec["recorded"]["result"]["excluded"] == {"suppressed": 1}


# ---- pins ---------------


def pins_notebook(tmp: Path, *, single: bool = False) -> Desk:
    d = Desk(tmp, "visits", "County visits")
    (tmp / "visits.csv").write_text(CSV)
    d.f("add-source", str(tmp / "visits.csv"), "--kind", "dataset")
    d.f("grade", "F1", "--independence", "independent", "--basis", "official-record", "--method", "test table", "--base-defined")
    d.f("claim", "add", "Reported visits total 82; one county is suppressed.", "--source", "F1")
    d.f("claim", "add", "The median rate across counties is 2.5.", "--source", "F1", "--value", "2.5", "--unit", "percent")
    d.f("claim", "add", "Reported visits average 27.3 per county.", "--source", "F1")
    for cid in ("C1", "C2", "C3"):
        d.f("claim", "status", cid, "verified")
    fig = d.nb / "analysis" / "figures"
    (fig / "rates").mkdir(parents=True)
    (fig / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "rates", "title": "Rates"}]}))
    (fig / "rates" / "figure.json").write_text(json.dumps({"title": "Rates", "geography": "Counties", "regionLabel": "Group", "method": "From F1.", "sources": ["F1"],
                                                           "metrics": [{"id": "rate", "label": "Rate", "unit": "%", "period": "2024", "digits": 1}, {"id": "visits", "label": "Visits", "unit": "visits", "period": "2024", "digits": 0}], "parts": ["rows.json"]}))
    (fig / "rates" / "rows.json").write_text(json.dumps([{"id": "a", "label": "A", "region": "g", "values": {"rate": 1.5, "visits": 12}}, {"id": "b", "label": "B", "region": "g", "values": {"rate": 2.5, "visits": None}},
                                                         {"id": "d", "label": "D", "region": "g", "values": {"rate": 4.0, "visits": 40}}]))
    (tmp / "draft.md").write_text("# County visits\n\nReported visits total 82 [C1], about 27.3 a county [C3]. The median rate is 2.5% [C2].\n")
    d.f("draft", "save", "--file", str(tmp / "draft.md"), "--because", "first draft")
    server = Serve({"/visits.csv": CSV})
    try:
        with d.rig.client(dev=False) as c:
            call = send_as(c)
            ok(call("package-rights", {"slug": "visits", "source": "F1", "redistribute": True, "licence": "CC0", "basis": "Made for this test."}))
            bring_in(c, call, "visits", {"url": f"{server.base}/visits.csv", "id": "visits"}, single=single)
            bring_in(c, call, "visits", {"source": "F1", "id": "held-visits"}, label="held", single=single)
            d.wrong = call("derivation-record", {"slug": "visits", "claim": "C1", "number": "82", "from": "dataset:visits", "op": "mean", "metric": "visits"}).status_code
            d.checks = [ok(call("derivation-record", {"slug": "visits", **b}))["check"] for b in (
                {"claim": "C1", "number": "82", "from": "dataset:visits", "op": "sum", "metric": "visits"},
                {"claim": "C3", "number": "27.3", "from": "dataset:held-visits", "op": "mean", "metric": "visits"},
                {"claim": "C2", "from": "figure:rates", "op": "median", "metric": "rate"})]
    finally:
        server.close()
    return d


def package_of(nb, out: Path) -> tuple[dict, dict]:
    plan = collect(str(nb))
    assert plan["verdict"]["ok"] is True, "; ".join(b["text"] for b in plan["verdict"]["blocks"])
    manifest = build_package(plan, out=str(out), actor=ACTOR, now=NOW)["manifest"]
    return manifest, reproduce(str(out))


def table(result: dict) -> list[tuple]:
    def plain(s: str) -> str:  # release ids and times carry the moment they were made
        return re.sub(r"\d{8}T\d{6}Z-[0-9a-f]{8}", "<release>", re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z", "<time>", s))
    return sorted((r["check"], plain(r["item"]), r["result"]) for r in result["rows"])


def portless(s: str) -> str:
    return re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<port>", s)


@needs
def test_a_package_from_a_notebook_with_pins_made_through_these_commands_carries_the_data_and_reproduces(tmp_path):
    d = pins_notebook(tmp_path)
    assert d.wrong == 409
    assert all(ch["recorded"] for ch in d.checks), d.checks
    snap = json.loads(d.f("snapshot"))
    assert [v["method"] for v in next(c for c in snap["claims"] if c["id"] == "C1")["verified"]] == ["recomputation"], "real flip took the check"
    out = tmp_path / "pkg"
    manifest, result = package_of(d.nb, out)
    listed = [x["path"] for x in manifest["files"]]
    for p in ["data/visits/data.csv", "data/visits/datapackage.json", "data/visits/README.md", "data/visits/pin.json", "data/visits/manifest.json", "derivations/claims.json"]:
        assert p in listed, p
    held = next(p for p in manifest["pins"] if p["dataset"] == "held-visits")
    assert "manifest.json" in held["rewritten"], "a local file address was removed"
    for p in files(out):
        assert str(tmp_path) not in (out / p).read_text(errors="replace"), f"{p} carries no machine path"
    assert result["ok"] is True, json.dumps([r for r in result["rows"] if r["result"] not in ("verified", "reproduced")], indent=1)
    assert result["coverage"]["reproduced"] == 3
    assert sum(1 for r in result["rows"] if r["check"] == "claim derivation" and r["result"] == "reproduced") == 3


@needs
def test_one_decision_brings_the_datasets_in_and_the_package_is_the_same_as_after_a_full_review(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "RECORD_RECOMPUTATION_IN_FLIP", False)
    full = pins_notebook(tmp_path / "full")
    single = pins_notebook(tmp_path / "single", single=True)
    for name in ("visits", "held-visits"):
        a = json.loads(portless((full.nb / "data" / "specs" / f"{name}.json").read_text()))["spec"]
        b = json.loads(portless((single.nb / "data" / "specs" / f"{name}.json").read_text()))["spec"]
        assert a == b, name
        assert portless((full.nb / "data" / "specs" / f"{name}.toml").read_text()) == portless((single.nb / "data" / "specs" / f"{name}.toml").read_text())
    _, r1 = package_of(full.nb, tmp_path / "pkg-full" / "pkg")
    _, r2 = package_of(single.nb, tmp_path / "pkg-single" / "pkg")
    assert files(tmp_path / "pkg-full" / "pkg") == files(tmp_path / "pkg-single" / "pkg") and table(r1) == table(r2)


# ---- refuse ---------------------------------------------------------


@needs
def test_a_dataset_whose_rights_refuse_redistribution_goes_out_as_a_pointer(tmp_path):
    d = Desk(tmp_path, "payroll", "Payroll")
    (tmp_path / "visits.csv").write_text(CSV)
    d.f("add-source", str(tmp_path / "visits.csv"), "--kind", "dataset")
    d.f("grade", "F1", "--independence", "independent", "--basis", "official-record", "--method", "test table", "--base-defined")
    d.f("claim", "add", "Reported visits total 82.", "--source", "F1")
    d.f("claim", "status", "C1", "verified")
    (tmp_path / "draft.md").write_text("# Payroll\n\nVisits total 82 [C1].\n")
    d.f("draft", "save", "--file", str(tmp_path / "draft.md"), "--because", "first")
    with d.rig.client(dev=False) as c:
        call = send_as(c)
        form = review(ok(call("data-adopt", {"slug": "payroll", "source": "F1", "id": "payroll"}))["form"], "restricted")
        unsaid = call("data-describe", {"slug": "payroll", "spec": form})
        assert unsaid.status_code == 422, "restricted needs to say who may have it"
        form["rights"]["redistribute_to"] = ["the desk"]
        ok(call("data-describe", {"slug": "payroll", "spec": form}))
        assert wait(c, ok(call("data-acquire", {"slug": "payroll", "id": "payroll", "pin": True})))["result"]["ok"] is True
        ok(call("derivation-record", {"slug": "payroll", "claim": "C1", "number": "82", "from": "dataset:payroll", "op": "sum", "metric": "visits"}))
    plan = collect(str(d.nb))
    assert re.search(r'contract\.toml line \d+: redistribution = "restricted"', plan["pinned"][0]["export"]["refused"])
    assert any(w["code"] == "dataset" and "pointer only" in w["text"] for w in plan["verdict"]["warnings"])
    out = tmp_path / "pkg"
    listed = [x["path"] for x in build_package(plan, out=str(out), draft=True, actor=ACTOR)["manifest"]["files"]]
    assert "data/payroll/pin.json" in listed and "data/payroll/data.csv" not in listed, "no rows of a restricted dataset"
    assert "refuses redistribution" in (out / "data/payroll/README.md").read_text()
    r = reproduce(str(out))
    assert next(x for x in r["rows"] if x["check"] == "dataset pin")["result"] == "not derivable"
    assert next(x for x in r["rows"] if x["check"] == "number" and re.search(r" 82$", x["item"]))["result"] == "not derivable"


@needs
def test_what_was_inferred_is_a_spec_pallet_accepts_with_only_the_rights_and_the_missing_publisher(tmp_path):
    rig = Rig(tmp_path, {"sources": [{"id": "F1", "title": "County visits", "local": "sources/raw/F1/visits.csv"}], "claims": []})
    (rig.root / "sources" / "raw" / "F1").mkdir(parents=True)
    (rig.root / "sources" / "raw" / "F1" / "visits.csv").write_text(CSV)
    with rig.client(dev=False) as c:
        call = send_as(c)
        out = ok(call("data-adopt", {"slug": "pipes", "source": "F1", "id": "visits", "rights": {"redistribution": "unknown"}, "set": {"publisher": "A county health office"}, "acquire": True}))
        assert out["needs"] == [] and [x["field"] for x in out["confirmed"]] == ["rights.redistribution", "publisher"]
        inferred = {x["field"]: x["value"] for x in out["inferred"]}
        assert inferred["title"] == "County visits" and inferred["source.editions.label"] == "held" and inferred["shape.fields.visits.tokens.*"] == "suppressed"
        done = wait(c, out["job"])
        assert done["state"] == "done" and done["result"]["ok"] is True, done
        d = ok(c.http.get("/api/nb/pipes/data", headers=TESTER))["datasets"][0]
        assert d["redistribution"] == "unknown" and d["title"] == "County visits"
