"""``logic/figure_stats.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_numeric_cases import check, ids, load, snake
from stringer.logic import figure_stats

CASES = load("figure-stats")


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_matches_javascript(case):
    check(case, getattr(figure_stats, snake(case["fn"])))
