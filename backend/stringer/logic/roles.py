"""The roles stringer plays through other tools (the pure parts).

Each role is a plug point: a capability filled by a configured command, with a simple open
default. `required` roles make `stringer doctor` exit 1; `soft` roles read "optional-missing"
when empty. The role dicts keep the JS key names (``filledBy``, ``openDefault``).

JavaScript export -> Python name
    FLIP_MIN          FLIP_MIN
    ROLES             ROLES
    roleById          role_by_id
    STARTER_CONFIG    STARTER_CONFIG
    parseVersion      parse_version
    versionAtLeast    version_at_least
    parseConfigShow   parse_config_show
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from .signals import NOT_WS_CLASS, WS_CLASS, coalesce, js_key_order, js_str, js_trim

FLIP_MIN = [0, 26, 0]
ROLES = [
    {
        "id": "flip",
        "title": "Notebooks",
        "purpose": "The flip CLI keeps every source, claim, question and draft as the record of evidence.",
        "filledBy": "the flip command (or STRINGER_FLIP)",
        "check": "flip --version, at least 0.26.0",
        "without": "Nothing works: the workbench has no notebooks to open.",
        "openDefault": "flip, from its public repository",
        "required": True,
        "soft": False,
        "fix": "install flip from https://github.com/lavallee/flip, then: flip --version",
    },
    {
        "id": "agent",
        "title": "Reporting agent",
        "purpose": "Runs a reporting agent inside a notebook, to answer, draft and propose.",
        "filledBy": "the Codex CLI, signed in",
        "check": "codex --version, then codex login status (neither spends anything)",
        "without": "The workbench works, but the stringer panel, drafts and proposals do not.",
        "openDefault": "the Codex CLI signed in with your own account",
        "required": False,
        "soft": False,
        "fix": "install the Codex CLI (https://github.com/openai/codex), then: codex login",
    },
    {
        "id": "capture",
        "title": "Source capture",
        "purpose": "Fetches a URL or file into a notebook as a held, hashed source.",
        "filledBy": "flip config [fetchers]",
        "check": "flip config show lists at least one fetcher, and its program exists",
        "without": "Sources cannot be captured; they can only be added by hand.",
        "openDefault": "flip-fetch, which ships with flip",
        "required": False,
        "soft": False,
        "fix": "flip config init",
    },
    {
        "id": "research.find",
        "title": "Find leads",
        "purpose": "Turns a question into candidate sources and leads to follow.",
        "filledBy": "flip config [research] find",
        "check": "flip config show lists a research find command, and its program exists",
        "without": "flip find and the leads tray have nothing to search with.",
        "openDefault": "the flip-research package",
        "required": False,
        "soft": False,
        "fix": """[research]
find = "flip-research find {query}\"""",
    },
    {
        "id": "research.ask",
        "title": "Ask for a cited answer",
        "purpose": "Answers a question from fetched sources, with citations.",
        "filledBy": "flip config [research] ask",
        "check": "flip config show lists a research ask command, and its program exists",
        "without": "flip ask cannot draw a cited first answer; answers must be built by hand.",
        "openDefault": "the flip-research package",
        "required": False,
        "soft": False,
        "fix": """[research]
ask = "flip-research ask {query}\"""",
    },
    {
        "id": "data",
        "title": "Datasets",
        "purpose": "Acquires a dataset and pins the exact release that was used.",
        "filledBy": "the pallet CLI",
        "check": "pallet --version",
        "without": "Datasets are captured as ordinary sources, with no release pin.",
        "openDefault": "pallet with its CSV and URL adapter",
        "required": False,
        "soft": True,
        "fix": "install the pallet CLI, then: pallet --version",
    },
    {
        "id": "figures",
        "title": "Charts",
        "purpose": "Recommends a chart for a dataset and renders it.",
        "filledBy": "the vizier CLI, with its show command",
        "check": "vizier --version (or --help), and vizier show --help",
        "without": "The Visuals tab still shows notebook figures but gives no chart suggestions.",
        "openDefault": "vizier with its built-in d3 renderer",
        "required": False,
        "soft": True,
        "fix": "install or update the vizier CLI, then: vizier show --help",
    },
    {
        "id": "map",
        "title": "External map canvas",
        "purpose": "Opens the story map on an outside canvas for freehand work.",
        "filledBy": "the toucan CLI",
        "check": "toucan --version",
        "without": "Nothing: the built-in map needs no tool.",
        "openDefault": "the built-in map",
        "required": False,
        "soft": True,
        "fix": "install the toucan CLI, then: toucan --version",
    },
    {
        "id": "publish",
        "title": "Publishing",
        "purpose": "Sends a finished package to wherever it will be read.",
        "filledBy": "STRINGER_PUBLISH_COMMAND, a command with {dir}",
        "check": "the variable, if set, contains {dir} and starts with a program that exists",
        "without": "Nothing: a finished package is written to a plain directory.",
        "openDefault": "a plain directory",
        "required": False,
        "soft": True,
        "fix": "export STRINGER_PUBLISH_COMMAND=\"your-host-upload {dir}\"",
    },
]
STARTER_CONFIG = """# Starter flip config for the open defaults. Merge into $FLIP_HOME/config.toml
# (`flip config init` writes the [fetchers] part for you).

[fetchers]
web = "flip-fetch {url} {dest}"

[research]
find = "flip-research find {query}"
ask = "flip-research ask {query}"
"""


def role_by_id(id: Any) -> dict[str, Any] | None:
    return next((r for r in ROLES if r["id"] == id), None)


_VERSION = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?", re.ASCII)


def _number(digits: str) -> int | float:
    """``Number(digits)``: exact up to 2**53, then the double JavaScript would print."""
    n = int(digits)
    if n <= 2**53:
        return n
    f = float(digits)
    if f >= 1e21:  # JavaScript prints these in exponent form, so they stay floats
        return f
    return int(Decimal(repr(f)))


def parse_version(text: Any = None) -> list[int | float] | None:
    m = _VERSION.search(js_str(coalesce(text, "")))
    if not m:
        return None
    return [_number(m.group(1)), _number(m.group(2)), _number(m.group(3) if m.group(3) is not None else "0")]


def version_at_least(have: list[Any], want: list[Any]) -> bool:
    def part(v: list[Any], i: int) -> Any:
        return v[i] if i < len(v) and v[i] is not None else 0

    for i in range(3):
        if part(have, i) != part(want, i):
            return part(have, i) > part(want, i)
    return True


_HEAD = re.compile(r"\[([a-z_]+)\]" + WS_CLASS + r"*\Z", re.ASCII)
# JS `.` does not match \n, \r, \u2028 or \u2029.
_ROW = re.compile(WS_CLASS + "+(" + NOT_WS_CLASS + "+)" + WS_CLASS + "+(" + NOT_WS_CLASS + "[^\n\r\u2028\u2029]*)\\Z", re.ASCII)


def parse_config_show(text: Any = None) -> dict[str, dict[str, str]]:
    """Parse `flip config show`: `[lane]` headers, indented `name  command` rows."""
    out: dict[str, dict[str, str]] = {}
    section: str | None = None
    for line in js_str(coalesce(text, "")).split("\n"):
        head = _HEAD.match(line)
        if head:
            section = head.group(1)
            # In JavaScript out["__proto__"] = {} sets the prototype, not a key: rows under it
            # land nowhere visible. Keep them in a scratch dict to match.
            out[section] = {}
            continue
        row = _ROW.match(line)
        if row and section:
            if row.group(1) != "__proto__":  # assigning a string to __proto__ is a no-op
                out[section][row.group(1)] = js_trim(row.group(2))
        elif line and not re.match(WS_CLASS, line):
            section = None
    return {k: js_key_order(v) for k, v in out.items() if k != "__proto__"}
