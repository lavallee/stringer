"""One read of everything stringer keeps about a pursuit's story. Features write their own file
(see ``STORY_FILES`` in ``logic/story.py`` for who owns which) and read the others through this,
so a missing or half-built feature reads as empty, never as an error.
"""
from __future__ import annotations

import os
from typing import Any

from .logic.story import STORY_FILES
from .store import Journal, _key_order, journal, read_json, story_dir


def _prop(value: Any, key: str) -> Any:
    """``value.key`` for a parsed JSON value: only an object has properties worth reading."""
    return value.get(key) if isinstance(value, dict) else None


def _keys(value: Any) -> list[str]:
    """``Object.keys`` of a parsed JSON value."""
    if isinstance(value, dict):
        return [k for k, _ in _key_order(value)]
    if isinstance(value, (list, str)):
        return [str(i) for i in range(len(value))]
    return []


def read_story(root: str) -> dict[str, Any]:
    folder = story_dir(root)

    def safe(name: str, fallback: Any) -> Any:
        try:
            value = read_json(os.path.join(folder, name), fallback)
        except (ValueError, OSError):
            return fallback
        return fallback if value is None else value

    def listed(name: str, key: str) -> Any:
        value = _prop(safe(name, {key: []}), key)
        return [] if value is None else value

    derivations = _prop(safe("derivations.json", {"derivations": {}}), "derivations")
    return {
        "commission": safe(STORY_FILES["commission"], None),
        "audiences": listed(STORY_FILES["audiences"], "audiences"),
        "readerQuestions": listed(STORY_FILES["readerQuestions"], "questions"),
        "projections": listed(STORY_FILES["outline"], "projections"),
        # Claim ids whose number has a recorded, checked derivation (written by the data feature).
        "derived": _keys({} if derivations is None else derivations),
    }


def story_journal(root: str) -> Journal:
    """The pursuit's own journal: every change a feature makes to story/ appends a row here."""
    return journal(os.path.join(story_dir(root), STORY_FILES["journal"]))
