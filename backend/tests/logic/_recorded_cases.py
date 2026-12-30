"""Shared by the recorded-case tests of signals, board, roles and audiences (``golden/README.md``).

A golden file is a list of ``{fn, args, result}`` (or ``{fn, args, throws[, status]}``). Constants
are ``{fn, const: true, result}``. A case may carry ``tz``: the time zone it was recorded in.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from stringer.logic.signals import to_json

GOLDEN = Path(__file__).resolve().parent / "golden"


def load_golden(name: str) -> list[dict[str, Any]]:
    return json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))


def case_id(i: int, case: dict[str, Any]) -> str:
    return f"{case['fn']}-{i}"


def ordered(v: Any) -> str:
    """JSON text with keys in the order they were built, so key order is compared too."""
    return json.dumps(v, ensure_ascii=True, sort_keys=False)


def normalise(v: Any) -> Any:
    return json.loads(ordered(to_json(v)))


class _Zone:
    def __init__(self, tz: str | None) -> None:
        self.tz = tz

    def __enter__(self) -> None:
        self.old = os.environ.get("TZ")
        if self.tz:
            os.environ["TZ"] = self.tz
            time.tzset()

    def __exit__(self, *exc: object) -> None:
        if self.tz:
            if self.old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = self.old
            time.tzset()


def check_case(case: dict[str, Any], table: dict[str, Any]) -> None:
    """Run one golden case and compare."""
    target = table[case["fn"]]
    if case.get("const"):
        assert ordered(normalise(target)) == ordered(case["result"])
        return
    args = json.loads(json.dumps(case["args"]))
    with _Zone(case.get("tz")):
        if "throws" in case:
            with pytest.raises(Exception) as err:
                target(*args)
            assert str(err.value) == case["throws"]
            assert getattr(err.value, "status", None) == case.get("status")
            return
        got = normalise(target(*args))
    expected = case["result"] if "result" in case else None
    assert got == expected
    assert ordered(got) == ordered(expected), "same values, different key order"
