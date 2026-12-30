"""Outputs recorded once and held to since: ``recorded.json`` (see ``logic/golden/README.md``)."""
import functools
import json
from pathlib import Path
from typing import Any


@functools.cache
def _all() -> dict[str, Any]:
    return json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))


def recorded(name: str) -> Any:
    return _all()[name]
