"""``logic/figures.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_numeric_cases import check, ids, load, snake
from stringer.logic import figures
from stringer.logic import js_compat as js

CASES = load("figures")
PATTERNS = {"FIGURE_ID", "CLAIM_ID", "RUN_FILE", "RUN_KEY", "VIEW_ID"}


def target(name):
    if name in PATTERNS:
        pattern = getattr(figures, name)
        return lambda s: bool(pattern.match(js.to_string(s)))
    if name.upper() == name:
        return getattr(figures, name)
    return getattr(figures, snake(name))


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_matches_javascript(case):
    check(case, target(case["fn"]))
