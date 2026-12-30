"""The published package end to end against a real flip notebook
built in a temporary directory: the gate, the rights firewall, claim links, data packages,
reproduce, and what reproduce does when the package has been tampered with."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime

import pytest
from _pkg_support import ACTOR, cli, files, fixture, needs_flip
from stringer.package.build import Refused, build_package
from stringer.package.collect import collect
from stringer.package.records import decide_source
from stringer.package.reproduce import reproduce


@needs_flip
def test_a_notebook_packages_keeps_uncleared_bytes_out_and_reproduces(tmp_path):
    d, nb, _ = fixture(tmp_path)
    # Undecided rights block a figure that publishes rows; a person clears F1.
    plan = collect(nb)
    assert any(b["code"] == "figure-rights" for b in plan["verdict"]["blocks"])
    with pytest.raises(Refused):
        build_package(plan, out=str(d / "refused"))
    decide_source(str(nb), ACTOR, {"source": "F1", "redistribute": True, "licence": "CC0", "basis": "Made for this test."})
    plan = collect(nb)
    assert plan["verdict"]["ok"] is True, "; ".join(b["text"] for b in plan["verdict"]["blocks"])
    assert any(w["code"] == "unsigned-draft" for w in plan["verdict"]["warnings"])

    out = d / "pkg"
    manifest = build_package(plan, out=str(out), actor=ACTOR, now=datetime(2026, 11, 22, 12, tzinfo=UTC))["manifest"]
    assert manifest["release"]["id"] == "r1-2026-11-22"
    assert manifest["release"]["unsigned"] is True
    assert manifest["notebook"]["uid"] == plan["snap"]["notebook"]["uid"]
    listed = [x["path"] for x in manifest["files"]]
    for p in ["index.html", "story.md", "evidence.html", "evidence/claims.json", "method.html", "derivations.html", "data.html", "corrections.jsonl", "ro-crate-metadata.json", "figures/tiny/rows.csv", "figures/tiny/scatter.svg", "data/F1/datapackage.json", "data/F1/README.md", "data/figure-tiny/datapackage.json"]:
        assert p in listed, f"{p} is in the manifest"
    assert set(files(out)) == {*listed, "package.json"}
    assert (out / "corrections.jsonl").read_text() == ""

    # The rights firewall: F1's bytes are in, F2's are not, anywhere.
    assert any(p.startswith("sources/F1/") for p in listed)
    assert not any(p.startswith("sources/F2") for p in listed)
    for p in files(out):
        assert "UNCLEARED-BYTES-7f3a" not in (out / p).read_text(errors="replace"), f"{p} carries no uncleared bytes"
    assert manifest["rights"]["F2"]["decision"] == "undecided"
    assert manifest["rights"]["F2"]["published"] is None
    assert re.search("redistribution not cleared", manifest["rights"]["F2"]["reason"])

    # Claim references become links to their entries; the aside the piece does not cite is left out.
    index = (out / "index.html").read_text()
    assert re.search(r'<a class="ref" href="evidence\.html#C1">C1</a>', index)
    assert "Unsigned draft" in index
    assert not re.search("<script", index, re.IGNORECASE)
    evidence = json.loads((out / "evidence/claims.json").read_text())
    assert [c["id"] for c in evidence["claims"]] == ["C1", "C2"]
    assert evidence["left_out"]["claims"] == 1
    assert 'id="C1"' in (out / "evidence.html").read_text()
    assert len(next(s for s in evidence["sources"] if s["id"] == "F1")["sha256"]) == 64

    # A Frictionless descriptor with typed fields and a hash that matches the CSV.
    dp = json.loads((out / "data/F1/datapackage.json").read_text())
    assert dp["name"] and len(dp["resources"]) == 1
    r = dp["resources"][0]
    assert [[x["name"], x["type"]] for x in r["schema"]["fields"]] == [["area", "string"], ["rate", "number"], ["count", "integer"]]
    assert isinstance(r["schema"]["missingValues"], list)
    assert r["hash"] == "sha256:" + next(x for x in manifest["files"] if x["path"] == f"data/F1/{r['path']}")["sha256"]
    fig_dp = json.loads((out / "data/figure-tiny/datapackage.json").read_text())
    assert next(x for x in fig_dp["resources"][0]["schema"]["fields"] if x["name"] == "rate")["unit"] == "%"

    # Reproduce passes, and the claim's number is recomputed, not merely traced.
    result = reproduce(str(out))
    assert result["ok"] is True, json.dumps([x for x in result["rows"] if x["result"] != "verified"], indent=1)
    n1 = next(x for x in result["rows"] if x["check"] == "number" and x["item"].startswith("N1 "))
    assert n1["result"] == "reproduced"
    assert result["coverage"]["reproduced"] == 1
    assert any(x["check"] == "figure rendering" and x["result"] == "reproduced" for x in result["rows"])
    assert cli("reproduce", str(out)).returncode == 0

    # Tamper with a data row: the hash fails.
    row_edit = d / "tampered-row"
    shutil.copytree(out, row_edit)
    csv = row_edit / "figures/tiny/rows.csv"
    csv.write_text(csv.read_text().replace("b,B,g,2.5", "b,B,g,9.5"))
    a = reproduce(str(row_edit))
    assert a["ok"] is False
    assert any(x["item"] == "figures/tiny/rows.csv" and x["result"] == "HASH FAIL" for x in a["rows"])
    assert cli("reproduce", str(row_edit)).returncode == 1

    # Tamper with a manifest hash: that file fails.
    hash_edit = d / "tampered-hash"
    shutil.copytree(out, hash_edit)
    m = json.loads((hash_edit / "package.json").read_text())
    next(x for x in m["files"] if x["path"] == "story.md")["sha256"] = "0" * 64
    (hash_edit / "package.json").write_text(json.dumps(m))
    b = reproduce(str(hash_edit))
    assert b["ok"] is False
    assert any(x["item"] == "story.md" and x["result"] == "HASH FAIL" for x in b["rows"])

    # Change a row and re-hash it in the manifest: the recomputation catches what the hash cannot.
    forged = d / "forged"
    shutil.copytree(row_edit, forged)
    fm = json.loads((forged / "package.json").read_text())
    buf = (forged / "figures/tiny/rows.csv").read_bytes()
    next(x for x in fm["files"] if x["path"] == "figures/tiny/rows.csv").update({"sha256": hashlib.sha256(buf).hexdigest(), "bytes": len(buf)})
    (forged / "package.json").write_text(json.dumps(fm))
    c = reproduce(str(forged))
    assert c["ok"] is False
    assert any(x["check"] == "number" and x["result"] == "MISMATCH" for x in c["rows"])
    assert any(x["check"] == "figure statistic" and x["result"] == "MISMATCH" for x in c["rows"])

    # A second release must be a correction, recorded append-only.
    with pytest.raises(Refused, match="correction"):
        build_package(plan, out=str(d / "again"), actor=ACTOR)
    second = build_package(plan, out=str(d / "pkg2"), actor=ACTOR, correct="Fixed a typo in the headline.", previous=str(out))
    assert second["manifest"]["release"]["sequence"] == 2
    assert second["manifest"]["release"]["previous"] == "r1-2026-11-22"
    rows = [json.loads(line) for line in (d / "pkg2" / "corrections.jsonl").read_text().strip().split("\n")]
    assert len(rows) == 1
    assert rows[0]["what"] == "Fixed a typo in the headline."
    with pytest.raises(Refused, match="not empty"):
        build_package(plan, out=str(out), actor=ACTOR, draft=True)


@needs_flip
def test_the_gate_refuses_an_unestablished_claim_and_draft_builds_a_marked_preview(tmp_path):
    d, nb, f = fixture(tmp_path)
    decide_source(str(nb), ACTOR, {"source": "F1", "redistribute": True, "basis": "Made for this test."})
    (d / "draft2.md").write_text("# Tiny rates\n\nThe median rate is 2.5% [C1], and there are 7 widgets [C3].\n")
    f("draft", "save", "--file", str(d / "draft2.md"), "--because", "cite the aside")
    refused = cli("package", str(nb), "--out", str(d / "refused"), env={"STRINGER_ACTOR": ACTOR})
    assert refused.returncode == 1
    assert re.search("C3, which is asserted, not established", refused.stderr)
    assert not (d / "refused").exists()
    signed = cli("package", str(nb), "--out", str(d / "signed"), "--require-signoff")
    assert re.search("Sign-off was required", signed.stderr)

    ok = cli("package", str(nb), "--out", str(d / "preview"), "--draft", env={"STRINGER_ACTOR": ACTOR})
    assert ok.returncode == 0, ok.stderr
    manifest = json.loads((d / "preview" / "package.json").read_text())
    assert manifest["release"]["kind"] == "preview"
    assert any("C3" in r for r in manifest["release"]["refused_because"])
    assert "Preview: this is not a release" in (d / "preview" / "index.html").read_text()
    result = reproduce(str(d / "preview"))
    assert result["ok"] is True
    assert any(x["item"] == "C3" and x["result"] == "warning" for x in result["rows"])
