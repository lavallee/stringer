"""JavaScript value semantics some of the rules depend on, in one place.

package, figures, figure_stats and data must return exactly what the first version's JavaScript
returned (``README.md`` here), and that JavaScript leans on language rules Python does not share:
one number type printed by ``Number::toString``, ``toFixed`` rounding on the binary value,
``Number('  12 ')`` being 12, truthiness, ``undefined`` versus ``null``, object key order with
integer-like keys first, UTF-16 string lengths, ``\\s`` meaning the Unicode whitespace set,
``JSON.stringify`` escaping, ``Math.max`` with ``-0`` and ``NaN``. Each is reproduced here.

``UNDEF`` stands for JavaScript's ``undefined``. In a dict, a key whose value is ``UNDEF`` is
dropped by ``to_json`` and ``json_stringify``, as ``JSON.stringify`` drops it; a missing key reads
as ``UNDEF`` through ``prop``.
"""

from __future__ import annotations

import ipaddress
import json
import math
import re
import unicodedata
from fractions import Fraction
from typing import Any, Callable, Iterable


class _Undefined:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNDEF"

    def __bool__(self) -> bool:
        return False


UNDEF: Any = _Undefined()


class JSFunction:
    """An inherited Object.prototype method read through a plain object (``{}.toString``)."""

    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return f"JSFunction({self.name})"


class _ProtoObject:
    __slots__ = ()

    def __repr__(self) -> str:
        return "Object.prototype"


OBJECT_PROTOTYPE: Any = _ProtoObject()
_INHERITED = {
    "constructor": "Object",
    "hasOwnProperty": "hasOwnProperty",
    "isPrototypeOf": "isPrototypeOf",
    "propertyIsEnumerable": "propertyIsEnumerable",
    "toString": "toString",
    "toLocaleString": "toLocaleString",
    "valueOf": "valueOf",
    "__defineGetter__": "__defineGetter__",
    "__defineSetter__": "__defineSetter__",
    "__lookupGetter__": "__lookupGetter__",
    "__lookupSetter__": "__lookupSetter__",
}


class JSError(ValueError):
    """``throw new Error(message)``."""


class JSRangeError(JSError):
    """``RangeError``."""


class JSTypeError(TypeError):
    """``TypeError`` raised where the JavaScript would fail reading a property."""


# ---- regular-expression fragments with JavaScript meanings --------------------------------------
# JavaScript (without the u flag): \d and \w and \b are ASCII; \s and trim() are the Unicode
# whitespace and line terminators below; `.` excludes the four line terminators; `$` without the
# m flag is the very end of the string (Python's `$` also matches before a final newline).

WS = "\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
S = f"[{WS}]"
NS = f"[^{WS}]"
W = "[A-Za-z0-9_]"
D = "[0-9]"
B = r"(?:(?<=[A-Za-z0-9_])(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])(?=[A-Za-z0-9_]))"
LT = "\\n\\r\\u2028\\u2029"
DOT = f"[^{LT}]"
BOL_M = f"(?<![^{LT}])"  # ^ with the m flag
EOL_M = f"(?![^{LT}])"  # $ with the m flag
WS_CHARS = "\t\n\x0b\x0c\r \xa0 " + "".join(chr(c) for c in range(0x2000, 0x200B)) + "    　﻿"


def trim(s: str) -> str:
    return s.strip(WS_CHARS)


# ---- types --------------------------------------------------------------------------------------


def is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def num(v: Any) -> float:
    """A Python int or float as the double JavaScript holds."""
    if isinstance(v, float):
        return v
    try:
        return float(v)
    except OverflowError:
        return math.inf if v > 0 else -math.inf


def is_finite(v: Any) -> bool:
    """``Number.isFinite``: a number, not NaN or infinite. No coercion."""
    return is_num(v) and math.isfinite(num(v))


def is_integer(v: Any) -> bool:
    """``Number.isInteger``."""
    return is_finite(v) and num(v) == math.floor(num(v))


def nullish(v: Any) -> bool:
    return v is None or v is UNDEF


def truthy(v: Any) -> bool:
    if v is None or v is UNDEF:
        return False
    if isinstance(v, bool):
        return v
    if is_num(v):
        x = num(v)
        return not (x == 0 or x != x)
    if isinstance(v, str):
        return len(v) > 0
    return True


def typeof(v: Any) -> str:
    if v is UNDEF:
        return "undefined"
    if isinstance(v, bool):
        return "boolean"
    if is_num(v):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, JSFunction) or callable(v):
        return "function"
    return "object"


def is_object(v: Any) -> bool:
    """``v && typeof v === 'object'`` (arrays included)."""
    return isinstance(v, (dict, list, _ProtoObject))


def is_plain_object(v: Any) -> bool:
    """``v && typeof v === 'object' && !Array.isArray(v)``."""
    return isinstance(v, (dict, _ProtoObject))


# ---- numbers ------------------------------------------------------------------------------------


def num_str(x: Any) -> str:
    """``Number::toString(10)``: the shortest round-trip digits, laid out as JavaScript does."""
    x = num(x)
    if x != x:
        return "NaN"
    if x == 0:
        return "0"
    if x < 0:
        return "-" + num_str(-x)
    if math.isinf(x):
        return "Infinity"
    r = repr(x)
    mant, _, exp = r.partition("e")
    e = int(exp) if exp else 0
    if "." in mant:
        ip, fp = mant.split(".")
    else:
        ip, fp = mant, ""
    digits = (ip + fp).lstrip("0")
    lead = len(ip + fp) - len((ip + fp).lstrip("0"))
    # value = 0.<ip+fp> * 10^(len(ip)+e); strip leading zeros
    n = len(ip) + e - lead
    digits = digits.rstrip("0")
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    ee = n - 1
    sign = "+" if ee >= 0 else "-"
    if k == 1:
        return f"{digits}e{sign}{abs(ee)}"
    return f"{digits[0]}.{digits[1:]}e{sign}{abs(ee)}"


_DEC = re.compile(r"[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\Z")
_RADIX = re.compile(r"0([xXoObB])([0-9A-Za-z]+)\Z")


def string_to_number(s: str) -> float:
    t = trim(s)
    if t == "":
        return 0.0
    if _DEC.match(t):
        return float(t.replace("Infinity", "inf"))
    m = _RADIX.match(t)
    if m:
        base = {"x": 16, "o": 8, "b": 2}[m.group(1).lower()]
        try:
            return num(int(m.group(2), base))
        except ValueError:
            return math.nan
    return math.nan


def to_number(v: Any) -> float:
    """``Number(v)``."""
    if v is UNDEF:
        return math.nan
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if is_num(v):
        return num(v)
    if isinstance(v, str):
        return string_to_number(v)
    if isinstance(v, list):
        return string_to_number(join(v, ","))
    return math.nan


def to_integer_or_infinity(x: float) -> float:
    if x != x:
        return 0.0
    if math.isinf(x):
        return x
    return float(math.trunc(x))


def js_max(*args: Any) -> float:
    """``Math.max``: NaN wins, +0 is above -0, empty is -Infinity."""
    r = -math.inf
    nan = False
    for a in args:
        v = to_number(a)
        if v != v:
            nan = True
        elif v > r or (v == 0 and r == 0 and math.copysign(1, r) < 0 and math.copysign(1, v) > 0):
            r = v
    return math.nan if nan else r


def js_min(*args: Any) -> float:
    r = math.inf
    nan = False
    for a in args:
        v = to_number(a)
        if v != v:
            nan = True
        elif v < r or (v == 0 and r == 0 and math.copysign(1, r) > 0 and math.copysign(1, v) < 0):
            r = v
    return math.nan if nan else r


def js_pow(base: float, exponent: float) -> float:
    """``base ** exponent`` for numbers."""
    b, e = num(base), num(exponent)
    if e != e:
        return math.nan
    if e == 0:
        return 1.0
    if b != b:
        return math.nan
    if abs(b) == 1 and math.isinf(e):
        return math.nan
    try:
        return b**e
    except OverflowError:
        return math.inf
    except ZeroDivisionError:
        return -math.inf if (math.copysign(1, b) < 0 and e == math.floor(e) and int(e) % 2 == 1) else math.inf


def to_fixed(x: Any, digits: Any = UNDEF) -> str:
    """``Number.prototype.toFixed``: rounds the exact binary value, halves away from zero."""
    f = to_integer_or_infinity(to_number(digits))
    if math.isinf(f) or f < 0 or f > 100:
        raise JSRangeError("toFixed() digits argument must be between 0 and 100")
    fd = int(f)
    v = num(x)
    if not math.isfinite(v):
        return num_str(v)
    if abs(v) >= 1e21:
        return num_str(v)
    sign = ""
    if v < 0:
        sign = "-"
        v = -v
    scaled = Fraction(v) * (10**fd)
    n = math.floor(scaled + Fraction(1, 2))
    m = "0" if n == 0 else str(n)
    if fd:
        k = len(m)
        if k <= fd:
            m = "0" * (fd + 1 - k) + m
            k = fd + 1
        m = m[: k - fd] + "." + m[k - fd :]
    return sign + m


# ---- strings ------------------------------------------------------------------------------------


def to_string(v: Any) -> str:
    """``String(v)``."""
    if isinstance(v, str):
        return v
    if v is UNDEF:
        return "undefined"
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if is_num(v):
        return num_str(v)
    if isinstance(v, list):
        return join(v, ",")
    if isinstance(v, JSFunction):
        return f"function {v.name}() {{ [native code] }}"
    if isinstance(v, (set, frozenset)):
        return "[object Set]"
    return "[object Object]"


def join(xs: Iterable[Any], sep: str = ",") -> str:
    """``Array.prototype.join``: null and undefined join as empty."""
    return sep.join("" if nullish(x) else to_string(x) for x in xs)


def _astral(s: str) -> bool:
    return any(ord(c) > 0xFFFF for c in s)


def u16len(s: str) -> int:
    """``s.length``: UTF-16 code units."""
    return len(s) + sum(1 for c in s if ord(c) > 0xFFFF)


def _rel(i: Any, n: int, default: int) -> int:
    if i is UNDEF:
        return default
    x = to_integer_or_infinity(to_number(i))
    if x < 0:
        return int(max(n + x, 0)) if not math.isinf(x) else 0
    return int(min(x, n)) if not math.isinf(x) else n


def u16slice(s: str, start: Any = 0, end: Any = UNDEF) -> str:
    """``s.slice(start, end)`` counted in UTF-16 code units (a pair may be split, as in JavaScript)."""
    if not _astral(s):
        n = len(s)
        a, b = _rel(start, n, 0), _rel(end, n, n)
        return s[a:b] if a < b else ""
    units = s.encode("utf-16-le", "surrogatepass")
    n = len(units) // 2
    a, b = _rel(start, n, 0), _rel(end, n, n)
    if a >= b:
        return ""
    return units[2 * a : 2 * b].decode("utf-16-le", "surrogatepass")


def u16index(s: str, sub: str, start: int = 0) -> int:
    """``s.indexOf(sub)`` as a UTF-16 index."""
    i = s.find(sub, start)
    if i < 0:
        return -1
    return i + sum(1 for c in s[:i] if ord(c) > 0xFFFF)


def u16units(s: str) -> list[str]:
    """The string as JavaScript indexes it: one entry per UTF-16 code unit."""
    if not _astral(s):
        return list(s)
    units = s.encode("utf-16-le", "surrogatepass")
    return [units[i : i + 2].decode("utf-16-le", "surrogatepass") for i in range(0, len(units), 2)]


# ---- equality, sets and maps --------------------------------------------------------------------


def _zkey(v: Any) -> Any:
    if v is UNDEF:
        return ("u",)
    if v is None:
        return ("null",)
    if isinstance(v, bool):
        return ("b", v)
    if is_num(v):
        x = num(v)
        if x != x:
            return ("nan",)
        return ("n", x + 0.0)
    if isinstance(v, str):
        return ("s", v)
    return ("o", id(v))


def strict_eq(a: Any, b: Any) -> bool:
    """``a === b``."""
    if is_num(a) and is_num(b):
        return num(a) == num(b)
    if is_num(a) or is_num(b):
        return False
    return _zkey(a) == _zkey(b)


def same_value_zero(a: Any, b: Any) -> bool:
    return _zkey(a) == _zkey(b)


def includes(xs: Iterable[Any], v: Any) -> bool:
    """``Array.prototype.includes`` (SameValueZero)."""
    k = _zkey(v)
    return any(_zkey(x) == k for x in xs)


def index_of(xs: list[Any], v: Any) -> int:
    """``Array.prototype.indexOf`` (strict equality)."""
    for i, x in enumerate(xs):
        if strict_eq(x, v):
            return i
    return -1


class JSSet:
    """``Set``: insertion order, SameValueZero membership."""

    def __init__(self, items: Iterable[Any] = ()) -> None:
        self._d: dict[Any, Any] = {}
        for x in items:
            self.add(x)

    def add(self, v: Any) -> None:
        k = _zkey(v)
        if k not in self._d:
            self._d[k] = v

    def has(self, v: Any) -> bool:
        return _zkey(v) in self._d

    def __iter__(self):
        return iter(list(self._d.values()))

    def __len__(self) -> int:
        return len(self._d)


class JSMap:
    """``Map``: SameValueZero keys; setting an existing key keeps its place."""

    def __init__(self, pairs: Iterable[Any] = ()) -> None:
        self._d: dict[Any, Any] = {}
        for k, v in pairs:
            self.set(k, v)

    def set(self, k: Any, v: Any) -> None:
        self._d[_zkey(k)] = v

    def get(self, k: Any) -> Any:
        return self._d.get(_zkey(k), UNDEF)

    def has(self, k: Any) -> bool:
        return _zkey(k) in self._d


def unique(xs: Iterable[Any]) -> list[Any]:
    """``[...new Set(xs)]``."""
    return list(JSSet(xs))


# ---- objects ------------------------------------------------------------------------------------

_INDEX = re.compile(r"(?:0|[1-9][0-9]*)\Z")


def _is_index(k: Any) -> bool:
    return isinstance(k, str) and bool(_INDEX.match(k)) and int(k) <= 4294967294


def key(k: Any) -> str:
    """ToPropertyKey."""
    return k if isinstance(k, str) else to_string(k)


def obj_order(d: dict) -> dict:
    """A plain object's own key order: integer-like keys ascending, then the rest as inserted."""
    ks = list(d.keys())
    idx = [k for k in ks if _is_index(k)]
    if not idx:
        return d
    idx.sort(key=int)
    out = {k: d[k] for k in idx}
    for k in ks:
        if not _is_index(k):
            out[k] = d[k]
    return out


def entries(d: Any) -> list[tuple[str, Any]]:
    """``Object.entries`` of an object (own keys in JavaScript order)."""
    if isinstance(d, dict):
        return list(obj_order(d).items())
    if isinstance(d, list):
        return [(str(i), v) for i, v in enumerate(d)]
    if isinstance(d, str):
        return [(str(i), c) for i, c in enumerate(u16units(d))]
    return []


def values(d: Any) -> list[Any]:
    """``Object.values``."""
    return [v for _, v in entries(d)]


def from_entries(pairs: Iterable[Any]) -> dict:
    """``Object.fromEntries``: a later key replaces the value in the earlier key's place."""
    out: dict = {}
    for k, v in pairs:
        out[key(k)] = v
    return obj_order(out)


def prop(obj: Any, k: Any) -> Any:
    """``obj?.[k]``: undefined when obj is null or undefined or has no such property."""
    if obj is None or obj is UNDEF:
        return UNDEF
    if isinstance(obj, dict):
        kk = key(k)
        if kk in obj:
            return obj[kk]
        if kk == "__proto__":
            return OBJECT_PROTOTYPE
        if kk in _INHERITED:
            return JSFunction(_INHERITED[kk])
        return UNDEF
    if isinstance(obj, _ProtoObject):
        kk = key(k)
        if kk in _INHERITED:
            return JSFunction(_INHERITED[kk])
        return None if kk == "__proto__" else UNDEF
    if isinstance(obj, list):
        kk = key(k)
        if kk == "length":
            return len(obj)
        if _is_index(kk):
            i = int(kk)
            return obj[i] if i < len(obj) else UNDEF
        return UNDEF
    if isinstance(obj, str):
        kk = key(k)
        if kk == "length":
            return u16len(obj)
        if _is_index(kk):
            us = u16units(obj)
            i = int(kk)
            return us[i] if i < len(us) else UNDEF
        return UNDEF
    return UNDEF


def get(obj: Any, k: Any) -> Any:
    """``obj[k]`` without optional chaining: reading from null or undefined is a TypeError."""
    if obj is None or obj is UNDEF:
        raise JSTypeError(f"Cannot read properties of {'null' if obj is None else 'undefined'} (reading '{key(k)}')")
    return prop(obj, k)


def has_in(k: Any, obj: Any) -> bool:
    """``k in obj`` for a plain object (inherited Object.prototype names count)."""
    kk = key(k)
    if isinstance(obj, dict):
        return kk in obj or kk in _INHERITED or kk == "__proto__"
    if isinstance(obj, list):
        return kk == "length" or (_is_index(kk) and int(kk) < len(obj))
    raise JSTypeError(f"Cannot use 'in' operator to search for '{kk}' in {to_string(obj)}")


def obj(*pairs: tuple[str, Any]) -> dict:
    """An object literal, dropping keys whose value is undefined (as JSON does)."""
    return {k: v for k, v in pairs if v is not UNDEF}


# ---- JSON ---------------------------------------------------------------------------------------


def _quote(s: str) -> str:
    out = ['"']
    for c in s:
        o = ord(c)
        if c == '"':
            out.append('\\"')
        elif c == "\\":
            out.append("\\\\")
        elif c == "\b":
            out.append("\\b")
        elif c == "\f":
            out.append("\\f")
        elif c == "\n":
            out.append("\\n")
        elif c == "\r":
            out.append("\\r")
        elif c == "\t":
            out.append("\\t")
        elif o < 0x20 or 0xD800 <= o <= 0xDFFF:
            out.append(f"\\u{o:04x}")
        else:
            out.append(c)
    out.append('"')
    return "".join(out)


def json_stringify(v: Any) -> Any:
    """``JSON.stringify(v)`` with no indent; ``UNDEF`` when JavaScript returns undefined."""
    if v is UNDEF or isinstance(v, JSFunction) or callable(v) and not isinstance(v, (dict, list)):
        return UNDEF
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if is_num(v):
        x = num(v)
        return num_str(x) if math.isfinite(x) else "null"
    if isinstance(v, str):
        return _quote(v)
    if isinstance(v, list):
        parts = []
        for x in v:
            s = json_stringify(x)
            parts.append("null" if s is UNDEF else s)
        return "[" + ",".join(parts) + "]"
    if isinstance(v, dict):
        parts = []
        for k, x in obj_order(v).items():
            s = json_stringify(x)
            if s is UNDEF:
                continue
            parts.append(_quote(key(k)) + ":" + s)
        return "{" + ",".join(parts) + "}"
    if isinstance(v, (set, frozenset, JSSet)):
        return "{}"
    return "{}"


def to_json(v: Any) -> Any:
    """The value JSON.stringify would write, as plain Python data (finite numbers kept, NaN None)."""
    if isinstance(v, dict):
        return {key(k): to_json(x) for k, x in obj_order(v).items() if x is not UNDEF and not isinstance(x, JSFunction)}
    if isinstance(v, (list, tuple)):
        return [None if (x is UNDEF or isinstance(x, JSFunction)) else to_json(x) for x in v]
    if is_num(v):
        x = num(v)
        return x if math.isfinite(x) else None
    if v is UNDEF:
        return None
    return v


def dumps(v: Any) -> str:
    """JSON text exactly as ``JSON.stringify`` writes it (``1`` not ``1.0``, ``1e+21``, …)."""
    s = json_stringify(v)
    return "undefined" if s is UNDEF else s


def _parse_int(s: str) -> Any:
    if s == "-0":
        return -0.0
    i = int(s)
    return i if abs(i) <= 2**53 else float(s)


def _no_constant(s: str) -> Any:
    raise ValueError(f"{s} is not JSON")


def loads(text: str) -> Any:
    """``JSON.parse``: object keys in JavaScript order, integers beyond 2^53 as doubles, ``-0`` kept."""
    return json.loads(text, object_pairs_hook=lambda ps: obj_order(dict(ps)), parse_int=_parse_int, parse_constant=_no_constant)


# ---- URIs and URLs ------------------------------------------------------------------------------


class JSURIError(JSError):
    pass


def decode_uri_component(s: str) -> str:
    """``decodeURIComponent``: raises JSURIError on a malformed escape or invalid UTF-8."""
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c != "%":
            out.append(c)
            i += 1
            continue
        buf = bytearray()
        while i < n and s[i] == "%":
            h = s[i + 1 : i + 3]
            if len(h) < 2 or not all(ch in "0123456789abcdefABCDEF" for ch in h):
                raise JSURIError("URI malformed")
            buf.append(int(h, 16))
            i += 3
        try:
            out.append(buf.decode("utf-8"))
        except UnicodeDecodeError:
            raise JSURIError("URI malformed") from None
    return "".join(out)


_SPECIAL = {"ftp", "file", "http", "https", "ws", "wss"}
_FORBIDDEN_HOST = set("\x00\t\n\r #/:<>?@[\\]^|")
_FORBIDDEN_DOMAIN = _FORBIDDEN_HOST | {chr(c) for c in range(0x20)} | {"%", "\x7f"}


class URLError(ValueError):
    pass


def _percent_decode_bytes(s: str) -> bytes:
    b = s.encode("utf-8", "surrogatepass")
    out = bytearray()
    i = 0
    while i < len(b):
        h = b[i + 1 : i + 3]
        if b[i] == 0x25 and len(h) == 2 and all(chr(x) in "0123456789abcdefABCDEF" for x in h):
            out.append(int(b[i + 1 : i + 3], 16))
            i += 3
        else:
            out.append(b[i])
            i += 1
    return bytes(out)


def _ipv4_number(part: str) -> int | None:
    if part == "":
        return None
    r = 10
    if len(part) >= 2 and part[:2] in ("0x", "0X"):
        part, r = part[2:], 16
    elif len(part) >= 2 and part[0] == "0":
        part, r = part[1:], 8
    if part == "":
        return 0
    allowed = {10: "0123456789", 8: "01234567", 16: "0123456789abcdefABCDEF"}[r]
    return int(part, r) if all(c in allowed for c in part) else None


def _ends_in_number(host: str) -> bool:
    parts = host.split(".")
    if parts[-1] == "":
        if len(parts) == 1:
            return False
        parts.pop()
    last = parts[-1]
    if last and all(c in "0123456789" for c in last):
        return True
    return _ipv4_number(last) is not None and len(last) >= 2 and last[:2] in ("0x", "0X")


def _ipv4(host: str) -> str:
    parts = host.split(".")
    if parts[-1] == "" and len(parts) > 1:
        parts.pop()
    if len(parts) > 4:
        raise URLError("Invalid URL")
    nums = []
    for p in parts:
        v = _ipv4_number(p)
        if v is None:
            raise URLError("Invalid URL")
        nums.append(v)
    if any(v > 255 for v in nums[:-1]) or nums[-1] >= 256 ** (5 - len(nums)):
        raise URLError("Invalid URL")
    ipv4 = nums[-1]
    for i, v in enumerate(nums[:-1]):
        ipv4 += v * 256 ** (3 - i)
    return ".".join(str((ipv4 >> s) & 255) for s in (24, 16, 8, 0))


def _domain_to_ascii(domain: str) -> str:
    if all(ord(c) < 128 for c in domain):
        return domain.lower()
    # An approximation of UTS #46 processing: case fold, compatibility normalisation, punycode.
    mapped = unicodedata.normalize("NFKC", domain.casefold()).replace("。", ".")
    labels = []
    for label in mapped.split("."):
        if all(ord(c) < 128 for c in label):
            labels.append(label)
        else:
            labels.append("xn--" + label.encode("punycode").decode("ascii"))
    return ".".join(labels)


def _host(s: str, special: bool) -> str:
    if s.startswith("["):
        if not s.endswith("]"):
            raise URLError("Invalid URL")
        try:
            return "[" + ipaddress.IPv6Address(s[1:-1]).compressed + "]"
        except ValueError:
            raise URLError("Invalid URL") from None
    if not special:
        if any(c in _FORBIDDEN_HOST for c in s):
            raise URLError("Invalid URL")
        out = []
        for c in s:
            if ord(c) < 0x20 or ord(c) > 0x7E:
                out.extend(f"%{b:02X}" for b in c.encode("utf-8", "surrogatepass"))
            else:
                out.append(c)
        return "".join(out)
    domain = _percent_decode_bytes(s).decode("utf-8", "replace")
    ascii_domain = _domain_to_ascii(domain)
    if ascii_domain == "" or any(c in _FORBIDDEN_DOMAIN for c in ascii_domain):
        raise URLError("Invalid URL")
    if _ends_in_number(ascii_domain):
        return _ipv4(ascii_domain)
    return ascii_domain


def url_hostname(url: str) -> str:
    """``new URL(url).hostname`` for an absolute URL; raises URLError where the constructor throws."""
    s = url.strip("".join(chr(c) for c in range(0x21)))
    s = s.replace("\t", "").replace("\n", "").replace("\r", "")
    m = re.match(r"([A-Za-z][A-Za-z0-9+\-.]*):", s)
    if not m:
        raise URLError("Invalid URL")
    scheme = m.group(1).lower()
    rest = s[m.end() :]
    special = scheme in _SPECIAL
    if scheme == "file":
        if len(rest) >= 2 and rest[0] in "/\\" and rest[1] in "/\\":
            auth = re.split(r"[/\\?#]", rest[2:], maxsplit=1)[0]
            if auth == "" or re.fullmatch(r"[A-Za-z][:|]", auth):
                return ""
            h = _host(auth, True)
            return "" if h == "localhost" else h
        return ""
    if special:
        rest = rest.lstrip("/\\")
        auth = re.split(r"[/\\?#]", rest, maxsplit=1)[0]
    else:
        if not rest.startswith("//"):
            return ""
        auth = re.split(r"[/?#]", rest[2:], maxsplit=1)[0]
    if "@" in auth:
        auth = auth[auth.rindex("@") + 1 :]
    host, port, inside = "", None, False
    for i, c in enumerate(auth):
        if c == "[":
            inside = True
        elif c == "]":
            inside = False
        if c == ":" and not inside:
            host, port = auth[:i], auth[i + 1 :]
            break
    else:
        host = auth
    if port is not None and port != "":
        if not all(c in "0123456789" for c in port) or int(port) > 65535:
            raise URLError("Invalid URL")
    if host == "":
        if special:
            raise URLError("Invalid URL")
        return ""
    return _host(host, special)


# ---- regex replace with a function, JavaScript style --------------------------------------------


def sub(pattern: re.Pattern[str], fn: Callable[..., str], s: str, count: int = 0) -> str:
    """``s.replace(re, (m, ...groups) => …)``: unmatched groups arrive as None (undefined)."""
    return pattern.sub(lambda m: fn(m.group(0), *m.groups()), s, count=count)
