"""``logic/standing_evidence.py`` against its recorded cases (``golden/README.md``)."""

from __future__ import annotations

from typing import Any

import pytest
from _recorded_story_cases import case_id, load_golden, run_case
from stringer.logic.standing_evidence import standing_evidence

TABLE: dict[str, Any] = {"standingEvidence": standing_evidence}
CASES = load_golden("standing-evidence")


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_standing_evidence_matches_javascript(case: dict[str, Any]) -> None:
    run_case(case, TABLE)
