"""Tests for instant grounded Q&A over held sources."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient
from stringer.app import create_app
from support import SLUG, Scratch, guard_headers


def test_sources_ask_verifies_verbatim_and_flags_hallucinated_quotes(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    text_dir = s.root / "sources" / "text"
    text_dir.mkdir(parents=True)
    (text_dir / "A1.txt").write_text("Audited ledgers show electricity spending fell 31 percent from $1.42M to $980,000.\n")

    app = create_app(s.settings(), dev=True, watch=False)
    seen_workloads: list[str] = []

    async def fake_ask(prompt: str, schema: dict[str, Any], *, cwd: str, timeout: float, workload: str = "stringer_ask") -> str:
        seen_workloads.append(workload)
        assert "SOURCE A1" in prompt
        return json.dumps({
            "answer": "Electricity spending dropped 31 percent according to audited ledgers [A1].",
            "suggested_claim": "Electricity spending fell 31 percent from $1.42M to $980,000.",
            "citations": [
                {"source": "A1", "quote": "electricity spending fell 31 percent from $1.42M to $980,000"},
                {"source": "A1", "quote": "invented quote not present in the source"},
            ],
        })

    app.services.ask = fake_ask  # type: ignore[method-assign]

    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = client.post(
            "/api/commands/sources-ask",
            json={"slug": SLUG, "question": "How much did electricity spending fall?"},
            headers=guard_headers(csrf),
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert seen_workloads == ["sources_qa"]
        assert body["sources_read"] == ["A1"]
        assert len(body["citations"]) == 2
        assert body["citations"][0]["verified"] is True
        assert body["citations"][1]["verified"] is False
        assert "31 percent" in body["suggested_claim"]


def test_sources_extract_claims_verifies_quotes(tmp_path: Path) -> None:
    s = Scratch(tmp_path)
    (s.root / "sources" / "text").mkdir(parents=True)
    (s.root / "sources" / "text" / "A1.txt").write_text("Twelve elementary schools installed rooftop solar panels in 2025.\n")
    app = create_app(s.settings(), dev=True, watch=False)

    async def fake_ask(prompt: str, schema: dict[str, Any], *, cwd: str, timeout: float, workload: str = "stringer_ask") -> str:
        assert workload == "claims_extract"
        return json.dumps({
            "candidates": [
                {"text": "Twelve elementary schools installed rooftop solar in 2025.", "source": "A1", "quote": "Twelve elementary schools installed rooftop solar panels in 2025."},
                {"text": "Costs rose 50%.", "source": "A1", "quote": "Costs rose 50 percent."},
            ],
        })

    app.services.ask = fake_ask  # type: ignore[method-assign]
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        res = client.post("/api/commands/sources-extract-claims", json={"slug": SLUG}, headers=guard_headers(csrf))
        assert res.status_code == 200, res.text
        cands = res.json()["candidates"]
        assert len(cands) == 2
        assert cands[0]["verified"] is True
        assert cands[1]["verified"] is False
