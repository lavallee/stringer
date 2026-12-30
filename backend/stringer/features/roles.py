"""roles: which plug points are filled on this machine. Checked at start and when asked, never
per request.

  GET  /api/roles                  {checkedAt, states, checking}: the last check
  POST /api/commands/roles-check   run the check again and answer with the same shape
  desk(ctx, services)              the same object, under ``features.roles`` in GET /api/desk
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from ..agent import llm_api
from ..roles import check_roles
from ..store import now_iso

Check = Callable[[], Awaitable[list[dict[str, Any]]]]


class RoleChecks:
    """The cached result. Concurrent asks share one run; a failed run keeps the last result."""

    def __init__(self, check: Check) -> None:
        self.check = check
        self.checked_at: str | None = None
        self.states: list[dict[str, Any]] | None = None
        self.checking: asyncio.Future[Any] | None = None

    async def recheck(self, check: Check | None = None) -> dict[str, Any]:
        if self.checking is None:
            self.checking = asyncio.ensure_future(self._run(check or self.check))
        return await asyncio.shield(self.checking)

    async def _run(self, check: Check) -> dict[str, Any]:
        try:
            states = await check()
        except Exception:  # noqa: BLE001 - the check never takes the desk down
            pass
        else:
            self.checked_at, self.states = now_iso(), states
        finally:
            self.checking = None
        return self.desk()

    def desk(self) -> dict[str, Any]:
        return {"checkedAt": self.checked_at, "states": self.states, "checking": self.checking is not None}


def _checks(services: Any) -> RoleChecks:
    found = getattr(services, "role_checks", None)
    if found is None:
        env = services.settings.environ
        found = RoleChecks(lambda: check_roles(env=env))
        services.role_checks = found
    return found


def _llm_summary(env: dict[str, str]) -> dict[str, Any]:
    provider = llm_api.detect_provider(env)
    return {
        "provider": provider or "codex-only",
        "preferExternal": llm_api.prefer_external(env),
        "workloadHeader": (env.get("STRINGER_LLM_WORKLOAD_HEADER") or "X-Somm-Workload").strip(),
    }


def desk(ctx: Any, services: Any) -> dict[str, Any]:
    return {**_checks(services).desk(), "llm": _llm_summary(services.settings.environ)}


def register(admin: Any, services: Any) -> None:
    checks = _checks(services)
    @admin.on_startup
    async def check_at_start() -> None:
        if checks.checking is None:
            checks.checking = asyncio.ensure_future(checks._run(checks.check))  # in the background

    @admin.on_shutdown
    async def stop_checking() -> None:
        task = checks.checking
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutting down; its end is all that matters
                pass

    @admin.read("/roles")
    def roles(ctx: Any) -> dict[str, Any]:
        return {**checks.desk(), "llm": _llm_summary(services.settings.environ)}

    @admin.command("roles-check")
    async def roles_check(ctx: Any, body: dict[str, Any]) -> dict[str, Any]:
        return {**(await checks.recheck()), "llm": _llm_summary(services.settings.environ)}
