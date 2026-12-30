"""Where stringer keeps records of its own. Two places, both plain files:

    <desk>/.desk/        things that belong to the desk, not to one inquiry: signals, people
    <notebook>/story/    things that belong to one pursuit and must travel with it: the
                         commission, audiences, reader questions, the outline, assignments

flip owns everything else in a notebook; nothing here edits a flip page. History is kept as
append-only JSONL journals (one event per line: who, when, what), and current state is either
folded from a journal or held in a small JSON file replaced atomically.

The bytes are the contract: a file written here is the file
the first version would have written for the same value, and either reads the other's. So JSON
is written as ``JSON.stringify`` writes it (``dumps_js``): numbers in JavaScript's form (``1``
not ``1.0``), integer-like object keys first, lone surrogates escaped, non-ASCII kept as is.
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any


def desk_dir(desk: str) -> str:
    return os.path.join(desk, ".desk")


def story_dir(root: str) -> str:
    return os.path.join(root, "story")


# --- JSON as JavaScript writes it --------------------------------------------------------------

_INDEX = re.compile(r"(?:0|[1-9][0-9]*)\Z")
_SURROGATE = re.compile("[\ud800-\udfff]")


def _number(x: float) -> str:
    """``Number.prototype.toString`` for a finite number (JSON.stringify writes NaN as null)."""
    if isinstance(x, int) and abs(x) <= 2**53:
        return str(x)
    if isinstance(x, int):
        x = float(x)  # JavaScript holds every number as a double
        if abs(x) < 1e21:
            return str(int(x))
    x = float(x)
    if not math.isfinite(x):
        return "null"
    if x == 0:
        return "0"
    if x < 0:
        return "-" + _number(-x)
    mantissa, _, exp = repr(x).partition("e")
    whole, _, frac = mantissa.partition(".")
    raw = whole + ("" if frac == "0" else frac)
    lead = len(raw) - len(raw.lstrip("0"))
    digits = raw.lstrip("0").rstrip("0") or "0"
    n = len(whole) - lead + (int(exp) if exp else 0)  # where the point falls after the first digit
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    sign = "+" if e >= 0 else "-"
    return f"{digits[0]}{'.' + digits[1:] if k > 1 else ''}e{sign}{abs(e)}"


def _quote(s: str) -> str:
    out = json.dumps(s, ensure_ascii=False)
    # JSON.stringify escapes a lone surrogate rather than writing bytes that are not UTF-8.
    return _SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", out) if _SURROGATE.search(out) else out


def _key_order(d: dict[Any, Any]) -> list[tuple[str, Any]]:
    """A JavaScript object's own-key order: array indices ascending, then the rest as inserted."""
    items = [(str(k), v) for k, v in d.items()]
    index = sorted((kv for kv in items if _INDEX.match(kv[0]) and int(kv[0]) < 2**32 - 1), key=lambda kv: int(kv[0]))
    if not index:
        return items
    taken = {k for k, _ in index}
    return index + [kv for kv in items if kv[0] not in taken]


def dumps_js(value: Any, indent: int | None = None) -> str:
    """``JSON.stringify(value)``, or ``JSON.stringify(value, null, indent)``."""
    step = " " * indent if indent else ""

    def enc(v: Any, depth: int) -> str | None:
        if v is None:
            return "null"
        if v is True:
            return "true"
        if v is False:
            return "false"
        if isinstance(v, (int, float)):
            return _number(v)
        if isinstance(v, str):
            return _quote(v)
        if isinstance(v, dict):
            parts = [(k, enc(x, depth + 1)) for k, x in _key_order(v)]
            parts = [(k, s) for k, s in parts if s is not None]
            if not parts:
                return "{}"
            if not step:
                return "{" + ",".join(f"{_quote(k)}:{s}" for k, s in parts) + "}"
            inner, outer = "\n" + step * (depth + 1), "\n" + step * depth
            return "{" + inner + ("," + inner).join(f"{_quote(k)}: {s}" for k, s in parts) + outer + "}"
        if isinstance(v, (list, tuple)):
            items = ["null" if (s := enc(x, depth + 1)) is None else s for x in v]
            if not items:
                return "[]"
            if not step:
                return "[" + ",".join(items) + "]"
            inner, outer = "\n" + step * (depth + 1), "\n" + step * depth
            return "[" + inner + ("," + inner).join(items) + outer + "]"
        return None  # undefined, a function: dropped from objects, null in arrays

    out = enc(value, 0)
    return "null" if out is None else out


def js_string(v: Any) -> str:
    """``String(v)`` for a parsed JSON value."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return "NaN" if isinstance(v, float) and math.isnan(v) else _number(v) if math.isfinite(v) else (
            "Infinity" if v > 0 else "-Infinity")
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return ",".join("" if x is None else js_string(x) for x in v)
    return "[object Object]"


def _no_constants(name: str) -> Any:
    raise ValueError(f"Unexpected token {name}")  # JSON.parse has no NaN or Infinity


def loads_js(text: str) -> Any:
    """``JSON.parse``: strict about NaN and Infinity, which Python's parser would accept."""
    return json.loads(text, parse_constant=_no_constants)


def now_iso() -> str:
    """``new Date().toISOString()``: UTC, milliseconds, ``Z``."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _read_text(file: str) -> str:
    # Node's 'utf8' decoding replaces bytes that are not UTF-8 rather than failing.
    with open(file, encoding="utf-8", errors="replace", newline="") as handle:
        return handle.read()


# --- files ---------------------------------------------------------------------------------------

def read_json(file: str, fallback: Any = None) -> Any:
    """The parsed file; ``fallback`` if it does not exist. Anything else unreadable raises."""
    try:
        text = _read_text(file)
    except FileNotFoundError:
        return fallback
    except OSError as error:
        raise ValueError(f"{file} is not readable JSON: {error.strerror or error}") from None
    try:
        return loads_js(text)
    except ValueError as error:
        raise ValueError(f"{file} is not readable JSON: {error}") from None


def write_json(file: str, value: Any) -> None:
    """Replace a JSON file in one step, so a reader never sees half of it."""
    os.makedirs(os.path.dirname(file) or ".", exist_ok=True)
    tmp = f"{file}.{secrets.token_hex(6)}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as handle:
        handle.write(dumps_js(value, 2) + "\n")
    os.replace(tmp, file)


class Journal:
    """An append-only journal. Rows are never edited; a correction is a new row."""

    def __init__(self, file: str) -> None:
        self.file = file

    def read(self) -> list[Any]:
        try:
            text = _read_text(self.file)
        except FileNotFoundError:
            return []
        rows: list[Any] = []
        for line in text.split("\n"):
            if not line:
                continue
            try:
                rows.append(loads_js(line))
            except ValueError:
                continue  # a torn last line from an interrupted write is skipped, not fatal
        return rows

    def append(self, by: str, event: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        """``by`` is a flip-style actor ("human:ana", "agent:codex"). Returns the row as written."""
        row = {"ts": now_iso(), "by": by, "event": event, **(detail or {})}
        os.makedirs(os.path.dirname(self.file) or ".", exist_ok=True)
        with open(self.file, "a", encoding="utf-8", newline="") as handle:
            handle.write(dumps_js(row) + "\n")
        return row


def journal(file: str) -> Journal:
    return Journal(file)


def next_id(prefix: str, existing: Iterable[str]) -> str:
    """Short ids for stringer's own records, prefixed so they never read as flip ids (S-, AU-, B-…)."""
    used = set(existing)
    n = len(used) + 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"
