"""The data feature: its routes against a fake pallet (every exit code becomes a
plain refusal, the acquire walk stops at the first failure with pallet's own words, nothing runs
without the data role, and a derivation is recorded only when it reproduces the number its claim
states), and the recomputation check in flip, the agent's reproducing drafts
kept by default, and a dataset brought in with one decision."""
from __future__ import annotations

import hashlib
import json
import re
import sys

import pytest
from stringer.features import data
from stringer.package.records import read_derivations
from support import FAKES

from features.lane_support import Rig, answer_with, failing_ask


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


CSV = "county,visits,visits__state,rate,rate__state\nA,12,reported,1.5,reported\nB,,suppressed,2.5,reported\nC,30,reported,,not_collected\nD,40,reported,4.0,reported\n"
HELD = "county,visits\nA,12\n"
STATE = {
    "notebook": {"slug": "pipes", "title": "Visits"},
    "sources": [{"id": "F1", "title": "Visits table", "local": "sources/raw/F1/t.csv", "custody": {"sha256": sha(HELD)}}],
    "claims": [
        {"id": "C1", "status": "verified", "text": "The median rate is 2.5%.", "value": "2.5"},
        {"id": "C2", "status": "asserted", "text": "Reported visits total 82 across 3 counties, with 1 suppressed."},
        {"id": "C3", "status": "asserted", "text": "North averages 2.0% and the south 3.5%."},
        {"id": "C4", "status": "asserted", "text": "Two rates: 3 and 3."},
    ],
    "questions": [],
}
READER = {"x-authentik-uid": "human:rae", "x-authentik-groups": "stringer"}

# The core fake flip, plus ``claim verify`` and ``claim test``, which write to the claim as flip does.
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
if root and rest[:2] in (["claim", "verify"], ["claim", "test"]):
    path = os.path.join(root, "state.json")
    state = json.load(open(path))
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({{"argv": rest, "actor": actor}}) + "\\n")
    opts = {{}}
    i = 3
    while i < len(rest):
        opts.setdefault(rest[i], []).append(rest[i + 1])
        i += 2
    for c in state["claims"]:
        if c["id"] == rest[2]:
            if rest[1] == "verify":
                c.setdefault("verified", []).append({{"method": opts["--method"][0], "against": opts.get("--against", []), "note": opts.get("--note", [""])[0], "by": actor, "at": core["now"]()}})
            else:
                c.setdefault("tests", []).append({{"probe": opts["--probe"][0], "result": opts["--result"][0], "against": opts.get("--against", []), "note": opts.get("--note", [""])[0], "by": actor}})
    with open(path + ".tmp", "w") as out:
        json.dump(state, out)
    os.replace(path + ".tmp", path)  # atomically: a concurrent snapshot never reads half a file
    print("ok")
    sys.exit(0)
sys.exit(core["main"](argv))
'''


def notebook_files(root) -> None:
    fig = root / "analysis" / "figures" / "tiny"
    fig.mkdir(parents=True)
    (root / "analysis" / "figures" / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "tiny", "title": "Rates"}]}))
    (fig / "figure.json").write_text(json.dumps({"title": "Rates", "metrics": [{"id": "rate", "label": "Rate", "unit": "%", "digits": 1}, {"id": "count", "label": "Count", "digits": 0}],
                                                 "parts": ["rows.json"], "sources": ["F1"]}))
    (fig / "rows.json").write_text(json.dumps([{"id": "a", "label": "A", "region": "north", "values": {"rate": 1.5, "count": 10}},
                                               {"id": "b", "label": "B", "region": "north", "values": {"rate": 2.5, "count": 20}},
                                               {"id": "c", "label": "C", "region": "south", "values": {"rate": 3.5, "count": None}}]))
    rel = root / "data" / "store" / "datasets" / "tiny" / "releases" / "r1"
    rel.mkdir(parents=True)
    (rel / "data.csv").write_text(CSV)
    manifest = json.dumps({"release_id": "r1"})
    (rel / "manifest.json").write_text(manifest)
    (rel / "datapackage.json").write_text(json.dumps({"title": "Tiny visits", "resources": [{"schema": {"fields": [{"name": "county", "type": "string"}, {"name": "visits", "type": "integer", "unit": "visits"}, {"name": "visits__state", "type": "string"}]}}],
                                                      "pallet": {"row_count": 4, "rights": {"redistribution": "allowed", "prohibited_uses": ["Do not present visits as people."]}, "issues": [], "state_counts": {"visits": {"reported": 3, "suppressed": 1}}}}))
    (root / "story" / "pins").mkdir(parents=True)
    (root / "story" / "pins" / "tiny.json").write_text(json.dumps({"pallet_pin": 1, "dataset_id": "tiny", "title": "Tiny visits", "release_id": "r1", "manifest_sha256": sha(manifest),
                                                                   "artifacts": [{"path": "data.csv", "sha256": sha(CSV), "bytes": len(CSV.encode())}], "redistribution": "allowed", "pinned_at": "2026-11-22T00:00:00Z"}))
    (root / "sources" / "raw" / "F1").mkdir(parents=True)
    (root / "sources" / "raw" / "F1" / "t.csv").write_text(HELD)


class D:
    """A rig: the notebook, the fake pallet's calls, and the settings put back afterwards."""

    def __init__(self, tmp_path, run=None, available=True) -> None:
        self.rig = Rig(tmp_path, STATE)
        self.rig.flip.write_text(FLIP_PLUS)
        self.root = self.rig.root
        notebook_files(self.root)
        self.calls: list[list[str]] = []
        default = lambda argv: {"code": 0, "json": {"ok": True}, "stdout": "{}", "stderr": ""}  # noqa: E731

        def fake(argv):
            self.calls.append(argv)
            return (run or default)(argv)

        data.settings.run = fake
        data.settings.available = (lambda: {"ready": True, "detail": "fake", "fix": ""}) if available else \
            (lambda: {"ready": False, "detail": "pallet is not installed.", "fix": "install the pallet CLI, then: pallet --version"})

    def flip_calls(self, sub: list[str]) -> list[dict]:
        p = self.root / "calls.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
        return [r for r in rows if r["argv"][: len(sub)] == sub]

    def journal(self) -> list[dict]:
        return self.rig.rows(self.root / "story" / "journal.jsonl")


@pytest.fixture(autouse=True)
def restore():
    yield
    data.settings.run = None
    data.settings.available = None


def err(got, status, pattern=""):
    assert got.status_code == status, got.text
    assert re.search(pattern, got.json()["error"]), got.json()


def wait_job(c, job):
    return c.wait_for(lambda: (j := c.get(f"/api/jobs/{job['id']}").json())["state"] != "running" and j)


# ---- cases ------------------------------------------------------------------------


def test_every_pallet_exit_code_is_a_plain_refusal_and_a_rights_refusal_keeps_the_contract_line():
    def r(code, message="detail from pallet"):
        return {"code": code, "json": {"ok": False, "error": {"message": message}}, "stdout": "", "stderr": ""}

    assert data.refusal({"code": 0}, "x") is None
    for code, status in {1: 500, 2: 500, 3: 422, 4: 502, 5: 409, 6: 403, 7: 409, 8: 404}.items():
        e = data.refusal(r(code), "Step")
        assert e.status == status, code
        assert re.fullmatch(r"Step: .+: detail from pallet", e.message)
    rights = data.refusal(r(6, 'refusing to export payroll release r1: contract.toml line 21: redistribution = "restricted".'), "Export")
    assert re.search(r'rights.*contract\.toml line 21: redistribution = "restricted"', rights.message)
    assert "invalid spec: no fields" in data.refusal({"code": 3, "json": None, "stdout": "", "stderr": "noise\npallet: invalid spec: no fields\n"}, "Describe").message
    assert data.refusal({"code": None, "timedOut": True}, "Capture").status == 504
    missing = data.refusal({"code": None, "missing": True, "stderr": ""}, "Capture")
    assert missing.status == 409 and "pallet --version" in missing.message
    assert "code 42" in data.refusal({"code": 42, "json": None, "stderr": ""}, "X").message


def test_without_the_data_role_every_pallet_command_is_a_409_with_the_fix_and_numbers_still_work(tmp_path):
    d = D(tmp_path, available=False)
    with d.rig.client() as c:
        for name in ["adopt", "describe", "acquire", "pin", "verify", "issue", "refresh"]:
            err(c.post(f"data-{name}", {"slug": "pipes", "id": "tiny"}), 409, r"pallet --version")
        assert d.calls == [], "pallet was never run"
        assert c.get("/api/nb/pipes/data").json()["role"]["ready"] is False
        tried = c.post("derivation-try", {"slug": "pipes", "claim": "C1", "from": "figure:tiny", "op": "median", "metric": "rate"})
        assert tried.json()["ok"] is True


def test_a_person_with_no_role_cannot_bring_data_in_or_record_a_derivation(tmp_path):
    d = D(tmp_path)
    with d.rig.client(dev=False) as c:
        send = c.as_(READER)
        assert send("data-adopt", {"slug": "pipes", "source": "F1"}).status_code == 403
        assert send("derivation-record", {"slug": "pipes", "claim": "C1", "from": "figure:tiny", "op": "median", "metric": "rate"}).status_code == 403
        assert c.http.get("/api/nb/pipes/data", headers=READER).status_code == 200


def test_adopt_describe_acquire_stopping_at_the_first_failure_pin_verify_and_issue_through_the_runner(tmp_path):
    pin = {"pallet_pin": 1, "dataset_id": "visits", "title": "Visits", "release_id": "r9", "manifest_sha256": "a" * 64,
           "artifacts": [{"path": "data.csv", "sha256": "b" * 64, "bytes": 10}], "redistribution": "allowed"}
    fail = {"cmd": None}

    def run(argv):
        cmd = argv[0]
        if cmd == "init":
            return {"code": 0, "json": {"ok": True}, "stdout": "", "stderr": ""}
        if fail["cmd"] == cmd:
            return {"code": 4, "json": {"ok": False, "error": {"kind": "fetch", "message": "HTTP 404 for https://publisher.example/2024.csv"}}, "stdout": "", "stderr": ""}
        if cmd == "adopt":
            with open(argv[argv.index("--out") + 1], "w") as fh:
                fh.write('title = "t"  # REVIEW\ndelimiter = "|"\n')
            return {"code": 0, "json": {"ok": True, "dataset_id": "visits", "format": "csv", "encoding": "utf-8", "rows": 1, "key": "county", "missing": {},
                                        "fields": [{"name": "county", "source": "county", "type": "string", "tokens": {}}, {"name": "visits", "source": "visits", "type": "integer", "tokens": {}}]},
                    "stdout": "", "stderr": ""}
        if cmd == "pin":
            return {"code": 0, "json": pin, "stdout": json.dumps(pin, indent=2), "stderr": ""}
        if cmd == "show":
            return {"code": 0, "json": {"ok": True, "dataset": {"title": "Visits"}, "rights": {"redistribution": "allowed", "prohibited_uses": []}, "issues": [{"id": "i1", "title": "Counted differently"}], "fields": []}, "stdout": "", "stderr": ""}
        if cmd == "verify":
            bad = any(a.endswith("tiny.json") for a in argv)
            return {"code": 5 if bad else 0, "json": {"ok": False, "error": {"message": "data.csv: sha256 mismatch"}} if bad else {"ok": True, "checked": 6}, "stdout": "", "stderr": ""}
        if cmd == "issue":
            return {"code": 0, "json": {"ok": True, "issue": {"id": "counted-differently"}}, "stdout": "", "stderr": ""}
        return {"code": 0, "json": {"ok": True, "row_count": 1, "release_id": "r9", "results": []}, "stdout": "", "stderr": ""}

    d = D(tmp_path, run=run)
    with d.rig.client() as c:
        # A URL must be http(s); a held source resolves to its bytes.
        err(c.post("data-adopt", {"slug": "pipes", "url": "file:///etc/passwd"}), 400)
        adopted = c.post("data-adopt", {"slug": "pipes", "source": "F1", "id": "visits"})
        assert adopted.status_code == 200, adopted.text
        call = next(x for x in d.calls if x[0] == "adopt")
        assert call[1] == str(d.root / "sources" / "raw" / "F1" / "t.csv")
        assert "--store" in call and "--json" in call
        form = adopted.json()["form"]
        assert form["rights"]["redistribution"] == "", "the rights are never defaulted"
        assert form["source"]["delimiter"] == "|"
        assert form["source"]["editions"][0]["url"] == "../../sources/raw/F1/t.csv"
        assert form["held"]["source"] == "F1"
        # The spec is refused until a person has chosen the rights.
        err(c.post("data-describe", {"slug": "pipes", "spec": form}), 422, "redistributed")
        form.update(title="Visits", description="One row per county.", publisher="County", cadence="one-off")
        form["rights"].update(license="CC0-1.0", redistribution="allowed")
        form["source"]["editions"][0]["label"] = "2024"
        bad = {**form, "source": {**form["source"], "editions": [{"label": "x", "url": "../../../../etc/passwd"}]}}
        err(c.post("data-describe", {"slug": "pipes", "spec": bad}), 400)
        described = c.post("data-describe", {"slug": "pipes", "spec": form})
        assert described.status_code == 200, described.text
        assert 'redistribution = "allowed"' in (d.root / "data" / "specs" / "visits.toml").read_text()
        # Acquire (a job) stops at the first failure with pallet's own message.
        fail["cmd"] = "shape"
        stopped = wait_job(c, c.post("data-acquire", {"slug": "pipes", "id": "visits"}).json())["result"]
        assert stopped["ok"] is False
        assert [(s["step"], s["ok"]) for s in stopped["steps"]] == [("capture", True), ("shape", False)]
        assert "HTTP 404 for https://publisher.example/2024.csv" in stopped["steps"][1]["message"]
        assert not any(x[0] == "release" for x in d.calls), "release never ran"
        fail["cmd"] = None
        acquired = wait_job(c, c.post("data-acquire", {"slug": "pipes", "id": "visits"}).json())["result"]
        assert [s["ok"] for s in acquired["steps"]] == [True, True, True]
        # Pin writes pallet's pin document and reads the dataset once, for the picture.
        pinned = c.post("data-pin", {"slug": "pipes", "id": "visits"})
        assert pinned.status_code == 200, pinned.text
        assert json.loads((d.root / "story" / "pins" / "visits.json").read_text()) == pin
        assert any(r["event"] == "data.pin" and r["dataset"] == "visits" for r in d.journal())
        pic = c.get("/api/nb/pipes/data").json()
        visits = next(x for x in pic["datasets"] if x["id"] == "visits")
        assert visits["pinned_by"] == "human:dev"
        assert visits["issues"][0]["title"] == "Counted differently"
        assert visits["read"] == "pallet show"
        assert next(x for x in pic["datasets"] if x["id"] == "tiny")["prohibited_uses"][0] == "Do not present visits as people."
        # Verify reports per dataset.
        by = {r["id"]: r for r in c.post("data-verify", {"slug": "pipes"}).json()["results"]}
        assert by["visits"]["ok"] is True and by["tiny"]["ok"] is False
        assert re.search(r"verification failed.*sha256 mismatch", by["tiny"]["message"])
        # An issue is added with its fields.
        issue = c.post("data-issue", {"slug": "pipes", "id": "visits", "title": "Counted differently", "effect": "Counts rise.", "misuse": "Reading it as real.", "field": "visits", "severity": "warning"})
        assert issue.status_code == 200, issue.text
        ic = next(x for x in d.calls if x[0] == "issue")
        assert ic[:13] == ["issue", "add", "visits", "--title", "Counted differently", "--effect", "Counts rise.", "--misuse", "Reading it as real.", "--field", "visits", "--severity", "warning"]
        err(c.post("data-issue", {"slug": "pipes", "id": "visits", "title": "x"}), 400)


def test_a_derivation_is_refused_unless_it_reproduces_the_stated_number_figures_and_datasets(tmp_path):
    d = D(tmp_path)
    with d.rig.client() as c:
        rec = lambda **b: c.post("derivation-record", {"slug": "pipes", **b})  # noqa: E731
        wrong = rec(claim="C1", **{"from": "figure:tiny"}, op="mean", metric="count")
        err(wrong, 409, r"Not recorded: It gives 15, which does not print as 2\.5")
        assert not (d.root / "story" / "derivations.json").exists(), "nothing saved"
        ok = rec(claim="C1", **{"from": "figure:tiny"}, op="median", metric="rate")
        assert ok.status_code == 200, ok.text
        err(rec(claim="C3", **{"from": "figure:tiny"}, op="mean", metric="rate", where={"region": "north"}), 409)
        err(rec(claim="C3", number="2.1", **{"from": "figure:tiny"}, op="mean", metric="rate", where={"region": "north"}), 409)
        north = rec(claim="C3", number="2.0", **{"from": "figure:tiny"}, op="mean", metric="rate", where={"region": "north"})
        assert north.status_code == 200, north.text
        assert rec(claim="C3", number="3.5", **{"from": "figure:tiny"}, op="max", metric="rate", where={"region": "south"}).status_code == 200
        # dataset: the suppressed row is excluded and counted, not summed as zero.
        tried = c.post("derivation-try", {"slug": "pipes", "claim": "C2", "number": "82", "from": "dataset:tiny", "op": "sum", "metric": "visits"}).json()
        assert tried["ok"] is True, tried["reason"]
        assert tried["result"]["excluded"] == {"suppressed": 1} and tried["result"]["used"] == 3
        err(rec(claim="C2", number="82", **{"from": "dataset:tiny"}, op="mean", metric="visits"), 409)
        assert rec(claim="C2", number="82", **{"from": "dataset:tiny"}, op="sum", metric="visits").status_code == 200
        err(rec(claim="C4", number="3", **{"from": "figure:tiny"}, op="count", metric="rate"), 409, "more than one number")
        err(rec(claim="C9", **{"from": "figure:tiny"}, op="count"), 400)
        err(rec(claim="C1", **{"from": "figure:tiny"}, op="divide"), 400)
        err(rec(claim="C1", **{"from": "figure:tiny"}, op="quantile", metric="rate", p=2), 400)
        err(rec(claim="C1", **{"from": "figure:tiny"}, op="spearman", x="rate"), 400)

        saved = json.loads((d.root / "story" / "derivations.json").read_text())["derivations"]
        assert saved["C1"]["op"] == "median", "one derivation is stored as one object"
        assert "number" not in saved["C1"], "a claim with a value needs no number"
        assert saved["C1"]["by"] == "human:dev"
        assert [s["number"] for s in saved["C3"]] == ["2.0", "3.5"], "several are stored as a list"
        assert saved["C2"]["pin"] == {"release_id": "r1", "manifest_sha256": sha(json.dumps({"release_id": "r1"}))}
        assert saved["C2"]["excluded"] == {"suppressed": 1}
        assert len(read_derivations(str(d.root))["C3"]) == 2, "the package reads the list"
        assert any(r["event"] == "derivation.record" and r["claim"] == "C2" for r in d.journal())
        # Withdrawing one of several.
        assert rec(claim="C3", number="2.0", withdraw=True).status_code == 200
        assert [s["number"] for s in read_derivations(str(d.root))["C3"]] == ["3.5"]
        err(rec(claim="C3", number="9", withdraw=True), 404)
        assert len(next(x for x in c.get("/api/nb/pipes/data").json()["numbers"] if x["id"] == "C3")["derivations"]) == 1


def test_the_agent_proposes_each_proposal_is_run_and_only_those_that_reproduce_are_kept_as_the_agents(tmp_path):
    prompt = {}

    async def ask(p, schema, *, cwd, timeout):
        prompt["text"] = p
        return json.dumps({"proposals": [
            {"claim": "C3", "number": "2.0", "from": "figure:tiny", "op": "mean", "metric": "rate", "x": None, "y": None, "control": None, "p": None, "where_field": "region", "where_value": "north", "why": "North rows, mean rate."},
            {"claim": "C2", "number": "82", "from": "dataset:tiny", "op": "mean", "metric": "visits", "x": None, "y": None, "control": None, "p": None, "where_field": None, "where_value": None, "why": "Wrong on purpose."},
            {"claim": "C99", "number": "1", "from": "figure:tiny", "op": "count", "metric": None, "x": None, "y": None, "control": None, "p": None, "where_field": None, "where_value": None, "why": "No such claim."},
        ]})

    d = D(tmp_path)
    with d.rig.client(ask=ask) as c:
        res = c.post("derivation-draft", {"slug": "pipes"})
        assert res.status_code == 200, res.text
        job = res.json()
        assert job["name"] == "derivation-draft" and job["state"] == "running", "a job: the agent may take two minutes"
        body = wait_job(c, job)["result"]
        assert "figure:tiny" in prompt["text"] and "dataset:tiny" in prompt["text"] and "[C2]" in prompt["text"]
        a, b, x = body["proposals"]
        assert a["ok"] is True and a["kept"] is True
        assert b["ok"] is False and "does not print as 82" in b["reason"]
        assert x["ok"] is False
        assert [k["claim"] for k in body["kept"]] == ["C3"]
        assert [e["claim"] for e in body["exceptions"]] == ["C2", "C99"]
        assert "does not print as 82" in body["exceptions"][0]["reason"]
        saved = read_derivations(str(d.root))
        assert list(saved) == ["C3"], "only what reproduced was saved"
        assert saved["C3"][0]["by"] == "agent:codex", "kept as the agent's, not the person's"
        row = next(r for r in d.journal() if r["event"] == "derivation.record")
        assert row["by"] == "agent:codex" and row["kept_by"] == "standard" and row["rule"] == "number@1" and row["requested_by"] == "human:dev"
        verify = d.flip_calls(["claim", "verify"])
        assert [(v["argv"][2], v["actor"]) for v in verify] == [("C3", "tool:stringer-standard")]
        # The exceptions are part of the data record: a reload (another tab, a person) reads them.
        refused = [r for r in d.journal() if r["event"] == "derivation.refused"]
        assert [(r["claim"], r["number"], r["by"], r["via"]) for r in refused] == [("C2", "82", "agent:codex", "derivation-draft"), ("C99", "1", "agent:codex", "derivation-draft")]
        assert refused[0]["stated"] == "82" and refused[0]["recomputed"] == pytest.approx(82 / 3)
        pic = c.get("/api/nb/pipes/data").json()
        assert [(e["claim"], e["number"]) for e in pic["exceptions"]] == [("C2", "82")], "only claims the notebook has"
        assert pic["exceptions"][0]["result"] == pytest.approx(82 / 3) and pic["exceptions"][0]["spec"]["op"] == "mean"
        assert pic["last_draft"]["proposed"] == 3 and pic["last_draft"]["kept"] == 1 and pic["last_draft"]["by"] == "human:dev"
        # recording the number by hand clears its exception; a person may also dismiss one
        assert c.post("derivation-record", {"slug": "pipes", "claim": "C2", "number": "82", "from": "dataset:tiny", "op": "sum", "metric": "visits"}).status_code == 200
        assert c.get("/api/nb/pipes/data").json()["exceptions"] == []
    quiet = D(tmp_path / "none")
    with quiet.rig.client(ask=failing_ask()) as c:
        out = wait_job(c, c.post("derivation-draft", {"slug": "pipes"}).json())["result"]
        assert out["by"] == "none" and "nothing was saved" in out["message"]
        assert "nothing was saved" in c.get("/api/nb/pipes/data").json()["last_draft"]["message"]


# ---- the design changes -----------------------------------------------------------------------


def test_a_derivation_recorded_by_hand_is_a_recomputation_check_in_flip_by_that_person_and_withdrawing_retracts_it(tmp_path):
    d = D(tmp_path)
    with d.rig.client() as c:
        ok = c.post("derivation-record", {"slug": "pipes", "claim": "C3", "number": "2.0", "from": "figure:tiny", "op": "mean", "metric": "rate", "where": {"region": "north"}})
        assert ok.status_code == 200, ok.text
        check = ok.json()["check"]
        assert check["recorded"] is True and check["actor"] == "human:dev" and check["rule"] == "number@1"
        [v] = d.flip_calls(["claim", "verify"])
        argv = v["argv"]
        assert v["actor"] == "human:dev"
        assert argv[:7] == ["claim", "verify", "C3", "--method", "recomputation", "--against", "story/derivations.json#C3"]
        note = argv[argv.index("--note") + 1]
        saved = read_derivations(str(d.root))["C3"][0]
        assert "number@1" in note and data.derivation_digest(saved) in note
        assert "rule number.v1" in note, "the standards feature's tag, so it does not record the check again"
        out = c.post("derivation-record", {"slug": "pipes", "claim": "C3", "number": "2.0", "withdraw": True})
        assert out.status_code == 200, out.text
        assert out.json()["retracted"][0]["recorded"] is True
        [t] = d.flip_calls(["claim", "test"])
        assert t["actor"] == "human:dev"
        assert t["argv"][t["argv"].index("--result") + 1] == "inconclusive"
        assert data.derivation_digest(saved) in t["argv"][t["argv"].index("--note") + 1]


def test_the_check_is_off_when_the_setting_is(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "RECORD_RECOMPUTATION_IN_FLIP", False)
    d = D(tmp_path)
    with d.rig.client() as c:
        ok = c.post("derivation-record", {"slug": "pipes", "claim": "C1", "from": "figure:tiny", "op": "median", "metric": "rate"})
        assert ok.json()["check"]["recorded"] is False
        assert d.flip_calls(["claim", "verify"]) == []


def test_with_auto_keep_off_the_agents_drafts_wait_for_a_person(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "AUTO_KEEP_REPRODUCING_DRAFTS", False)
    d = D(tmp_path)
    proposal = {"claim": "C3", "number": "2.0", "from": "figure:tiny", "op": "mean", "metric": "rate", "x": None, "y": None, "control": None, "p": None,
                "where_field": "region", "where_value": "north", "why": "North."}
    with d.rig.client(ask=answer_with({"proposals": [proposal]})) as c:
        out = wait_job(c, c.post("derivation-draft", {"slug": "pipes"}).json())["result"]
        assert out["proposals"][0]["ok"] is True and out["kept"] == []
        assert not (d.root / "story" / "derivations.json").exists()
        assert "kept only by a person" in c.get("/api/nb/pipes/data").json()["exceptions"][0]["reason"]


def test_a_draft_never_replaces_a_derivation_already_recorded(tmp_path):
    d = D(tmp_path)
    proposal = {"claim": "C1", "number": "2.5", "from": "figure:tiny", "op": "median", "metric": "rate", "x": None, "y": None, "control": None, "p": None,
                "where_field": None, "where_value": None, "why": "Median."}
    with d.rig.client(ask=answer_with({"proposals": [proposal]})) as c:
        assert c.post("derivation-record", {"slug": "pipes", "claim": "C1", "from": "figure:tiny", "op": "median", "metric": "rate"}).status_code == 200
        out = wait_job(c, c.post("derivation-draft", {"slug": "pipes"}).json())["result"]
        assert out["kept"] == [] and "already has" in out["proposals"][0]["note"]
        assert read_derivations(str(d.root))["C1"][0]["by"] == "human:dev"


ADOPTED = {"ok": True, "dataset_id": "visits", "format": "csv", "encoding": "utf-8", "rows": 4, "key": "county", "missing": {"suppressed": ["*"]},
           "fields": [{"name": "county", "source": "county", "type": "string", "tokens": {}}, {"name": "visits", "source": "visits", "type": "integer", "tokens": {"*": "suppressed"}}]}


def one_decision_pallet(argv):
    pin = {"pallet_pin": 1, "dataset_id": "visits", "title": "Visits", "release_id": "r1", "manifest_sha256": "a" * 64, "artifacts": [{"path": "data.csv", "sha256": "b" * 64, "bytes": 10}]}
    if argv[0] == "adopt":
        with open(argv[argv.index("--out") + 1], "w") as fh:
            fh.write('title = "t"  # REVIEW\n')
        return {"code": 0, "json": ADOPTED, "stdout": "", "stderr": ""}
    if argv[0] == "pin":
        return {"code": 0, "json": pin, "stdout": json.dumps(pin), "stderr": ""}
    if argv[0] == "show":
        return {"code": 0, "json": {"ok": True, "dataset": {"title": "Visits"}, "rights": {"redistribution": "restricted"}, "issues": [], "fields": []}, "stdout": "", "stderr": ""}
    return {"code": 0, "json": {"ok": True, "row_count": 4, "release_id": "r1", "results": []}, "stdout": "", "stderr": ""}


def test_what_pallet_and_the_record_infer_is_accepted_and_shown_and_only_the_rights_wait_on_a_person(tmp_path):
    d = D(tmp_path, run=one_decision_pallet)
    with d.rig.client() as c:
        out = c.post("data-adopt", {"slug": "pipes", "source": "F1", "id": "visits"}).json()
        form = out["form"]
        assert form["rights"]["redistribution"] == "", "never defaulted"
        assert form["title"] == "Visits table" and form["cadence"] == "unknown" and form["rights"]["license"] == "unknown"
        fields = {x["field"]: x for x in out["inferred"]}
        assert fields["shape.fields.visits.type"]["by"] == "pallet" and fields["shape.fields.visits.tokens.*"]["value"] == "suppressed"
        assert fields["title"]["by"] == "stringer" and "F1" in fields["title"]["how"]
        assert "rights.redistribution" not in fields
        assert out["needs"] == ["rights.redistribution", "publisher"], "no address and no publisher on record: a person says who publishes it"
        assert out["confirmed"] == []
        # The draft carries what was inferred, for a person to pick up later.
        assert c.get("/api/nb/pipes/data").json()["draftInferred"]["visits"]["needs"] == ["rights.redistribution", "publisher"]
        # Rights are never assumed; restricted needs who may have it.
        err(c.post("data-describe", {"slug": "pipes", "id": "visits", "rights": {}}), 400, "Nothing is assumed")
        err(c.post("data-describe", {"slug": "pipes", "id": "visits", "rights": {"redistribution": "restricted"}, "set": {"publisher": "County"}}), 422, "shared with")
        err(c.post("data-describe", {"slug": "pipes", "id": "visits", "rights": {"redistribution": "allowed"}, "set": {"shape.fields.nope.unit": "x"}}), 400, "no shape.fields.nope.unit")
        # One decision (and the one fact the record lacked), then acquire and pin as one job.
        got = c.post("data-describe", {"slug": "pipes", "id": "visits", "rights": {"redistribution": "restricted", "redistribute_to": ["the desk"]},
                                       "set": {"publisher": "County health office", "shape.fields.visits.unit": "visits"}, "acquire": True})
        assert got.status_code == 200, got.text
        body = got.json()
        assert {x["field"] for x in body["confirmed"]} == {"rights.redistribution", "rights.redistribute_to", "publisher", "shape.fields.visits.unit"}
        assert "publisher" not in {x["field"] for x in body["inferred"]}
        toml = (d.root / "data" / "specs" / "visits.toml").read_text()
        assert 'redistribution = "restricted"' in toml and 'unit = "visits"' in toml and 'publisher = "County health office"' in toml
        job = wait_job(c, body["job"])
        assert job["state"] == "done" and job["result"]["ok"] is True and job["result"]["pin"]["dataset_id"] == "visits"
        assert [x[0] for x in d.calls if x[0] in ("capture", "shape", "release", "pin")] == ["capture", "shape", "release", "pin"]
        assert (d.root / "story" / "pins" / "visits.json").exists()
        events = [r["event"] for r in d.journal()]
        assert events[:2] == ["data.adopt", "data.describe"] and "data.pin" in events


def test_a_held_source_with_an_address_comes_in_with_one_call(tmp_path):
    state = json.loads(json.dumps(STATE))
    state["sources"][0]["url"] = "https://data.example.gov/visits.csv"
    d = D(tmp_path, run=one_decision_pallet)
    (d.root / "state.json").write_text(json.dumps({**json.loads((d.root / "state.json").read_text()), "sources": state["sources"]}))
    with d.rig.client() as c:
        got = c.post("data-adopt", {"slug": "pipes", "source": "F1", "id": "visits", "rights": {"redistribution": "allowed", "license": "Public domain"}, "acquire": True})
        assert got.status_code == 200, got.text
        body = got.json()
        assert body["described"]["id"] == "visits" and body["needs"] == []
        assert next(x for x in body["inferred"] if x["field"] == "publisher")["value"] == "data.example.gov"
        assert [x["field"] for x in body["confirmed"]] == ["rights.redistribution", "rights.license"]
        assert wait_job(c, body["job"])["result"]["ok"] is True


# ---- the agent's file-drop for derivations ---------------------------------------------------


def step(c, slug: str = "pipes"):
    """Run the after-revision step (the standards step, which takes the drop first) now."""
    async def run():
        hub = c.app.services.hubs.get(slug)
        await hub.refresh()
        return await c.app.services.standards.step(slug)
    return c.http.portal.call(run)


def test_derivations_dropped_by_the_agent_are_run_and_kept_only_when_they_reproduce(tmp_path):
    d = D(tmp_path)
    drop = d.root / "story" / "proposals" / "derivations.jsonl"
    drop.parent.mkdir(parents=True, exist_ok=True)
    good = {"claim": "C3", "from": "figure:tiny", "op": "mean", "metric": "rate", "where": {"region": "north"}, "number": "2.0", "why": "ignored"}
    wrong = {"claim": "C2", "from": "dataset:tiny", "op": "mean", "metric": "visits", "number": "82"}
    drop.write_text("\n".join([json.dumps(good), json.dumps(wrong), "not json", "[1]"]) + "\n" + '{"claim": "C1", "from": "fig')
    with d.rig.client() as c:
        assert c.get("/api/nb/pipes/data").json()["drop"]["pending"] > 0, "a line appended changes the picture, so a revision runs the step"
        out = step(c)["derivations"]
        assert out == {"recorded": 1, "refused": 3, "already": 0}
        saved = read_derivations(str(d.root))
        assert list(saved) == ["C3"] and saved["C3"][0]["by"] == "agent:codex" and saved["C3"][0]["number"] == "2.0"
        rec = next(r for r in d.journal() if r["event"] == "derivation.record")
        assert rec["by"] == "agent:codex" and rec["kept_by"] == "standard" and rec["via"] == "story/proposals/derivations.jsonl"
        assert [(v["argv"][2], v["actor"]) for v in d.flip_calls(["claim", "verify"])] == [("C3", "tool:stringer-standard")], "the recomputation check in flip"
        refused = [r for r in d.journal() if r["event"] == "derivation.refused"]
        assert refused[0]["claim"] == "C2" and refused[0]["stated"] == "82" and refused[0]["recomputed"] == pytest.approx(82 / 3)
        assert "does not print as 82" in refused[0]["reason"] and refused[0]["line"] == len(json.dumps(good)) + 1
        assert [r["reason"] for r in refused[1:]] == ["The line is not a JSON object."] * 2
        pic = c.get("/api/nb/pipes/data").json()
        assert [(e["claim"], e["number"], e["via"]) for e in pic["exceptions"]] == [("C2", "82", "story/proposals/derivations.jsonl")]
        # a line still being written is not taken; taken lines are never taken twice
        assert step(c)["derivations"] == {"recorded": 0, "refused": 0, "already": 0}
        with drop.open("a") as h:
            h.write('ure:tiny", "op": "median", "metric": "rate"}\n')
        assert step(c)["derivations"] == {"recorded": 1, "refused": 0, "already": 0}
        assert set(read_derivations(str(d.root))) == {"C1", "C3"}
        assert c.get("/api/nb/pipes/data").json()["drop"]["pending"] == 0
        # the agent corrects a refused line by appending it again; the exception clears
        with drop.open("a") as h:
            h.write(json.dumps({**wrong, "op": "sum"}) + "\n")
        step(c)
        assert c.get("/api/nb/pipes/data").json()["exceptions"] == []
        # a person may set an exception aside
        with drop.open("a") as h:
            h.write(json.dumps({"claim": "C4", "from": "figure:tiny", "op": "max", "metric": "rate", "number": "3"}) + "\n")
        step(c)
        assert [e["claim"] for e in c.get("/api/nb/pipes/data").json()["exceptions"]] == ["C4"]
        assert c.post("derivation-dismiss", {"slug": "pipes", "claim": "C4"}).status_code == 200
        assert c.get("/api/nb/pipes/data").json()["exceptions"] == []
