"""A JSON-RPC client for ``codex app-server`` over stdio: one child process, one reader task,
one future per request id.

Messages are one JSON object per line. A line with an ``id`` and no ``method`` answers one of
our calls; a line with a ``method`` and an ``id`` is a request from the server (an approval)
that we must answer with ``reply``; a line with a ``method`` and no ``id`` is a notification.

The child is made by ``spawn(env)``, which returns something shaped like an
``asyncio.subprocess.Process`` (``stdin.write``/``drain``, ``stdout.readline``, ``wait``,
``kill``, ``returncode``). Tests pass a spawner that starts a fake app-server.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger("stringer.codex")

LINE_LIMIT = 64 * 1024 * 1024  # a completed command item can carry a lot of output

Spawn = Callable[[dict[str, str]], Awaitable[Any]]
Handler = Callable[[dict[str, Any]], None]

UNAVAILABLE = ("The stringer needs the Codex CLI (https://github.com/openai/codex), signed in with `codex login`. "
               "The workbench itself works without it, and any terminal agent can work this notebook with flip.")


class RpcError(Exception):
    pass


async def spawn_codex(env: dict[str, str]) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(
        "codex", "app-server", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, env=env, limit=LINE_LIMIT,
    )


class AppServer:
    """``on_message(msg)`` gets every notification and server request; ``on_exit(code)`` is
    called once when the child goes away, after every pending call has failed."""

    def __init__(self, spawn: Spawn, env: Callable[[], dict[str, str]], *, on_message: Handler,
                 on_exit: Callable[[int | None], None], client_info: dict[str, Any]) -> None:
        self._spawn = spawn
        self._env = env
        self._on_message = on_message
        self._on_exit = on_exit
        self._client_info = client_info
        self.proc: Any = None
        self._ids = itertools.count(1)
        self._calls: dict[int, asyncio.Future[Any]] = {}
        self._ready: asyncio.Future[None] | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self.default_model: str | None = None
        self.user_agent: str | None = None

    @property
    def running(self) -> bool:
        return self.proc is not None

    async def start(self) -> None:
        """Start the child once and complete the handshake; later calls wait on the same one."""
        if self._ready is None:
            self._ready = asyncio.ensure_future(self._start())
            self._ready.add_done_callback(lambda f: f.exception() if not f.cancelled() else None)
        ready = self._ready
        try:
            await asyncio.shield(ready)
        except BaseException:
            if self._ready is ready and ready.done():
                self._ready = None  # a failed start is retried by the next caller
            raise

    async def _start(self) -> None:
        try:
            self.proc = await self._spawn(self._env())
        except OSError as error:
            log.error("[codex] couldn't start: %s", error)
            raise RpcError(UNAVAILABLE) from None
        proc = self.proc
        self._task(self._read(proc))
        if getattr(proc, "stderr", None) is not None:
            self._task(self._drain_stderr(proc))
        init = await self.call("initialize", {"clientInfo": self._client_info, "capabilities": None})
        self.user_agent = (init or {}).get("userAgent") if isinstance(init, dict) else None
        await self.notify("initialized", {})
        try:
            models = await self.call("model/list", {})
        except RpcError:
            models = None
        data = (models or {}).get("data") if isinstance(models, dict) else None
        self.default_model = next((m.get("id") for m in data or [] if m.get("isDefault")), None)

    def _task(self, coro: Awaitable[Any]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _write(self, message: dict[str, Any]) -> None:
        proc = self.proc
        if proc is None:
            raise RpcError("The agent is not running.")
        proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
        try:
            await proc.stdin.drain()
        except (ConnectionError, BrokenPipeError) as error:
            raise RpcError("The agent is not running.") from error

    async def call(self, method: str, params: Any) -> Any:
        if self.proc is None:
            raise RpcError("The agent is not running.")
        rid = next(self._ids)
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._calls[rid] = future
        try:
            await self._write({"method": method, "id": rid, "params": params})
            return await future
        finally:
            self._calls.pop(rid, None)

    async def notify(self, method: str, params: Any) -> None:
        await self._write({"method": method, "params": params})

    async def reply(self, rid: Any, result: Any) -> None:
        if self.proc is not None:
            await self._write({"id": rid, "result": result})

    async def _read(self, proc: Any) -> None:
        try:
            while True:
                try:
                    line = await proc.stdout.readline()
                except ValueError:  # a line over the limit: skip it, keep the connection
                    log.warning("[codex] dropped an over-long line")
                    continue
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if "id" in msg and "method" not in msg:
                    future = self._calls.get(msg["id"])
                    if future is not None and not future.done():
                        if msg.get("error"):
                            future.set_exception(RpcError(str((msg["error"] or {}).get("message", msg["error"]))))
                        else:
                            future.set_result(msg.get("result"))
                    continue
                try:
                    self._on_message(msg)
                except Exception:
                    log.exception("[codex] handling %s failed", msg.get("method"))
        finally:
            code = await proc.wait() if hasattr(proc, "wait") else None
            log.error("[codex] app-server exited (%s)", code)
            if self.proc is proc:
                self.proc = None
                self._ready = None
            for future in list(self._calls.values()):
                if not future.done():
                    future.set_exception(RpcError("codex app-server exited"))
            self._calls.clear()
            self._on_exit(code)

    async def _drain_stderr(self, proc: Any) -> None:
        while True:
            line = await proc.stderr.readline()
            if not line:
                return
            log.info("[codex] %s", line.decode(errors="replace").rstrip())

    async def stop(self, wait: float = 5.0) -> None:
        """Kill the child. The reader sees the end of its output and reports the exit
        (``on_exit``) before this returns, so in-flight turns are failed, not left hanging."""
        proc = self.proc
        if proc is not None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), wait)
            except Exception:  # noqa: BLE001 - shutting down: a child that will not wait is killed next
                pass
        tasks = list(self._tasks)
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=wait)
            for task in pending:
                task.cancel()
