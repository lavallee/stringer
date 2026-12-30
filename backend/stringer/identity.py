"""Who is asking: the identity mode, stringer's own sign-in, and the membership gate.

``STRINGER_AUTH`` chooses the mode:

``local`` (the default, for someone running stringer for themselves)
    stringer's own sign-in. At first start the server prints the owner's link
    (``/#token=<secret>``) once and keeps only its hash, with the people file's seal key, in
    ``<config>/owner.json`` (0600). Everyone else gets a link from an editor
    (``features/people.py``). The browser reads the token from the link's fragment, so the
    server never sees it in a URL, and exchanges it once at ``POST /api/signin`` for a session
    cookie (``stringer_session``: HttpOnly, SameSite=Strict, Secure unless the request is plain
    http to a loopback host). The session id is random; only its hash is kept, in
    ``<config>/sessions.json`` (0600), tied to the person and to the hash of the secret they
    signed in with, so reissuing or revoking their link ends it. Sessions expire after
    ``STRINGER_SESSION_DAYS`` (30) days without use. ``POST /api/signout`` ends one. Failed
    exchanges are limited per source address (``SIGNIN_LIMIT`` per ``SIGNIN_WINDOW`` seconds).
    Proxy headers are ignored.

``proxy``
    identity from the sign-in proxy's headers (wheelhouse's ``proxy_headers``; the names are
    ``STRINGER_PROXY_UID_HEADER``, ``STRINGER_PROXY_GROUPS_HEADER``, ``STRINGER_PROXY_NAME_HEADER``
    and ``STRINGER_PROXY_GROUP_SEPARATOR``, with wheelhouse's defaults). Groups become roles
    through ``authz.RoleTable``. No people store, no cookie, no token.

``STRINGER_ADMIN_MODE=dev`` overrides both (wheelhouse's development identity).

In every mode the command guard (exact ``X-Requested-With``, same origin, CSRF token,
idempotency key) is wheelhouse's and unchanged, and ``guard_notebooks`` applies membership to
every notebook read, stream and command.

Wiring, in ``app.create_app``::

    auth = identity.configure(settings)
    admin = Admin(app=APP_ID, ..., **auth["admin"])
    ...
    identity.install(admin, services, auth)       # before guard_commands
    guard_commands(admin, services.person)

One worker: sessions are read from disk at start and then held in this process (written
through on every change). A second worker would not see a session the first created until it
restarted, and the two would overwrite each other's file.
"""
from __future__ import annotations

import asyncio
import functools
import hashlib
import inspect
import ipaddress
import json
import logging
import os
import secrets
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from wheelhouse import Identity, proxy_headers
from wheelhouse.errors import NotFound

from .authz import ROLES, Person, RoleTable
from .people import Membership, People, hash_secret, new_secret, seal_key_from
from .settings import Settings
from .store import now_iso

log = logging.getLogger("stringer.identity")

APP_ID = "stringer"
REQUESTED_WITH = f"{APP_ID}-admin"
COOKIE = "stringer_session"
#: Held only by the owner's local identity; stripped from anything the proxy says.
OWNER_GROUP = "stringer:owner"
LOCAL_AUTH = "links"
#: Who asks for the page before signing in (see ``Auth._page_visitor``); never holds a session.
VISITOR = "visitor:signing-in"
SESSION_DAYS = 30
#: The browser keeps the cookie this long; the server's own expiry (which slides) decides.
COOKIE_MAX_AGE = 400 * 86400
#: Failed sign-ins allowed per source address in each window.
SIGNIN_LIMIT = 10
SIGNIN_WINDOW = 600.0
#: How far a session's expiry may move in memory before the file is rewritten.
SLIDE_WRITE = 86400.0
MAX_TOKEN = 200
BAD_LINK = "That sign-in link is not valid. Ask an editor for a new one."
MANAGED_ELSEWHERE = "People are managed by the sign-in system here, not in stringer."


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _write_private(path: str, value: Any) -> None:
    """Replace a JSON file in one step, readable by this user only."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.{secrets.token_hex(6)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def owner_actor(environ: dict[str, str]) -> str:
    """The owner's actor, as the first version chose it: ``STRINGER_ACTOR``, else the first word of
    git's user.name, else ``human:reporter``."""
    if environ.get("STRINGER_ACTOR"):
        return environ["STRINGER_ACTOR"]
    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=5, check=False,
                              env=environ).stdout.strip()
        first = "".join(c for c in (name.split() or [""])[0].lower() if c.isascii() and (c.isalnum() or c == "-"))
        if first:
            return f"human:{first}"
    except (OSError, subprocess.SubprocessError):
        pass
    return "human:reporter"


# --- the owner's secret -------------------------------------------------------------------------

class Owner:
    """``<config>/owner.json``: the hash of the owner's secret and the people file's seal key.

    A config directory the first version used holds its plain ``token``; it is taken over as it
    is (same secret, same seal key, so its people file stays valid) and nothing is printed."""

    def __init__(self, config_dir: str) -> None:
        self.config_dir = config_dir
        self.file = os.path.join(config_dir, "owner.json")
        self.legacy = os.path.join(config_dir, "token")
        self._stamp: Any = None
        self._value: dict[str, Any] | None = None
        self.lock = threading.Lock()

    def ensure(self) -> str | None:
        """Make sure there is an owner secret. Returns a new one to print once, or None."""
        with self.lock:
            if os.path.exists(self.file):
                return None
            if os.path.exists(self.legacy):
                with open(self.legacy, encoding="utf-8") as handle:
                    token = handle.read().strip()
                if token:
                    self._write(token, seal_key_from(token))
                    log.warning("stringer: took over the owner link from %s; that file can be deleted once the old "
                                "server no longer uses this config directory.", self.legacy)
                    return None
            token = new_secret()
            self._write(token, seal_key_from(token))
            return token

    def rotate(self) -> str:
        """A new owner secret. The old link and every owner session stop working; the seal key,
        and so the people file, are kept."""
        with self.lock:
            current = self._read()
            token = new_secret()
            key = bytes.fromhex(current["seal_key"]) if current else seal_key_from(token)
            self._write(token, key)
            return token

    def _write(self, token: str, key: bytes) -> None:
        _write_private(self.file, {"hash": hash_secret(token), "seal_key": key.hex(), "at": now_iso()})
        self._stamp = None

    def _read(self) -> dict[str, Any] | None:
        try:
            st = os.stat(self.file)
        except OSError:
            return None
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        if stamp != self._stamp:
            try:
                with open(self.file, encoding="utf-8") as handle:
                    raw = json.load(handle)
                bytes.fromhex(raw["seal_key"])
                value = raw if isinstance(raw.get("hash"), str) else None
            except (OSError, ValueError, KeyError, TypeError):
                value = None
            self._stamp, self._value = stamp, value
        return self._value

    def hash(self) -> str | None:
        value = self._read()
        return value["hash"] if value else None

    def seal_key(self) -> bytes:
        value = self._read()
        if not value:
            raise RuntimeError(f"{self.file} is missing or unreadable")
        return bytes.fromhex(value["seal_key"])


# --- sessions -----------------------------------------------------------------------------------

class Sessions:
    """Session ids are 32 random bytes; the file keeps only their SHA-256, the person's id, and
    a digest of the secret hash the person signed in with."""

    def __init__(self, file: str, days: float = SESSION_DAYS, clock: Callable[[], float] | None = None) -> None:
        self.file = file
        self.lifetime = days * 86400
        self.clock = clock or (lambda: time.time())
        self.lock = threading.Lock()
        self.rows: dict[str, dict[str, Any]] = {}
        self.loaded = False

    def load(self) -> int:
        """Read the file and drop expired sessions. Returns how many were pruned."""
        with self.lock:
            try:
                with open(self.file, encoding="utf-8") as handle:
                    raw = json.load(handle).get("sessions") or {}
            except FileNotFoundError:
                raw = {}
            except (OSError, ValueError, AttributeError):
                log.warning("stringer: %s is unreadable; every session has ended", self.file)
                raw = {}
            now = self.clock()
            rows = {k: v for k, v in raw.items() if isinstance(v, dict) and isinstance(v.get("expires"), (int, float))}
            self.rows = {k: v for k, v in rows.items() if v["expires"] > now}
            self.loaded = True
            pruned = len(raw) - len(self.rows)
            self._save()
            return pruned

    def _save(self) -> None:
        _write_private(self.file, {"sessions": self.rows})

    def create(self, who: str, bind: str) -> str:
        raw = secrets.token_urlsafe(32)
        now = self.clock()
        with self.lock:
            self.rows[_digest(raw)] = {"who": who, "bind": _digest(bind), "created": now, "expires": now + self.lifetime,
                                       "written": now}
            self._save()
        return raw

    def get(self, raw: str) -> dict[str, Any] | None:
        """The live session for this cookie, its expiry moved on; None if unknown or expired."""
        if not raw or len(raw) > 100:
            return None
        key, now = _digest(raw), self.clock()
        with self.lock:
            row = self.rows.get(key)
            if row is None:
                return None
            if row["expires"] <= now:
                del self.rows[key]
                self._save()
                return None
            row["expires"] = now + self.lifetime
            if now - row.get("written", 0) > SLIDE_WRITE:
                row["written"] = now
                self._save()
            return dict(row)

    @staticmethod
    def bound(row: dict[str, Any], hashed: str) -> bool:
        return secrets.compare_digest(row.get("bind", ""), _digest(hashed))

    def delete(self, raw: str) -> None:
        with self.lock:
            if self.rows.pop(_digest(raw or ""), None) is not None:
                self._save()

    def delete_for(self, who: str) -> int:
        with self.lock:
            gone = [k for k, v in self.rows.items() if v.get("who") == who]
            for k in gone:
                del self.rows[k]
            if gone:
                self._save()
            return len(gone)


# --- the limiter --------------------------------------------------------------------------------

class FixedWindow:
    """At most ``limit`` failures per key in each ``window`` seconds."""

    def __init__(self, limit: int = SIGNIN_LIMIT, window: float = SIGNIN_WINDOW, clock: Callable[[], float] | None = None,
                 max_keys: int = 10_000) -> None:
        self.limit, self.window, self.max_keys = limit, window, max_keys
        self.clock = clock or (lambda: time.monotonic())
        self.counts: dict[str, tuple[float, int]] = {}
        self.lock = threading.Lock()

    def _current(self, key: str) -> tuple[float, int]:
        start = self.clock() // self.window * self.window
        began, n = self.counts.get(key, (start, 0))
        return (start, 0) if began != start else (began, n)

    def blocked(self, key: str) -> float | None:
        """Seconds until this key may try again, or None."""
        with self.lock:
            began, n = self._current(key)
            return max(1.0, began + self.window - self.clock()) if n >= self.limit else None

    def fail(self, key: str) -> None:
        with self.lock:
            began, n = self._current(key)
            if len(self.counts) >= self.max_keys and key not in self.counts:
                stale = [k for k, (b, _) in self.counts.items() if b != began]
                for k in stale or list(self.counts)[: self.max_keys // 10]:
                    del self.counts[k]
            self.counts[key] = (began, n + 1)


# --- the modes ----------------------------------------------------------------------------------

def _loopback_http(request: Request) -> bool:
    if request.url.scheme != "http":
        return False
    host = (request.url.hostname or "").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _same_origin(request: Request) -> bool:
    """wheelhouse's rule for commands, for the public sign-in routes."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin")
    if origin is None:
        return True
    parts = urlsplit(origin.rstrip("/").lower())
    return parts.scheme in ("http", "https") and parts.netloc == request.headers.get("host", "").lower()


def _error(message: str, status: int, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=headers)


@dataclass
class Auth:
    """What ``configure`` decided. ``people`` is None outside local mode."""

    mode: str
    settings: Settings
    table: RoleTable
    membership: Membership
    people: People | None = None
    owner: Owner | None = None
    sessions: Sessions | None = None
    limiter: FixedWindow = field(default_factory=FixedWindow)
    dev: bool = False

    @property
    def local(self) -> bool:
        return self.mode == "local"

    def groups_for(self, person: Person) -> frozenset[str]:
        """The groups that give these roles through the role table (and the owner's mark)."""
        held = {sorted(self.table.readers)[0]} if self.table.readers else set()
        for role in person.roles:
            got = getattr(self.table, role)
            if got:
                held.add(sorted(got)[0])
        if person.owner:
            held.add(OWNER_GROUP)
        return frozenset(held)

    # --- local: the provider and the exchange --------------------------------------------------

    def resolve(self, raw: str) -> Identity | None:
        assert self.people is not None and self.sessions is not None
        row = self.sessions.get(raw)
        if row is None:
            return None
        found = self.people.binding(row["who"])
        if found is None or not self.sessions.bound(row, found[1]):
            self.sessions.delete(raw)
            return None
        person = found[0]
        return Identity(person.actor, self.groups_for(person), person.name)

    async def identify(self, request: Request) -> Identity | None:
        raw = request.cookies.get(COOKIE, "")
        if not raw:
            return self._page_visitor(request)
        found = await asyncio.to_thread(self.resolve, raw)
        return found if found is not None else self._page_visitor(request)

    def _page_visitor(self, request: Request) -> Identity | None:
        """Someone with no session asking for the page itself. The page holds no data (every
        read it makes needs a session), and it is what reads the sign-in link's token and
        exchanges it, so it is served; wheelhouse cannot declare ``/`` public. Anything else
        without a session is refused as before."""
        root = request.scope.get("root_path", "")
        path = request.scope.get("path", "")
        path = path[len(root):] if root and path.startswith(root) else path
        if request.method in ("GET", "HEAD") and path == "/" and self.table.allowed:
            return Identity(VISITOR, frozenset({sorted(self.table.allowed)[0]}), None)
        return None

    async def signin(self, request: Request) -> Response:
        assert self.people is not None and self.sessions is not None
        if request.headers.get("x-requested-with") != REQUESTED_WITH or not _same_origin(request):
            return _error("Cross-origin sign-in denied", 403)
        where = request.client.host if request.client else "unknown"
        wait = self.limiter.blocked(where)
        if wait is not None:
            minutes = max(1, round(wait / 60))
            return _error(f"Too many failed sign-ins from here. Try again in {minutes} minute{'s' if minutes != 1 else ''}.", 429,
                          {"Retry-After": str(int(wait))})
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            body = None
        token = body.get("token") if isinstance(body, dict) else None
        person = None
        if isinstance(token, str) and 0 < len(token) <= MAX_TOKEN:
            person = await asyncio.to_thread(self.people.who_is, token)
        if person is None:
            self.limiter.fail(where)
            return _error(BAD_LINK, 401)
        found = self.people.binding(person.id)
        if found is None:
            return _error(BAD_LINK, 401)
        old = request.cookies.get(COOKIE)
        if old:
            self.sessions.delete(old)
        raw = await asyncio.to_thread(self.sessions.create, person.id, found[1])
        response = JSONResponse({"person": {**person.public(), "actor": person.actor}})
        response.set_cookie(COOKIE, raw, max_age=COOKIE_MAX_AGE, path="/", httponly=True, samesite="strict",
                            secure=not _loopback_http(request))
        return response

    async def signout(self, request: Request) -> Response:
        if request.headers.get("x-requested-with") != REQUESTED_WITH or not _same_origin(request):
            return _error("Cross-origin sign-out denied", 403)
        raw = request.cookies.get(COOKIE)
        if raw and self.sessions is not None:
            await asyncio.to_thread(self.sessions.delete, raw)
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict", secure=not _loopback_http(request))
        return response

    def end_sessions(self, pid: str) -> int:
        return self.sessions.delete_for(pid) if self.sessions is not None else 0

    def startup(self) -> None:
        """Make the owner's secret if there is none (printing its link once), and prune sessions."""
        if not self.local:
            return
        assert self.owner is not None and self.sessions is not None
        os.makedirs(self.settings.config_dir, mode=0o700, exist_ok=True)
        fresh = self.owner.ensure()
        if fresh is not None:
            base = self.settings.environ.get("STRINGER_URL", "").rstrip("/")
            where = f"{base}/#token={fresh}" if base else f"/#token={fresh}  (after the server's address)"
            print(f"stringer: the owner's sign-in link, shown once: {where}", flush=True)
        pruned = self.sessions.load()
        if pruned:
            log.info("stringer: %d expired session(s) pruned", pruned)


def configure(settings: Settings) -> dict[str, Any]:
    """The identity mode from the settings: ``{"admin": <keyword arguments for Admin>, "auth":
    Auth}``. Reads no file and opens no desk; ``install`` does the rest at startup."""
    env = settings.environ
    mode = (env.get("STRINGER_AUTH") or "local").strip().lower()
    table = RoleTable.from_env(env)
    membership = Membership(settings.desk)
    if mode == "proxy":
        inner = proxy_headers(uid=env.get("STRINGER_PROXY_UID_HEADER") or "x-authentik-uid",
                              groups=env.get("STRINGER_PROXY_GROUPS_HEADER") or "x-authentik-groups",
                              name=env.get("STRINGER_PROXY_NAME_HEADER") or None,
                              separator=env.get("STRINGER_PROXY_GROUP_SEPARATOR") or "|")

        def from_proxy(request: Request) -> Identity | None:
            found = inner(request)
            if found is None or OWNER_GROUP not in found.groups:
                return found
            return Identity(found.actor, found.groups - {OWNER_GROUP}, found.display_name)

        auth = Auth("proxy", settings, table, membership)
        return {"admin": {"identify": from_proxy, "auth": "authentik"}, "auth": auth}
    if mode != "local":
        raise ValueError(f"STRINGER_AUTH must be 'local' or 'proxy', not {mode!r}")
    days = float(env.get("STRINGER_SESSION_DAYS") or SESSION_DAYS)
    owner = Owner(settings.config_dir)
    people = People(settings.desk, seal_key=owner.seal_key, owner_actor=owner_actor(env), owner_hash=owner.hash,
                    membership=membership)
    auth = Auth("local", settings, table, membership, people=people, owner=owner,
                sessions=Sessions(os.path.join(settings.config_dir, "sessions.json"), days))
    return {"admin": {"identify": auth.identify, "auth": LOCAL_AUTH}, "auth": auth}


def auth_of(services: Any) -> Auth:
    """The services' identity state; a proxy-mode one (membership only) if ``install`` was not run."""
    found = getattr(services, "identity", None)
    if found is None:
        found = Auth("proxy", services.settings, getattr(services, "roles", RoleTable.from_env({})), Membership(services.settings.desk),
                     dev=getattr(services, "dev", False))
        services.identity = found
    return found


def person_of(services: Any, ctx: Any) -> Person:
    """``services.person`` with the owner's mark, which only a local owner identity carries."""
    return _with_owner(services.person, auth_of(services), ctx)


def _with_owner(plain: Callable[[Any], Person], auth: Auth, ctx: Any) -> Person:
    person = plain(ctx)
    owner = auth.local and not auth.dev and OWNER_GROUP in ctx.groups
    return replace(person, owner=owner) if owner != person.owner else person


def can_see(services: Any, ctx: Any, slug: str) -> bool:
    """May the person behind this request open this notebook?"""
    return auth_of(services).membership.can_see(person_of(services, ctx), slug)


# --- installing ---------------------------------------------------------------------------------

def install(admin: Any, services: Any, configured: dict[str, Any]) -> Auth:
    """Keep the identity state on the services, give ``services.person`` the owner's mark,
    register the sign-in routes (local mode) and the startup step, and apply membership to every
    notebook route registered from now on. Call it before ``guard_commands``."""
    auth: Auth = configured["auth"]
    auth.dev = bool(getattr(admin, "dev", False))
    services.identity = auth
    plain = services.person
    services.person = lambda ctx: _with_owner(plain, auth, ctx)
    if auth.local:
        admin.public("/api/signin", methods=("POST",))(auth.signin)
        admin.public("/api/signout", methods=("POST",))(auth.signout)
    admin.on_startup(auth.startup)
    guard_notebooks(admin, services)
    return auth


async def _call(handler: Callable[..., Any], *args: Any) -> Any:
    if inspect.iscoroutinefunction(handler):
        return await handler(*args)
    result = await run_in_threadpool(handler, *args)
    return await result if inspect.isawaitable(result) else result


def guard_notebooks(admin: Any, services: Any) -> None:
    """Apply membership to every route registered from now on: a read or stream whose path names
    ``{slug}``, and a command whose body names a ``slug``, answers 404 to a person who may not
    see that notebook (the same answer as a notebook that does not exist). The desk read's
    notebook list is filtered the same way."""
    read, stream, command = admin.read, admin.stream, admin.command

    def hidden(slug: Any) -> NotFound:
        return NotFound(f'No notebook "{slug}" on this desk.')

    def check(ctx: Any, slug: Any) -> None:
        if isinstance(slug, str) and not can_see(services, ctx, slug):
            raise hidden(slug)

    def guarded_read(path: str, *, etag: Callable[..., Any] | None = None) -> Callable[..., Any]:
        if path == "/desk":
            register = read(path, etag=etag)

            def wrap_desk(handler: Callable[..., Any]) -> Callable[..., Any]:
                @functools.wraps(handler)
                async def filtered(ctx: Any) -> Any:
                    out = await _call(handler, ctx)
                    if isinstance(out, dict) and isinstance(out.get("notebooks"), list):
                        out = {**out, "notebooks": [n for n in out["notebooks"]
                                                    if not isinstance(n, dict) or can_see(services, ctx, n.get("slug"))]}
                    return out
                register(filtered)
                return handler
            return wrap_desk
        if "{slug}" not in path:
            return read(path, etag=etag)
        checked_etag = None
        if etag is not None:
            async def checked_etag(ctx: Any) -> Any:
                check(ctx, ctx.path_params.get("slug"))
                return await _call(etag, ctx)
        register = read(path, etag=checked_etag)

        def wrap(handler: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(handler)
            async def checked(ctx: Any) -> Any:
                check(ctx, ctx.path_params.get("slug"))
                return await _call(handler, ctx)
            register(checked)
            return handler
        return wrap

    def guarded_stream(path: str, **kw: Any) -> Callable[..., Any]:
        register = stream(path, **kw)
        if "{slug}" not in path:
            return register

        def wrap(handler: Callable[..., Any]) -> Callable[..., Any]:
            async def checked(ctx: Any) -> Any:
                check(ctx, ctx.path_params.get("slug"))  # before the stream starts, so a refusal is a 404
                if inspect.isasyncgenfunction(handler) or inspect.isgeneratorfunction(handler):
                    return handler(ctx)
                return await _call(handler, ctx)
            register(checked)
            return handler
        return wrap

    def guarded_command(name: str) -> Callable[..., Any]:
        register = command(name)

        def wrap(handler: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(handler)
            async def checked(ctx: Any, body: Any) -> Any:
                if isinstance(body, dict):
                    check(ctx, body.get("slug"))
                return await _call(handler, ctx, body)
            register(checked)
            return handler
        return wrap

    admin.read, admin.stream, admin.command = guarded_read, guarded_stream, guarded_command


def reset_owner_link(settings: Settings) -> str:
    """A new owner secret, for ``stringer owner-link``: the old link and every owner session stop
    working. Returns the new secret, to print once."""
    # Owner sessions are bound to the old secret's hash, so the running server ends them itself.
    return Owner(settings.config_dir).rotate()


__all__ = [
    "COOKIE",
    "OWNER_GROUP",
    "ROLES",
    "Auth",
    "FixedWindow",
    "Owner",
    "Sessions",
    "auth_of",
    "can_see",
    "configure",
    "guard_notebooks",
    "install",
    "person_of",
    "reset_owner_link",
]
