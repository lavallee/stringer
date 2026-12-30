"""The package writer's JavaScript behaviours, held to outputs recorded from Node (``recorded.json``):
``toLocaleString('en-US', …)`` as the chart writer's ``fmt`` uses it, ``toPrecision``,
``localeCompare`` on package paths, ``JSON.stringify(v, null, 2)``, and ``node:util parseArgs``
errors. And the fast CSV reader against ``parse_delimited`` on random input."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest
from stringer.logic.js_compat import UNDEF, loads
from stringer.logic.package import parse_delimited
from stringer.package._js import fmt, locale_compare, locale_number, precision, stringify
from stringer.package.cli import ArgError, parse_args
from stringer.package.tables import parse_rows

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recorded import recorded


@pytest.fixture(scope="module")
def js_cases():
    return recorded("javascript")


def _num(s: str) -> float:
    return -0.0 if s == "-0" else float(s)


def test_fmt_is_to_locale_string_en_us(js_cases):
    bad = []
    for row in js_cases["out"]:
        v = _num(row["v"])
        for d, want in row["fmt"].items():
            got = fmt(v, UNDEF if d == "u" else None if d == "n" else int(d))
            if got != want:
                bad.append((row["v"], d, want, got))
        if locale_number(v) != row["plain"]:
            bad.append((row["v"], "plain", row["plain"], locale_number(v)))
    assert not bad, bad[:10]


def test_precision_is_to_precision(js_cases):
    from stringer.logic.js_compat import num_str

    bad = []
    for row in js_cases["out"]:
        if row["prec"] is None:
            continue
        v = _num(row["v"])
        got = num_str(precision(v, 6)) + "|" + num_str(precision(v, 12))
        if got != row["prec"]:
            bad.append((row["v"], row["prec"], got))
    assert not bad, bad[:10]


def test_paths_sort_as_locale_compare_sorts_them(js_cases):
    import functools

    assert sorted(js_cases["paths"], key=functools.cmp_to_key(locale_compare)) == js_cases["sorted"]


def test_stringify_is_json_stringify_with_two_spaces(js_cases):
    for d in js_cases["docs"]:
        assert stringify(loads(d["d"])) == d["pretty"]


def test_parse_args_is_node_parse_args():
    from stringer.package.cli import _OPTIONS, _SHORT

    for row in recorded("parse_args"):
        argv, w = row["argv"], row["want"]
        try:
            values, positionals = parse_args(argv, _OPTIONS["package"], _SHORT)
            got = {"values": values, "positionals": positionals}
        except ArgError as e:
            got = {"error": str(e)}
        assert got == w, argv


def test_the_fast_csv_reader_is_parse_delimited():
    alphabet = ["a", "b", ",", "\t", "|", ";", '"', '"', "\n", "\r", "\r\n", " ", "﻿", "😀", "é", "x"]
    rnd = random.Random(7)
    for _ in range(20000):
        s = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 25)))
        for d in (",", "\t", "|", ";"):
            assert parse_rows(s, d) == parse_delimited(s, d), (s, d)
