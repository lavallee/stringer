"""Tests for one-click sample notebook creation."""
from __future__ import annotations

import json
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from support import Scratch, guard_headers


def test_sample_notebook_seeds_sources_claims_and_table(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    app = create_app(s.settings(), dev=True, watch=False)
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = client.post("/api/commands/sample-notebook", json={}, headers=guard_headers(csrf))
        assert res.status_code == 200, res.text
        slug = res.json()["slug"]
        assert slug == "sample-solar-schools"
        nb_dir = s.desk / slug
        assert nb_dir.is_dir()
        tables = json.loads((nb_dir / "story" / "tables.json").read_text())
        assert len(tables["tables"]) == 1
        assert len(tables["tables"][0]["rows"]) == 2

        # Creating a second sample allocates a unique slug instead of conflicting.
        res2 = client.post("/api/commands/sample-notebook", json={}, headers=guard_headers(csrf))
        assert res2.status_code == 200
        assert res2.json()["slug"] == "sample-solar-schools-2"
