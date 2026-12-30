"""``logic/story.py`` against its recorded cases (``golden/README.md``)."""

from __future__ import annotations

from typing import Any

import pytest
from _recorded_story_cases import load_golden, run_case
from stringer.logic import story

CASES = load_golden("story")
TABLE: dict[str, Any] = {c["fn"]: getattr(story, c["fn"]) for c in CASES}


def test_every_export_is_ported() -> None:
    public = {k for k in vars(story) if k.isupper()}
    assert public == {c["fn"] for c in CASES}


@pytest.mark.parametrize("case", CASES, ids=[c["fn"] for c in CASES])
def test_story_matches_javascript(case: dict[str, Any]) -> None:
    run_case(case, TABLE)
