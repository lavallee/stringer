"""The assignment runs' registry: where each run stands, kept on disk so it survives a
restart (``<config>/agent/runs.json``).

The first version held runs in memory only, so a restart forgot them and their transcripts. Here
each run's record (its spec, state, last report and error, and its place in line) is written on
every change. When a new server reads the file, a run that was waiting or working is no longer
either: it is recorded as ``stopped`` with the reason, and listed in ``Runner.recovered`` so the
board can close its own record of the run. Its conversation (``threads.json``, key
``<notebook path>#<run id>``) and its transcript are kept, so a follow-up resumes it.

The scheduling itself (``start_run``, the cap, ``say_run``, ``stop_run``) is on ``Runner``.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any

STATES = ("waiting", "running", "reported", "stopped", "failed")
LIVE = ("waiting", "running")
RUN_ID = re.compile(r"^[A-Za-z0-9-]+$")
CUT_OFF = "The run was cut off when the server restarted."
SHUT_DOWN = "The server shut down while the agent was working."


class RunRefused(Exception):
    """A run request that cannot be met as asked; ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass
class Run:
    slug: str
    id: str
    spec: dict[str, Any]
    state: str = "waiting"
    report: str | None = None
    error: str | None = None
    order: int = 0
    stopping: bool = field(default=False, compare=False)
    interrupted: bool = field(default=False, compare=False)

    @property
    def key(self) -> str:
        return f"{self.slug}#{self.id}"

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "state": self.state, "report": self.report, "error": self.error}

    def record(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("stopping")
        d.pop("interrupted")
        return d


class RunStore:
    def __init__(self, path: str) -> None:
        self.path = path

    def load(self) -> dict[str, Run]:
        try:
            with open(self.path, encoding="utf-8") as handle:
                raw = json.load(handle)
        except (FileNotFoundError, ValueError):
            return {}
        out: dict[str, Run] = {}
        for key, r in (raw or {}).items():
            if not isinstance(r, dict) or not isinstance(r.get("spec"), dict):
                continue
            try:
                run = Run(slug=str(r["slug"]), id=str(r["id"]), spec=r["spec"], state=str(r.get("state") or "stopped"),
                          report=r.get("report"), error=r.get("error"), order=int(r.get("order") or 0))
            except (KeyError, TypeError, ValueError):
                continue
            out[key] = run
        return out

    def save(self, runs: dict[str, Run]) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({k: r.record() for k, r in runs.items()}, handle, indent=2, ensure_ascii=False)
        os.replace(temp, self.path)
