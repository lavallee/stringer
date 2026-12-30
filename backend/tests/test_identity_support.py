"""Support for the identity and people tests (no tests here): a scratch desk with two notebooks,
and the app as ``app.create_app`` builds it (identity wired in). ``served_app`` is the same, for a real server process
(``uvicorn --factory test_identity_support:served_app``)."""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

FAKES = Path(__file__).resolve().parent / "fakes"
GUARD = {"X-Requested-With": "stringer-admin"}


def notebook_state(slug: str) -> dict[str, Any]:
    return {"title": slug, "notebook": {"title": slug, "kind": "pursuit"},
            "sources": [{"id": "A1", "title": "A source", "grade": "B", "read_by": [{"actor": "human:ana-ruiz", "ts": "2026-01-02T00:00:00Z"}]}],
            "claims": [{"id": "C1", "text": "A claim", "status": "asserted", "sources": ["A1"]}],
            "questions": [{"id": "Q1", "text": "q", "status": "open"}], "passed": [], "leads": [], "directives": [], "log": [],
            "events": [{"ts": "2026-01-01T00:00:00Z", "actor": "human:ana-ruiz", "op": "question.add", "id": "Q1", "text": "q"}]}


class PeopleDesk:
    """A scratch desk (``open-nb`` and ``closed-nb``) on the core fake flip, with its own config."""

    def __init__(self, tmp: Path, **env: str) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.config = tmp / "config"
        for slug in ("open-nb", "closed-nb"):
            root = self.desk / slug
            root.mkdir(parents=True)
            (root / "index.md").write_text(f"---\nflip: '0.9'\nslug: {slug}\ntitle: {slug}\nkind: pursuit\n---\n\n# {slug}\n")
            (root / "state.json").write_text(json.dumps(notebook_state(slug)))
        self.flip = tmp / "flip"
        self.flip.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(FAKES / 'fake_flip_core.py')!r}\n"
                             "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        self.flip.chmod(self.flip.stat().st_mode | stat.S_IXUSR)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**base, "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(self.config), "STRINGER_FLIP": str(self.flip),
                    "STRINGER_ACTOR": "human:owner", "HOME": str(tmp / "home"), "FLIP_HOME": str(tmp / "flip-home"), **env}

    def settings(self):
        from stringer.settings import Settings
        return Settings.from_env(self.env)

    def owner_token(self) -> str:
        """Make the owner's secret before the server starts (it then prints nothing)."""
        from stringer.identity import Owner
        token = Owner(str(self.config)).ensure()
        assert token is not None, "the owner secret already exists"
        return token

    def app(self, *, dev: bool = False):
        app = make_app(self.settings(), dev=dev, watch=False)
        return app


async def _no_checks() -> list:
    return []


def make_app(settings: Any, **kw: Any) -> Any:
    """``create_app`` applies the identity lines itself now; this only quiets the role checks."""
    import stringer.app as app_module

    app = app_module.create_app(settings, **kw)
    from stringer.features.roles import _checks
    _checks(app.services).check = _no_checks
    return app


def served_app() -> Any:
    """For a real server process: the environment's settings, the identity lines applied."""
    from stringer.settings import Settings
    return make_app(Settings.from_env(), watch=False)


def session(client: Any, headers: dict[str, str] | None = None) -> str:
    return client.get("/api/session", headers=headers or {}).json()["csrf"]
