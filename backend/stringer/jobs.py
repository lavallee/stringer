"""Long calls as jobs, so a command answers at once.

A command starts a job and returns its record; the work runs on the event loop. Each change of
state is sent on the notebook's event stream as

    {"type": "job", "id", "name", "state": "running" | "done" | "failed", "slug", "by",
     "started", "progress"?, "ended"?, "result"?, "error"?}

and the latest record is kept for ``GET /api/jobs/{id}`` (the same object without ``type``),
so a tab that missed the events, or opened later, can still read the outcome. Records are kept
in this process only (see the one-worker rule in ``app.py``): the newest ``KEEP`` of them, and
a finished one for at most ``TTL`` seconds.

    job = services.jobs.start("package-build", work, slug=slug, by=ctx.actor)
    return job                                   # {"id": …, "state": "running", …}

    async def work(progress):                    # progress(anything JSON) reports on the stream
        progress({"step": 1, "of": 3})
        return {"ok": True}                      # the result, kept on the record
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any

from .store import now_iso

log = logging.getLogger("stringer.jobs")

KEEP = 200
TTL = 3600.0

Publish = Callable[[str, dict[str, Any]], None]
Work = Callable[[Callable[[Any], None]], Awaitable[Any]]


class Jobs:
    def __init__(self, publish: Publish | None = None, *, keep: int = KEEP, ttl: float = TTL) -> None:
        self.publish = publish
        self.keep = keep
        self.ttl = ttl
        self._records: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._ended: dict[str, float] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def start(self, name: str, work: Work, *, slug: str | None = None, by: str | None = None) -> dict[str, Any]:
        """Start ``work(progress)`` and return the job's first record at once."""
        self._prune()
        job_id = "job-" + secrets.token_hex(8)
        record: dict[str, Any] = {"id": job_id, "name": name, "state": "running", "slug": slug, "by": by, "started": now_iso()}
        self._records[job_id] = record
        self._send(record)

        def progress(value: Any) -> None:
            if record["state"] == "running":
                record["progress"] = value
                self._send(record)

        async def run() -> None:
            try:
                result = await work(progress)
            except asyncio.CancelledError:
                record.update(state="failed", error="Stopped before it finished.", ended=now_iso())
                self._finish(job_id, record)
                raise
            except Exception as error:  # noqa: BLE001 - the job's failure is its result
                log.warning("job %s (%s) failed: %s", job_id, name, error)
                record.update(state="failed", error=str(error) or type(error).__name__, ended=now_iso())
            else:
                record.update(state="done", result=result, ended=now_iso())
            self._finish(job_id, record)

        self._tasks[job_id] = asyncio.get_running_loop().create_task(run(), name=f"job {name}")
        return dict(record)

    def get(self, job_id: str) -> dict[str, Any] | None:
        self._prune()
        record = self._records.get(job_id)
        return None if record is None else dict(record)

    async def wait(self, job_id: str) -> dict[str, Any] | None:
        """The job's final record (for tests and for callers that must have the outcome)."""
        task = self._tasks.get(job_id)
        if task is not None:
            await asyncio.shield(task)
        return self.get(job_id)

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        for task in list(self._tasks.values()):
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutting down; its end is all that matters
                pass
        self._tasks.clear()

    def _finish(self, job_id: str, record: dict[str, Any]) -> None:
        self._ended[job_id] = time.monotonic()
        self._tasks.pop(job_id, None)
        self._send(record)

    def _send(self, record: dict[str, Any]) -> None:
        if self.publish is not None and record.get("slug"):
            try:
                self.publish(record["slug"], {"type": "job", **record})
            except Exception:
                log.exception("publishing job %s failed", record.get("id"))

    def _prune(self) -> None:
        now = time.monotonic()
        for job_id, ended in list(self._ended.items()):
            if now - ended > self.ttl:
                self._ended.pop(job_id, None)
                self._records.pop(job_id, None)
        while len(self._records) > self.keep:
            oldest = next((j for j in self._records if j in self._ended), None)
            if oldest is None:
                break  # every kept record is still running
            self._records.pop(oldest)
            self._ended.pop(oldest, None)
