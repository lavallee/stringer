"""Shared by the signals, audiences and map feature tests: a scratch desk driven by the core fake
flip (or the real flip), the app on Starlette's test client, and a command helper."""
from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.settings import Settings
from support import FAKES, SLUG, guard_headers, make_notebook


async def _no_checks():
    return []


def no_agent(*_a, **_k):
    return None


class Rig:
    """A scratch desk with one notebook (``pipes``) whose snapshot is ``state`` (fake flip)."""

    def __init__(self, tmp: Path, state: dict | None = None, *, real_flip: bool = False) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.root = make_notebook(self.desk)
        base = {"title": "Pipes", "claims": [], "events": [], "questions": []}
        (self.root / "state.json").write_text(json.dumps({**base, **(state or {})}))
        self.flip = tmp / "flip"
        self.flip.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(FAKES / 'fake_flip_core.py')!r}\n"
                             "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        self.flip.chmod(self.flip.stat().st_mode | stat.S_IXUSR)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**env, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(tmp / "config"),
                    "HOME": str(tmp / "home"), **({} if real_flip else {"STRINGER_FLIP": str(self.flip)})}
        if real_flip:
            self.env["FLIP_HOME"] = str(tmp / "flip-home")

    def app(self, *, ask=None, dev: bool = True):
        app = create_app(Settings.from_env(self.env), dev=dev, watch=False)
        app.services.runner.ask = ask  # the runner's one-shot ask; None: no agent
        app.services.role_checks.check = _no_checks
        return app

    def client(self, *, ask=None, dev: bool = True):
        return Cmd(self.app(ask=ask, dev=dev), dev=dev)

    def story(self, name: str, value) -> None:
        path = self.root / "story" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))

    def read_story(self, name: str):
        return json.loads((self.root / "story" / name).read_text())

    def rows(self, path: Path) -> list[dict]:
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


class Cmd:
    """The app, started, with a signed-in session: ``with rig.client() as c: c.post("name", {...})``."""

    def __init__(self, app, dev: bool = True) -> None:
        self.http = TestClient(app) if dev else TestClient(app, base_url="https://testserver")
        self.app = app
        self.dev = dev
        self.csrf = ""

    def __enter__(self) -> Cmd:
        self.http.__enter__()
        if self.dev:
            self.csrf = self.http.get("/api/session").json()["csrf"]
        return self

    def as_(self, who: dict):
        """Under the sign-in proxy: a ``send(name, body)`` for one person's headers."""
        csrf = self.http.get("/api/session", headers=who).json()["csrf"]
        return lambda name, body: self.http.post(f"/api/commands/{name}", json=body, headers={**guard_headers(csrf), **who})

    def __exit__(self, *exc) -> None:
        self.http.__exit__(*exc)

    def post(self, name: str, body: dict, headers: dict | None = None):
        return self.http.post(f"/api/commands/{name}", json=body, headers={**guard_headers(self.csrf), **(headers or {})})

    def get(self, path: str, **kw):
        return self.http.get(path, **kw)

    def wait_for(self, check, timeout: float = 10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            got = check()
            if got:
                return got
            time.sleep(0.02)
        raise AssertionError("timed out waiting")


def answer_with(raw):
    async def ask(prompt, schema, *, cwd, timeout):
        return json.dumps(raw)
    return ask


def failing_ask(message="no agent configured"):
    async def ask(prompt, schema, *, cwd, timeout):
        raise RuntimeError(message)
    return ask


__all__ = ["SLUG", "Cmd", "Rig", "answer_with", "failing_ask", "no_agent"]
