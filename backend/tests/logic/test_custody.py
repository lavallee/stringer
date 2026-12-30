"""Tests for Berkeley Protocol custody completeness and shared-origin cluster detection."""
from __future__ import annotations

from stringer.logic.custody import audit_notebook, audit_source, origin_clusters


def test_audit_source_levels() -> None:
    full = audit_source({
        "id": "A1",
        "url": "https://city.example/report.pdf",
        "held": True,
        "sha256": "abc123",
        "retrieved_at": "2026-12-01T10:00:00Z",
        "by": "human:dev",
        "method": "http",
        "extracted": True,
    })
    assert full["level"] == "complete"
    assert full["missing"] == []

    partial = audit_source({"id": "A2", "url": "https://city.example/a", "held": True, "sha256": "def456"})
    assert partial["level"] == "partial"
    assert "collector" in partial["missing"]

    pointer = audit_source({"id": "A3", "url": "https://city.example/paywall"})
    assert pointer["level"] == "pointer-only"


def test_origin_clusters_and_notebook_summary() -> None:
    sources = [
        {"id": "A1", "title": "Wire Story: City Approves Solar Bond", "origin": "ap:wire-42", "held": True, "sha256": "1"},
        {"id": "A2", "title": "Local Reprint of Solar Bond", "origin": "ap:wire-42", "held": True, "sha256": "2"},
        {"id": "A3", "title": "Independent Municipal Budget Audit 2025"},
    ]
    clusters = origin_clusters(sources)
    assert len(clusters) == 1
    assert clusters[0]["sources"] == ["A1", "A2"]

    summary = audit_notebook(sources)
    assert summary["counts"]["total"] == 3
    assert summary["counts"]["partial"] == 2
    assert summary["counts"]["pointer_only"] == 1
    assert len(summary["shared_origins"]) == 1
