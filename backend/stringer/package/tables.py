"""Which held copies are tables, and their rows.

A notebook dataset is a source whose held copy is a table: delimited text, a JSON array of records
or of rows under a header row, or a zip archive of those. Anything else (a page, a PDF, a results
document) is not a table here, and the package says so rather than guess at its shape.

| JavaScript    | Python        |
|---------------|---------------|
| ``READ_LIMIT``| ``READ_LIMIT``|
| ``tablesIn``  | ``tables_in`` |
| ``zipTables`` | ``zip_tables``|
| ``zipEntries``| ``zip_entries``|

A table is ``{"name", "header", "rows", "delimiter"?, "entry"?}``; a zip entry is a ``ZipEntry``
with ``name`` and ``read()``.
"""

from __future__ import annotations

import os
import re
import struct
import zlib
from typing import Any, Callable

from ..logic import js_compat as js
from ..logic.package import parse_delimited
from ._js import S, loads

__all__ = ["READ_LIMIT", "tables_in", "zip_tables", "zip_entries", "ZipEntry", "parse_rows"]

#: Held copies larger than this are not opened to look for a table.
READ_LIMIT = 64 * 1024 * 1024

_TEXT_EXT = {".csv", ".tsv", ".txt", ".psv", ".tab"}
_EXT = re.compile(r"\.[^.]+\Z")
_LINES = re.compile(r"\r?\n")
_ZIP_TABLE = re.compile(r"\.(csv|tsv|txt|json)\Z", re.I)


def _extname(name: str) -> str:
    """``path.extname``: the last dot and after, unless the name starts with it."""
    base = name.rsplit("/", 1)[-1]
    i = base.rfind(".")
    return "" if i <= 0 else base[i:]


def _basename(name: str) -> str:
    return name.rstrip("/").rsplit("/", 1)[-1]


def tables_in(path: str) -> list[dict[str, Any]]:
    """``[{name, header, rows}]`` for a held file, or ``[]`` when it is not tabular."""
    try:
        size = os.stat(path).st_size
    except OSError:
        return []
    if not size or size > READ_LIMIT:
        return []
    with open(path, "rb") as fh:
        buf = fh.read()
    if _extname(path).lower() == ".zip":
        return zip_tables(buf)
    return _tables_from(os.path.basename(path), buf)


def _decode(buf: bytes) -> str:
    return buf.decode("utf-8", errors="replace")


def _tables_from(name: str, buf: bytes) -> list[dict[str, Any]]:
    ext = _extname(name).lower()
    stem = _EXT.sub("", name, count=1)
    if ext in _TEXT_EXT:
        t = _delimited(_decode(buf))
        return [{"name": stem, **t}] if t else []
    if ext in (".json", ".geojson"):
        try:
            data = loads(_decode(buf))
        except ValueError:
            return []
        t = _json_table(data)
        return [{"name": stem, **t}] if t else []
    return []


def _head(text: str, n: int) -> str:
    """``text.slice(0, n)`` in UTF-16 units, without scanning the whole text."""
    head = text[:n]
    return head if head.isascii() or not any(ord(c) > 0xFFFF for c in head) else js.u16slice(text, 0, n)


_SPECIAL = {c: re.compile("[" + re.escape(c) + '"\n\r]') for c in (",", "\t", "|", ";")}
_QUOTE = re.compile('"')


def parse_rows(text: Any, delimiter: str = ",") -> list[list[str]]:
    """``parse_delimited`` (logic.package) for the four
    delimiters a table can use, reading runs of ordinary characters at once. The state machine is
    the same; a test checks the two agree on random input."""
    if delimiter not in _SPECIAL:
        return parse_delimited(text, delimiter)
    s = js.to_string(text)
    if s.startswith("\ufeff"):
        s = s[1:]
    special = _SPECIAL[delimiter]
    rows: list[list[str]] = []
    row: list[str] = []
    cell: list[str] = []
    filled = False  # the JavaScript's `cell` is non-empty
    quoted = False
    i = 0
    n = len(s)
    while i < n:
        if quoted:
            m = _QUOTE.search(s, i)
            if not m:
                cell.append(s[i:])
                filled = filled or i < n
                i = n
                break
            j = m.start()
            if j > i:
                cell.append(s[i:j])
                filled = True
            if j + 1 < n and s[j + 1] == '"':
                cell.append('"')
                filled = True
                i = j + 2
            else:
                quoted = False
                i = j + 1
            continue
        m = special.search(s, i)
        j = m.start() if m else n
        if j > i:
            cell.append(s[i:j])
            filled = True
        if not m:
            i = n
            break
        c = s[j]
        if c == '"' and not filled:
            quoted = True
            i = j + 1
        elif c == '"':
            cell.append('"')
            i = j + 1
        elif c == delimiter:
            row.append("".join(cell))
            cell, filled = [], False
            i = j + 1
        else:
            i = j + 2 if (c == "\r" and j + 1 < n and s[j + 1] == "\n") else j + 1
            row.append("".join(cell))
            rows.append(row)
            row, cell, filled = [], [], False
    if filled or row:
        row.append("".join(cell))
        rows.append(row)
    return rows


def _delimited(text: str) -> dict[str, Any] | None:
    """Delimited text with a header and a consistent column count, or None."""
    head = _head(text, 20000)
    if head.startswith("﻿"):
        head = head[1:]
    sample = [line for line in _LINES.split(head) if line][:20]
    if len(sample) < 2:
        return None
    for d in (",", "\t", "|", ";"):
        counts = [len(line.split(d)) for line in sample]
        if counts[0] > 1 and sum(1 for c in counts if c == counts[0]) >= len(sample) * 0.9:
            rows = [r for r in parse_rows(text, d) if len(r) > 1 or js.truthy(r[0])]
            header, body = rows[0], rows[1:]
            return {"header": [js.trim(h) for h in header], "rows": body, "delimiter": d}
    return None


def _cell(v: Any) -> str:
    if isinstance(v, str):
        return v
    if js.nullish(v):
        return ""
    if isinstance(v, (dict, list)):
        return js.dumps(v)
    return S(v)


def _json_table(data: Any) -> dict[str, Any] | None:
    """A JSON array of flat-ish records, or of arrays under a header row (the Census API form)."""
    if not isinstance(data, list) or len(data) < 1:
        return None
    if all(isinstance(r, list) for r in data) and all(isinstance(h, str) for h in data[0]):
        header, rows = data[0], data[1:]
        return {"header": header, "rows": [[_cell(c) for c in r] for r in rows]}
    if all(isinstance(r, dict) for r in data):
        header: list[str] = []
        seen: set[str] = set()
        for r in data:
            for k in js.obj_order(r):
                if k not in seen:
                    seen.add(k)
                    header.append(k)
        return {"header": header, "rows": [[_cell(r.get(k, js.UNDEF)) for k in header] for r in data]}
    return None


def zip_tables(buf: bytes) -> list[dict[str, Any]]:
    """The tables inside a zip archive (stored or deflated entries; no encryption, no zip64)."""
    out = []
    for entry in zip_entries(buf):
        if not _ZIP_TABLE.search(entry.name) or entry.name.startswith("__MACOSX"):
            continue
        try:
            for t in _tables_from(_basename(entry.name), entry.read()):
                out.append({**t, "entry": entry.name})
        except Exception:  # noqa: BLE001 - the Node code skips any unreadable entry
            pass
    return out


class ZipEntry:
    __slots__ = ("name", "_read")

    def __init__(self, name: str, read: Callable[[], bytes]) -> None:
        self.name = name
        self._read = read

    def read(self) -> bytes:
        return self._read()


def _u32(buf: bytes, i: int) -> int:
    if i < 0 or i + 4 > len(buf):
        raise IndexError("out of range")
    return struct.unpack_from("<I", buf, i)[0]


def _u16(buf: bytes, i: int) -> int:
    if i < 0 or i + 2 > len(buf):
        raise IndexError("out of range")
    return struct.unpack_from("<H", buf, i)[0]


def zip_entries(buf: bytes) -> list[ZipEntry]:
    # The end-of-central-directory record is in the last 64 KiB.
    eocd = -1
    for i in range(len(buf) - 22, max(0, len(buf) - 65557) - 1, -1):
        if _u32(buf, i) == 0x06054B50:
            eocd = i
            break
    if eocd < 0:
        return []
    count = _u16(buf, eocd + 10)
    p = _u32(buf, eocd + 16)
    entries: list[ZipEntry] = []
    n = 0
    while n < count and _u32(buf, p) == 0x02014B50:
        method = _u16(buf, p + 10)
        compressed = _u32(buf, p + 20)
        name_len = _u16(buf, p + 28)
        extra_len = _u16(buf, p + 30)
        comment_len = _u16(buf, p + 32)
        local = _u32(buf, p + 42)
        name = _decode(buf[p + 46 : p + 46 + name_len])
        p += 46 + name_len + extra_len + comment_len

        def read(local: int = local, compressed: int = compressed, method: int = method) -> bytes:
            start = local + 30 + _u16(buf, local + 26) + _u16(buf, local + 28)
            data = buf[start : start + compressed]
            if method == 0:
                return bytes(data)
            if method == 8:
                return zlib.decompressobj(-15).decompress(data)
            raise js.JSError(f"zip method {method} is not supported")

        entries.append(ZipEntry(name, read))
        n += 1
    return entries
