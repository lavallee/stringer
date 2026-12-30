"""stringer's server on ``wheelhouse.Admin``: the desk, each notebook's resources, its event
stream, and the commands that change a notebook or steer its agent.

    uvicorn stringer.app:app --app-dir backend --workers 1 --timeout-graceful-shutdown 3

(one worker, see below; without the shutdown timeout a browser tab holding the event stream
open blocks shutdown for good)

The routes are registered by modules, each with ``register(admin, services)``:
``core_routes.py`` (the desk, a notebook's reads and event stream, ``act``, ``notebook-open``,
``standing-rewrite``, jobs), ``agent/routes.py`` (the agent commands) and every module in
``features/``. Their docstrings list what each serves. Every command except ``act`` needs a
role (``authz.guard_commands``, applied here before anything registers); reads are open to
anyone the gate lets in.

Agent events on the notebook's stream keep the first version's shapes ({"type": "user" | "turn" |
"item" | "plan" | "approval" | "approved" | "error", ..., "at", "seq"}), each with
``id: <seq>``; streaming deltas ("delta", "reasoning", "output") carry no ``seq`` and no ``id``.
A comment line (``: keep-alive``) is sent after 20 seconds of quiet. A client resumes with the
``Last-Event-ID`` header ``EventSource`` sends on its own, or ``?after=<seq>``; the events after
that one are replayed from the conversation's log, so nothing is lost or repeated.

One worker. The idempotency memory, the hubs, the agent's child process, the transcripts'
sequence numbers, the jobs and the write locks are all state in this process. Two workers
would each have their own and disagree, so the server takes an exclusive lock on its config
directory at startup and refuses to start if another process holds it (a second worker, or a
second server pointed at the same ``STRINGER_CONFIG``).

Settings: ``STRINGER_DESK``, ``STRINGER_CONFIG``, ``STRINGER_FLIP`` (``settings.py``),
``STRINGER_ADMIN_MODE=dev`` for wheelhouse's development identity (it holds every role), and
the groups in ``authz.py`` (``STRINGER_GROUPS``, ``STRINGER_REPORTER_GROUPS``,
``STRINGER_EDITOR_GROUPS``).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from wheelhouse import Admin

from . import core_routes, identity
from .agent.codex import Spawn
from .agent.prompts import desk_brief
from .agent.runner import Runner
from .authz import RoleTable, guard_commands
from .features import pictures, register_all
from .flip import Flip
from .hub import Hubs
from .jobs import Jobs
from .services import KEEPALIVE_SECONDS, Services
from .settings import Settings

APP_ID = "stringer"
WEB_DIR = Path(__file__).resolve().parents[2] / "web"


def create_app(settings: Settings | None = None, *, spawn: Spawn | None = None, dev: bool | None = None,
               watch: bool = True, debounce: float | None = None, web_dir: Path | None = None,
               keepalive: float = KEEPALIVE_SECONDS) -> Any:
    settings = settings or Settings.from_env()
    table = RoleTable.from_env(settings.environ)
    auth = identity.configure(settings)  # proxy headers, or stringer's own sign-in links (the default)
    admin = Admin(app=APP_ID, web_dir=web_dir or WEB_DIR, allowed_groups=table.allowed, dev=dev, **auth["admin"])
    flip = Flip(settings.flip, settings.environ)
    hubs = Hubs(settings.desk, flip, watch=watch, pictures=pictures(), config_dir=settings.config_dir,
                auto_standing=settings.environ.get("STRINGER_AUTO_SYNOPSIS") == "1",
                **({"debounce": debounce} if debounce is not None else {}))

    async def brief(slug: str) -> str | None:
        hub = hubs.peek(slug)
        if hub is None:
            return None
        await hub.ensure()
        return desk_brief(hub.picture)

    async def turn_ended(key: str, status: Any) -> None:
        # When the agent finishes a piece of work, the picture is rebuilt from what the notebook
        # now holds, and the synopsis rewritten if that moved it and the owner has turned that on.
        hub = hubs.peek(key.split("#")[0])
        if hub is not None:
            await hub.refresh()
            hub.restand_soon()

    runner = Runner(state_dir=settings.config_dir, notebook_of=hubs.notebook_of, publish=hubs.publish,
                    brief=brief, on_turn_end=turn_ended, spawn=spawn, environ=settings.environ)
    services = Services(settings, flip, hubs, runner, keepalive, roles=table, dev=admin.dev, jobs=Jobs(hubs.publish))
    hubs.ask = services.ask

    @admin.on_startup
    async def started() -> None:
        await services.startup()

    @admin.on_shutdown
    async def stopping() -> None:
        await services.shutdown()

    identity.install(admin, services, auth)  # sign-in routes; membership on every notebook route below
    guard_commands(admin, services.person)  # before anything registers a command
    core_routes.register(admin, services)
    register_all(admin, services)

    asgi = admin.asgi()
    asgi.services = services  # type: ignore[attr-defined]
    return asgi


def __getattr__(name: str) -> Any:
    # `uvicorn stringer.app:app` reads this. Built on first use, so importing the module
    # (as the tests do) reads no environment and opens no desk.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
