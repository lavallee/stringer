"""Tests for direct source ingestion (URL capture, local file upload, pasted notes)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from support import SLUG, Scratch, calls, guard_headers


def _post(client: TestClient, name: str, body: dict, csrf: str):
    return client.post(f"/api/commands/{name}", json=body, headers=guard_headers(csrf))


def test_source_capture_runs_flip_and_journals(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    app = create_app(s.settings(), dev=True, watch=False)
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = _post(client, "source-capture", {"slug": SLUG, "url": "https://example.org/report.pdf", "note": "Annual report"}, csrf)
        assert res.status_code == 200, res.text
        assert res.json()["ok"] is True
        add_calls = [c for c in calls(s.root) if c["argv"] and c["argv"][0] == "add-source"]
        assert len(add_calls) == 1
        assert add_calls[0]["argv"] == ["add-source", "https://example.org/report.pdf", "--note", "Annual report", "--extract"]

        bad = _post(client, "source-capture", {"slug": SLUG, "url": "--flag"}, csrf)
        assert bad.status_code == 422


def test_source_upload_sanitizes_filename_and_captures(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    app = create_app(s.settings(), dev=True, watch=False)
    payload = base64.b64encode(b"col1,col2\n1,2\n").decode("ascii")
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = _post(
            client,
            "source-upload",
            {"slug": SLUG, "filename": "../../evil path/budget 2026.csv", "content_base64": payload, "note": "City budget"},
            csrf,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["filename"] == "budget-2026.csv"
        assert body["bytes"] == len(b"col1,col2\n1,2\n")
        add_calls = [c for c in calls(s.root) if c["argv"] and c["argv"][0] == "add-source"]
        assert len(add_calls) == 1
        assert add_calls[0]["argv"][1].endswith("/budget-2026.csv")
        assert "--kind" in add_calls[0]["argv"] and "file" in add_calls[0]["argv"]

        journal = s.root / "story" / "journal.jsonl"
        rows = [json.loads(line) for line in journal.read_text().splitlines() if line.strip()]
        assert any(r["event"] == "source.uploaded" and r["filename"] == "budget-2026.csv" for r in rows)


def test_source_note_writes_markdown_and_captures(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    app = create_app(s.settings(), dev=True, watch=False)
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = _post(
            client,
            "source-note",
            {"slug": SLUG, "title": "Interview with Water Director", "text": "Confirmed 420 pipes replaced in Q3.", "kind": "talk"},
            csrf,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["filename"] == "interview-with-water-director.md"
        add_calls = [c for c in calls(s.root) if c["argv"] and c["argv"][0] == "add-source"]
        assert len(add_calls) == 1
        assert add_calls[0]["argv"][1].endswith("/interview-with-water-director.md")
        assert "--kind" in add_calls[0]["argv"] and "talk" in add_calls[0]["argv"]


def test_parse_references_bibtex_and_ris() -> None:
    from stringer.features.ingest import parse_references

    bib = '@article{a1, title={Heat Pump Study}, doi={10.1000/hp1}, url={https://example.org/hp}}\n'
    parsed = parse_references(bib)
    assert len(parsed) == 1
    assert parsed[0]["title"] == "Heat Pump Study"
    assert parsed[0]["url"] == "https://example.org/hp"

    ris = "TY  - JOUR\nTI  - Solar Audit\nDO  - 10.1000/sol\nER  -\n"
    parsed_ris = parse_references(ris)
    assert len(parsed_ris) == 1
    assert parsed_ris[0]["title"] == "Solar Audit"
    assert parsed_ris[0]["doi"] == "10.1000/sol"


def test_a_source_held_but_not_extracted_is_a_success(tmp_path):
    """flip with no extractor set up for a type holds the source, then exits 1."""
    import asyncio

    import pytest
    from stringer.flip import Flip, FlipError

    stub = tmp_path / "flip"
    stub.write_text('#!/bin/sh\ncase "$*" in *missing*) echo "no such file" >&2;; *) echo "F1 · sources/raw/F1.md";'
                    ' echo "no extractors command configured for \'md\'" >&2;; esac\nexit 1\n')
    stub.chmod(0o755)
    flip = Flip(str(stub))
    out = asyncio.run(flip.run(str(tmp_path), ["add-source", "a.md", "--extract"]))
    assert out.startswith("F1 · ") and "no extractors" in out
    with pytest.raises(FlipError):
        asyncio.run(flip.run(str(tmp_path), ["add-source", "missing.md", "--extract"]))
    with pytest.raises(FlipError):
        asyncio.run(flip.run(str(tmp_path), ["add-source", "a.md"]))
