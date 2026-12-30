"""Tests for structured extraction tables: CRUD, passage verification, CSV export, and file drops."""
from __future__ import annotations

import json
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.features.tables import ingest_drops
from support import SLUG, Scratch, guard_headers


def _post(client: TestClient, name: str, body: dict, csrf: str):
    return client.post(f"/api/commands/{name}", json=body, headers=guard_headers(csrf))


def test_tables_crud_passage_verification_and_csv(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    text_dir = s.root / "sources" / "text"
    text_dir.mkdir(parents=True)
    (text_dir / "A1.txt").write_text("The city awarded Acme Pipe Co. a contract for $2.4M on 2026-03-14.\n")

    app = create_app(s.settings(), dev=True, watch=False)
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        created = _post(
            client,
            "table-new",
            {
                "slug": SLUG,
                "title": "Contracts",
                "description": "Pipe replacement awards",
                "columns": [
                    {"label": "Vendor", "kind": "text"},
                    {"label": "Amount", "kind": "number"},
                ],
            },
            csrf,
        )
        assert created.status_code == 200, created.text
        table = created.json()["table"]
        assert table["id"] == "TB1"
        assert [c["id"] for c in table["columns"]] == ["vendor", "amount"]

        added = _post(
            client,
            "table-row-add",
            {
                "slug": SLUG,
                "table": "TB1",
                "source": "A1",
                "cells": {
                    "vendor": {"value": "Acme Pipe Co.", "passage": "awarded Acme Pipe Co."},
                    "amount": {"value": "$2.4M", "passage": "not in the document"},
                },
            },
            csrf,
        )
        assert added.status_code == 200, added.text
        row = added.json()["row"]
        assert row["id"] == "TR1"
        assert row["cells"]["vendor"]["verified"] is True
        assert row["cells"]["amount"]["verified"] is False

        listed = client.get(f"/api/nb/{SLUG}/tables").json()
        assert len(listed["tables"]) == 1
        assert len(listed["tables"][0]["rows"]) == 1

        csv_res = client.get(f"/api/nb/{SLUG}/tables/TB1/csv")
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers["content-type"]
        lines = csv_res.text.strip().splitlines()
        assert lines[0] == "Row,Source,Vendor,Amount"
        assert lines[1] == "TR1,A1,Acme Pipe Co.,$2.4M"

        removed = _post(client, "table-row-delete", {"slug": SLUG, "table": "TB1", "row": "TR1"}, csrf)
        assert removed.status_code == 200
        assert client.get(f"/api/nb/{SLUG}/tables").json()["tables"][0]["rows"] == []


def test_tables_file_drop_ingests_valid_and_refuses_unknown(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    (s.root / "story").mkdir(parents=True)
    (s.root / "story" / "tables.json").write_text(json.dumps({
        "tables": [{"id": "TB1", "title": "Findings", "columns": [{"id": "item", "label": "Item", "kind": "text"}], "rows": []}],
        "taken": {"offset": 0},
    }))
    proposals = s.root / "story" / "proposals"
    proposals.mkdir(parents=True)
    (proposals / "tables.jsonl").write_text(
        json.dumps({"table": "TB1", "source": "A1", "cells": {"item": {"value": "Lead service line"}}}) + "\n"
        + json.dumps({"table": "TB99", "source": "A1", "cells": {"item": {"value": "Bad table"}}}) + "\n"
    )

    added = ingest_drops(str(s.root), {"A1"})
    assert added == 1
    # Running again at the same offset is idempotent.
    assert ingest_drops(str(s.root), {"A1"}) == 0
    saved = json.loads((s.root / "story" / "tables.json").read_text())
    assert len(saved["tables"][0]["rows"]) == 1
    assert saved["tables"][0]["rows"][0]["cells"]["item"]["value"] == "Lead service line"


def test_table_extract_runs_llm_and_verifies_passages(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    (s.root / "sources" / "text").mkdir(parents=True)
    (s.root / "sources" / "text" / "A1.txt").write_text("Vendor Acme Solar delivered 12 arrays for $450,000.\n")
    app = create_app(s.settings(), dev=True, watch=False)

    async def fake_ask(prompt: str, schema: dict, *, cwd: str, timeout: float, workload: str = "stringer_ask") -> str:
        assert workload == "table_extract"
        assert "SOURCE A1" in prompt
        return json.dumps({
            "rows": [{
                "source": "A1",
                "cells": {
                    "vendor": {"value": "Acme Solar", "passage": "Vendor Acme Solar delivered 12 arrays"},
                    "amount": {"value": "$450,000", "passage": "nonexistent quote"},
                },
            }],
        })

    app.services.ask = fake_ask  # type: ignore[method-assign]
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        _post(client, "table-new", {"slug": SLUG, "title": "Awards", "columns": ["Vendor", "Amount"]}, csrf)
        res = _post(client, "table-extract", {"slug": SLUG, "table": "TB1"}, csrf)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["added"] == 1
        assert body["rows"][0]["cells"]["vendor"]["verified"] is True
        assert body["rows"][0]["cells"]["amount"]["verified"] is False
