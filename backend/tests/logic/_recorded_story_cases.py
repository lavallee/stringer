"""Shared by the recorded-case tests of outline, story_map, claim_review, story and
standing_evidence (``golden/README.md``).

A golden file is a list of ``{fn, args, result}``, ``{fn, args, throws}`` or ``{fn, const: true,
result}``. An argument ``{"$fixture": name}`` stands for ``golden/fixtures/<name>``. A case with ``call`` is a
function that returns a function: the result is ``fn(*args)(*call)``.

The comparison is strict about what reaches a client as JSON: the same keys in the same order,
the same types (a bool is not a number), equal numbers and strings.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent / "golden"
_fixtures: dict[str, Any] = {}


def load_golden(name: str) -> list[dict[str, Any]]:
    return json.loads((ROOT / f"{name}.json").read_text(encoding="utf-8"))


def fixture(name: str) -> Any:
    if name not in _fixtures:
        _fixtures[name] = (ROOT / "fixtures" / name).read_text(encoding="utf-8")
    return json.loads(_fixtures[name])


def resolve(v: Any) -> Any:
    if isinstance(v, dict):
        if len(v) == 1 and "$fixture" in v:
            return fixture(v["$fixture"])
        return {k: resolve(x) for k, x in v.items()}
    if isinstance(v, list):
        return [resolve(x) for x in v]
    return v


def as_json(v: Any) -> Any:
    """What JSON.stringify would send, read back."""
    return json.loads(json.dumps(v, ensure_ascii=False, allow_nan=False))


def assert_same(got: Any, want: Any, path: str = "$") -> None:
    if isinstance(want, dict):
        assert isinstance(got, dict), f"{path}: want an object, got {type(got).__name__}"
        assert list(got) == list(want), f"{path}: keys {list(got)} != {list(want)}"
        for k in want:
            assert_same(got[k], want[k], f"{path}.{k}")
    elif isinstance(want, list):
        assert isinstance(got, list), f"{path}: want an array, got {type(got).__name__}"
        assert len(got) == len(want), f"{path}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            assert_same(g, w, f"{path}[{i}]")
    elif isinstance(want, bool) or want is None or isinstance(want, str):
        assert type(got) is type(want) and got == want, f"{path}: {got!r} != {want!r}"
    else:
        assert isinstance(got, (int, float)) and not isinstance(got, bool), f"{path}: want a number, got {got!r}"
        assert got == want, f"{path}: {got!r} != {want!r}"


def case_id(i: int, case: dict[str, Any]) -> str:
    return f"{i:04d}-{case['fn']}"


def run_case(case: dict[str, Any], table: dict[str, Any]) -> None:
    target = table[case["fn"]]
    if case.get("const"):
        assert_same(as_json(target), case["result"])
        return
    fn: Callable[..., Any] = target
    args = resolve(case["args"])
    if "throws" in case:
        with pytest.raises(Exception) as err:
            r = fn(*args)
            if "call" in case:
                r(*resolve(case["call"]))
        if case["throws"].startswith("Cannot read properties of"):
            # A TypeError the JS engine raised on a missing value: any Python error will do.
            return
        assert str(err.value) == case["throws"]
        return
    result = fn(*args)
    if "call" in case:
        result = result(*resolve(case["call"]))
    if case.get("undefined"):
        assert result is None
        return
    assert_same(as_json(result), case["result"])
