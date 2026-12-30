"""Datasets pinned through real pallet, then packaged and reproduced. The notebooks are made through
the data feature's commands (``features/test_data_pallet.py``); everything after that (reading the
pins, exporting, building, reproducing, tampering) is the package code under test. Skipped when
pallet or flip is missing."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from _pkg_support import ACTOR, files, needs_flip, needs_pallet
from stringer.package.build import build_package
from stringer.package.collect import check_derivation, collect, sources_for
from stringer.package.pins import pallet_sync, pinned_rows, read_pins, release_dir, release_info, verify_pin_files
from stringer.package.reproduce import reproduce

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from features.lane_support import Rig
from features.test_data_pallet import CSV, bring_in, pins_notebook, real_pallet, send_as  # noqa: F401 (real_pallet is a fixture)


@needs_pallet
def test_adopt_describe_acquire_and_pin_against_the_real_pallet(tmp_path):
    rig = Rig(tmp_path, {"sources": [{"id": "F1", "title": "Visits", "local": "sources/raw/F1/visits.csv"}],
                         "claims": [{"id": "C1", "status": "asserted", "text": "Reported visits total 82; one county is suppressed."}]})
    held_at = rig.root / "sources" / "raw" / "F1"
    held_at.mkdir(parents=True)
    (held_at / "visits.csv").write_text(CSV)
    with rig.client(dev=False) as c:
        pin = bring_in(c, send_as(c), "pipes", {"source": "F1", "id": "visits"})
    root = str(rig.root)
    assert pin["dataset_id"] == "visits"
    assert os.path.exists(os.path.join(root, "data", "store", "pallet-store.json")), "the store lives in the notebook"
    [held] = read_pins(root)
    assert held["pin"] == pin
    assert json.load(open(os.path.join(root, "story", "pins", "visits.json"))) == pin
    rows = pinned_rows(root, pin)
    assert len(rows["rows"]) == 4
    info = release_info(root, pin)
    assert info["pallet"]["rights"]["redistribution"] == "allowed"
    assert info["pallet"]["rights"]["prohibited_uses"] == ["Do not present visits as a count of people."]
    assert info["pallet"]["state_counts"]["visits"]["suppressed"] == 1
    assert [f["name"] for f in info["fields"]] == ["county", "visits", "rate"]
    # The pin checks in plain Python and with pallet.
    assert verify_pin_files(release_dir(root, pin), pin)["ok"] is True
    v = pallet_sync(["verify", "--pin", os.path.join(root, "story", "pins", "visits.json"), "--dir", release_dir(root, pin), "--json"])
    assert v["code"] == 0, v["stderr"]
    # The dataset derivation, suppressed row excluded.
    d = check_derivation({"id": "C1", "value": None}, {"from": "dataset:visits", "op": "sum", "metric": "visits", "number": "82"}, sources_for([], [{"id": "visits", "rows": rows["rows"]}]))
    assert d["agrees"] is True
    assert d["excluded"] == {"suppressed": 1}


@needs_pallet
@needs_flip
def test_a_package_from_a_notebook_with_pins_carries_the_data_and_reproduce_verifies_and_recomputes_it(tmp_path):
    nb = str(pins_notebook(tmp_path).nb)
    plan = collect(nb)
    assert plan["verdict"]["ok"] is True, "; ".join(b["text"] for b in plan["verdict"]["blocks"])
    assert sorted(p["id"] for p in plan["pinned"]) == ["held-visits", "visits"]
    out = tmp_path / "pkg"
    manifest = build_package(plan, out=str(out), actor=ACTOR, now=datetime(2026, 11, 22, 12, tzinfo=UTC))["manifest"]
    listed = [x["path"] for x in manifest["files"]]
    for p in ["data/visits/data.csv", "data/visits/datapackage.json", "data/visits/README.md", "data/visits/issues.json", "data/visits/pin.json", "data/visits/manifest.json", "derivations/claims.json"]:
        assert p in listed, f"{p} is in the package"
    assert len(manifest["pins"]) == 2
    visits = next(p for p in manifest["pins"] if p["dataset"] == "visits")
    assert visits["included"] is True
    assert visits["rewritten"] == {}, "a release fetched from an address carries no local path"
    assert visits["pin"]["dataset_id"] == "visits"
    held = next(p for p in manifest["pins"] if p["dataset"] == "held-visits")
    assert "manifest.json" in held["rewritten"], "a local file address was removed"
    for p in files(out):
        assert str(tmp_path) not in (out / p).read_text(errors="replace"), f"{p} carries no machine path"
    assert "Do not present visits as a count of people" in (out / "data.html").read_text()

    result = reproduce(str(out))
    assert result["ok"] is True, json.dumps([r for r in result["rows"] if r["result"] not in ("verified", "reproduced")], indent=1)
    row = lambda check, start: next(r for r in result["rows"] if r["check"] == check and r["item"].startswith(start))  # noqa: E731
    assert row("dataset pin", "visits ")["result"] == "verified"
    assert row("pallet verify", "visits ")["result"] == "verified"
    assert row("dataset pin", "held-visits ")["result"] == "verified"
    n82 = next(r for r in result["rows"] if r["check"] == "number" and re.search(r" 82$", r["item"]))
    assert n82["result"] == "reproduced", n82
    assert re.search(r"dataset visits = 82 \(1 rows without a value left out\)", n82["detail"])
    assert next(r for r in result["rows"] if r["check"] == "number" and re.search(r" 27\.3$", r["item"]))["result"] == "reproduced"
    assert next(r for r in result["rows"] if r["check"] == "number" and re.search(r" 2\.5%$", r["item"]))["result"] == "reproduced"
    assert result["coverage"]["reproduced"] == 3
    assert sum(1 for r in result["rows"] if r["check"] == "claim derivation" and r["result"] == "reproduced") == 3
    # Without pallet, the plain check still verifies every pinned hash.
    plain = reproduce(str(out), pallet=False)
    assert plain["ok"] is True
    assert not any(r["check"] == "pallet verify" for r in plain["rows"])

    # Tamper with the exported rows: the package and the pin both fail.
    bad = tmp_path / "tampered"
    shutil.copytree(out, bad)
    csv = bad / "data/visits/data.csv"
    csv.write_text(csv.read_text().replace("A,12", "A,99"))
    t = reproduce(str(bad))
    assert t["ok"] is False
    assert next(r for r in t["rows"] if r["check"] == "file" and r["item"] == "data/visits/data.csv")["result"] == "HASH FAIL"
    assert next(r for r in t["rows"] if r["check"] == "dataset pin" and r["item"].startswith("visits "))["result"] == "HASH FAIL"


def test_without_pallet_an_allowed_release_is_copied_from_the_store_and_checked(tmp_path):
    """exportPinned's no-pallet path : copy, write pin.json, check, cache."""
    import hashlib

    from stringer.package.pins import export_pinned

    root = tmp_path
    rel = root / "data" / "store" / "datasets" / "good" / "releases" / "r1"
    rel.mkdir(parents=True)
    data = b"year,visits\n2024,100\n"
    (rel / "data.csv").write_bytes(data)
    (rel / "manifest.json").write_bytes(b"{}")
    pin = {"pallet_pin": 1, "dataset_id": "good", "release_id": "r1", "manifest_sha256": hashlib.sha256(b"{}").hexdigest(), "redistribution": "allowed", "artifacts": [{"path": "data.csv", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}]}
    e = export_pinned(str(root), pin)
    assert e["error"] is None and e["refused"] is None
    assert e["files"] == ["data.csv", "manifest.json", "pin.json"]
    assert e["via"] == "release copy"
    assert export_pinned(str(root), pin) == e, "the export is cached"
    refused = export_pinned(str(root), {**pin, "manifest_sha256": "c" * 64, "redistribution": "restricted"})
    assert refused["refused"] == 'the pin records redistribution as "restricted", and pallet is not installed to say more'
