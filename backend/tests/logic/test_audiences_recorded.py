"""``logic/audiences.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_cases import case_id, check_case, load_golden
from stringer.logic import audiences as A

TABLE = {
    "COVERAGE": A.COVERAGE,
    "cleanAudience": A.clean_audience,
    "coverage": A.coverage,
    "standing": A.standing,
    "headline": A.headline,
    "summarize": A.summarize,
    "cleanLinks": A.clean_links,
}
CASES = load_golden("audiences")


def test_every_export_is_covered():
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_matches_the_javascript(case):
    check_case(case, TABLE)
