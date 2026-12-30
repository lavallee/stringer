"""The commands that steer a notebook's desk conversation. Its events reach the browser on
the notebook's event stream (``app.py``). They replace the first version's socket messages:

  agent-send       {slug, text, mode?, label?}   a message; mid-turn it steers the turn
  agent-queue      {slug, text, mode?, label?}   held until the current turn completes
  agent-unqueue    {slug, index}                 drop a held message
  agent-new        {slug}                        start the conversation over
  agent-interrupt  {slug}                        stop the turn in progress
  agent-approve    {slug, key, decision}         "accept", or anything else to decline

Each answers ``{ok, busy}`` (``agent-queue`` adds ``queued``). The run commands
(``board-start``, ``board-stop``, ``board-say``) are the board feature's; they call
``Runner.start_run``, ``stop_run`` and ``say_run``.
"""
from __future__ import annotations

from typing import Any

from wheelhouse.admin import Context

from .codex import RpcError


def _text(admin: Any, body: dict[str, Any]) -> tuple[str, str | None, str | None]:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise admin.Invalid("Say something to the agent.")
    mode = body.get("mode") if isinstance(body.get("mode"), str) else None
    label = body.get("label") if isinstance(body.get("label"), str) else None
    return text, mode, label


def register(admin: Any, services: Any) -> None:
    runner = services.runner

    def answer(slug: str, **extra: Any) -> dict[str, Any]:
        return {"ok": True, "busy": runner.busy(slug), **extra}

    async def delivered(slug: str, sending: Any) -> None:
        try:
            await sending
        except (RpcError, LookupError) as error:
            runner.emit(slug, {"type": "error", "message": str(error)})
            raise admin.AdminError(str(error), 502) from None

    @admin.command("agent-send")
    async def agent_send(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        text, mode, label = _text(admin, body)
        await delivered(hub.slug, runner.enqueue(hub.slug, text, mode, label))
        return answer(hub.slug)

    @admin.command("agent-queue")
    async def agent_queue(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        text, mode, label = _text(admin, body)
        await delivered(hub.slug, runner.hold(hub.slug, text, mode, label))
        return answer(hub.slug, queued=runner.queued(hub.slug))

    @admin.command("agent-unqueue")
    async def agent_unqueue(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        index = body.get("index")
        if not isinstance(index, int) or isinstance(index, bool):
            raise admin.Invalid("Name the held message by its place in the queue (index).")
        runner.unhold(hub.slug, index)
        return answer(hub.slug, queued=runner.queued(hub.slug))

    @admin.command("agent-new")
    async def agent_new(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        await runner.reset(hub.slug)
        return answer(hub.slug)

    @admin.command("agent-interrupt")
    async def agent_interrupt(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        await runner.interrupt(hub.slug)
        return answer(hub.slug)

    @admin.command("agent-approve")
    async def agent_approve(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        key = body.get("key")
        if not isinstance(key, str):
            raise admin.Invalid("Name the approval (key).")
        if not await runner.answer(key, "accept" if body.get("decision") == "accept" else "decline", hub.slug):
            raise admin.NotFound("That request is no longer waiting for an answer.")
        return answer(hub.slug)
