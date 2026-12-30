"""``logic/board.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_cases import case_id, check_case, load_golden
from stringer.logic import board as B

TABLE = {
    "ROUTES": B.ROUTES,
    "ROUTE_LABEL": B.ROUTE_LABEL,
    "PERSON_ROUTES": B.PERSON_ROUTES,
    "COLUMNS": B.COLUMNS,
    "EDITOR_SCHEMA": B.EDITOR_SCHEMA,
    "fold": B.fold,
    "columnOf": B.column_of,
    "refusal": B.refusal,
    "board": B.board,
    "gapsOf": B.gaps_of,
    "editorPrompt": B.editor_prompt,
    "acceptProposals": B.accept_proposals,
    "kickoff": B.kickoff,
}
CASES = load_golden("board")


def test_every_export_is_covered():
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_matches_the_javascript(case):
    check_case(case, TABLE)
