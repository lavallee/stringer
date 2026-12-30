"""``logic/data.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_numeric_cases import check, ids, load, snake
from stringer.logic import data
from stringer.logic import js_compat as js

CASES = load("data")


def target(name):
    if name == "DATASET_ID":
        return lambda s: bool(data.DATASET_ID.match(js.to_string(s)))
    if name.upper() == name:
        return getattr(data, name)
    return getattr(data, snake(name))


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_matches_javascript(case):
    check(case, target(case["fn"]))
