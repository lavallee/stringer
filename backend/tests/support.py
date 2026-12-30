"""Shared helpers for the server's tests: a scratch desk with one notebook driven by the fake
flip, a fake app-server spawner, and a real uvicorn server for event-stream tests."""
from __future__ import annotations

import asyncio
import json
import os
import socket
import stat
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

FAKES = Path(__file__).resolve().parent / "fakes"
SLUG = "pipes"


def fake_flip_binary(where: Path) -> str:
    """An executable that runs the fake flip with this interpreter."""
    path = where / "flip"
    path.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(FAKES / 'fake_flip.py')!r}\n"
                    f"runpy.run_path(sys.argv[0], run_name='__main__')\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def make_notebook(desk: Path, slug: str = SLUG, title: str = "Pipes") -> Path:
    root = desk / slug
    root.mkdir(parents=True)
    (root / "index.md").write_text(f"---\nflip: '0.9'\nslug: {slug}\ntitle: {title}\nkind: pursuit\nupdated: '2026-11-20'\n---\n\n# {title}\n")
    (root / "state.json").write_text(json.dumps({"title": title, "claims": [], "events": []}))
    return root


def calls(root: Path) -> list[dict]:
    path = root / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().rpartition("\n")[0].splitlines()] if path.exists() else []


def environ(tmp: Path, desk: Path, flip: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
    flip_home = tmp / "flip-home-real"
    flip_home.mkdir(exist_ok=True)
    # Tests sign in with proxy headers; a server run by hand defaults to its own sign-in links.
    env.update(STRINGER_AUTH="proxy", STRINGER_DESK=str(desk), STRINGER_CONFIG=str(tmp / "config"), STRINGER_FLIP=flip,
               FLIP_HOME=str(flip_home), FAKE_CODEX_LOG=str(tmp / "codex.jsonl"), HOME=str(tmp / "home"))
    return env


def codex_spawner(extra: dict[str, str] | None = None):
    async def spawn(env: dict[str, str]):
        return await asyncio.create_subprocess_exec(
            sys.executable, str(FAKES / "fake_codex.py"), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env={**env, **(extra or {})})
    return spawn


def codex_calls(tmp: Path) -> list[dict]:
    path = tmp / "codex.jsonl"
    return [json.loads(line) for line in path.read_text().rpartition("\n")[0].splitlines()] if path.exists() else []


class Scratch:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.root = make_notebook(self.desk)
        self.flip = fake_flip_binary(tmp)
        self.env = environ(tmp, self.desk, self.flip)

    def settings(self):
        from stringer.settings import Settings
        return Settings.from_env(self.env)


@pytest.fixture
def scratch(tmp_path: Path) -> Scratch:
    return Scratch(tmp_path)


def guard_headers(csrf: str, key: str | None = None) -> dict[str, str]:
    return {"X-Requested-With": "stringer-admin", "X-CSRF-Token": csrf, "Idempotency-Key": key or uuid.uuid4().hex}


class LiveServer:
    """The app under a real uvicorn on a free port, in a thread: streams need a real socket."""

    def __init__(self, app) -> None:
        import uvicorn
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning", lifespan="on"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> LiveServer:
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline or not self.thread.is_alive():
                raise RuntimeError("the server did not start")
            time.sleep(0.02)
        return self

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(10)


def read_events(response, until, timeout: float = 10.0) -> list[dict]:
    """Parse SSE from an httpx streaming response until ``until(events)`` holds."""
    events: list[dict] = []
    if not hasattr(response, "_sse_lines"):
        response._sse_lines, response._sse_current = response.iter_lines(), {}
    current: dict = response._sse_current
    deadline = time.time() + timeout
    for line in response._sse_lines:
        if time.time() > deadline:
            raise AssertionError(f"timed out; saw {events}")
        if line.startswith(":"):
            events.append({"comment": line[1:].strip()})
        elif line.startswith("id: "):
            current["id"] = line[4:]
        elif line.startswith("data: "):
            current["data"] = json.loads(line[6:])
        elif line == "" and current:
            events.append(dict(current))
            current.clear()
        if until(events):
            return events
    raise AssertionError(f"stream ended; saw {events}")
