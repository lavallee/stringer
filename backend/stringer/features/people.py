"""people: who can sign in, with which roles, and who can see each notebook.

Reads
  GET /api/people              the roster (editor). Local mode: everyone added, their roles, who
                               added them, who is revoked, and any problem with the people file;
                               never a hash. Proxy mode: read-only, the people seen in the
                               notebooks' events (their roles are the sign-in system's and are
                               not known here, except the reader's own).
  GET /api/nb/{slug}/people    {members, here, problem, canManage, people}: the notebook's members
                               (null when it is open to the whole desk), who else has it open now
                               (null when that cannot be told), and who could be added.

Commands (POST /api/commands/<name>)
  person-add      {name, roles}   -> {person, link}; the link is shown once (editor)
  person-reissue  {id}            -> {person, link}; the old link and its sessions stop working (editor)
  person-revoke   {id}            -> {ok}; their link and sessions stop working at once (editor)
  person-roles    {id, roles}     -> {person} (editor)
  members-set     {slug, members: [ids] | null}, or the old forms {slug, on: true} | {slug, off: true}
                  | {slug, add: id} | {slug, remove: id}  -> {members}

The four person commands are local mode's; behind a sign-in proxy they answer 409, because
people are managed there. Switching membership on makes the notebook visible only to its
members (and to editors and the owner). Its first members are the person who opened the
notebook, as flip's first recorded human event names them, and whoever switched it on. Members
and editors may change the list; anyone with a role may switch on a notebook that is open.

desk(ctx, services) -> {manage, auth}: whether this person can manage people here, and the mode.
"""
from __future__ import annotations

import asyncio
from typing import Any

from ..authz import Person, need
from ..flip import FlipError
from ..identity import MANAGED_ELSEWHERE, Auth, auth_of, person_of
from ..people import ID
from ..people import picture as people_picture

name = "people"


def link(secret: str) -> str:
    return f"/#token={secret}"


# --- open streams ---------------------------------------------------------------------------------

def _subscribers(services: Any, slug: str | None = None) -> list[Any]:
    hubs = getattr(services.hubs, "hubs", {})
    return [sub for hub in list(hubs.values()) if slug is None or hub.slug == slug for sub in list(hub.subscribers)]


def presence(services: Any, slug: str) -> list[Person] | None:
    """Who has this notebook's event stream open, or None when the hub does not record who
    opened each stream (``Subscriber.actor``)."""
    here = []
    for sub in _subscribers(services, slug):
        if not hasattr(sub, "actor"):
            return None
        if sub.actor is not None and not sub.closed:  # a stream the server opened for itself names nobody
            here.append(Person(actor=sub.actor, name=getattr(sub, "name", None)))
    return here


def close_streams(services: Any, pid: str, slug: str | None = None) -> int:
    """Close this person's open streams (on one notebook, or all). Their client reconnects and
    is asked again who it is. Needs ``Subscriber.actor``; without it nothing can be closed."""
    closed = 0
    for sub in _subscribers(services, slug):
        if getattr(sub, "actor", None) == f"human:{pid}":
            sub.close()
            closed += 1
    return closed


# --- who has been seen (proxy mode) --------------------------------------------------------------

async def seen(services: Any, ctx: Any) -> dict[str, Any]:
    """Everyone the notebooks' events name, for a desk whose people the sign-in system manages."""
    notebooks = await asyncio.to_thread(services.hubs.notebooks)
    gate = asyncio.Semaphore(4)
    problems: list[str] = []

    async def events_of(nb: dict[str, Any]) -> list[dict[str, Any]]:
        hub = services.hubs.peek(nb["slug"])
        if hub is not None and hub.snap is not None:
            return hub.snap.get("events") or []
        async with gate:
            try:
                got = await services.flip.json(nb["path"], ["events", "--json"], {"events": []})
            except (FlipError, ValueError) as error:
                problems.append(f'{nb["slug"]}: {getattr(error, "message", str(error))}')
                return []
        return (got or {}).get("events") or []

    people: dict[str, dict[str, Any]] = {}
    for nb, events in zip(notebooks, await asyncio.gather(*(events_of(nb) for nb in notebooks))):
        for e in events:
            actor = e.get("actor") if isinstance(e, dict) else None
            if not isinstance(actor, str) or not actor.startswith("human:"):
                continue
            row = people.setdefault(actor, {"id": actor.removeprefix("human:"), "name": actor.removeprefix("human:"), "roles": None,
                                            "last_seen": None, "notebooks": []})
            ts = e.get("ts")
            if isinstance(ts, str) and (row["last_seen"] is None or ts > row["last_seen"]):
                row["last_seen"] = ts
            if nb["slug"] not in row["notebooks"]:
                row["notebooks"].append(nb["slug"])
    me = person_of(services, ctx)
    mine = people.setdefault(me.actor, {"id": me.id, "name": me.name or me.id, "roles": None, "last_seen": None, "notebooks": []})
    mine.update(roles=list(me.roles), name=me.name or mine["name"])
    return {"mode": "proxy", "readOnly": True, "managedBy": "the sign-in system", "problem": "; ".join(problems) or None,
            "basis": "People named in the notebooks' events. Roles come from the sign-in system and are known here only for you.",
            "people": sorted(people.values(), key=lambda r: r["id"])}


def _known(auth: Auth, roster: list[dict[str, Any]] | None = None) -> list[Person]:
    if auth.people is not None:
        return auth.people.list()
    return [Person(actor=f"human:{r['id']}", name=r["name"]) for r in roster or [] if ID.fullmatch(r["id"])]


# --- routes -------------------------------------------------------------------------------------

def register(admin: Any, services: Any) -> None:
    auth = auth_of(services)
    if auth.people is not None:
        def tell(event: dict[str, Any]) -> None:
            # A revoked or reissued person's sessions end and their open streams close; so do a
            # person's streams on a notebook they left. Their next request is asked again who it is.
            pid = event.get("id")
            if not isinstance(pid, str):
                return
            if event["type"] == "signed-out":
                auth.end_sessions(pid)
            if event["type"] == "left":
                close_streams(services, pid, event.get("slug"))
            else:
                close_streams(services, pid)
        auth.people.on(tell)

    def people_store() -> Any:
        if auth.people is None:
            raise admin.Conflict(MANAGED_ELSEWHERE)
        return auth.people

    @admin.read("/people")
    async def roster(ctx: Any) -> dict[str, Any]:
        need(person_of(services, ctx), "editor")
        if auth.people is None:
            return await seen(services, ctx)
        return {"mode": "local", "readOnly": False, **await asyncio.to_thread(auth.people.roster)}

    @admin.command("person-add")
    async def person_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        by = person_of(services, ctx)
        need(by, "editor")
        added, secret = await asyncio.to_thread(people_store().add, p.get("name"), p.get("roles"), by)
        return {"person": _public(added), "link": link(secret)}

    @admin.command("person-reissue")
    async def person_reissue(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        by = person_of(services, ctx)
        need(by, "editor")
        again, secret = await asyncio.to_thread(people_store().reissue, p.get("id"), by)
        return {"person": _public(again), "link": link(secret)}

    @admin.command("person-revoke")
    async def person_revoke(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        by = person_of(services, ctx)
        need(by, "editor")
        return await asyncio.to_thread(people_store().revoke, p.get("id"), by)

    @admin.command("person-roles")
    async def person_roles(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        by = person_of(services, ctx)
        need(by, "editor")
        return {"person": _public(await asyncio.to_thread(people_store().set_roles, p.get("id"), p.get("roles"), by))}

    async def standing(ctx: Any, slug: str) -> tuple[Person, list[str] | None, bool, bool]:
        person = person_of(services, ctx)
        members = auth.membership.members(slug)
        member = members is not None and person.id in members
        editor = "editor" in person.roles
        return person, members, editor or member, editor or member or (members is None and bool(person.roles))

    @admin.read("/nb/{slug}/people")
    async def notebook_people(ctx: Any) -> dict[str, Any]:
        slug = ctx.path_params["slug"]
        services.open_hub(admin, slug)  # a missing notebook is a 404
        person, _, _, may_manage = await standing(ctx, slug)
        roster = None if auth.people is not None or not may_manage else (await seen(services, ctx))["people"]
        known = _known(auth, roster)
        names = {p.id: p.name or p.id for p in known}
        out = people_picture(auth.membership, slug, person, presence(services, slug), names)
        return {**out, "canManage": may_manage, "people": [{"id": p.id, "name": p.name or p.id} for p in known] if may_manage else []}

    @admin.command("members-set")
    async def members_set(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, p.get("slug"))
        slug = hub.slug
        person, members, member_or_editor, may_manage = await standing(ctx, slug)

        def refuse() -> None:
            raise admin.AdminError("Only an editor or a member of this notebook can change who is on it.", 403)

        if "members" in p:
            wanted = p["members"]
            if wanted is not None and (not isinstance(wanted, list) or any(not isinstance(i, str) for i in wanted)):
                raise admin.AdminError("members must be a list of ids, or null to open the notebook to the whole desk.", 400)
            if not (member_or_editor if members is not None else may_manage):
                refuse()
            ids = wanted
        elif p.get("on") is True:
            if members is not None:
                return {"members": members}
            if not may_manage:
                refuse()
            if hub.snap is None:
                await hub.refresh()
            opener = next((e["actor"].removeprefix("human:") for e in (hub.snap or {}).get("events") or []
                           if isinstance(e, dict) and isinstance(e.get("actor"), str) and e["actor"].startswith("human:")), None)
            known = {x.id for x in _known(auth, None if auth.people else (await seen(services, ctx))["people"])}
            first = [i for i in (opener, None if person.owner else person.id) if i and i in known]
            ids = first or [person.id]
        elif p.get("off") is True:
            if not member_or_editor:
                refuse()
            ids = None
        elif isinstance(p.get("add"), str) or isinstance(p.get("remove"), str):
            if members is None:
                raise admin.Conflict("This notebook is open to the whole desk. Switch membership on first.")
            if not member_or_editor:
                refuse()
            ids = [*members, p["add"]] if p.get("add") else [i for i in members if i != p.get("remove")]
        else:
            raise admin.AdminError("Say members, on, off, add or remove.", 400)
        async with hub.lock:
            if auth.people is not None:
                out = await asyncio.to_thread(auth.people.set_members, slug, ids, person)
            else:
                roster = (await seen(services, ctx))["people"]
                known = [r["id"] for r in roster]
                out, lost = await asyncio.to_thread(auth.membership.set_members, slug, ids, person, known=known, everyone=known)
                for pid in lost:
                    close_streams(services, pid, slug)
        hub.poke()
        return out


def _public(person: Person) -> dict[str, Any]:
    return {"id": person.id, "name": person.name or person.id, "actor": person.actor, "roles": list(person.roles), "owner": person.owner}


def desk(ctx: Any, services: Any) -> dict[str, Any]:
    """Whether this person can manage people here, and how people sign in."""
    auth = auth_of(services)
    person = person_of(services, ctx)
    return {"manage": auth.people is not None and "editor" in person.roles,
            "auth": "dev" if auth.dev else auth.mode}
