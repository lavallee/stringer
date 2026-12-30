"""The core reads and commands: the desk, a notebook's resources and event stream, opening a
notebook, the action table, the synopsis and jobs.

Reads (open to anyone the gate lets in)
  GET /api/desk                        the person, their roles and allowed actions, the notebooks,
                                       flip's kinds and version, the vocabulary, each feature's
                                       ``desk(ctx, services)`` under ``features``
  GET /api/nb/{slug}/picture           shared: snapshot, trail summary {total, recent}, leads,
                                       guidance, basis, story (prebuilt bytes, ETag, 304)
  GET /api/nb/{slug}/mine              this person's: {opened, needsYou}
  GET /api/nb/{slug}/trail             the whole trail, oldest first, paged (?limit=&offset=)
  GET /api/nb/{slug}/standing          {standing, writing, error}
  GET /api/nb/{slug}/story/{feature}   one feature's story picture
  GET /api/nb/{slug}/page?path=        a file inside the notebook
  GET /api/nb/{slug}/passage?ref=T1§a  a pinned transcript passage, from flip
  GET /api/nb/{slug}/draft-version?version=  a saved draft version's text (or ``working``)
  GET /api/nb/{slug}/events            the event stream (below)
  GET /api/jobs/{id}                   a job's latest record (``jobs.py``)

Commands (POST /api/commands/<name>; every one but ``act`` needs some role, ``authz.py``)
  act              {slug, action, params}  one flip command from the action table
  notebook-open    {title, slug?, kind?, question?}  -> {slug, kind, why, by}
  standing-rewrite {slug}  rewrite the synopsis now, in the background

The event stream sends JSON in ``data:`` lines, told apart by ``type``:
  {"type": "rev", "rev", "changed": [names]}  these reads changed; refetch them with
      If-None-Match. Names: picture, trail, mine, standing, story/<feature>. Sent on connect
      with every name. Carries no ``id``.
  {"type": "job", ...}   a job's state (``jobs.py``). No ``id``.
  the agent's events (see ``app.py``), each with ``id: <seq>``.
  {"type": "history", "events": [...]}  on a connect that names no position.
  {"type": "notice", "level": "error", "message"}  the notebook could not be read.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
from typing import Any

from wheelhouse import Event
from wheelhouse.admin import Context

from . import features
from .actions import ACTION_NAMES, VOCAB, ActionError, act, argv_for
from .authz import may_act, need_act
from .flip import FlipError, read_page
from .hub import Hub
from .kind import choose_kind
from .standing import needs_you
from .store import js_string

HISTORY = 600
PASSAGE = re.compile(r"(T\d+)§([a-z0-9][a-z0-9-]*)", re.ASCII)


def _text(v: Any) -> str:
    """``String(v ?? '')``."""
    return "" if v is None else js_string(v)


def _said(params: dict[str, Any], key: str) -> str:
    """A parameter as a JavaScript template literal prints it (absent is "undefined")."""
    return js_string(params[key]) if key in params else "undefined"


_tasks: set[asyncio.Future[Any]] = set()


def _background(coro: Any) -> None:
    """Run ``coro`` on its own, holding a reference until it ends so it is not collected."""
    task = asyncio.ensure_future(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def mine(snap: dict[str, Any], actor: str) -> dict[str, Any]:
    """One person's part of a notebook: the sources they have opened, and what that leaves
    waiting on them. It is kept beside the standards' queue; it is computed only here."""
    opened = (snap.get("readers") or {}).get(actor) or {}
    return {"opened": opened, "needsYou": needs_you({**snap, "opened": opened})}


def register(admin: Any, services: Any) -> None:
    settings, flip, hubs, runner = services.settings, services.flip, services.hubs, services.runner

    def open_hub(slug: Any) -> Hub:
        return services.open_hub(admin, slug)

    async def ready(ctx: Context) -> Hub:
        hub = open_hub(ctx.path_params["slug"])
        await hub.ensure()
        if hub.body is None:
            raise admin.AdminError(hub.error or "Couldn't read the notebook.", 502)
        return hub

    def etag_of(name: str):
        def etag(ctx: Context) -> str | None:
            hub = hubs.peek(ctx.path_params["slug"])
            r = hub.resource(name.format(**ctx.path_params)) if hub is not None else None
            return r.etag if r is not None else None  # None: not built yet, so the handler decides
        return etag

    async def cached(ctx: Context, name: str) -> Any:
        hub = await ready(ctx)
        r = hub.resource(name)
        if r is None:
            raise admin.NotFound(f'No "{name}" for this notebook.')
        return admin.Cached(r.body, etag=r.etag)

    # --- the desk ------------------------------------------------------------------------

    @admin.read("/desk")
    async def desk(ctx: Context) -> dict[str, Any]:
        person = services.person(ctx)
        extra: dict[str, Any] = {}
        for module in features.modules():
            hook = getattr(module, "desk", None)
            if hook is not None:
                value = hook(ctx, services)
                extra[module.__name__.rsplit(".", 1)[1]] = await value if inspect.isawaitable(value) else value
        notebooks = await asyncio.to_thread(hubs.notebooks)
        facts = await services.flip_facts()
        return {"person": person.public(), "roles": list(person.roles), "features": extra,
                "practice": settings.environ.get("STRINGER_PRACTICE_DESK") == "1",
                "actions": [a for a in ACTION_NAMES if may_act(person, a)], "desk": settings.desk, "actor": ctx.actor,
                "notebooks": notebooks, "kinds": facts["kinds"], "vocab": VOCAB, "flip": facts["flip"]}

    # --- one notebook's resources --------------------------------------------------------

    @admin.read("/nb/{slug}/picture", etag=etag_of("picture"))
    async def picture(ctx: Context) -> Any:
        return await cached(ctx, "picture")

    @admin.read("/nb/{slug}/standing", etag=etag_of("standing"))
    async def standing(ctx: Context) -> Any:
        hub = open_hub(ctx.path_params["slug"])
        r = hub.resource("standing")
        return admin.Cached(r.body, etag=r.etag)

    @admin.read("/nb/{slug}/story/{feature}", etag=etag_of("story/{feature}"))
    async def story(ctx: Context) -> Any:
        hub = open_hub(ctx.path_params["slug"])
        name = ctx.path_params["feature"]
        if name not in hub.pictures:
            raise admin.NotFound(f'No feature "{name}" adds to the picture.')
        return await cached(ctx, f"story/{name}")

    @admin.read("/nb/{slug}/mine")
    async def mine_read(ctx: Context) -> dict[str, Any]:
        hub = await ready(ctx)
        return mine(hub.snap or {}, ctx.actor)

    @admin.read("/nb/{slug}/trail")
    async def trail_read(ctx: Context) -> dict[str, Any]:
        hub = await ready(ctx)
        return admin.page(hub.rows, ctx, default_limit=200, max_limit=1000)

    @admin.read("/nb/{slug}/page")
    async def page(ctx: Context) -> dict[str, Any]:
        hub = open_hub(ctx.path_params["slug"])
        try:
            return await asyncio.to_thread(read_page, hub.root, ctx.query.get("path", ""))
        except (ValueError, OSError) as error:
            raise admin.Invalid(str(error)) from None

    @admin.read("/nb/{slug}/passage")
    async def passage(ctx: Context) -> Any:
        hub = open_hub(ctx.path_params["slug"])
        match = PASSAGE.fullmatch(ctx.query.get("ref", ""))
        if not match:
            raise admin.AdminError("Expected a pinned transcript reference.", 400)
        try:
            return json.loads(await flip.run(hub.root, ["transcript", "read", match.group(1), match.group(2), "--json"]))
        except FlipError as error:
            raise admin.Invalid(error.message) from None
        except ValueError as error:
            raise admin.Invalid(str(error)) from None

    @admin.read("/nb/{slug}/draft-version")
    async def draft_version(ctx: Context) -> dict[str, Any]:
        hub = await ready(ctx)
        unavailable = admin.NotFound("Draft version unavailable.")
        snap = hub.snap or {}
        version = ctx.query.get("version")
        saved = (snap.get("notebook") or {}).get("draft_versions") or []
        item = next((v for v in saved if isinstance(v, dict) and v.get("version") == version), None) if version is not None else None
        rel = (snap.get("draft") or {}).get("path") if version == "working" else (
            None if item is None else (item.get("saved_path") if item.get("saved_path") is not None else item.get("path")))
        if not rel or not isinstance(rel, str):
            raise unavailable

        def read() -> dict[str, Any]:
            try:
                absolute = os.path.realpath(os.path.join(hub.root, rel), strict=True)
                drafts = os.path.realpath(os.path.join(hub.root, "drafts"), strict=True)
                root = os.path.realpath(hub.root, strict=True)
            except OSError:
                raise unavailable from None
            if not absolute.startswith(drafts + os.sep) or not absolute.startswith(root + os.sep) or not os.path.isfile(absolute):
                raise unavailable
            with open(absolute, encoding="utf-8", errors="replace") as handle:
                return {"text": handle.read()}

        return await asyncio.to_thread(read)

    @admin.stream("/nb/{slug}/events", keepalive=services.keepalive)
    async def events(ctx: Any) -> Any:
        # Not a generator itself, so a missing notebook is a 404 before the stream starts; async,
        # so the hub is opened on the event loop and not in the handler threadpool.
        hub = open_hub(ctx.path_params["slug"])
        return _stream(services, hub, _position(ctx.last_event_id))

    @admin.read("/jobs/{job_id}")
    async def job(ctx: Context) -> dict[str, Any]:
        record = services.jobs.get(ctx.path_params["job_id"])
        if record is None:
            raise admin.NotFound("No such job, or it finished long enough ago to be forgotten.")
        return record

    # --- commands ------------------------------------------------------------------------

    @admin.command("act")
    async def act_command(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = open_hub(body.get("slug"))
        action, params = body.get("action"), body.get("params") or {}
        need_act(services.person(ctx), action, params)  # the action table's one guard point
        if not isinstance(params, dict):
            raise admin.Invalid("params must be an object.")
        try:
            argv_for(action, params)  # refuse a bad request before waiting on the lock
        except ActionError as error:
            raise admin.Invalid(str(error)) from None
        async with hub.lock:
            try:
                out = await act(flip, hub.root, ctx.actor, action, params)
            except FlipError as error:
                raise admin.Invalid(error.message) from None
        # Mid-run, a change to standing guidance reaches the agent now rather than at its next turn.
        if runner.busy(hub.slug) and action == "directive.add":
            _background(runner.enqueue(hub.slug, f"New directive from the reporter: {_said(params, 'text')}"))
        if runner.busy(hub.slug) and action == "directive.withdraw":
            _background(runner.enqueue(hub.slug, f"The reporter withdrew directive {_said(params, 'id')}; it no longer applies."))
        hub.poke()
        return out

    @admin.command("notebook-open")
    async def notebook_open(ctx: Context, p: dict[str, Any]) -> dict[str, Any]:
        title = _text(p.get("title")).strip()
        if not title:
            raise admin.AdminError("Give the notebook a title.", 400)
        slug = re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", _text(p.get("slug") or title).lower()))[:48]
        if not slug:
            raise admin.AdminError("That title has nothing to make a name from.", 400)
        dest = os.path.join(settings.desk, slug)
        if os.path.exists(dest):
            raise admin.Conflict(f'There is already a "{slug}" on this desk.')
        try:
            every = await services.kinds()
        except (FlipError, ValueError) as error:
            raise admin.Invalid(getattr(error, "message", str(error))) from None
        # The reporter says what they want to know; the kind of work follows from that unless they chose one.
        if p.get("kind"):
            chosen = {"kind": _text(p["kind"]), "why": "You chose this kind.", "by": "reporter"}
        else:
            async def ask(prompt: str, schema: dict[str, Any]) -> str:
                return await services.ask(prompt, schema, cwd=settings.desk, timeout=45.0, workload="choose_kind")
            chosen = await choose_kind(_text(p.get("question") or title), every, ask)
        if not any(k.get("id") == chosen["kind"] for k in every):
            raise admin.AdminError("Unknown kind.", 400)
        kind = chosen["kind"]
        try:
            await flip.bare(["--actor", ctx.actor, "new", slug, "--kind", kind, "--title", title, "--dest", dest], cwd=settings.desk)
        except FlipError as error:
            raise admin.Invalid(error.message) from None
        question = _text(p.get("question")).strip()
        # A pursuit seeds its own Q1 from the title; other kinds start with no question at all.
        try:
            seeded = json.loads(await flip.run(dest, ["question", "list", "--json"]))
        except (FlipError, ValueError):
            seeded = []
        seeded = seeded if isinstance(seeded, list) else []
        if question and not any(isinstance(q, dict) and q.get("text") == question for q in seeded) and (question != title or not seeded):
            try:
                await flip.run(dest, ["question", "add", question], actor=ctx.actor)
            except FlipError:
                pass
        # The notebook keeps why it is the kind it is, and who decided.
        decider = (ctx.actor if chosen["by"] == "reporter" else
                   settings.environ.get("STRINGER_AGENT_ACTOR", "agent:codex") if chosen["by"] == "agent" else "agent:stringer-rules")
        try:
            await flip.run(dest, ["log", f"kind chosen: {kind}. {chosen['why']}"], actor=decider)
        except FlipError:
            pass
        return {"slug": slug, "kind": kind, "why": chosen["why"], "by": chosen["by"]}

    @admin.command("standing-rewrite")
    async def standing_rewrite(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = open_hub(body.get("slug"))
        await hub.refresh()
        hub.restand_soon(force=True)
        return {"ok": True}


def _position(raw: str | None) -> int | None:
    return int(raw.strip()) if raw is not None and raw.strip().isdigit() else None


async def _stream(services: Any, hub: Hub, after: int | None):
    """Subscribe first, then replay from the log, then follow; an event both replayed and
    queued is sent once, because a kept event's ``seq`` is never sent twice."""
    sub = hub.subscribe()
    try:
        # The runner opens the stream: on a fresh connection, the desk conversation's history plus
        # each run's history, state and the queue; on a resume, every kept event after the position,
        # merged across the desk conversation and the runs under the notebook's one sequence.
        opening, last = services.runner.connect(hub.slug, after)
        for event, seq in opening:
            yield Event(event, id=seq)
        if hub.body is not None:
            yield Event({"type": "rev", "rev": hub.rev, "changed": hub.names()})
        # As the first version did on each new tab: make sure the picture is there, then, where
        # the owner has turned that on, bring the synopsis up to date unless the agent is mid-turn (its turn's end does that).
        _background(_settle(services, hub))
        while True:
            event = await sub.get()  # the stream helper sends the keep-alives
            if event is sub.CLOSED:
                return
            seq = event.get("seq")
            if seq is not None:
                if seq <= last:
                    continue
                last = seq
            yield Event(event, id=seq)
    finally:
        hub.unsubscribe(sub)


async def _settle(services: Any, hub: Hub) -> None:
    await hub.ensure()  # a first revision arrives through the subscription
    if not services.runner.busy(hub.slug):
        hub.restand_soon()
