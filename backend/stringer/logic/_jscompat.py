"""JavaScript semantics the outline, story map and claim-review ports lean on.

The shared JavaScript runs on JSON-shaped values and relies on JS coercion, truthiness, UTF-16
strings, JS regular-expression character classes and ICU collation. These helpers reproduce
exactly the parts those modules use, so the ports can read like the originals.

- ``UNDEFINED`` is a missing property. It is never equal to ``None`` (JSON ``null``). Results are
  built with ``obj()``, which leaves out keys whose value is ``UNDEFINED``, as JSON.stringify does.
- ``WS`` is the body of a character class matching what JS ``\\s`` and ``trim()`` treat as white
  space. Python's ``\\s`` and ``str.strip()`` use a different set, so the ports never use them.
- ``natural(a, b)`` is ``String(a).localeCompare(String(b), 'en', {numeric: true})``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable


class _Undefined:
    """JavaScript ``undefined``."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNDEFINED"

    def __bool__(self) -> bool:
        return False


UNDEFINED: Any = _Undefined()


def get(d: Any, key: str) -> Any:
    """``d[key]`` as JS reads it: ``UNDEFINED`` when the key is missing or ``d`` is not an object."""
    if isinstance(d, dict):
        return d.get(key, UNDEFINED)
    return UNDEFINED


def nullish(v: Any) -> bool:
    return v is None or v is UNDEFINED


def coalesce(*values: Any) -> Any:
    """``a ?? b ?? c``."""
    for v in values[:-1]:
        if not nullish(v):
            return v
    return values[-1]


def is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def same(a: Any, b: Any) -> bool:
    """``a === b`` for JSON values (objects compare by identity)."""
    if a is UNDEFINED or b is UNDEFINED or a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if is_number(a) and is_number(b):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a is b


def truthy(v: Any) -> bool:
    """JS truthiness: ``[]`` and ``{}`` are truthy, ``0``, ``''``, ``NaN``, null and undefined are not."""
    if v is None or v is UNDEFINED or v is False:
        return False
    if v is True:
        return True
    if is_number(v):
        return v != 0 and not (isinstance(v, float) and math.isnan(v))
    if isinstance(v, str):
        return v != ""
    return True


def obj(d: dict[str, Any]) -> dict[str, Any]:
    """An object literal: keys whose value is ``UNDEFINED`` are left out."""
    return {k: v for k, v in d.items() if v is not UNDEFINED}


def arr(xs: Iterable[Any]) -> list[Any]:
    """An array as JSON carries it: ``UNDEFINED`` elements become ``null``."""
    return [None if x is UNDEFINED else x for x in xs]


# ---- numbers ---------------------------------------------------------------------------------


def to_float(v: Any) -> float:
    try:
        return float(v)
    except OverflowError:
        return math.inf if v > 0 else -math.inf


def num_str(x: Any) -> str:
    """``String(number)``: the ECMAScript Number::toString form of the shortest round-trip digits."""
    x = to_float(x)
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    if x < 0:
        return "-" + num_str(-x)
    r = repr(x)
    mantissa, _, exp = r.partition("e")
    whole, _, frac = mantissa.partition(".")
    if frac == "0":
        frac = ""
    digits = (whole + frac).lstrip("0")
    # position of the decimal point relative to the first significant digit
    lead_zeros = len(whole + frac) - len((whole + frac).lstrip("0"))
    n = len(whole) - lead_zeros + (int(exp) if exp else 0)
    digits = digits.rstrip("0") or "0"
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    sign = "+" if e >= 0 else "-"
    if k == 1:
        return f"{digits}e{sign}{abs(e)}"
    return f"{digits[0]}.{digits[1:]}e{sign}{abs(e)}"


def js_round(x: float) -> float:
    """``Math.round``: halves go toward +Infinity; NaN and infinities pass through."""
    if math.isnan(x) or math.isinf(x):
        return x
    f = math.floor(x)
    return float(f + 1 if x - f >= 0.5 else f)


def base36(n: int) -> str:
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, 36)
        out.append("0123456789abcdefghijklmnopqrstuvwxyz"[r])
    return "".join(reversed(out))


# ---- strings ---------------------------------------------------------------------------------


def js_str(v: Any) -> str:
    """``String(v)``."""
    if v is UNDEFINED:
        return "undefined"
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return v
    if is_number(v):
        return num_str(v)
    if isinstance(v, list):
        return join(v, ",")
    return "[object Object]"


def join(xs: Iterable[Any], sep: str = ",") -> str:
    """``Array.prototype.join``: null and undefined elements become ''."""
    return sep.join("" if nullish(x) else js_str(x) for x in xs)


#: What JS ``\s`` matches (WhiteSpace and LineTerminator), as the body of a character class.
WS = r"\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
#: JS ``.`` without the s flag.
DOT = r"[^\n\r\u2028\u2029]"
_TRIM = re.compile(rf"^[{WS}]+|[{WS}]+\Z")
_TRIM_END = re.compile(rf"[{WS}]+\Z")


def trim(s: str) -> str:
    return _TRIM.sub("", s)


def trim_end(s: str) -> str:
    return _TRIM_END.sub("", s)


def utf16_len(s: str) -> int:
    return len(s) + sum(1 for ch in s if ord(ch) > 0xFFFF)


def utf16_slice(s: str, start: int, end: int) -> str:
    """``s.slice(start, end)`` in UTF-16 code units, for non-negative bounds. May split a pair."""
    units = s.encode("utf-16-le", "surrogatepass")
    return units[start * 2 : end * 2].decode("utf-16-le", "surrogatepass")


def uniq(xs: Iterable[Any]) -> list[Any]:
    """``[...new Set(xs)]``: SameValueZero, first occurrence wins, order kept."""
    seen: set[Any] = set()
    out = []
    for x in xs:
        if isinstance(x, bool):
            key: Any = ("b", x)
        elif is_number(x):
            key = ("n", float(x)) if not (isinstance(x, float) and math.isnan(x)) else ("nan",)
        elif isinstance(x, str) or x is None or x is UNDEFINED:
            key = ("s", x) if isinstance(x, str) else ("u", id(x))
        else:
            key = ("o", id(x))
        if key in seen:
            continue
        seen.add(key)
        out.append(x)
    return out


_INDEX = re.compile(r"(?:0|[1-9][0-9]*)\Z")


def entries(d: dict[str, Any]) -> list[tuple[str, Any]]:
    """``Object.entries``: array-index keys first in ascending order, then insertion order."""
    idx = [k for k in d if _INDEX.match(k) and int(k) < 4294967295]
    rest = [k for k in d if k not in set(idx)]
    return [(k, d[k]) for k in sorted(idx, key=int)] + [(k, d[k]) for k in rest]


def escape_regex(s: str) -> str:
    """``s.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&')`` and then read by Python ``re``."""
    return re.sub(r"[.*+?^${}()|\[\]\\]", lambda m: "\\" + m.group(0), s)


# Case-insensitive matching as a JS RegExp without the u flag does it: each code unit is
# canonicalised by toUpperCase, unless that gives more than one unit, or maps non-ASCII to ASCII.
_CANON: dict[str, list[str]] | None = None


def _js_canon(ch: str) -> str:
    up = ch.upper()
    if len(up) != 1 or ord(up) > 0xFFFF:
        return ch
    if ord(ch) >= 128 and ord(up) < 128:
        return ch
    return up


def _canon_classes() -> dict[str, list[str]]:
    global _CANON
    if _CANON is None:
        groups: dict[str, list[str]] = {}
        for cp in range(0x10000):
            if 0xD800 <= cp <= 0xDFFF:
                continue
            ch = chr(cp)
            groups.setdefault(_js_canon(ch), []).append(ch)
        _CANON = groups
    return _CANON


def ci_literal(s: str) -> str:
    """A Python pattern matching the literal ``s`` the way a JS ``i``-flag RegExp would."""
    out = []
    for ch in s:
        if ord(ch) > 0xFFFF:
            out.append(re.escape(ch))
            continue
        members = _canon_classes()[_js_canon(ch)]
        if len(members) == 1:
            out.append(re.escape(ch))
        else:
            out.append("[" + "".join(re.escape(m) for m in members) + "]")
    return "".join(out)


# ---- collation -------------------------------------------------------------------------------
# localeCompare(…, 'en', {numeric: true}) is ICU's root collation with numeric ordering. The
# table below was read from ICU 77 for ASCII, Latin-1 punctuation and symbols, General
# Punctuation and some arrows: each group shares a primary weight, each string in a group a
# secondary weight, and the order inside a string is tertiary (lower case before upper).
# Letters with diacritics are decomposed (NFD) and the marks ranked as ICU ranks them.
# Characters outside the table fall back to an approximation placed by their Unicode category
# (letters after z; currency, maths, other symbols and punctuation each where ICU puts the
# nearest table entries), in code point order within that place.

_PRIMARY = [
    ['\u0009'], ['\u000a'], ['\u000b'], ['\u000c'], ['\u000d'], ['\u0085'], ['\u2028'], ['\u2029'],
    ['\u0020\u3000\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2008\u2009\u200a\u205f\u00a0\u2007\u202f'],
    ['\u203e'], ['_'], ['\u2017'], ['-'], ['\u2010\u2011'], ['\u2012'], ['\u2013'], ['\u2014'],
    ['\u2015'], ['\u2053'], [','], [';'], ['\u204f'], [':'], ['!'], ['\u203c'], ['\u2049'],
    ['\u00a1'], ['?'], ['\u2048'], ['\u2047'], ['\u00bf'], ['\u203d'], ['.\u2024'], ['\u2025'],
    ['\u2026'], ['\u00b7'], ['\u2055'], ['\u2056'], ['\u2058'], ['\u2059'], ['\u205a'], ['\u205b'],
    ['\u205c'], ['\u205d'], ['\u205e'], ['\u0027', '\u2018', '\u2019', '\u201a', '\u201b'],
    ['\u2039'], ['\u203a'], ['"', '\u201c', '\u201d', '\u201e', '\u201f'], ['\u00ab'], ['\u00bb'],
    ['('], [')'], ['['], [']'], ['{'], ['}'], ['\u2045'], ['\u2046'], ['\u2016'], ['\u00a7'],
    ['\u00b6'], ['\u204b'], ['@'], ['*'], ['\u204e'], ['\u2051'], ['/'], ['\u005c'], ['&'],
    ['\u204a'], ['#'], ['%'], ['\u2030'], ['\u2031'], ['\u2020'], ['\u2021'], ['\u2022'],
    ['\u2023'], ['\u2027'], ['\u2043'], ['\u204c'], ['\u204d'], ['\u2032'], ['\u2033'], ['\u2034'],
    ['\u2057'], ['\u2035'], ['\u2036'], ['\u2037'], ['\u2038'], ['\u203b'], ['\u203f'], ['\u2054'],
    ['\u2040'], ['\u2050'], ['\u2041'], ['\u2042'], ['`'], ['\u00b4'], ['^'], ['\u00af'],
    ['\u00a8'], ['\u00b8'], ['\u00b0'], ['\u00a9'], ['\u00ae'], ['\u2190'], ['\u2192'], ['\u2191'],
    ['\u2193'], ['\u2194'], ['\u2195'], ['\u2196'], ['\u2197'], ['\u2198'], ['\u2199'], ['+'],
    ['\u00b1'], ['\u00f7'], ['\u00d7'], ['<'], ['='], ['>'], ['\u00ac'], ['|'], ['\u00a6'], ['~'],
    ['\u2052'], ['\u2044'], ['\u00a4'], ['\u00a2'], ['$'], ['\u00a3'], ['\u00a5'], ['\u20ac'],
    ['0'], ['1'], ['2'], ['3'], ['4'], ['5'], ['6'], ['7'], ['8'], ['9'], ['\u00b9'], ['\u00bd'],
    ['\u00bc'], ['\u00b2'], ['\u00b3'], ['\u00be'], ['aA\u00aa'], ['bB'], ['cC'], ['dD'], ['eE'],
    ['fF'], ['gG'], ['hH'], ['iI'], ['jJ'], ['kK'], ['lL'], ['mM'], ['nN'], ['oO\u00ba'], ['pP'],
    ['qQ'], ['rR'], ['sS'], ['tT'], ['\u2122'], ['uU'], ['vV'], ['wW'], ['xX'], ['yY'], ['zZ'],
    ['\u00b5'],
]
# Combining marks U+0300–U+036F in ICU's secondary order; a group shares a weight.
_MARKS = [
    [818], [787, 835], [788], [769, 833], [768, 832], [774], [770], [780], [778], [834], [776],
    [836], [779], [771], [775], [824], [807], [808], [772],
    [781, 782, 786, 789, 794, 829, 830, 831, 838, 842, 843, 844, 848, 849, 850, 855, 859, 861, 862],
    [790, 791, 792, 793, 796, 797, 798, 799, 800, 809, 810, 811, 812, 815, 819, 826, 827, 828, 839,
     840, 841, 845, 846, 851, 852, 853, 854, 857, 858, 860, 863, 866],
    [822, 823], [821], [773], [777], [783], [784], [785], [795], [801], [802], [803], [804], [805],
    [806], [813], [814], [816], [817], [820], [825], [837], [856], [864], [865], [867], [872],
    [873], [868], [874], [869], [875], [870], [876], [877], [871], [878], [879],
]
_IGNORABLE = set(
    chr(c)
    for c in [*range(0x00, 0x09), 0x0E, 0x0F, *range(0x10, 0x20), *range(0x7F, 0x85), *range(0x86, 0xA0),
              0xAD, 0x034F, 0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D,
              0x202E, 0xFEFF]
)
# Letters ICU treats as a base letter plus a mark, though Unicode gives them no decomposition.
_EXTRA = {"ø": "o\u0338", "Ø": "O\u0338", "ł": "l\u0335", "Ł": "L\u0335", "đ": "d\u0335",
          "Đ": "D\u0335", "ħ": "h\u0335", "Ħ": "H\u0335"}

# Latin letters with no decomposition that ICU sorts as a letter of their own just after the
# given one (or, for eth, as a variant of d).
_AFTER = {"\u00de": "z", "\u00fe": "z", "\u0131": "i", "\u0138": "q", "\u014a": "n", "\u014b": "n", "\u0166": "t", "\u0167": "t"}
_VARIANT = {"\u00f0": "d", "\u00d0": "D"}

_WEIGHT: dict[str, tuple[int, int, int]] = {}
for _p, _group in enumerate(_PRIMARY):
    for _s, _sub in enumerate(_group):
        for _t, _ch in enumerate(_sub):
            _WEIGHT[_ch] = (_p, _s, _t)
_MARK_RANK = {cp: i for i, g in enumerate(_MARKS) for cp in g}
_P_ZERO = _WEIGHT["0"][0]
_P_LETTERS = _WEIGHT["a"][0]
_P_SPACE = _WEIGHT[" "][0]


# Characters ICU sorts as a sequence of others (a tertiary difference only): read from ICU 77.
_EXPAND = {
    "\u203c": "!!", "\u2049": "!?", "\u2048": "?!", "\u2047": "??", "\u2025": "..", "\u2026": "...",
    "\u2033": "\u2032\u2032", "\u2034": "\u2032\u2032\u2032", "\u2057": "\u2032\u2032\u2032\u2032",
    "\u2036": "\u2035\u2035", "\u2037": "\u2035\u2035\u2035", "\u2122": "TM", "\u00e6": "ae", "\u00c6": "AE",
    "\u00df": "ss", "\u1e9e": "SS", "\u0153": "oe", "\u0152": "OE",
}
_EXPANDED = 20  # tertiary weight added to the parts of an expansion, so "..." sorts before the ellipsis


def _units(s: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for c in s:
        exp = _EXPAND.get(c)
        if exp is None and c not in _WEIGHT and c not in _EXTRA:
            k = unicodedata.normalize("NFKD", c)
            if len(k) > 1 and k != unicodedata.normalize("NFD", c):
                exp = k
        if exp is not None:
            out += [(x, _EXPANDED) for x in unicodedata.normalize("NFD", exp)]
        else:
            out += [(x, 0) for x in unicodedata.normalize("NFD", _EXTRA.get(c, c))]
    return out


def _collation_key(s: str) -> tuple[list[tuple[float, int]], list[int], list[int]]:
    text = _units(s)
    primary: list[tuple[float, int]] = []
    secondary: list[int] = []
    tertiary: list[int] = []
    i = 0
    while i < len(text):
        ch, bump = text[i]
        if unicodedata.decimal(ch, None) is not None:
            j = i
            while j < len(text) and unicodedata.decimal(text[j][0], None) is not None:
                j += 1
            primary.append((_P_ZERO, int("".join(str(unicodedata.decimal(c)) for c, _ in text[i:j]))))
            secondary.append(0)
            tertiary.append(bump)
            i = j
            continue
        i += 1
        if ch in _IGNORABLE:
            continue
        w = _WEIGHT.get(ch)
        if w is not None:
            primary.append((w[0], 0))
            secondary.append(w[1])
            tertiary.append(w[2] + bump)
            continue
        if ch in _VARIANT:
            w = _WEIGHT[_VARIANT[ch]]
            primary.append((w[0], 0))
            secondary.append(50)
            tertiary.append(w[2] + bump)
            continue
        if ch in _AFTER:
            primary.append((_WEIGHT[_AFTER[ch]][0] + 0.5, ord(ch.lower())))
            secondary.append(0)
            tertiary.append((1 if ch != ch.lower() else 0) + bump)
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("M"):
            secondary.append(100 + _MARK_RANK.get(ord(ch), 1000 + ord(ch)))
            continue
        if cat in ("Cc", "Cf"):
            continue
        if cat.startswith("Z"):
            primary.append((_P_SPACE, 0))
        elif cat.startswith("L"):
            primary.append((len(_PRIMARY) + 1, ord(ch.lower()) if len(ch.lower()) == 1 else ord(ch)))
        elif cat.startswith("N"):
            primary.append((_P_LETTERS - 0.5, ord(ch)))
        elif cat == "Sc":
            primary.append((_P_ZERO - 0.5, ord(ch)))
        elif cat == "Sm":
            primary.append((_WEIGHT["+"][0] - 0.5, ord(ch)))
        elif cat.startswith("S"):
            primary.append((_WEIGHT["\u00a4"][0] - 0.5, ord(ch)))
        else:
            primary.append((_WEIGHT[","][0] + 0.5, ord(ch)))
        secondary.append(0)
        tertiary.append((1 if ch != ch.lower() else 0) + bump)
    return primary, secondary, tertiary


def natural(a: Any, b: Any) -> int:
    """``String(a).localeCompare(String(b), 'en', {numeric: true})``, as -1, 0 or 1."""
    ka, kb = _collation_key(js_str(a)), _collation_key(js_str(b))
    for x, y in zip(ka, kb):
        if x != y:
            return -1 if x < y else 1
    return 0
