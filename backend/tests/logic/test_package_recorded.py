"""``logic/package.py`` against its recorded cases (``golden/README.md``)."""

import re

import pytest
from _recorded_numeric_cases import check, ids, load, snake
from stringer.logic import js_compat as js
from stringer.logic import package

CASES = load("package")


def _hostname(u):
    try:
        return js.url_hostname(u)
    except js.URLError as e:
        raise TypeError(str(e)) from None


def _whitespace():
    return [c for c in range(0x10000) if re.match(js.S, chr(c))]


JS = {
    "js:toFixed": js.to_fixed,
    "js:String": js.to_string,
    "js:Number": js.to_number,
    "js:decodeURIComponent": js.decode_uri_component,
    "js:hostname": _hostname,
    "js:whitespace": _whitespace,
}


def target(name):
    if name in JS:
        return JS[name]
    if name.isupper() or ("_" in name and name.upper() == name):
        return getattr(package, name)
    return getattr(package, snake(name))


@pytest.mark.parametrize("case", CASES, ids=ids(CASES))
def test_matches_javascript(case):
    check(case, target(case["fn"]))


def test_trim_is_the_whitespace_set():
    ws = "".join(chr(c) for c in _whitespace())
    assert set(ws) == set(js.WS_CHARS)
