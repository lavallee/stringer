"""One hub per open notebook: its watcher, its latest picture, its write lock and the event
streams looking at it.

- A file change under the notebook (except flip's own ``.flip`` cache, ``.git`` and anything
  with ``viewcache`` in its path, which flip rewrites on every read) schedules a refresh after
  300 ms of quiet.
- A refresh runs ``flip snapshot`` and ``flip events --json`` together, adds the composed
  answers and draft, calls each feature's ``picture(root, snap)`` (one failing feature reads
  as ``{"error": …}`` and never takes the rest down), and serialises each resource once, to
  bytes with a content-hash ETag:

      picture       the shared picture: the snapshot, a trail summary, leads, guidance, the
                    synopsis basis and every feature's story picture
      trail         the whole trail, oldest first (served paged)
      story/<name>  one feature's story picture
      mine          per person (opened marks, what waits on them); computed per request from
                    the hub's snapshot, so here it only marks when its inputs moved
      standing      the "where things stand" synopsis and whether it is being written

- The revision counter moves only when some resource's content changes, and each move is
  sent to the hub's subscribers as ``{"type": "rev", "rev", "changed": [names]}``. Then each
  of ``Hubs.after_revision`` (async callbacks taking the hub) is awaited, each under
  try/except; a callback should only schedule its work. ``Hubs.also_changed`` maps a resource
  name to further read names a feature serves from it (``story/standards`` -> ``queue``, …), so
  a change to the resource names those reads in ``changed`` too.
- Writes through the workbench take the hub's lock, one at a time (flip is single-writer).
- A hub nobody has used or watched for a while is closed; the next request opens it again.

All of this is process state, so the server runs as one worker (see ``app.py``).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any

from watchfiles import awatch

from .flip import Flip, composed, list_notebooks, snapshot, trail
from .standing import basis, compose
from .store import dumps_js, read_json

log = logging.getLogger("stringer.hub")

DEBOUNCE = 0.3
IDLE_SECONDS = 600.0
QUEUE_LIMIT = 2000
TRAIL_RECENT = 20
STANDING_TIMEOUT = 90.0

Pictures = dict[str, Callable[[str, dict[str, Any]], Any]]
Ask = Callable[..., Awaitable[str]]


def dumps(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, default=str).encode()


def ignored(root: str, path: str) -> bool:
    """The first version's watch rule, applied to the path relative to the notebook."""
    rel = os.path.relpath(path, root)
    return rel.startswith((".flip", ".git")) or "viewcache" in rel


def story_pictures(root: str, snap: dict[str, Any], pictures: Pictures) -> dict[str, Any]:
    """What each feature adds to a notebook's picture. One feature failing does not take the rest down."""
    out: dict[str, Any] = {}
    for name, picture in pictures.items():
        try:
            out[name] = picture(root, snap)
        except Exception as error:  # noqa: BLE001
            log.warning("%s: the %s picture failed: %s", root, name, error)
            out[name] = {"error": str(error) or type(error).__name__}
    return out


def full_snapshot(root: str, snap: dict[str, Any]) -> dict[str, Any]:
    """The normalised snapshot with flip's composed prose (answers, the newest draft) added."""
    return {**snap, **composed(root, snap)}


def build_picture(root: str, full: dict[str, Any], pictures: Pictures | None = None) -> dict[str, Any]:
    """What every viewer of the notebook shares. Per-person parts (``opened``, what is waiting
    on whom) are not in it; they are the ``mine`` read."""
    rows = trail(full)
    rest = {k: v for k, v in full.items() if k not in ("leads", "guidance", "readers", "events")}
    return {"snapshot": rest, "trail": {"total": len(rows), "recent": rows[-TRAIL_RECENT:]}, "leads": full["leads"],
            "guidance": full["guidance"], "basis": basis(full), "story": story_pictures(root, full, pictures or {}),
            "_rows": rows}


class Subscriber:
    """One open event stream. A subscriber that falls too far behind is closed rather than
    allowed to grow without bound; its client reconnects and replays from the log."""

    CLOSED = object()

    def __init__(self, limit: int = QUEUE_LIMIT) -> None:
        self.queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=limit)
        self.closed = False

    def put(self, event: dict[str, Any]) -> None:
        if self.closed:
            return
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.close()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(self.CLOSED)

    async def get(self) -> Any:
        return await self.queue.get()


class Resource:
    """One read's current bytes and validator."""

    __slots__ = ("body", "digest", "etag")

    def __init__(self, body: bytes, digest: str) -> None:
        self.body = body
        self.digest = digest
        self.etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def standing_file(config_dir: str, root: str) -> str:
    """Where the first version kept a notebook's synopsis: beside the app, not in the notebook."""
    return os.path.join(config_dir, "standing", hashlib.sha256(root.encode()).hexdigest()[:16] + ".json")


class Hub:
    def __init__(self, slug: str, root: str, flip: Flip, *, debounce: float = DEBOUNCE, watch: bool = True,
                 pictures: Pictures | None = None, config_dir: str | None = None, ask: Ask | None = None,
                 after_revision: list[Callable[[Hub], Awaitable[Any]]] | None = None,
                 also_changed: dict[str, list[str]] | None = None, auto_standing: bool = False) -> None:
        self.slug = slug
        self.auto_standing = auto_standing  # rewrite the synopsis unasked, which sends the notebook to a model
        self.after_revision = after_revision if after_revision is not None else []
        self.also_changed = also_changed if also_changed is not None else {}
        self.root = root
        self.flip = flip
        self.debounce = debounce
        self.pictures: Pictures = pictures or {}
        self.ask = ask
        self.rev = 0
        self.resources: dict[str, Resource] = {}
        self.picture: dict[str, Any] | None = None
        self.rows: list[dict[str, Any]] = []
        # The whole normalised snapshot with the composed prose, readers and events included.
        self.snap: dict[str, Any] | None = None
        self.error: str | None = None
        self.refreshed_at: float | None = None
        self.lock = asyncio.Lock()  # the workbench's writes, one at a time
        self.subscribers: set[Subscriber] = set()
        self.last_used = time.monotonic()
        self._timer: asyncio.TimerHandle | None = None
        self._task: asyncio.Task[None] | None = None
        self._again = False
        self._stop = asyncio.Event()
        self._watcher: asyncio.Task[None] | None = None
        self._fired: asyncio.Task[None] | None = None
        self._mine_digest: str | None = None
        # The synopsis, kept where the first version kept it so either server reads the other's.
        self.standing_path = standing_file(config_dir, root) if config_dir else None
        self.standing: dict[str, Any] | None = self._load_standing()
        self.writing = False
        self.standing_error: str | None = None
        self._restanding: asyncio.Task[None] | None = None
        self._set_standing_resource()
        if watch:
            self._watcher = asyncio.get_running_loop().create_task(self._watch(), name=f"watch {slug}")

    # --- the reads' bytes --------------------------------------------------------------

    @property
    def body(self) -> bytes | None:
        r = self.resources.get("picture")
        return r.body if r else None

    @property
    def etag(self) -> str | None:
        r = self.resources.get("picture")
        return r.etag if r else None

    @property
    def digest(self) -> str | None:
        r = self.resources.get("picture")
        return r.digest if r else None

    def resource(self, name: str) -> Resource | None:
        return self.resources.get(name)

    def names(self) -> list[str]:
        """Every read this hub can answer now, as named in a ``rev`` event's ``changed``."""
        names = [*self.resources, *(["mine"] if self.snap is not None else [])]
        return list(dict.fromkeys([*names, *(x for n in names for x in self.also_changed.get(n, []))]))

    # --- watching ----------------------------------------------------------------------

    async def _watch(self) -> None:
        try:
            async for _ in awatch(self.root, watch_filter=lambda _c, path: not ignored(self.root, path),
                                  stop_event=self._stop, step=50, debounce=1600, ignore_permission_denied=True,
                                  yield_on_timeout=False, rust_timeout=1000, recursive=True):
                self.poke()
        except asyncio.CancelledError:
            raise
        except Exception:  # the poll fallback still works without a watcher
            log.exception("watching %s failed", self.root)

    def poke(self) -> None:
        """Refresh after ``debounce`` seconds of quiet."""
        self.touch()
        if self._timer is not None:
            self._timer.cancel()
        self._timer = asyncio.get_running_loop().call_later(self.debounce, self._fire)

    def _fire(self) -> None:
        self._timer = None
        self._fired = asyncio.get_running_loop().create_task(self.refresh())  # held so it is not collected

    # --- the picture -------------------------------------------------------------------

    async def refresh(self) -> None:
        """Rebuild the picture. A refresh asked for while one runs is folded into one more run."""
        if self._task is not None and not self._task.done():
            self._again = True
            await asyncio.shield(self._task)
            return
        self._task = asyncio.get_running_loop().create_task(self._refresh_until_quiet())
        await asyncio.shield(self._task)

    async def _refresh_until_quiet(self) -> None:
        while True:
            self._again = False
            await self._build()
            if not self._again:
                return

    async def _build(self) -> None:
        try:
            snap = await snapshot(self.flip, self.root)
            full, picture = await asyncio.to_thread(self._assemble, snap)
            built = await asyncio.to_thread(_serialise, picture)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - said on the stream; the last good picture stands
            self.error = f"Couldn't read the notebook: {error}"
            log.warning("%s: %s", self.slug, self.error)
            self.publish({"type": "notice", "level": "error", "message": self.error})
            return
        self.error = None
        self.snap = full
        self.refreshed_at = time.monotonic()
        changed = [name for name, r in built.items() if name not in self.resources or self.resources[name].digest != r.digest]
        changed += [name for name in self.resources if name.startswith("story/") and name not in built]
        mine = hashlib.sha256(built["picture"].digest.encode() + dumps(full.get("readers") or {})).hexdigest()
        if mine != self._mine_digest:
            self._mine_digest = mine
            changed.append("mine")
        if not changed:
            return
        changed = list(dict.fromkeys([*changed, *(x for n in changed for x in self.also_changed.get(n, []))]))
        self.rows = picture.pop("_rows")
        self.picture = picture
        self.resources = {**{k: v for k, v in self.resources.items() if k == "standing"}, **built}
        self.rev += 1
        self.publish({"type": "rev", "rev": self.rev, "changed": changed})
        for hook in list(self.after_revision):
            try:
                await hook(self)
            except Exception:
                log.exception("%s: an after-revision hook failed", self.slug)

    def _assemble(self, snap: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        full = full_snapshot(self.root, snap)
        return full, build_picture(self.root, full, self.pictures)

    async def ensure(self) -> None:
        """A picture to answer with: the current one, or a first refresh."""
        self.touch()
        if self.body is None:
            await self.refresh()

    # --- where things stand ------------------------------------------------------------

    def _load_standing(self) -> dict[str, Any] | None:
        if not self.standing_path:
            return None
        try:
            value = read_json(self.standing_path)
        except (OSError, ValueError) as error:
            log.warning("%s: the saved synopsis is unreadable: %s", self.slug, error)
            return None
        return value if isinstance(value, dict) else None

    def standing_view(self) -> dict[str, Any]:
        return {"standing": self.standing, "writing": self.writing, "error": self.standing_error}

    def _set_standing_resource(self) -> bool:
        body = dumps(self.standing_view())
        digest = hashlib.sha256(body).hexdigest()
        old = self.resources.get("standing")
        if old is not None and old.digest == digest:
            return False
        self.resources["standing"] = Resource(body, digest)
        return True

    def _standing_moved(self) -> None:
        if self._set_standing_resource():
            self.rev += 1
            self.publish({"type": "rev", "rev": self.rev, "changed": ["standing"]})

    def restand_soon(self, *, force: bool = False) -> None:
        """Rewrite the synopsis in the background (see ``restand``): when a person asks (``force``),
        or when the notebook has moved if the desk's owner has turned that on."""
        if not force and not self.auto_standing:
            return
        if self._restanding is not None and not self._restanding.done():
            return
        self._restanding = asyncio.get_running_loop().create_task(self.restand(force=force), name=f"standing {self.slug}")

    async def restand(self, *, force: bool = False) -> None:
        """Rewrite the synopsis if the notebook has moved since it was written. One at a time."""
        snap = self.snap
        if self.writing or snap is None or self.ask is None:
            return
        if not force and (self.standing or {}).get("basis") == basis(snap):
            return
        # A notebook with nothing in it has nothing to summarise.
        if not snap["sources"] and not snap["claims"] and len(snap["questions"]) <= 1 and not snap["passed"]:
            return
        ask = self.ask
        self.writing = True
        self.standing_error = None
        self._standing_moved()
        try:
            self.standing = await compose(snap, lambda p, s: ask(p, s, cwd=self.root, timeout=STANDING_TIMEOUT))
            if self.standing_path:
                os.makedirs(os.path.dirname(self.standing_path), exist_ok=True)
                with open(self.standing_path, "w", encoding="utf-8") as handle:
                    handle.write(dumps_js(self.standing))  # as JSON.stringify wrote it
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - the failure is shown, not raised
            self.standing_error = f"Couldn't write the synopsis: {error}"
        finally:
            self.writing = False
            self._standing_moved()

    # --- streams -----------------------------------------------------------------------

    def subscribe(self) -> Subscriber:
        sub = Subscriber()
        self.subscribers.add(sub)
        self.touch()
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.subscribers.discard(sub)
        self.touch()

    def publish(self, event: dict[str, Any]) -> None:
        for sub in list(self.subscribers):
            sub.put(event)
            if sub.closed:
                self.subscribers.discard(sub)

    # --- lifetime ----------------------------------------------------------------------

    def touch(self) -> None:
        self.last_used = time.monotonic()

    def idle(self, seconds: float) -> bool:
        busy = self.lock.locked() or self.writing or (self._task is not None and not self._task.done())
        return not self.subscribers and not busy and time.monotonic() - self.last_used > seconds

    async def close(self) -> None:
        self._stop.set()
        if self._timer is not None:
            self._timer.cancel()
        for sub in list(self.subscribers):
            sub.close()
        self.subscribers.clear()
        for task in (self._watcher, self._restanding):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutting down; its end is all that matters
                    pass


def _serialise(picture: dict[str, Any]) -> dict[str, Resource]:
    """Each resource's bytes, and a digest of its content. ``snapshot.at`` is when flip
    generated the snapshot, which differs on every read, so it is left out of the digest: an
    unchanged notebook keeps its bytes, its ETag and its revision."""
    shared = {k: v for k, v in picture.items() if k != "_rows"}
    body = dumps(shared)
    snap = shared.get("snapshot") or {}
    out = {"picture": Resource(body, hashlib.sha256(dumps({**shared, "snapshot": {**snap, "at": None}})).hexdigest())}
    rows = dumps(picture.get("_rows") or [])
    out["trail"] = Resource(rows, hashlib.sha256(rows).hexdigest())
    for name, value in (shared.get("story") or {}).items():
        part = dumps(value)
        out[f"story/{name}"] = Resource(part, hashlib.sha256(part).hexdigest())
    return out


class NoNotebook(LookupError):
    pass


class Hubs:
    """The open hubs, by slug."""

    def __init__(self, desk: str, flip: Flip, *, idle: float = IDLE_SECONDS, debounce: float = DEBOUNCE,
                 watch: bool = True, pictures: Pictures | None = None, config_dir: str | None = None,
                 ask: Ask | None = None, auto_standing: bool = False) -> None:
        self.desk = desk
        self.auto_standing = auto_standing
        self.flip = flip
        self.idle_seconds = idle
        self.debounce = debounce
        self.watch = watch
        self.pictures = pictures or {}
        self.config_dir = config_dir
        self.ask = ask
        self.after_revision: list[Callable[[Hub], Awaitable[Any]]] = []
        self.also_changed: dict[str, list[str]] = {}
        self.hubs: dict[str, Hub] = {}
        self._sweeper: asyncio.Task[None] | None = None

    def notebooks(self) -> list[dict[str, Any]]:
        return list_notebooks(self.desk)

    def notebook_of(self, slug: str) -> dict[str, Any] | None:
        return next((n for n in self.notebooks() if n["slug"] == slug), None)

    def get(self, slug: str) -> Hub:
        hub = self.hubs.get(slug)
        if hub is not None:
            hub.touch()
            return hub
        nb = self.notebook_of(slug)
        if nb is None:
            raise NoNotebook(f'No notebook "{slug}" on this desk.')
        hub = Hub(slug, nb["path"], self.flip, debounce=self.debounce, watch=self.watch, pictures=self.pictures,
                  config_dir=self.config_dir, ask=self.ask, after_revision=self.after_revision,
                  also_changed=self.also_changed, auto_standing=self.auto_standing)
        self.hubs[slug] = hub
        return hub

    def peek(self, slug: str) -> Hub | None:
        return self.hubs.get(slug)

    def publish(self, slug: str, event: dict[str, Any]) -> None:
        hub = self.hubs.get(slug)
        if hub is not None:
            hub.publish(event)

    async def sweep(self) -> list[str]:
        gone = [slug for slug, hub in self.hubs.items() if hub.idle(self.idle_seconds)]
        for slug in gone:
            await self.hubs.pop(slug).close()
        return gone

    def start(self, every: float = 30.0) -> None:
        async def loop() -> None:
            while True:
                await asyncio.sleep(every)
                try:
                    await self.sweep()
                except Exception:
                    log.exception("sweeping idle hubs failed")

        self._sweeper = asyncio.get_running_loop().create_task(loop(), name="hub sweeper")

    async def close(self) -> None:
        if self._sweeper is not None:
            self._sweeper.cancel()
        for hub in list(self.hubs.values()):
            await hub.close()
        self.hubs.clear()
