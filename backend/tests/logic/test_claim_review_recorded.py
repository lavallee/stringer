"""``logic/claim_review.py`` against its recorded cases (``golden/README.md``)."""

from __future__ import annotations

from typing import Any

import pytest
from _recorded_story_cases import case_id, load_golden, run_case
from stringer.logic import claim_review as R

TABLE: dict[str, Any] = {
    "adverseFinding": R.adverse_finding, "canEstablish": R.can_establish, "sourceClaimRoles": R.source_claim_roles,
    "corroborationLabel": R.corroboration_label, "answerSourceLinks": R.answer_source_links,
}
CASES = load_golden("claim-review")


def test_every_export_is_covered() -> None:
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_claim_review_matches_javascript(case: dict[str, Any]) -> None:
    run_case(case, TABLE)
