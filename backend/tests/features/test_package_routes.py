"""The package feature's routes: the pre-flight read, rights (one, a batch, a rule), the preview as
a job served read-only, and the release as a person's confirmed act; with the design changes: how
each cited claim was settled, and the standards in the release gate. The notebook is a real flip
notebook on a scratch desk; the rights tests use the fake flip."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC

import pytest
from stringer.features import package as pkg

from features.lane_support import Rig

HAS_FLIP = shutil.which("flip") is not None
needs_flip = pytest.mark.skipif(not HAS_FLIP, reason="flip is not installed")
ACTOR = "human:tester"
READER = {"x-authentik-uid": "human:rae", "x-authentik-groups": "stringer"}
REPORTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}


def real_notebook(tmp_path):
    """A rig whose desk holds ``tiny``: the package test's flip notebook (a table, a private file,
    three claims, a figure, a recorded derivation and a draft)."""
    rig = Rig(tmp_path, real_flip=True)
    nb = rig.desk / "tiny"
    env = {**rig.env, "FLIP_ACTOR": ACTOR, "NO_COLOR": "1"}
    os.makedirs(env["FLIP_HOME"], exist_ok=True)

    def f(*args):
        return subprocess.run(["flip", "--notebook", str(nb), *args], cwd=nb, env=env, capture_output=True, text=True, check=True).stdout

    subprocess.run(["flip", "new", "tiny", "--kind", "data-investigation", "--title", "Tiny rates", "--dest", str(nb)], cwd=rig.desk, env=env, capture_output=True, check=True)
    (tmp_path / "rates.csv").write_text("area,rate,count\na,1.5,10\nb,2.5,20\nc,3.5,30\n")
    (tmp_path / "private.txt").write_text("UNCLEARED-BYTES-7f3a\n")
    f("add-source", str(tmp_path / "rates.csv"), "--kind", "dataset")
    f("add-source", str(tmp_path / "private.txt"), "--kind", "file")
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
    (fig / "tiny" / "figure.json").write_text(json.dumps({"title": "Rates and counts", "geography": "Test areas", "regionLabel": "Group", "method": "Copied from F1.", "sources": ["F1"],
                                                          "metrics": [{"id": "rate", "label": "Rate", "unit": "%", "period": "2025", "digits": 1}, {"id": "count", "label": "Count", "unit": "people", "period": "2025", "digits": 0}], "parts": ["rows.json"]}))
    (fig / "tiny" / "rows.json").write_text(json.dumps([{"id": "a", "label": "A", "region": "g", "values": {"rate": 1.5, "count": 10}}, {"id": "b", "label": "B", "region": "g", "values": {"rate": 2.5, "count": 20}},
                                                        {"id": "c", "label": "C", "region": "g", "values": {"rate": 3.5, "count": None}}]))
    (nb / "story").mkdir(exist_ok=True)
    (nb / "story" / "derivations.json").write_text(json.dumps({"derivations": {"C1": {"from": "figure:tiny", "op": "median", "metric": "rate", "by": ACTOR, "at": "2026-11-22T00:00:00Z"}}}))
    (tmp_path / "draft.md").write_text("# Tiny rates\n\nThe median rate is 2.5% [C1]. Counts sum to 60 [C2], from the table [F1].\n")
    f("draft", "save", "--file", str(tmp_path / "draft.md"), "--because", "first draft")
    return rig, nb, f


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def wait(c, job, headers=None):
    return c.wait_for(lambda: (j := c.http.get(f"/api/jobs/{job['id']}", headers=headers or {}).json())["state"] != "running" and j, timeout=60)


# ---- the pre-flight, the preview, the release ------------------------------------------------------


@needs_flip
def test_the_preflight_says_what_blocks_how_each_claim_was_settled_and_a_person_clears_a_source(tmp_path):
    rig, _nb, _ = real_notebook(tmp_path)
    with rig.client() as c:
        got = ok(c.get("/api/nb/tiny/package"))
        pf = got["preflight"]
        assert pf["piece"]["kind"] == "draft" and pf["piece"]["cited"] == ["C1", "C2", "F1"]
        assert any(b["code"] == "figure-rights" for b in pf["blocks"]) and pf["ok"] is False
        assert "defaultOut" not in got, "no server path reaches the screen"
        assert got["next"]["id"].startswith("r1-") and got["next"]["dir"] == f"renders/package/{got['next']['id']}/" and got["next"]["corrects"] is None
        assert all("standing" in c for c in got["preflight"]["claims"])
        settled = {r["id"]: r for r in got["settled"]}
        assert set(settled) == {"C1", "C2"} and settled["C1"]["cited"] is True
        # Both were set verified by a person in flip; the standards read that as the person's ruling.
        assert settled["C1"]["way"] == "person" and settled["C1"]["standing"] == "established", settled["C1"]
        assert settled["C1"]["how"].startswith("Established by a person")
        assert got["rules"][0]["id"] == "us-federal-works" and got["rules"][0]["sources"] == []
        ok(c.post("package-rights", {"slug": "tiny", "source": "F1", "redistribute": True, "licence": "CC0", "basis": "Made for this test."}))
        pf = ok(c.get("/api/nb/tiny/package"))["preflight"]
        assert pf["ok"] is True, pf["blocks"]
        assert next(s for s in pf["sources"] if s["id"] == "F1")["rights"]["publish"] is True


@needs_flip
def test_a_preview_is_a_job_served_read_only_in_its_own_tab_and_only_the_last_few_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(pkg, "KEEP_PREVIEWS", 2)
    rig, nb, _ = real_notebook(tmp_path)
    with rig.client() as c:
        job = ok(c.post("package-preview", {"slug": "tiny"}))
        assert job["state"] == "running" and job["name"] == "package-preview"
        done = wait(c, job)
        assert done["state"] == "done", done
        last = done["result"]
        assert last["id"].startswith("preview-") and last["by"] == "human:dev"
        assert any(b["code"] == "figure-rights" for b in last["blocks"]), "a preview is built whatever the gate says, and says why it would be refused"
        assert last["reproduce"]["ok"] is True, last["reproduce"]
        assert ok(c.get("/api/nb/tiny/package"))["last"]["id"] == last["id"]
        page = c.get(f"/api/nb/tiny/package/preview/{last['id']}/", follow_redirects=False)
        assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
        assert page.headers["x-frame-options"] == "DENY"
        assert "default-src 'none'" in page.headers["content-security-policy"] and page.headers["x-content-type-options"] == "nosniff"
        assert "Preview: this is not a release" in page.text
        bare = c.get(f"/api/nb/tiny/package/preview/{last['id']}", follow_redirects=False)
        assert bare.status_code == 307 and bare.headers["location"].endswith(f"/preview/{last['id']}/")
        assert c.get(f"/api/nb/tiny/package/preview/{last['id']}/evidence.html").status_code == 200
        assert c.get(f"/api/nb/tiny/package/preview/{last['id']}/package.json").headers["content-type"] == "application/json"
        for bad in [f"{last['id']}/../last.json", f"{last['id']}/%2e%2e/last.json", "preview-x/index.html", "last.json/x", f"{last['id']}/nope.html"]:
            assert c.get(f"/api/nb/tiny/package/preview/{bad}").status_code == 404, bad
        for _ in range(2):
            assert wait(c, ok(c.post("package-preview", {"slug": "tiny"})))["state"] == "done"
        base = pkg.preview_root(str(tmp_path / "config"), str(nb))
        assert len([n for n in os.listdir(base) if n.startswith("preview-")]) == 2, "old previews are a cache, not a record"


@needs_flip
def test_a_release_is_a_persons_confirmed_act_and_the_gate_refuses_what_is_not_cleared(tmp_path):
    rig, nb, _f = real_notebook(tmp_path)
    with rig.client(dev=False) as c:
        ana, rae = c.as_(REPORTER), c.as_(READER)
        assert rae("package-release", {"slug": "tiny", "confirm": True}).status_code == 403
        assert rae("package-rights", {"slug": "tiny", "source": "F1", "redistribute": True, "basis": "x"}).status_code == 403
        r = ana("package-release", {"slug": "tiny"})
        assert r.status_code == 400 and "Confirm it" in r.json()["error"]
        refused = wait(c, ok(ana("package-release", {"slug": "tiny", "confirm": True})), REPORTER)
        assert refused["state"] == "failed" and "The release was refused" in refused["error"] and "no rights decision" in refused["error"]
        ok(ana("package-rights", {"slug": "tiny", "source": "F1", "redistribute": True, "licence": "CC0", "basis": "Made for this test."}))
        # Only inside the notebook's renders/package/: not elsewhere on the server, not by "..", not through a symlink.
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        (nb / "renders" / "package").mkdir(parents=True, exist_ok=True)
        os.symlink(elsewhere, nb / "renders" / "package" / "link")
        for bad in [str(tmp_path / "out" / "r1"), "../../escape", str(nb / "renders" / "package"), "link/r1", str(nb / "renders" / "package" / "link" / "r1"), ""]:
            r = ana("package-release", {"slug": "tiny", "confirm": True, "out": bad})
            assert r.status_code == 400 and "renders/package" in r.json()["error"], (bad, r.text)
        assert list(elsewhere.iterdir()) == [] and not (tmp_path / "out").exists() and not (tmp_path / "escape").exists()
        nxt = ok(c.http.get("/api/nb/tiny/package", headers=REPORTER))["next"]
        done = wait(c, ok(ana("package-release", {"slug": "tiny", "confirm": True})), REPORTER)
        assert done["state"] == "done", done
        assert done["result"]["release"]["kind"] == "release" and done["result"]["release"]["by"] == "human:ana"
        assert done["result"]["release"]["id"] == nxt["id"], "the pre-flight names the release a release writes"
        assert done["result"]["reproduce"]["ok"] is True
        assert (nb / nxt["dir"] / "package.json").exists()
        assert [r["id"] for r in done["result"]["settled"]] == ["C1", "C2"]
        after = ok(c.http.get("/api/nb/tiny/package", headers=REPORTER))
        assert after["next"]["id"].startswith("r2-") and after["next"]["corrects"] == nxt["id"]
        assert after["releases"] == [{"id": nxt["id"], "date": nxt["id"][3:], "dir": f"renders/package/{nxt['id']}"}]
        # A second release must say what it corrects; a relative name inside renders/package/ is allowed.
        again = wait(c, ok(ana("package-release", {"slug": "tiny", "confirm": True, "out": "second"})), REPORTER)
        assert again["state"] == "failed" and "correction" in again["error"]


@needs_flip
def test_the_gate_holds_a_cited_claim_the_standards_do_not_establish(tmp_path):
    rig, _nb, f = real_notebook(tmp_path)
    (tmp_path / "draft2.md").write_text("# Tiny rates\n\nThe median rate is 2.5% [C1], and there are 7 widgets [C3].\n")
    f("draft", "save", "--file", str(tmp_path / "draft2.md"), "--because", "cite the aside")
    with rig.client() as c:
        ok(c.post("package-rights", {"slug": "tiny", "source": "F1", "redistribute": True, "basis": "Made for this test."}))
        blocks = ok(c.get("/api/nb/tiny/package"))["preflight"]["blocks"]
        c3 = [b for b in blocks if b.get("ref") == "C3"]
        # One block, in the standards' words: flip's "asserted, not established" is restated, not repeated.
        assert [b["code"] for b in c3] == ["standards"], c3
        assert not any(b["code"] == "not-established" for b in blocks)
        preview = wait(c, ok(c.post("package-preview", {"slug": "tiny"})))
        page = c.get(f"/api/nb/tiny/package/preview/{preview['result']['id']}/").text
        assert "verified by a person" not in page and "C3" in page
        method = c.get(f"/api/nb/tiny/package/preview/{preview['result']['id']}/method.html").text
        assert "How each fact was settled" in method, "the workbench's package says how each fact was settled"
        assert not any(b.get("ref") == "C1" and b["code"] in ("standards", "person") for b in blocks)
        assert ok(c.get("/api/nb/tiny/package"))["settled"][-1]["how"].startswith("Not settled")


# ---- rights: one, a batch, a rule (fake flip) -------------------------------------------------------

SOURCES = [{"id": "A1", "title": "Census table", "url": "https://www.census.gov/data/x.csv"}, {"id": "A2", "title": "Agency report", "url": "https://www.epa.gov/report.pdf"},
           {"id": "A3", "title": "A newspaper", "url": "https://news.example.com/story"}, {"id": "A4", "title": "Another census page", "url": "https://data.census.gov/t"}]


@pytest.fixture
def rights_rig(tmp_path):
    return Rig(tmp_path, {"sources": SOURCES})


def rights_of(rig):
    p = rig.root / "story" / "rights.json"
    return json.loads(p.read_text()) if p.exists() else {"sources": {}, "figures": {}}


def test_the_single_form_still_works_and_a_figure_decision_too(rights_rig):
    with rights_rig.client() as c:
        out = ok(c.post("package-rights", {"slug": "pipes", "source": "A3", "redistribute": False, "basis": "Their terms forbid it."}))
        assert out["rights"]["sources"]["A3"]["redistribute"] is False and out["rights"]["sources"]["A3"]["by"] == "human:dev"
        assert ok(c.post("package-rights", {"slug": "pipes", "figure": "tiny", "rows": "withhold"}))["rights"]["figures"]["tiny"]["rows"] == "withhold"
        r = c.post("package-rights", {"slug": "pipes", "source": "A9", "redistribute": True, "basis": "x"})
        assert r.status_code == 400 and "Name a source" in r.json()["error"]
        r = c.post("package-rights", {"slug": "pipes", "source": "A1", "redistribute": True})
        assert r.status_code == 400 and "Say why" in r.json()["error"]
        assert c.wait_for(lambda: c.get("/api/nb/pipes/picture").json()["story"]["package"]["decided"] == 1)


def test_a_batch_is_checked_whole_before_anything_is_written(rights_rig):
    with rights_rig.client() as c:
        bad = c.post("package-rights", {"slug": "pipes", "decisions": [{"source": "A1", "redistribute": True, "basis": "Federal."}, {"source": "A3", "redistribute": "maybe"}]})
        assert bad.status_code == 400
        assert rights_of(rights_rig)["sources"] == {}, "nothing was written"
        out = ok(c.post("package-rights", {"slug": "pipes", "decisions": [{"source": "A1", "redistribute": True, "licence": "Public domain", "basis": "Federal."},
                                                                            {"source": "A3", "redistribute": False, "basis": "Their terms."}, {"figure": "tiny", "rows": "include"}]}))
        assert out["applied"] == ["A1", "A3", "tiny"]
        r = rights_of(rights_rig)
        assert set(r["sources"]) == {"A1", "A3"} and r["figures"]["tiny"]["rows"] == "include"
        rows = rights_rig.rows(rights_rig.root / "story" / "journal.jsonl")
        assert [x["event"] for x in rows] == ["rights.source", "rights.source", "rights.figure"]


def test_a_rule_decides_once_for_every_source_of_its_kind_each_recorded_with_the_person_and_the_rule(rights_rig):
    with rights_rig.client() as c:
        ok(c.post("package-rights", {"slug": "pipes", "source": "A4", "redistribute": False, "basis": "Third-party map tiles."}))
        r = c.post("package-rights", {"slug": "pipes", "rule": "us-federal-works"})
        assert r.status_code == 400 and "true or false" in r.json()["error"]
        assert c.post("package-rights", {"slug": "pipes", "rule": "anything-goes", "redistribute": True}).status_code == 400
        out = ok(c.post("package-rights", {"slug": "pipes", "rule": "us-federal-works", "redistribute": True}))
        assert out["applied"] == ["A1", "A2"], "the newspaper is not a federal work"
        assert out["skipped"] == [{"source": "A4", "why": "already decided by human:dev"}], "a person's earlier decision stands"
        r = rights_of(rights_rig)["sources"]
        for sid in ("A1", "A2"):
            assert r[sid]["redistribute"] is True and r[sid]["by"] == "human:dev"
            assert r[sid]["basis"].startswith("By rule us-federal-works: Published on ")
            assert r[sid]["licence"].startswith("Public domain in the United States")
        assert r["A4"]["redistribute"] is False and "A3" not in r
        rows = rights_rig.rows(rights_rig.root / "story" / "journal.jsonl")
        assert [x["event"] for x in rows][-3:] == ["rights.source", "rights.source", "rights.rule"]
        assert rows[-1]["sources"] == ["A1", "A2"] and rows[-1]["skipped"] == ["A4"]
        over = ok(c.post("package-rights", {"slug": "pipes", "rule": "us-federal-works", "redistribute": True, "override": True, "basis": "Checked: no third-party material."}))
        assert over["applied"] == ["A1", "A2", "A4"]
        assert rights_of(rights_rig)["sources"]["A4"]["basis"] == "By rule us-federal-works: Checked: no third-party material."


# ---- the pure halves ---------------------------------------------------------------------------------


CLAIMS = {"C1": {"id": "C1", "text": "x", "status": "verified"}, "C2": {"id": "C2", "text": "y", "status": "verified"},
          "C3": {"id": "C3", "text": "z", "status": "asserted"}, "C4": {"id": "C4", "text": "w", "status": "retracted"}}


def test_the_standards_blocks_name_each_cited_claim_not_established_or_waiting_on_a_person():
    a = {"C1": {"way": "standard", "standing": "established", "rule": "number.v1"},
         "C2": {"way": "person", "standing": "probable", "awaiting": True, "why": "A person reads the lede.", "load_bearing": ["first beat of P1"]},
         "C3": {"way": "default", "standing": "not established", "reasons": ["No derivation is recorded."]}}
    blocks = pkg.standards_blocks(["C1", "C2", "C3", "C4", "C9", "F1"], CLAIMS, a)
    assert [(b["code"], b["ref"]) for b in blocks] == [("person", "C2"), ("standards", "C3")]
    assert "load-bearing (first beat of P1)" in blocks[0]["text"] and "not established" in blocks[1]["text"]
    assert [b["ref"] for b in pkg.standards_blocks(["C1"], CLAIMS, None)] == ["C1"], "standards that cannot run establish nothing"
    adverse = pkg.standards_blocks(["C2"], CLAIMS, {"C2": {"way": "person", "standing": "probable", "awaiting": True, "adverse": "adverse", "why_code": "adverse"}})
    assert "may be adverse" in adverse[0]["text"]


def test_how_each_fact_was_settled_reads_the_settlements_flips_records_and_the_assessments():
    claims = [{"id": "C1", "text": "x", "status": "verified", "verified": [{"method": "recomputation", "by": "tool:stringer-standard", "at": "2026-11-24T01:00:00Z"}]},
              {"id": "C2", "text": "y", "status": "verified", "verified": [{"method": "adversarial", "by": "human:ana", "at": "2026-11-23T00:00:00Z"}]},
              {"id": "C3", "text": "z", "status": "asserted"}, {"id": "C4", "text": "w", "status": "verified"}]
    settlements = [{"act": "settle", "item": "C1", "way": "standard", "standing": "established", "rule": "number.v1", "by": "tool:stringer-standard", "at": "2026-11-24T01:00:00Z",
                    "standards": {"id": "desk-default", "version": 1, "digest": "abc"}},
                   {"act": "settle", "item": "C3", "rule": "document.v1", "by": "tool:stringer-standard", "at": "2026-11-20T00:00:00Z", "standards": {"id": "desk-default", "version": 1}},
                   {"act": "reopen", "item": "C3", "at": "2026-11-21T00:00:00Z"}]
    assessments = {"C1": {"way": "standard", "standing": "established", "rule": "number.v1"}, "C2": {"way": "person", "standing": "established"},
                   "C3": {"way": "default", "standing": "not established", "reasons": ["No passage is recorded."]}}
    rows = {r["id"]: r for r in pkg.how_settled(claims, cited=["C1", "C2"], assessments=assessments, settlements=settlements)}
    assert rows["C1"]["how"] == "Established by standard desk-default v1, rule number.v1." and rows["C1"]["by"] == "tool:stringer-standard" and rows["C1"]["cited"] is True
    assert rows["C2"]["how"] == "Established by a person: human:ana." and rows["C2"]["way"] == "person"
    assert rows["C3"]["how"] == "Not settled (not established): No passage is recorded." and rows["C3"]["cited"] is False, "a reopened settlement is not in force"
    assert rows["C4"]["how"] == "Not settled: nothing records how it was settled."
    # Without assessments, the records alone still say who.
    alone = {r["id"]: r for r in pkg.how_settled(claims, settlements=settlements)}
    assert alone["C1"]["how"].startswith("Established by standard") and alone["C2"]["how"] == "Established by a person: human:ana."
    sampled = pkg.how_settled([claims[0]], assessments={"C1": {"way": "sample", "standing": "established", "rule": "number.v1", "standards": {"id": "desk-default", "version": 1}}})
    assert sampled[0]["how"] == "Established by standard desk-default v1, rule number.v1, and confirmed by a sampled audit."


def test_flips_status_blocks_are_restated_in_the_desks_terms():
    blocks = [{"code": "not-established", "ref": "C1", "text": "The piece cites C1, which is asserted, not established."},
              {"code": "not-established", "ref": "C2", "text": "The piece cites C2, which is asserted, not established."},
              {"code": "not-established", "ref": "C3", "text": "The piece cites C3, which is asserted, not established."},
              {"code": "standards", "ref": "C3", "text": "The piece cites C3, which the desk's standards do not establish (they read it as probable)."},
              {"code": "figure-rights", "ref": "tiny", "text": "Figure tiny will publish its rows."}]
    a = {"C1": {"way": "standard", "standing": "established", "rule": "document.v1"}, "C2": {"way": "default", "standing": "probable", "next": "It waits on a passage."}}
    out = pkg.restate_blocks(blocks, a)
    assert [(b["code"], b["ref"]) for b in out] == [("standards", "C1"), ("standards", "C2"), ("standards", "C3"), ("figure-rights", "tiny")]
    assert "established by standard, rule document.v1" in out[0]["text"] and "turn applying on" in out[0]["text"]
    assert out[1]["text"] == "The piece cites C2, which is probable. It waits on a passage."
    assert "do not establish" in out[2]["text"], "the standards' own block stands; flip's is not repeated"
    assert not any("asserted, not established" in b["text"] for b in out)
    assert pkg.restate_blocks(blocks[:1], None)[0]["text"] == "The piece cites C1, which the notebook does not record as established."


def test_release_out_is_refused_outside_renders_package(tmp_path):
    root = tmp_path / "nb"
    (root / "renders" / "package").mkdir(parents=True)
    base = os.path.realpath(root / "renders" / "package")
    assert pkg.release_out(str(root), "r1") == os.path.join(base, "r1")
    assert pkg.release_out(str(root), str(root / "renders" / "package" / "deep" / "r1")) == os.path.join(base, "deep", "r1")
    os.symlink(tmp_path, root / "renders" / "package" / "out")
    for bad in ["/etc/stringer", str(tmp_path / "r1"), "../r1", "r1/../../r1", "out/r1", ".", "", "a\0b"]:
        with pytest.raises(pkg.BadRequest):
            pkg.release_out(str(root), bad)
    # renders/ itself leading out of the notebook refuses every release there.
    other = tmp_path / "other"
    (other / "renders").mkdir(parents=True)
    (tmp_path / "nb2").mkdir()
    os.symlink(other / "renders", tmp_path / "nb2" / "renders")
    with pytest.raises(pkg.BadRequest):
        pkg.release_out(str(tmp_path / "nb2"), "r1")


def test_the_next_release_is_numbered_as_the_builder_numbers_it(tmp_path):
    from datetime import datetime

    now = datetime(2026, 11, 24, 3, tzinfo=UTC)
    assert pkg.next_release(str(tmp_path), now) == {"id": "r1-2026-11-24", "dir": "renders/package/r1-2026-11-24/", "corrects": None}
    d = tmp_path / "renders" / "package" / "r1-2026-10-01"
    d.mkdir(parents=True)
    (d / "package.json").write_text(json.dumps({"format": "stringer-package/v1", "release": {"id": "r1-2026-10-01", "kind": "release", "sequence": 1}}))
    from stringer.logic.package import PACKAGE_FORMAT

    (d / "package.json").write_text(json.dumps({"format": PACKAGE_FORMAT, "release": {"id": "r1-2026-10-01", "kind": "release", "sequence": 1}}))
    assert pkg.next_release(str(tmp_path), now) == {"id": "r2-2026-11-24", "dir": "renders/package/r2-2026-11-24/", "corrects": "r1-2026-10-01"}


def test_the_preflight_cache_key_moves_with_the_revision_and_the_records_it_reads(tmp_path):
    (tmp_path / "story").mkdir()
    k = pkg.inputs_key(str(tmp_path), 3)
    assert pkg.inputs_key(str(tmp_path), 3) == k and pkg.inputs_key(str(tmp_path), 4) != k
    (tmp_path / "story" / "rights.json").write_text("{}")
    k2 = pkg.inputs_key(str(tmp_path), 3)
    assert k2 != k
    (tmp_path / "story" / "outline.json").write_text("{}")
    assert pkg.inputs_key(str(tmp_path), 3) != k2


@needs_flip
def test_the_preflight_is_computed_once_per_revision_and_records(tmp_path, monkeypatch):
    rig, _nb, _ = real_notebook(tmp_path)
    calls = []
    real = pkg.collect

    def counting(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(pkg, "collect", counting)
    with rig.client() as c:
        first = ok(c.get("/api/nb/tiny/package"))
        n = len(calls)
        assert ok(c.get("/api/nb/tiny/package")) == first and len(calls) == n, "an unchanged notebook is not recomputed"
        ok(c.post("package-rights", {"slug": "tiny", "source": "F1", "redistribute": True, "basis": "Made for this test."}))
        assert ok(c.get("/api/nb/tiny/package"))["preflight"]["ok"] is True, "a rights decision is seen at once, before the revision moves"
        assert len(calls) > n


@needs_flip
def test_a_kept_charts_dataset_caveats_are_carried_into_the_published_chart(tmp_path):
    from stringer.package.build import build_package
    from stringer.package.collect import collect

    from features.test_figures_package import keep_through_commands

    nb, kept = keep_through_commands(tmp_path)
    chart_file = nb / "analysis" / "figures" / kept["id"] / "chart.json"
    out = tmp_path / "plain"
    build_package(collect(str(nb)), out=str(out), draft=True, actor=ACTOR)
    assert "Caveats in force" not in (out / f"figures/{kept['id']}/README.md").read_text(), "none recorded: the README is the first version's"
    chart = json.loads(chart_file.read_text())
    chart["dataset_caveats"] = [{"id": "visits", "known": True, "title": "Clinic visits", "release": "rel-1", "redistribution": "open", "words": "may be republished",
                                 "prohibited": ["Do not present visits as people."],
                                 "issues": [{"id": "I1", "title": "Counts visits, not people", "severity": "high", "effect": "One person can visit twice.", "misuse": "", "instead": "Say visits.", "fields": []}]}]
    chart_file.write_text(json.dumps(chart))
    out = tmp_path / "caveats"
    build_package(collect(str(nb)), out=str(out), draft=True, actor=ACTOR)
    readme = (out / f"figures/{kept['id']}/README.md").read_text()
    assert "**Caveats in force.**" in readme and "Clinic visits" in readme and "Prohibited use: Do not present visits as people." in readme
    assert "Known issue [high]: Counts visits, not people. One person can visit twice. Instead: Say visits." in readme
    assert json.loads((out / f"figures/{kept['id']}/chart.json").read_text())["dataset_caveats"][0]["id"] == "visits"
