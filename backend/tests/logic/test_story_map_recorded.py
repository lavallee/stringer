"""``logic/story_map.py`` against its recorded cases (``golden/README.md``)."""

from __future__ import annotations

from typing import Any

import pytest
from _recorded_story_cases import case_id, load_golden, run_case
from stringer.logic import story_map as M

TABLE: dict[str, Any] = {
    "ROUTES": M.ROUTES, "KINDS": M.KINDS, "GAP_TYPES": M.GAP_TYPES,
    "beatId": M.beat_id, "figureId": M.figure_id, "evidenceOf": M.evidence_of, "buildMap": M.build_map,
    "walk": M.walk, "gapPrompt": M.gap_prompt, "toTG": M.to_tg, "toMermaid": M.to_mermaid,
}
CASES = load_golden("story-map")


def test_every_export_is_covered() -> None:
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_story_map_matches_javascript(case: dict[str, Any]) -> None:
    run_case(case, TABLE)
