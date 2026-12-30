"""The signal desk's own logic.

A signal is a lead before it is a notebook. Its history is an append-only journal; its present
is folded from that journal here. The eight triage dimensions stay eight separate judgments:
nothing here adds them up, averages them or ranks signals by them.

JavaScript export -> Python name
    MOVES               MOVES
    canMove             can_move
    canTriage           can_triage
    isoDate             iso_date
    today               today
    validateAdd         validate_add
    validateEdit        validate_edit
    validateTriage      validate_triage
    validateMove        validate_move
    COMMISSION_FIELDS   COMMISSION_FIELDS
    validateCommission  validate_commission
    fold                fold
    overdue             overdue
    due                 due
    marked              marked
    group               group
    against             against

Errors: the JS ``refuse`` helper becomes ``SignalRefusal`` (a ``ValueError`` with ``.status`` 400).

This file also holds the small set of JavaScript-semantics helpers (``UNDEFINED``, ``js_str``,
``truthy`` ...) that board.py and audiences.py reuse. They exist because the inputs are
JSON-shaped values and the JS code leans on JS coercion, truthiness and UTF-16 strings.
Values that JSON cannot carry (``undefined``) are the ``UNDEFINED`` sentinel while a result is
being built and are removed by ``to_json`` before it is returned, exactly as JSON.stringify
would drop them.
"""

from __future__ import annotations

import functools
import math
import re
import time
import unicodedata
from decimal import Decimal
from typing import Any

from .story import SIGNAL_STATES, TRIAGE, TRIAGE_MARKS

# ---------------------------------------------------------------------------------------------
# JavaScript semantics
# ---------------------------------------------------------------------------------------------


class _Undefined:
    """JavaScript ``undefined``: a missing property. Never equal to ``None`` (``null``)."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNDEFINED"

    def __bool__(self) -> bool:
        return False


UNDEFINED: Any = _Undefined()

# What JavaScript's \s, trim() and String.prototype.trim treat as white space.
_WS_CHARS = (
    "\t\n\v\f\r \u00a0\u1680" + "".join(chr(c) for c in range(0x2000, 0x200B)) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_WS_CLASS = "[" + re.escape(_WS_CHARS) + "]"
_NOT_WS_CLASS = "[^" + re.escape(_WS_CHARS) + "]"
_RE_WS_RUN = re.compile(_WS_CLASS + "+")
WS_CHARS = _WS_CHARS
WS_CLASS = _WS_CLASS
NOT_WS_CLASS = _NOT_WS_CLASS
RE_WS_RUN = _RE_WS_RUN


def get(obj: Any, key: str) -> Any:
    """``obj?.key``: the property, or ``UNDEFINED`` when obj is not an object or lacks it."""
    if isinstance(obj, dict):
        return obj.get(key, UNDEFINED)
    return UNDEFINED


def nullish(v: Any) -> bool:
    return v is None or v is UNDEFINED


def coalesce(v: Any, default: Any) -> Any:
    """``v ?? default``."""
    return default if nullish(v) else v


def truthy(v: Any) -> bool:
    """JavaScript truthiness: ``[]`` and ``{}`` are truthy; 0, '', null, undefined, NaN are not."""
    if v is None or v is UNDEFINED or v is False:
        return False
    if isinstance(v, bool):
        return True
    if isinstance(v, (int, float)):
        return not (v == 0 or v != v)
    if isinstance(v, str):
        return v != ""
    return True


def _num_str(v: int | float) -> str:
    """Number.prototype.toString for a JSON number."""
    if isinstance(v, int):
        return str(v)
    if v != v:
        return "NaN"
    if v == math.inf:
        return "Infinity"
    if v == -math.inf:
        return "-Infinity"
    if v == 0:
        return "0"
    sign = "-" if v < 0 else ""
    _, digit_tuple, exp = Decimal(repr(abs(v))).as_tuple()
    digits = "".join(map(str, digit_tuple)).rstrip("0") or "0"
    # value = 0.DIGITS * 10**n  (n is the position of the decimal point)
    n = len(digit_tuple) + exp  # type: ignore[operator]
    k = len(digits)
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        es = ("+" if e >= 0 else "-") + str(abs(e))
        out = digits + "e" + es if k == 1 else digits[0] + "." + digits[1:] + "e" + es
    return sign + out


def js_str(v: Any) -> str:
    """``String(v)`` (and a template-literal ``${v}``) for a JSON-shaped value."""
    if v is UNDEFINED:
        return "undefined"
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return _num_str(v)
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return ",".join("" if nullish(x) else js_str(x) for x in v)
    return "[object Object]"


def js_join(items: Any, sep: str) -> str:
    """``array.join(sep)``: null and undefined become the empty string."""
    return sep.join("" if nullish(x) else js_str(x) for x in items)


def clean(v: Any) -> str:
    """``String(s ?? '').replace(/\\s+/g, ' ').trim()``"""
    return _RE_WS_RUN.sub(" ", js_str(coalesce(v, ""))).strip(_WS_CHARS)


def js_trim(s: str) -> str:
    return s.strip(_WS_CHARS)


def utf16_len(s: str) -> int:
    """``s.length``: UTF-16 code units."""
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def utf16_slice(s: str, start: int, end: int) -> str:
    """``s.slice(start, end)`` for non-negative bounds, on UTF-16 code units."""
    b = s.encode("utf-16-le", "surrogatepass")
    return b[start * 2 : end * 2].decode("utf-16-le", "surrogatepass")


def _utf16_bytes(s: str) -> bytes:
    return s.encode("utf-16-be", "surrogatepass")


def map_key(v: Any) -> Any:
    """A hashable key with JavaScript Map (SameValueZero) semantics for a JSON-shaped value.

    Strings, numbers, booleans, null and undefined compare by value and type; arrays and
    objects compare by identity, so two equal-looking ones are two keys.
    """
    if v is UNDEFINED:
        return ("undefined",)
    if v is None:
        return ("null",)
    if isinstance(v, bool):
        return ("boolean", v)
    if isinstance(v, (int, float)):
        return ("number", "NaN" if v != v else (0 if v == 0 else v))
    if isinstance(v, str):
        return ("string", v)
    return ("object", id(v))


def strict_equal(a: Any, b: Any) -> bool:
    """``a === b`` for JSON-shaped values (containers by identity)."""
    return map_key(a) == map_key(b) and not (isinstance(a, float) and a != a)


def to_number(v: Any) -> float:
    """``Number(v)`` for a primitive."""
    if v is UNDEFINED:
        return math.nan
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = js_trim(js_str(v))
    if s == "":
        return 0.0
    if re.fullmatch(r"[+-]?(Infinity)", s):
        return -math.inf if s[0] == "-" else math.inf
    if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", s, re.ASCII):
        return float(s)
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", s):
        return float(int(s, 16))
    return math.nan


def less_than(a: Any, b: Any, or_equal: bool = False) -> bool:
    """``a < b`` (or ``a <= b``) with JavaScript's abstract relational comparison."""
    if isinstance(a, (list, dict)):
        a = js_str(a)
    if isinstance(b, (list, dict)):
        b = js_str(b)
    if isinstance(a, str) and isinstance(b, str):
        x, y = _utf16_bytes(a), _utf16_bytes(b)
        return x <= y if or_equal else x < y
    x, y = to_number(a), to_number(b)
    if x != x or y != y:
        return False
    return x <= y if or_equal else x < y


def to_json(v: Any) -> Any:
    """What ``JSON.parse(JSON.stringify(v))`` would give: undefined properties vanish, undefined
    array items and non-finite numbers become null. Always returns fresh containers."""
    if v is UNDEFINED:
        return None
    if isinstance(v, dict):
        return {k: to_json(x) for k, x in v.items() if x is not UNDEFINED}
    if isinstance(v, (list, tuple)):
        return [to_json(x) for x in v]
    if isinstance(v, float):
        if v != v or v in (math.inf, -math.inf):
            return None
        if v == int(v) and abs(v) < 1e21:
            return int(v)
    return v


_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*", re.ASCII)


def js_key_order(d: dict[str, Any]) -> dict[str, Any]:
    """The key order a JavaScript object would enumerate: array-index keys first, ascending,
    then the other keys in insertion order."""
    ints = [k for k in d if _ARRAY_INDEX.fullmatch(k) and int(k) < 2**32 - 1]
    if not ints:
        return d
    ints.sort(key=int)
    rest = [k for k in d if k not in set(ints)]
    return {k: d[k] for k in ints + rest}


# ---- String.prototype.localeCompare (default locale, as ICU's root collation) ----------------
#
# Emulated for what this code compares: ISO timestamps, dates and short ASCII text. ASCII order
# is the root collation order (white space, punctuation, symbols, digits, then letters with
# lower case before upper case); C0 controls other than the white space ones are ignorable;
# accents are a second-level difference; the common ligatures sort as their letters. Letters of
# other scripts sort after the Latin ones by code point, and symbols outside ASCII by code point
# before the digits. That is the known gap: ICU's order inside those groups is not reproduced.

_PUNCT_ORDER = " _-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$"
_PRIMARY: dict[str, int] = {"\t": 1, "\n": 2, "\v": 3, "\f": 4, "\r": 5, "\x85": 6}
for _i, _c in enumerate(_PUNCT_ORDER):
    _PRIMARY[_c] = 10 + _i
for _i, _c in enumerate("0123456789"):
    _PRIMARY[_c] = 100 + _i
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _PRIMARY[_c] = 200 + _i
_IGNORABLE = {chr(c) for c in range(0x20) if c not in (9, 10, 11, 12, 13)} | {"\x7f", "\u200b", "\ufeff"}
_SPACE_VARIANTS = {"\u00a0", "\u1680", "\u2000", "\u2001", "\u2002", "\u2003", "\u2004", "\u2005", "\u2006", "\u2007", "\u2008", "\u2009", "\u200a", "\u202f", "\u205f", "\u3000"}


_EXPANSIONS = {"\u00df": "ss", "\u00e6": "ae", "\u00c6": "AE", "\u0153": "oe", "\u0152": "OE", "\u01c6": "d\u017e"}


def _collation_key(s: str) -> tuple[list[float], list[str], list[int]]:
    primary: list[float] = []
    secondary: list[str] = []
    tertiary: list[int] = []
    for src in s:
        expanded = src in _EXPANSIONS  # a ligature sorts as its letters, a little after them
        for ch in unicodedata.normalize("NFD", _EXPANSIONS.get(src, src)):
            if ch in _IGNORABLE:
                continue
            if unicodedata.combining(ch):
                if secondary:
                    secondary[-1] += ch
                continue
            lower = ch.lower() if len(ch.lower()) == 1 else ch
            case = 1 if lower != ch else 0
            if ch in _SPACE_VARIANTS:
                primary.append(_PRIMARY[" "])
                case = 1
            elif lower in _PRIMARY:
                primary.append(_PRIMARY[lower])
            elif unicodedata.category(ch)[0] in "PS":  # symbols and punctuation sort before digits
                primary.append(60 + ord(ch) / 2**21)
                case = 0
            else:
                primary.append(1000 + ord(lower))
            tertiary.append(2 + case if expanded else case)
            secondary.append("")
    return primary, secondary, tertiary


def locale_compare(a: str, b: str) -> int:
    """``a.localeCompare(b)``: -1, 0 or 1."""
    ka, kb = _collation_key(a), _collation_key(b)
    for x, y in zip(ka, kb):
        if x != y:
            return -1 if x < y else 1
    return 0


# ---------------------------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------------------------


class SignalRefusal(ValueError):
    """The JS ``refuse``: an Error with a plain-words message and ``status`` 400."""

    status = 400


def _refuse(message: str) -> SignalRefusal:
    return SignalRefusal(message)


_DIMENSIONS = [d["id"] for d in TRIAGE]


def _is_dimension(v: Any) -> bool:
    return isinstance(v, str) and v in _DIMENSIONS


def _is_mark(v: Any) -> bool:
    return isinstance(v, str) and v in TRIAGE_MARKS


def _days_in_month(year: int, month: int) -> int:
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def iso_date(value: Any) -> str | None:
    """A calendar date as YYYY-MM-DD, or None if it is not one."""
    s = clean(value)
    if not _ISO_DATE.fullmatch(s):
        return None
    year, month, day = int(s[0:4]), int(s[5:7]), int(s[8:10])
    if not (1 <= month <= 12 and 1 <= day <= _days_in_month(year, month)):
        return None
    return s


def _days_from_civil(y: int, m: int, d: int) -> int:
    y -= m <= 2
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z: int) -> tuple[int, int, int]:
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return y + (m <= 2), m, d


def _local_offset_ms(utc_ms: int) -> int:
    """The process's local UTC offset at an instant, in ms (0 when the platform cannot say)."""
    try:
        return time.localtime(utc_ms // 1000).tm_gmtoff * 1000
    except (OverflowError, OSError, ValueError):
        return 0


_ISO_STRING = re.compile(
    r"([+-]\d{6}|\d{4})(?:-(\d{2})(?:-(\d{2}))?)?"
    r"(?:[Tt ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?(Z|z|[+-]\d{2}:?\d{2})?)?",
    re.ASCII,
)


def _parse_date_string(s: str) -> int | None:
    """``Date.parse`` for the ISO 8601 forms (date-only is UTC, date-time without an offset is
    local time). Other, legacy, spellings are not supported and read as invalid."""
    m = _ISO_STRING.fullmatch(s)
    if not m:
        return None
    ys, mo, dd, hh, mi, ss, frac, zone = m.groups()
    if ys[0] in "+-" and ys == "-000000":
        return None
    year = int(ys)
    month = int(mo) if mo else 1
    day = int(dd) if dd else 1
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    hour = int(hh) if hh else 0
    minute = int(mi) if mi else 0
    second = int(ss) if ss else 0
    ms = int((frac or "0")[:3].ljust(3, "0")) if frac else 0
    if hour == 24:
        if minute or second or ms:
            return None
    elif hour > 23:
        return None
    if minute > 59 or second > 59:
        return None
    wall = ((_days_from_civil(year, month, day) * 24 + hour) * 60 + minute) * 60_000 + second * 1000 + ms
    if hh is None:  # a date alone is UTC
        return wall
    if zone is None:  # a date-time without an offset is local time
        guess = wall - _local_offset_ms(wall)
        return wall - _local_offset_ms(guess)
    if zone in ("Z", "z"):
        return wall
    sign = -1 if zone[0] == "-" else 1
    digits = zone[1:].replace(":", "")
    return wall - sign * (int(digits[:2]) * 60 + int(digits[2:])) * 60_000


def _date_ms(value: Any) -> int | None:
    """``+new Date(value)``: epoch milliseconds, or None for an Invalid Date."""
    if isinstance(value, (list, dict)):
        value = js_str(value)
    if isinstance(value, str):
        ms: float | None = _parse_date_string(value)
    else:
        n = to_number(value)
        ms = None if n != n or n in (math.inf, -math.inf) else float(math.trunc(n))
    if ms is None or abs(ms) > 8.64e15:
        return None
    return int(ms)


_UNSET: Any = object()


def today(now: Any = _UNSET) -> str:
    """Today in the desk's local calendar, as YYYY-MM-DD (local time of the process)."""
    ms = int(time.time() * 1000) if now is _UNSET or now is UNDEFINED else _date_ms(now)
    if ms is None:
        return "NaN-NaN-NaN"
    local = ms + _local_offset_ms(ms)
    y, m, d = _civil_from_days(local // 86_400_000)
    return f"{y}-{m:02d}-{d:02d}"




# ---------------------------------------------------------------------------------------------
# The signal desk
# ---------------------------------------------------------------------------------------------

# Which outcome can follow which. A commissioned signal has become a notebook and stays one.
MOVES = {
    "watch": ["observed", "watching", "routed"],
    "route": ["observed", "watching", "routed"],
    "close": ["observed", "watching", "routed"],
    "reopen": ["watching", "routed", "closed"],
    "commission": ["observed", "watching", "routed"],
}

# The state each move leaves a signal in.
_LANDS = {"watch": "watching", "route": "routed", "close": "closed", "reopen": "observed", "commission": "commissioned"}


def can_move(signal: Any, move: Any) -> bool:
    """``!!signal && (MOVES[move] ?? []).includes(signal.state)``"""
    if not truthy(signal):
        return False
    allowed = MOVES.get(js_str(move), [])  # a property key: any value is turned into text
    state = get(signal, "state")
    return isinstance(state, str) and state in allowed


def can_triage(signal: Any) -> bool:
    return truthy(signal) and get(signal, "state") != "commissioned"


def _source_of(p: Any) -> dict[str, str] | None:
    # A bare string is a link if it looks like one, otherwise a note about where it came from.
    if isinstance(p, str):
        p = {"url": p} if re.match(r"https?://", js_trim(p), re.ASCII | re.IGNORECASE) else {"note": p}
    url = clean(coalesce(get(p, "url"), get(get(p, "source"), "url")))
    note = clean(coalesce(get(p, "note"), get(get(p, "source"), "note")))
    if url and not re.fullmatch("https?://" + NOT_WS_CLASS + "+", url, re.ASCII | re.IGNORECASE):
        raise _refuse("A source link has to be a web address (http or https).")
    if not url and not note:
        return None
    out: dict[str, str] = {}
    if url:
        out["url"] = url
    if note:
        out["note"] = note
    return out


# ---- validation: what a route accepts, cleaned; anything else is refused with a plain reason ---


def validate_add(p: Any) -> dict[str, Any]:
    text = clean(get(p, "text"))
    if not text:
        raise _refuse("Say what the signal is.")
    if utf16_len(text) > 4000:
        raise _refuse("Keep a signal under 4,000 characters; attach the rest as its source.")
    source = _source_of(
        coalesce(get(p, "source"), {"url": get(p, "url"), "note": get(p, "source_note")})
    )
    out: dict[str, Any] = {"text": text}
    if source:
        out["source"] = source
    return out


def validate_edit(p: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if get(p, "text") is not UNDEFINED:
        out["text"] = clean(get(p, "text"))
        if not out["text"]:
            raise _refuse("A signal cannot be blank.")
    if get(p, "source") is not UNDEFINED:
        source = _source_of(get(p, "source"))
        out["source"] = source if source is not None else None
    if not out:
        raise _refuse("Nothing to change.")
    return out


def validate_triage(p: Any) -> dict[str, str]:
    dimension = clean(get(p, "dimension"))
    if dimension not in _DIMENSIONS:
        raise _refuse(f'Unknown triage dimension "{dimension}". Use one of: {", ".join(_DIMENSIONS)}.')
    mark = clean(get(p, "mark"))
    if mark not in TRIAGE_MARKS:
        raise _refuse(f"A mark is one of: {', '.join(TRIAGE_MARKS)}.")
    return {"dimension": dimension, "mark": mark, "note": clean(get(p, "note"))}


def validate_move(move: Any, p: Any) -> dict[str, str]:
    if move == "watch":
        note = clean(get(p, "note"))
        if not note:
            raise _refuse("Say when to look again: what would make this worth a second look.")
        until = iso_date(get(p, "until")) if truthy(get(p, "until")) else None
        if truthy(get(p, "until")) and not until:
            raise _refuse("A look-again date is written YYYY-MM-DD.")
        out = {"note": note}
        if until:
            out["until"] = until
        return out
    if move == "route":
        to = clean(get(p, "to"))
        if not to:
            raise _refuse("Say who or where it is going to.")
        return {"to": to, "note": clean(get(p, "note"))}
    if move == "close":
        reason = clean(get(p, "reason"))
        if not reason:
            raise _refuse("Give the reason it is closed, so nobody chases it again without knowing.")
        return {"reason": reason}
    if move == "reopen":
        return {"note": clean(get(p, "note"))}
    raise _refuse(f'Unknown move "{js_str(move)}".')


# The commission fields, as AGENTS.md has them. Lists accept an array or one item per line.
COMMISSION_FIELDS = [
    {
        "id": "question",
        "label": "The exact question",
        "hint": "One question the pursuit will answer. It becomes the notebook title and its first question.",
    },
    {
        "id": "reader_change",
        "label": "What changes for the reader",
        "hint": "What a reader will know or be able to do once it is answered.",
    },
    {
        "id": "smallest_answer",
        "label": "The smallest useful answer",
        "hint": "The least that would still be worth publishing.",
    },
    {
        "id": "answer_standard",
        "label": "The answer standard",
        "hint": "What evidence an answer must rest on before it counts.",
    },
    {
        "id": "rivals",
        "label": "Rival explanations",
        "list": True,
        "optional": True,
        "hint": "Other things that would explain the same signal. One per line.",
    },
    {
        "id": "stop_when",
        "label": "Stop when",
        "list": True,
        "optional": True,
        "hint": "Conditions under which the pursuit ends, answered or not. One per line.",
    },
    {
        "id": "reopen_when",
        "label": "Reopen when",
        "list": True,
        "optional": True,
        "hint": "What would make it worth picking up again. One per line.",
    },
]


def _list_of(v: Any) -> list[str]:
    items = v if isinstance(v, list) else js_str(coalesce(v, "")).split("\n")
    return [c for c in (clean(x) for x in items) if c][:20]


def validate_commission(p: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in COMMISSION_FIELDS:
        if f.get("list"):
            out[f["id"]] = _list_of(get(p, f["id"]))
        else:
            out[f["id"]] = clean(get(p, f["id"]))
            if not out[f["id"]]:
                raise _refuse(f"The commission needs {f['label'].lower()}.")
    if utf16_len(out["question"]) > 400:
        raise _refuse("Keep the question to one sentence; put the rest in the answer standard.")
    return out


# ---- folding ------------------------------------------------------------------------------


def fold(rows: Any) -> list[dict[str, Any]]:
    """The journal's rows, in order, folded into the signals they describe. A row that names an
    unknown signal, or a move its signal could not make at that point, is skipped: the journal
    keeps it, but it does not change the present."""
    by_id: dict[Any, dict[str, Any]] = {}
    for row in coalesce(rows, []):
        if not isinstance(row, dict):
            continue  # null, text, numbers and arrays: nothing to read (an array names no signal)
        at = row.get("ts", UNDEFINED)
        by = row.get("by", UNDEFINED)
        rid = row.get("id", UNDEFINED)
        event = row.get("event", UNDEFINED)
        if event == "signal.add":
            if not truthy(rid) or map_key(rid) in by_id or not clean(row.get("text", UNDEFINED)):
                continue
            s: dict[str, Any] = {"id": rid, "text": clean(row.get("text", UNDEFINED))}
            if truthy(row.get("source", UNDEFINED)):
                s["source"] = row["source"]
            s.update(
                state="observed",
                triage={},
                added_by=by,
                added_at=at,
                updated_at=at,
                history=[{"event": "add", "by": by, "at": at}],
            )
            by_id[map_key(rid)] = s
            continue
        s = by_id.get(map_key(rid))  # type: ignore[assignment]
        if s is None:
            continue
        move = re.sub(r"^signal\.", "", js_str(coalesce(event, "")))

        def mark(entry: dict[str, Any], s: dict[str, Any] = s, move: str = move) -> None:
            s["updated_at"] = at
            s["history"].append({"event": move, "by": by, "at": at, **entry})

        if event == "signal.edit":
            if s["state"] == "commissioned":
                continue
            text = row.get("text", UNDEFINED)
            if text is not UNDEFINED and clean(text):
                s["text"] = clean(text)
            source = row.get("source", UNDEFINED)
            if source is None:
                s.pop("source", None)
            elif truthy(source):
                s["source"] = source
            mark({})
        elif event == "signal.triage":
            dimension, mk = row.get("dimension", UNDEFINED), row.get("mark", UNDEFINED)
            if not can_triage(s) or not _is_dimension(dimension) or not _is_mark(mk):
                continue
            note = coalesce(row.get("note", UNDEFINED), "")
            s["triage"][dimension] = {"mark": mk, "note": note, "by": by, "at": at}
            mark({"dimension": dimension, "mark": mk, "note": note})
        elif event in ("signal.watch", "signal.route", "signal.close", "signal.reopen", "signal.commission"):
            if not can_move(s, move):
                continue
            s["state"] = _LANDS[move]
            for k in ("watch", "routed", "closed"):
                s.pop(k, None)
            note = coalesce(row.get("note", UNDEFINED), "")
            until = row.get("until", UNDEFINED)
            to = row.get("to", UNDEFINED)
            reason = row.get("reason", UNDEFINED)
            notebook = row.get("notebook", UNDEFINED)
            if move == "watch":
                s["watch"] = {"note": note}
                if truthy(until):
                    s["watch"]["until"] = until
                s["watch"].update(by=by, at=at)
            if move == "route":
                s["routed"] = {"to": to, "note": note, "by": by, "at": at}
            if move == "close":
                s["closed"] = {"reason": coalesce(reason, ""), "by": by, "at": at}
            if move == "commission":
                s["notebook"] = notebook
            entry: dict[str, Any] = {}
            for key, val in (("note", row.get("note", UNDEFINED)), ("until", until), ("to", to), ("reason", reason), ("notebook", notebook)):
                if truthy(val):
                    entry[key] = val
            mark(entry)
    return to_json(list(by_id.values()))


def overdue(signal: Any, on: Any = _UNSET) -> bool:
    """Is a watched signal past the date someone said to look at it again?"""
    if on is _UNSET:
        on = today()
    until = get(get(signal, "watch"), "until")
    return get(signal, "state") == "watching" and truthy(until) and less_than(until, on)


def due(signal: Any, on: Any = _UNSET) -> bool:
    """Due today or overdue: what the desk should put in front of someone."""
    if on is _UNSET:
        on = today()
    until = get(get(signal, "watch"), "until")
    return get(signal, "state") == "watching" and truthy(until) and less_than(until, on, or_equal=True)


def marked(signal: Any) -> int:
    """How many of the eight dimensions have a mark other than "unknown". A count of work done,
    not a score."""
    n = 0
    for d in TRIAGE:
        entry = get(get(signal, "triage"), d["id"])
        if truthy(entry) and get(entry, "mark") != "unknown":
            n += 1
    return n


def _newest(a: Any, b: Any) -> int:
    return locale_compare(js_str(get(b, "updated_at")), js_str(get(a, "updated_at")))


def group(signals: Any, on: Any = _UNSET) -> dict[str, list[Any]]:
    """The desk's list, by state, in the order to read it. Observed first, newest first; watched
    by look-again date, soonest (and so overdue) first, undated last; routed and closed newest
    first."""
    if on is _UNSET:
        on = today()
    out: dict[str, list[Any]] = {s: [] for s in SIGNAL_STATES}
    for s in coalesce(signals, []):
        out.setdefault(js_str(get(s, "state")), []).append(s)
    for k in list(out):
        out[k].sort(key=functools.cmp_to_key(_newest))

    def by_until(a: Any, b: Any) -> int:
        x = coalesce(get(get(a, "watch"), "until"), "9999-99-99")
        y = coalesce(get(get(b, "watch"), "until"), "9999-99-99")
        if strict_equal(x, y):
            return _newest(a, b)
        if not isinstance(x, str):
            raise TypeError("x.localeCompare is not a function")
        return locale_compare(x, js_str(y))

    out["watching"].sort(key=functools.cmp_to_key(by_until))
    out["overdue"] = [s for s in out["watching"] if overdue(s, on)]
    return js_key_order(out)


def against(commission: Any, snap: Any) -> dict[str, Any] | None:
    """Where a pursuit stands against its commission, read from the flip snapshot. Says only what
    the notebook records; whether a stop condition has been met is a person's judgment."""
    if not truthy(commission) or not truthy(snap):
        return None
    questions = coalesce(get(snap, "questions"), [])
    claims = coalesce(get(snap, "claims"), [])
    wanted = clean(get(commission, "question"))
    lead = next((q for q in questions if clean(get(q, "text")) == wanted), None)
    if lead is None:
        lead = next((q for q in questions if get(q, "id") == "Q1"), None)
    return to_json(
        {
            "question": {"id": get(lead, "id"), "status": get(lead, "status")} if lead is not None else None,
            "open": [get(q, "id") for q in questions if get(q, "status") == "open"],
            "answered": [get(q, "id") for q in questions if get(q, "status") == "answered"],
            "questions": len(questions),
            "verified": sum(1 for c in claims if get(c, "status") == "verified"),
            "claims": len(claims),
            "sources": len(coalesce(get(snap, "sources"), [])),
        }
    )
