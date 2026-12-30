"""Shared by the recorded-case tests of package, figures, figure_stats and data
(``golden/README.md``; ``decode`` below reads the encoding). Results are compared exactly: every number by its JavaScript printing (which is
the shortest round-trip form, so equal prints mean equal doubles) with ``-0`` kept apart, every
object with its keys in order.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from stringer.logic import js_compat as js

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURES = GOLDEN / "fixtures"
_FIXTURES: dict[str, Any] = {}


def fixture(name: str) -> Any:
    """The larger inputs, kept once and named by the cases."""
    if not _FIXTURES:
        data = js.loads((FIXTURES / "town-air.json").read_text(encoding="utf-8"))
        _FIXTURES["town-air-figure"] = data["figure"]
        _FIXTURES["town-air-rows"] = [{"id": r["id"], "label": r["label"], "region": r["region"], "values": r["values"]} for r in data["rows"]]
        _FIXTURES["q1-answer"] = (FIXTURES / "q1-answer.md").read_text(encoding="utf-8")
    return _FIXTURES[name]


def load(name: str) -> list[dict[str, Any]]:
    return [decode_case(c) for c in js.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))]


def decode(v: Any) -> Any:
    if isinstance(v, dict):
        if len(v) == 1 and "$u" in v:
            return js.UNDEF
        if len(v) == 1 and "$n" in v:
            return {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf, "-0": -0.0}[v["$n"]]
        if len(v) == 1 and "$fixture" in v:
            return fixture(v["$fixture"])
        if len(v) == 1 and "$set" in v:
            return ("$set", [decode(x) for x in v["$set"]])
        if "$fn" in v:
            return fn_of(v)
        return {k: decode(x) for k, x in v.items()}
    if isinstance(v, list):
        return [decode(x) for x in v]
    return v


def decode_case(c: dict[str, Any]) -> dict[str, Any]:
    out = dict(c)
    if "args" in c:
        out["args"] = [decode(a) for a in c["args"]]
    if "result" in c:
        out["result"] = decode(c["result"])
    return out


def fn_of(spec: dict[str, Any]) -> Any:
    kind = spec["$fn"]
    if kind == "known":
        ids = spec["ids"]
        return lambda id: js.includes(ids, id)
    if kind == "link":
        m = spec["map"]
        return lambda id: None if js.nullish(js.prop(m, id)) else js.prop(m, id)
    if kind == "sources":
        fig, ds = spec.get("figure"), spec.get("dataset")
        return {
            "figure": lambda id: None if js.nullish(js.prop(fig, id)) else js.prop(fig, id),
            "dataset": lambda id: None if js.nullish(js.prop(ds, id)) else js.prop(ds, id),
        }
    if kind == "prefix":
        p = spec["prefix"]
        return lambda u: js.to_string(p) + js.to_string(u)
    raise AssertionError(f"unknown callback {kind}")


def canon(v: Any, top: bool = True) -> Any:
    """A comparable form: numbers by their JavaScript printing, dict keys in order."""
    if v is js.UNDEF or isinstance(v, js.JSFunction) or (callable(v) and not isinstance(v, (dict, list))):
        return ("undefined",) if top else None
    if v is None:
        return None
    if isinstance(v, bool):
        return ("bool", v)
    if js.is_num(v):
        x = js.num(v)
        if x == 0 and math.copysign(1, x) < 0:
            return ("num", "-0")
        return ("num", js.num_str(x))
    if isinstance(v, str):
        return ("str", v)
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "$set":
        return ("set", frozenset(repr(canon(x, False)) for x in v[1]))
    if isinstance(v, (set, frozenset, js.JSSet)):
        return ("set", frozenset(repr(canon(x, False)) for x in v))
    if isinstance(v, (list, tuple)):
        return ("list", tuple(canon(x, False) for x in v))
    if isinstance(v, dict):
        return ("dict", tuple((js.key(k), canon(x, False)) for k, x in js.obj_order(v).items() if not (x is js.UNDEF or isinstance(x, js.JSFunction) or (callable(x) and not isinstance(x, (dict, list))))))
    raise AssertionError(f"cannot compare {type(v)}: {v!r}")


def call(fn: Callable[..., Any], args: list[Any]) -> Any:
    """Call with the JavaScript's arguments; a trailing undefined becomes the Python default."""
    import inspect

    args = list(args)
    try:
        params = list(inspect.signature(fn).parameters.values())
        required = sum(1 for p in params if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))
    except (TypeError, ValueError):
        required = 0
    while len(args) > required and args[-1] is js.UNDEF:
        args.pop()
    return fn(*args)


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def check(case: dict[str, Any], fn: Callable[..., Any]) -> None:
    if case.get("const"):
        assert canon(fn) == canon(case["result"])
        return
    if "throws" in case:
        if case["type"] == "TypeError":
            with pytest.raises(TypeError):
                call(fn, case["args"])
        else:
            with pytest.raises(ValueError) as info:
                call(fn, case["args"])
            assert str(info.value) == case["throws"]
        return
    got = call(fn, case["args"])
    assert canon(got) == canon(case["result"]), f"{case['fn']}{case['args']!r}"[:2000]


def ids(cases: list[dict[str, Any]]) -> list[str]:
    return [f"{i}-{c['fn']}" for i, c in enumerate(cases)]
