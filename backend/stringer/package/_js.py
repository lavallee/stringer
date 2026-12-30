"""JavaScript behaviour the package writer needs beyond ``stringer.logic.js_compat``.

``js_compat`` holds the shared rules (number printing, ``toFixed``, ``JSON.stringify`` without an
indent, ``JSON.parse`` key order). The package also writes indented JSON, formats numbers the way
``toLocaleString('en-US', …)`` does, rounds with ``toPrecision`` and ``Math.round``, prints dates
with ``toISOString`` and sorts with ``localeCompare``. Those are here, so every byte the Python
builder writes is the byte the first version writes.

| JavaScript                                         | Python            |
|----------------------------------------------------|-------------------|
| ``JSON.stringify(v, null, 2)``                     | ``stringify(v)``  |
| ``JSON.stringify(v)``                              | ``dumps(v)``      |
| ``JSON.parse(text)``                               | ``loads(text)``   |
| ``Number(v).toLocaleString('en-US', {min, max})``  | ``fmt(v, digits)``|
| ``Number(v).toLocaleString('en-US')``              | ``locale_number`` |
| ``Number(v.toPrecision(p))``                       | ``precision``     |
| ``Math.round(v)``                                  | ``js_round``      |
| ``date.toISOString()``                             | ``iso``           |
| ``a.localeCompare(b)``                             | ``locale_compare``|
| ``String(v)`` / template ``${v}``                  | ``S``             |
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from fractions import Fraction
from typing import Any

from ..logic import js_compat as js
from ..logic.js_compat import UNDEF, JSFunction, dumps, is_finite, loads, nullish, num, num_str, obj_order, prop, to_number, to_string
from ..logic.signals import locale_compare

__all__ = ["UNDEF", "S", "P", "nn", "dumps", "loads", "stringify", "fmt", "locale_number", "precision", "js_round", "iso", "locale_compare", "truthy", "prop", "nullish"]

truthy = js.truthy
S = to_string


def P(o: Any, *keys: str) -> Any:
    """``o?.a?.b``: UNDEF as soon as a step is null, undefined or missing."""
    for k in keys:
        o = prop(o, k)
        if o is UNDEF:
            return UNDEF
    return o


def nn(v: Any, d: Any) -> Any:
    """``v ?? d``."""
    return d if nullish(v) else v


# ---- JSON.stringify(v, null, 2) ---------------------------------------------------------------


def stringify(v: Any, indent: str = "  ") -> str:
    out = _pretty(v, indent, "")
    return "undefined" if out is UNDEF else out


def _skip(x: Any) -> bool:
    return x is UNDEF or isinstance(x, JSFunction) or (callable(x) and not isinstance(x, (dict, list)))


def _pretty(v: Any, step: str, cur: str) -> Any:
    if _skip(v):
        return UNDEF
    if isinstance(v, (list, tuple)):
        if not v:
            return "[]"
        inner = cur + step
        parts = []
        for x in v:
            s = _pretty(x, step, inner)
            parts.append("null" if s is UNDEF else s)
        return "[\n" + inner + (",\n" + inner).join(parts) + "\n" + cur + "]"
    if isinstance(v, dict):
        inner = cur + step
        parts = []
        for k, x in obj_order(v).items():
            s = _pretty(x, step, inner)
            if s is UNDEF:
                continue
            parts.append(js.json_stringify(js.key(k)) + ": " + s)
        if not parts:
            return "{}"
        return "{\n" + inner + (",\n" + inner).join(parts) + "\n" + cur + "}"
    return js.json_stringify(v)


# ---- numbers ----------------------------------------------------------------------------------

_CTX = Context(prec=1200)


def _group(int_part: str) -> str:
    out = []
    while len(int_part) > 3:
        out.append(int_part[-3:])
        int_part = int_part[:-3]
    out.append(int_part)
    return ",".join(reversed(out))


def _locale(v: float, lo: int, hi: int) -> str:
    """ICU's en-US decimal format: the shortest round-trip digits, rounded half away from zero."""
    negative = math.copysign(1.0, v) < 0
    d = Decimal(num_str(abs(v))) if abs(v) < 1e21 else Decimal(repr(abs(v)))
    with localcontext(_CTX):
        q = d.quantize(Decimal(1).scaleb(-hi), rounding=ROUND_HALF_UP)
    text = format(q, "f")
    whole, _, frac = text.partition(".")
    frac = frac.rstrip("0")
    if len(frac) < lo:
        frac = frac + "0" * (lo - len(frac))
    return ("-" if negative else "") + _group(whole) + ("." + frac if frac else "")


def _digits(d: Any) -> int:
    x = to_number(d)
    if x != x or x < 0 or x > 100:
        raise js.JSRangeError("maximumFractionDigits value is out of range.")
    return int(math.floor(x))


def fmt(v: Any, digits: Any = UNDEF) -> str:
    """``toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d})``, or a dash."""
    if not is_finite(v):
        return "—"
    if digits is UNDEF:
        return _locale(num(v), 0, 3)
    d = _digits(digits)
    return _locale(num(v), d, d)


def locale_number(v: Any) -> str:
    """``Number(v).toLocaleString('en-US')``."""
    x = to_number(v)
    if x != x:
        return "NaN"
    if math.isinf(x):
        return "-∞" if x < 0 else "∞"
    return _locale(x, 0, 3)


def precision(v: Any, p: int) -> float:
    """``Number(v.toPrecision(p))``: rounds the exact binary value, ties away from zero."""
    x = num(v)
    if x == 0 or not math.isfinite(x):
        return x
    a = abs(x)
    e = math.floor(math.log10(a))
    f = Fraction(a)
    # make sure e is the true exponent of the exact value
    while f >= Fraction(10) ** (e + 1):
        e += 1
    while f < Fraction(10) ** e:
        e -= 1
    scale = Fraction(10) ** (p - 1 - e)
    n = math.floor(f * scale + Fraction(1, 2))
    if n >= 10**p:  # rounding carried into a new digit
        n //= 10
        e += 1
        scale = Fraction(10) ** (p - 1 - e)
    out = float(Fraction(n) / scale)
    return -out if x < 0 else out


def js_round(v: Any) -> float:
    """``Math.round``: halves go up."""
    x = num(v)
    if not math.isfinite(x):
        return x
    return float(math.floor(x + 0.5)) if abs(x) < 2**52 else x


def iso(dt: datetime) -> str:
    """``Date.prototype.toISOString``."""
    dt = dt.astimezone(timezone.utc)
    return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{dt.microsecond // 1000:03d}Z"
