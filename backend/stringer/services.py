"""What every route needs: the settings, flip, the notebooks' hubs, the agent runner, the role
table and the job runner.

Built once in ``app.create_app`` and handed to each ``register(admin, services)``.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

from .agent import llm_api
from .agent.runner import Runner
from .authz import Person, RoleTable
from .flip import Flip, FlipError
from .hub import Hub, Hubs, NoNotebook
from .jobs import Jobs
from .settings import Settings

log = logging.getLogger("stringer")

KEEPALIVE_SECONDS = 20.0


@dataclass
class Services:
    settings: Settings
    flip: Flip
    hubs: Hubs
    runner: Runner
    keepalive: float = KEEPALIVE_SECONDS
    roles: RoleTable = field(default_factory=lambda: RoleTable.from_env({}))
    dev: bool = False
    jobs: Jobs = field(default_factory=Jobs)
    _lock_fd: int | None = None
    _cache: dict[str, Any] = field(default_factory=dict)

    async def startup(self) -> None:
        workers = self.settings.environ.get("WEB_CONCURRENCY", "").strip()
        if workers and workers != "1":
            raise RuntimeError("stringer runs as one worker; unset WEB_CONCURRENCY or set it to 1.")
        os.makedirs(self.settings.desk, exist_ok=True)
        os.makedirs(self.settings.config_dir, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(self.settings.config_dir, "server.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise RuntimeError(f"Another stringer process holds {self.settings.config_dir}: run one worker, "
                               "and give each server its own STRINGER_CONFIG.") from None
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        self._lock_fd = fd
        self.hubs.start()
        log.info("stringer: desk %s, config %s", self.settings.desk, self.settings.config_dir)

    async def shutdown(self) -> None:
        await self.jobs.close()
        await self.runner.stop()
        await self.hubs.close()
        if self._lock_fd is not None:
            os.close(self._lock_fd)  # releases the lock
            self._lock_fd = None

    async def flip_facts(self) -> dict[str, Any]:
        """flip's version and kinds: asked once, kept for the life of the process."""
        if "kinds" not in self._cache:
            try:
                raw = json.loads(await self.flip.bare(["kind", "list", "--json"]))
                self._cache["kinds"] = [{"id": k.get("id"), "summary": k.get("summary"), "origin": k.get("origin"),
                                         "aka": k.get("aka") or []} for k in raw]
            except (FlipError, ValueError):
                return {"kinds": [], "flip": ""}
            try:
                self._cache["flip"] = (await self.flip.bare(["--version"])).strip()
            except FlipError:
                self._cache["flip"] = ""
        return {"kinds": self._cache["kinds"], "flip": self._cache["flip"]}

    async def kinds(self) -> list[dict[str, Any]]:
        """flip's kinds, or flip's own error: for a command that cannot go on without them."""
        facts = await self.flip_facts()
        if facts["kinds"]:
            return facts["kinds"]
        raw = json.loads(await self.flip.bare(["kind", "list", "--json"]))  # raises flip's message
        return [{"id": k.get("id"), "summary": k.get("summary"), "origin": k.get("origin"), "aka": k.get("aka") or []} for k in raw]

    async def ask(self, prompt: str, schema: dict[str, Any], *, cwd: str, timeout: float, workload: str = "stringer_ask") -> str:
        """The agent's one-shot answer, as text.

        Uses ``STRINGER_LLM_COMMAND`` or ``somm`` directly when explicitly selected; otherwise tries
        the Codex runner first and falls back to any configured ``somm`` or HTTP LLM provider.
        """
        if llm_api.prefer_external(self.settings.environ):
            return await llm_api.ask(prompt, schema, env=self.settings.environ, workload=workload, cwd=cwd, timeout=timeout)
        ask = getattr(self.runner, "ask", None)
        if ask is not None:
            try:
                return await ask(prompt, schema, cwd=cwd, timeout=timeout)
            except Exception:
                if not llm_api.configured(self.settings.environ):
                    raise
        if llm_api.configured(self.settings.environ):
            return await llm_api.ask(prompt, schema, env=self.settings.environ, workload=workload, cwd=cwd, timeout=timeout)
        raise RuntimeError("The agent is not available.")

    def person(self, ctx: Any) -> Person:
        """The person behind a request, with the roles their groups give them."""
        return Person(actor=ctx.actor, roles=self.roles.roles(ctx.groups, dev=self.dev),
                      name=getattr(ctx, "display_name", None))

    def open_hub(self, admin: Any, slug: Any) -> Hub:
        """The hub for a notebook named in a request, or the right refusal."""
        if not isinstance(slug, str) or not slug:
            raise admin.Invalid("Name the notebook (slug).")
        try:
            return self.hubs.get(slug)
        except NoNotebook as error:
            raise admin.NotFound(str(error)) from None
