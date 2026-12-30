"""Tests for cross-notebook desk search."""
from __future__ import annotations

import json
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from support import SLUG, Scratch


def test_desk_search_finds_claims_sources_questions_and_tables(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    (s.root / "claims").mkdir(parents=True)
    (s.root / "claims" / "C1.md").write_text("---\ntitle: Lead pipe replacement count\n---\n\nThe city replaced 420 lead pipes in Q3.\n")
    (s.root / "references").mkdir(parents=True)
    (s.root / "references" / "A1.md").write_text("---\ntitle: Municipal Water Audit\n---\n\nAudit confirmed 420 lead pipes replaced.\n")
    (s.root / "story").mkdir(parents=True)
    (s.root / "story" / "tables.json").write_text(json.dumps({
        "tables": [{
            "id": "TB1",
            "title": "District totals",
            "columns": [{"id": "district", "label": "District", "kind": "text"}],
            "rows": [{"id": "TR1", "source": "A1", "cells": {"district": {"value": "Northside 420 lead pipes"}}}],
        }],
    }))

    app = create_app(s.settings(), dev=True, watch=False)
    with TestClient(app) as client:
        short = client.get("/api/desk/search?q=a").json()
        assert short["hits"] == []

        res = client.get("/api/desk/search?q=420+lead")
        assert res.status_code == 200, res.text
        hits = res.json()["hits"]
        kinds = {h["kind"] for h in hits}
        assert {"claim", "source", "table"}.issubset(kinds)
        assert all(h["slug"] == SLUG for h in hits)
