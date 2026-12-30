"""How sources are used by claims, with the review rules outline and the story map rely on."""

from __future__ import annotations

from stringer.logic.claim_review import adverse_finding, can_establish, corroboration_label, source_claim_roles


def test_a_subject_passage_is_distinct_from_evidentiary_use_and_older_unknown_roles_remain_visible() -> None:
    source = {"id": "T1", "cited_by": ["C1", "C2", "C3", "C4"]}
    claims = [
        {"id": "C1", "citations": [{"ref": "T1§spoken", "role": "subject"}]},
        {"id": "C2", "about": [], "sources": ["T1"]},
        {"id": "C3", "about": ["T1"], "sources": ["T1"]},
        {"id": "C4", "sources": ["T1"]},
    ]
    assert source_claim_roles(source, claims) == {"subject": ["C1", "C3"], "evidence": ["C2", "C3"], "other": ["C4"]}


def test_a_recorded_refutation_overrides_a_verified_status() -> None:
    assert can_establish({"status": "verified"}) is True
    for exposure in ("misattributed", "refuted"):
        claim = {"status": "verified", "exposure": exposure}
        assert adverse_finding(claim)
        assert can_establish(claim) is False
    assert adverse_finding(None) is None
    assert can_establish(None) is False


def test_the_corroboration_label_says_when_a_count_does_not_apply() -> None:
    assert corroboration_label(1) == "1 independent source"
    assert corroboration_label(2) == "2 independent sources"
    assert corroboration_label(None, ["A1"], []) == "Subject-only attribution · independent count inapplicable"
    assert corroboration_label(None) == "Independent count unavailable"
