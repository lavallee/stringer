"""Helpers for the chronology and cast feature tests (no tests here): the invented notebooks
(``test_standards_support.Frozen``), drop files written by hand from their held text, and a
way to run the step that takes them, inside the running app."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from stringer.logic import standards as S

from features.test_standards_support import EDITOR, FERRY, READER, REPORTER, SCHOOL, Client, Frozen  # noqa: F401

AGENT = "agent:codex"


def drop(f: Frozen, slug: str, name: str, lines: list, *, tail: str = "") -> Path:
    """Append lines to ``story/proposals/<name>.jsonl`` as the agent would."""
    path = f.roots[slug] / "story" / "proposals" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as h:
        h.writelines((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines)
        h.write(tail)
    return path


def held(f: Frozen, slug: str, sid: str) -> str:
    return (f.roots[slug] / "sources" / "text" / f"{sid}.txt").read_text()


def record(f: Frozen, slug: str, name: str) -> dict:
    path = f.roots[slug] / "story" / name
    return json.loads(path.read_text()) if path.exists() else {}


def step(c: Client, slug: str) -> dict:
    """Run the step that takes the drop files, in the app's own loop."""
    c.get(f"/nb/{slug}/chronology", REPORTER)  # opens the hub
    app = c.app
    hub = app.services.hubs.get(slug)
    c.http.portal.call(hub.refresh)
    return c.http.portal.call(app.services.chronology.step, slug)


def check_extract(f: Frozen, slug: str, extract: str, passage: str) -> None:
    """An extract link opens the passage: the page text's digest matches and its words are there."""
    sid, rest = extract.split("@")
    span, digest = rest.split(".")
    a, b = (int(x) for x in span.split("-"))
    text = held(f, slug, sid)[:200_000]
    assert hashlib.sha256(text.encode()).hexdigest() == digest
    units = text.encode("utf-16-le")
    shown = units[a * 2:b * 2].decode("utf-16-le")
    assert S.words(shown) == S.words(passage)


def cmd(c: Client, name: str, body: dict, who: dict | None = None):
    return c.cmd(name, body, who or REPORTER)


def refresh(c: Client, slug: str) -> None:
    """Rebuild the notebook's picture now (the app would after its debounce)."""
    c.http.portal.call(c.app.services.hubs.get(slug).refresh)
