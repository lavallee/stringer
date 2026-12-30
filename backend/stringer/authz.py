"""Who may do what at the desk: the role rules, as pure functions over a person's roles.

A person's roles come from the groups the sign-in proxy (or another identity provider) says
they hold, through a small table read from the settings:

    STRINGER_GROUPS            groups that may read the desk at all (default ``stringer``)
    STRINGER_REPORTER_GROUPS   groups that hold the reporter role (default ``stringer-reporters``)
    STRINGER_EDITOR_GROUPS     groups that hold the editor role (default ``stringer-editors``)

Each is comma-separated. Anyone in any of them is let in; someone in none of the role groups
is a reader. In development mode the development identity holds both roles.

Reading is open to anyone the gate lets in. Every
command needs some role (``guard_commands`` applies it to every command, so none can forget),
except ``act``, which applies ``need_act`` itself: opening a source is open to every reader,
because it is how "opened by you" is kept.
"""
from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from starlette.concurrency import run_in_threadpool
from wheelhouse.errors import AdminError

ROLES = ["reporter", "editor"]

READ_ONLY = "You can read this desk but not change it. Ask an editor for a role."

# Which workbench actions need which role. A person's rulings on evidence and the words that go
# out under the desk's name are a reporter's; everything else that writes needs some role.
REPORTER_ACTIONS = frozenset({"question.answer", "question.revise", "draft.save", "directive.add", "directive.withdraw",
                              "question.report", "question.exchange"})
OPEN_ACTIONS = frozenset({"source.read"})

#: Commands that check their own role rule instead of ``need_some_role``.
SELF_CHECKED_COMMANDS = frozenset({"act"})


def _groups(raw: str | None, default: str) -> frozenset[str]:
    return frozenset(g.strip() for g in (default if raw is None else raw).split(",") if g.strip())


@dataclass(frozen=True)
class RoleTable:
    readers: frozenset[str]
    reporter: frozenset[str]
    editor: frozenset[str]

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> RoleTable:
        return cls(readers=_groups(environ.get("STRINGER_GROUPS"), "stringer"),
                   reporter=_groups(environ.get("STRINGER_REPORTER_GROUPS"), "stringer-reporters"),
                   editor=_groups(environ.get("STRINGER_EDITOR_GROUPS"), "stringer-editors"))

    @property
    def allowed(self) -> frozenset[str]:
        """Every group the gate lets in."""
        return self.readers | self.reporter | self.editor

    def roles(self, groups: Iterable[str], *, dev: bool = False) -> list[str]:
        if dev:
            return list(ROLES)
        held = frozenset(groups)
        return [role for role in ROLES if held & getattr(self, role)]


@dataclass(frozen=True)
class Person:
    """The person behind a request: ``actor`` attributes their writes."""

    actor: str
    roles: list[str] = field(default_factory=list)
    name: str | None = None
    owner: bool = False

    @property
    def id(self) -> str:
        return self.actor.removeprefix("human:")

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name or self.id, "roles": list(self.roles), "owner": self.owner}


def refuse(message: str) -> AdminError:
    return AdminError(message, 403)


def need(person: Person | None, role: str) -> None:
    """Refuse unless the person holds the role."""
    if person is None or role not in person.roles:
        raise refuse(f"That needs the {role} role.")


def role_for(action: Any, params: Any = None) -> str | None:
    """The role an action needs, or None if anyone who can see the notebook may take it.
    ``"any"`` means either role."""
    if action in OPEN_ACTIONS:
        return None
    if action in REPORTER_ACTIONS:
        return "reporter"
    if action == "claim.status" and isinstance(params, dict) and params.get("status") == "verified":
        return "reporter"
    return "any"


def may_act(person: Person | None, action: Any, params: Any = None) -> bool:
    if person is None:
        return False
    role = role_for(action, params)
    return role is None or (bool(person.roles) if role == "any" else role in person.roles)


def need_act(person: Person | None, action: Any, params: Any = None) -> None:
    """Refuse unless the person may take this action."""
    if may_act(person, action, params):
        return
    role = role_for(action, params)
    raise refuse(READ_ONLY if role == "any" else f"That needs the {role} role.")


def need_some_role(person: Person | None) -> None:
    """Refuse a write from a person with neither role."""
    if person is None or not person.roles:
        raise refuse(READ_ONLY)


def guard_commands(admin: Any, person_of: Callable[[Any], Person]) -> None:
    """Make every ``admin.command`` registered from now on refuse a person with no role.

    Applied once in ``create_app`` before any route module registers, so a command added by a
    feature gets the rule without asking for it. The commands in ``SELF_CHECKED_COMMANDS``
    apply their own, finer rule."""
    original = admin.command

    def command(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        register = original(name)

        def wrap(handler: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(handler)
            async def guarded(ctx: Any, body: Any) -> Any:
                if name not in SELF_CHECKED_COMMANDS:
                    need_some_role(person_of(ctx))
                if inspect.iscoroutinefunction(handler):
                    return await handler(ctx, body)
                result = await run_in_threadpool(handler, ctx, body)
                return await result if inspect.isawaitable(result) else result

            register(guarded)
            return handler

        return wrap

    admin.command = command
