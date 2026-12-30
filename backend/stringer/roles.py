"""Checks which roles (``logic/roles.py``) are filled on this machine. Never raises, never calls
anything that spends money or reaches the network: only ``--version``, ``--help`` and
``login status`` style probes, plus a look at whether a configured command's program exists.

The runner and the program lookup are injectable, so tests can fake a machine.
"""
from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from .logic.roles import FLIP_MIN, ROLES, parse_config_show, parse_version, version_at_least
from .store import js_string

TIMEOUT = 8.0

Result = dict[str, Any]
Run = Callable[..., Awaitable[Result | None]]


async def run(cmd: str, args: list[str] | None = None, *, env: Mapping[str, str] | None = None,
              timeout: float = TIMEOUT) -> Result:
    """The default runner: ``{ok, code, stdout, stderr, missing}``, never raising."""
    environ = {**(os.environ if env is None else env), "NO_COLOR": "1"}
    try:
        proc = await asyncio.create_subprocess_exec(cmd, *(args or []), env=environ, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        return {"ok": False, "code": None, "stdout": "", "stderr": "", "missing": True}
    except OSError as error:  # not executable, a directory: there, but it does not run
        return {"ok": False, "code": None, "stdout": "", "stderr": str(error.strerror or error), "missing": False}
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        out, err = await proc.communicate()
        return {"ok": False, "code": None, "stdout": out.decode(errors="replace"), "stderr": err.decode(errors="replace"),
                "missing": False}
    stdout, stderr = out.decode(errors="replace"), err.decode(errors="replace")
    if proc.returncode == 0:
        return {"ok": True, "code": 0, "stdout": stdout, "stderr": stderr, "missing": False}
    code = proc.returncode if proc.returncode and proc.returncode > 0 else None  # a signal has no exit code
    return {"ok": False, "code": code, "stdout": stdout, "stderr": stderr, "missing": False}


def on_path(program: str, env: Mapping[str, str] | None = None) -> bool:
    """Is this program reachable? A path is tested directly, a bare name through PATH."""
    if not program:
        return False
    environ = os.environ if env is None else env
    dirs = [""] if "/" in program else str(environ.get("PATH", "")).split(os.pathsep)
    return any(os.access(os.path.join(d, program) if d else program, os.X_OK) for d in dirs)


_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_WS = "\t\n\v\f\r    -     　﻿"
_SPLIT = re.compile(f"[{_WS}]+")
_TRIM = re.compile(f"^[{_WS}]+|[{_WS}]+$")


def _trim(s: str) -> str:
    return _TRIM.sub("", s)


def program_of(command: Any) -> str:
    """The program a configured command line starts with, skipping VAR=value prefixes."""
    tokens = _SPLIT.split(_trim("" if command is None else js_string(command)))
    return next((t for t in tokens if not _ASSIGN.match(t)), "")


def _text(s: Any) -> str:
    return "" if s is None else js_string(s)


def _first_line(s: Any) -> str:
    return _trim(_text(s)).split("\n")[0][:200]


def _line_with(s: Any, pattern: re.Pattern[str]) -> str:
    """Shims and wrappers can print banners; pick the line that says what we asked for."""
    line = next((line for line in _text(s).split("\n") if pattern.search(line)), None)
    return _first_line(s) if line is None else _trim(line)[:200]


def _last_line(s: Any) -> str:
    return _trim(_text(s)).split("\n")[-1][:200]


_VERSIONISH = re.compile(r"\d+\.\d+", re.ASCII)


def _dotted(v: list[Any]) -> str:
    return ".".join(js_string(x) for x in v)


def _vizier_command(env: Mapping[str, str]) -> list[str]:
    from .logic.figures import vizier_command
    return vizier_command(dict(env))


async def check_roles(*, env: Mapping[str, str] | None = None, run: Run | None = None,
                      which: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
    """One entry per role: ``{id, state, detail, fix, title, required, purpose, without}`` with
    state ``ready``, ``missing``, ``broken`` or ``optional-missing``."""
    environ: Mapping[str, str] = os.environ if env is None else env
    execute: Run = run or globals()["run"]
    found = which or (lambda program: on_path(program, environ))

    async def safe(cmd: str, args: list[str]) -> Result:
        try:
            got = await execute(cmd, args, env=environ, timeout=TIMEOUT)
        except Exception as error:  # noqa: BLE001
            return {"ok": False, "missing": False, "code": None, "stdout": "", "stderr": str(error)}
        return got if got is not None else {"ok": False, "missing": True, "stdout": "", "stderr": ""}

    by = {r["id"]: r for r in ROLES}

    def state(role: dict[str, Any], st: str, detail: str, fix: str | None = None) -> dict[str, Any]:
        return {"id": role["id"], "state": st, "detail": detail, "fix": "" if st == "ready" else (role["fix"] if fix is None else fix)}

    def absent(role: dict[str, Any]) -> str:
        return "optional-missing" if role.get("soft") else "missing"

    flip_bin = environ.get("STRINGER_FLIP") or "flip"
    out: dict[str, dict[str, Any]] = {}

    # flip, and the config it reports
    fv = await safe(flip_bin, ["--version"])
    config: dict[str, Any] | None = None
    if fv.get("missing"):
        out["flip"] = state(by["flip"], "missing", f"{flip_bin} is not installed or not on PATH.")
    elif not fv.get("ok"):
        out["flip"] = state(by["flip"], "broken", f"{flip_bin} --version failed: {_first_line(fv.get('stderr') or fv.get('stdout'))}")
    else:
        v = parse_version(fv.get("stdout"))
        if not v:
            out["flip"] = state(by["flip"], "broken", f'Could not read a version from "{_first_line(fv.get("stdout"))}".')
        elif not version_at_least(v, FLIP_MIN):
            out["flip"] = state(by["flip"], "broken", f"flip {_dotted(v)} is older than the {_dotted(FLIP_MIN)} stringer needs.",
                                "upgrade flip to 0.26 or later, then: flip --version")
        else:
            out["flip"] = state(by["flip"], "ready", f"flip {_dotted(v)}")
        cs = await safe(flip_bin, ["config", "show"])
        config = parse_config_show(cs.get("stdout")) if cs.get("ok") else {"_error": _first_line(cs.get("stderr") or cs.get("stdout"))}

    # the flip-configured roles
    def configured(role: dict[str, Any], section: str, key: str | None = None) -> dict[str, Any]:
        if config is None:
            return state(role, "broken", "Cannot tell: flip is not working.", by["flip"]["fix"])
        if config.get("_error"):
            return state(role, absent(role), f"No flip config: {config['_error']}")
        lanes = [(k, c) for k, c in (config.get(section) or {}).items() if not key or k == key]
        if not lanes:
            return state(role, absent(role), f"No [{section}] {key} in the flip config." if key else f"No [{section}] lanes in the flip config.")
        gone = [(k, c) for k, c in lanes if not found(program_of(c))]
        if len(gone) == len(lanes):
            missing = ", ".join(dict.fromkeys(program_of(c) for _, c in gone))
            return state(role, "broken", f"Configured, but {missing} was not found.")
        note = f" ({', '.join(k for k, _ in gone)} not found)" if gone else ""
        return state(role, "ready", f"{len(lanes)} lane{'' if len(lanes) == 1 else 's'}: {', '.join(k for k, _ in lanes)}{note}")

    out["capture"] = configured(by["capture"], "fetchers")
    out["research.find"] = configured(by["research.find"], "research", "find")
    out["research.ask"] = configured(by["research.ask"], "research", "ask")

    # agent
    cv = await safe("codex", ["--version"])
    if cv.get("missing"):
        out["agent"] = state(by["agent"], "missing", "The Codex CLI is not installed.")
    elif not cv.get("ok"):
        out["agent"] = state(by["agent"], "broken", f"codex --version failed: {_first_line(cv.get('stderr') or cv.get('stdout'))}")
    else:
        ls = await safe("codex", ["login", "status"])
        said = _last_line(ls.get("stdout") or ls.get("stderr"))
        version = _line_with(cv.get("stdout"), _VERSIONISH)
        out["agent"] = (state(by["agent"], "ready", f"{version}; {said or 'signed in'}") if ls.get("ok") else
                        state(by["agent"], "broken", f"Installed ({version}) but not signed in{f': {said}' if said else ''}.", "codex login"))

    # companion CLIs: data, figures, map
    async def cli(role: dict[str, Any], binary: str, extra: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
                  pre: list[str] | None = None) -> dict[str, Any]:
        pre = pre or []
        r = await safe(binary, [*pre, "--version"])
        if r.get("missing"):
            return state(role, absent(role), f"{binary} is not installed.")
        version = _line_with(r.get("stdout"), _VERSIONISH) if r.get("ok") else ""
        if not r.get("ok"):
            # some CLIs have no --version flag; a working --help still shows the tool is there
            r = await safe(binary, [*pre, "--help"])
            if not r.get("ok"):
                return state(role, "broken", f"{binary} is installed but does not run: {_first_line(r.get('stderr') or r.get('stdout'))}")
            version = f"{binary} (no --version flag)"
        return await extra(version) if extra else state(role, "ready", version)

    out["data"] = await cli(by["data"], "pallet")
    out["map"] = await cli(by["map"], "toucan")
    # STRINGER_VIZIER is a command line (default `vizier`), as the figures feature runs it.
    vizier, *vizier_pre = _vizier_command(environ)

    async def figures(version: str) -> dict[str, Any]:
        show = await safe(vizier, [*vizier_pre, "show", "--help"])
        if show.get("ok"):
            return state(by["figures"], "ready", f"{version}; show available")
        return state(by["figures"], "optional-missing", f"{version} has no show command yet, so there are no chart suggestions.")

    out["figures"] = await cli(by["figures"], vizier, figures, vizier_pre)

    # publish
    pc = environ.get("STRINGER_PUBLISH_COMMAND")
    if not pc:
        out["publish"] = state(by["publish"], "ready", "Writes the package to a plain directory.")
    elif "{dir}" not in pc:
        out["publish"] = state(by["publish"], "broken", "STRINGER_PUBLISH_COMMAND has no {dir} to put the package path in.")
    elif not found(program_of(pc)):
        out["publish"] = state(by["publish"], "broken", f"STRINGER_PUBLISH_COMMAND runs {program_of(pc)}, which was not found.")
    else:
        out["publish"] = state(by["publish"], "ready", f"Publishes with {program_of(pc)}.")

    return [{**out[r["id"]], "title": r["title"], "required": r["required"], "purpose": r["purpose"], "without": r["without"]}
            for r in ROLES]


def doctor_fails(states: list[dict[str, Any]]) -> bool:
    """True when a required role is missing or broken."""
    return any(s.get("required") and s.get("state") in ("missing", "broken") for s in states)
