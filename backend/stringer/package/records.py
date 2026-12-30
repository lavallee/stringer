"""The two records the package feature owns under ``<notebook>/story/``.

  rights.json        a person's decision, per source, on whether its bytes may be published,
                     and per figure, whether its rows are published.
                     {sources: {<id>: {redistribute, licence, basis, by, at}},
                      figures: {<id>: {rows: "include"|"withhold", by, at}}}
  derivations.json   how a claim's number is computed, so reproduce can compute it again.
                     {derivations: {<claim id>: spec | [spec, …]}}. Written by the data feature,
                     which runs each derivation and refuses one that does not reproduce.

A source with no decision is published as a pointer. Every change appends a journal row to
``story/journal.jsonl``. The files are written exactly as the first version writes them.

| JavaScript           | Python               |
|----------------------|----------------------|
| ``RIGHTS_FILE``      | ``RIGHTS_FILE``      |
| ``DERIVATIONS_FILE`` | ``DERIVATIONS_FILE`` |
| ``readRights``       | ``read_rights``      |
| ``decideSource``     | ``decide_source``    |
| ``decideFigure``     | ``decide_figure``    |
| ``readDerivations``  | ``read_derivations`` |
"""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timezone
from typing import Any

from ..logic import js_compat as js
from ..logic.package import derivation_list
from ._js import S, dumps, iso, loads, nn, prop, stringify

__all__ = ["RIGHTS_FILE", "DERIVATIONS_FILE", "BadRequest", "read_rights", "decide_source", "decide_figure", "read_derivations", "read_json", "write_json", "journal_append", "story_dir"]

RIGHTS_FILE = "rights.json"
DERIVATIONS_FILE = "derivations.json"
JOURNAL_FILE = "journal.jsonl"


class BadRequest(ValueError):
    """A refusal the workbench answers with ``status`` (400)."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def story_dir(root: str) -> str:
    return os.path.join(root, "story")


def read_json(file: str, fallback: Any = None) -> Any:
    """The fallback when the file is missing; an error when it is not JSON."""
    try:
        with open(file, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except FileNotFoundError:
        return fallback
    try:
        return loads(text)
    except ValueError as e:
        raise ValueError(f"{file} is not readable JSON: {e}") from None


def write_json(file: str, value: Any) -> None:
    """Replace a JSON file in one step, as ``JSON.stringify(value, null, 2) + '\\n'``."""
    os.makedirs(os.path.dirname(file), exist_ok=True)
    tmp = f"{file}.{secrets.token_hex(6)}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(stringify(value) + "\n")
    os.replace(tmp, file)


def journal_append(file: str, by: Any, event: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    """An append-only journal row ``{ts, by, event, ...detail}``."""
    row = {"ts": iso(datetime.now(timezone.utc)), "by": by, "event": event, **(detail or {})}
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, "a", encoding="utf-8", newline="") as fh:
        fh.write(dumps(row) + "\n")
    return row


def read_rights(root: str) -> dict[str, Any]:
    try:
        r = nn(read_json(os.path.join(story_dir(root), RIGHTS_FILE), None), {})
        return {"sources": nn(prop(r, "sources"), {}), "figures": nn(prop(r, "figures"), {})}
    except Exception:  # noqa: BLE001 - any unreadable record reads as no decisions
        return {"sources": {}, "figures": {}}


_SOURCE_ID = re.compile(r"[A-Z]{1,2}[0-9]+\Z")
_FIGURE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
_CLAIM_ID = re.compile(r"C[0-9]+\Z")


def _trimmed(v: Any) -> Any:
    t = js.trim(S(nn(v, "")))
    return t or None


def decide_source(root: str, by: Any, decision: dict[str, Any], known: Any = None) -> dict[str, Any]:
    """Record a person's rights decision on a source. ``redistribute: None`` withdraws it."""
    source = prop(decision, "source")
    redistribute = prop(decision, "redistribute")
    licence = prop(decision, "licence")
    basis = prop(decision, "basis")
    if not _SOURCE_ID.match(S(nn(source, ""))) or (known is not None and source not in known):
        raise BadRequest("Name a source the notebook holds.")
    if redistribute is not True and redistribute is not False and redistribute is not None:
        raise BadRequest("Say whether its bytes may be redistributed: true, false, or null to withdraw the decision.")
    if redistribute is True and not js.trim(S(nn(basis, ""))):
        raise BadRequest("Say why it may be redistributed (the licence or the reason it is free to publish).")
    rights = read_rights(root)
    at = iso(datetime.now(timezone.utc))
    if redistribute is None:
        rights["sources"].pop(source, None)
    else:
        rights["sources"][source] = {"redistribute": redistribute, "licence": _trimmed(licence), "basis": _trimmed(basis), "by": by, "at": at}
    write_json(os.path.join(story_dir(root), RIGHTS_FILE), rights)
    journal_append(os.path.join(story_dir(root), JOURNAL_FILE), by, "rights.source", {"source": source, "redistribute": redistribute, "licence": nn(licence, None), "basis": nn(basis, None)})
    return rights


def decide_figure(root: str, by: Any, decision: dict[str, Any]) -> dict[str, Any]:
    """Record whether a figure's rows go into the package."""
    figure = prop(decision, "figure")
    rows = prop(decision, "rows")
    if not _FIGURE_ID.match(S(nn(figure, ""))):
        raise BadRequest("Name a figure.")
    if rows not in ("include", "withhold"):
        raise BadRequest('Rows are either "include" or "withhold".')
    rights = read_rights(root)
    rights["figures"][figure] = {"rows": rows, "by": by, "at": iso(datetime.now(timezone.utc))}
    write_json(os.path.join(story_dir(root), RIGHTS_FILE), rights)
    journal_append(os.path.join(story_dir(root), JOURNAL_FILE), by, "rights.figure", {"figure": figure, "rows": rows})
    return rights


def read_derivations(root: str) -> dict[str, list[Any]]:
    """Every recorded derivation, as ``{<claim id>: [spec, …]}``. The data feature writes it."""
    try:
        d = nn(read_json(os.path.join(story_dir(root), DERIVATIONS_FILE), None), {})
        out: dict[str, list[Any]] = {}
        for claim, entry in js.entries(nn(prop(d, "derivations"), {})):
            specs = derivation_list(entry)
            if _CLAIM_ID.match(claim) and specs:
                out[claim] = specs
        return out
    except Exception:  # noqa: BLE001
        return {}

