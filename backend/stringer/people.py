"""Who is at the desk, and who can see each notebook.

People (``STRINGER_AUTH=local`` only; behind a sign-in proxy the proxy says who people are):
the desk's owner holds both roles. Everyone else is a person in ``<desk>/.desk/people.json``,
added by an editor, with their own secret. Only a SHA-256 hash of each secret is kept, and the
file is sealed with a key derived from the owner's secret: a people file that is unreadable,
malformed or edited by hand fails closed, and nobody but the owner can sign in until an editor
repairs it or it is removed. A desk with no people file is exactly the single-owner desk.

Membership (both modes) is per notebook, in ``<desk>/.desk/membership.json`` as
``{<slug>: [ids]}``. A notebook with no entry is open to everyone at the desk. Editors and the
owner see every notebook. ``Membership.can_see`` is the one check; ``identity.guard_notebooks``
applies it to every notebook read, stream and command.

History of both files is appended to ``<desk>/.desk/people.jsonl``: who added whom, role
changes, reissued links, revocations and membership changes. The files are byte-compatible
with the first version's, and a people file it sealed is accepted here (same key, same seal).

What role an action needs is ``authz.py``'s, not this module's.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable, Iterable
from typing import Any

from wheelhouse.errors import AdminError

from .authz import ROLES, Person
from .logic.js_compat import S, trim
from .store import desk_dir, dumps_js, journal, js_string, now_iso, read_json, write_json

ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
HASH = re.compile(r"[0-9a-f]{64}")
SEAL_CONTEXT = b"stringer people seal v1"
UNUSABLE = "The people file is not usable ({problem}). Nobody but the owner can sign in until it is repaired or removed."


def _id_ok(value: Any) -> bool:
    return ID.fullmatch("" if value is None else js_string(value)) is not None


def hash_secret(secret: str) -> str:
    return hashlib.sha256(str(secret).encode()).hexdigest()


def new_secret() -> str:
    """24 random bytes, base64url without padding (32 characters)."""
    return secrets.token_urlsafe(24)


def seal_key_from(token: str) -> bytes:
    """The key a people file is sealed with, derived from the owner's secret as the first version did."""
    return hmac.new(token.encode(), SEAL_CONTEXT, hashlib.sha256).digest()


def slug_of(name: Any) -> str:
    s = unicodedata.normalize("NFKD", "" if name is None else js_string(name))
    s = re.sub("[̀-ͯ]", "", s).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"^-+|-+$", "", s)[:40]
    return re.sub(r"-+$", "", s)


def same_secret(a: Any, b: Any) -> bool:
    """Do two strings match, in time that does not depend on where they differ?"""
    if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
        return False
    return hmac.compare_digest(a.encode(), b.encode())


def matches_hash(secret: Any, hashed: Any) -> bool:
    """Does this secret hash to the stored one? Both sides are 32 bytes, so the compare is constant-time."""
    if not isinstance(secret, str) or not secret or not isinstance(hashed, str) or not HASH.fullmatch(hashed):
        return False
    return hmac.compare_digest(bytes.fromhex(hash_secret(secret)), bytes.fromhex(hashed))


def refuse(message: str, status: int) -> AdminError:
    return AdminError(message, status)


def check_people(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("people is not a list")
    seen: set[str] = set()
    for p in raw:
        if not isinstance(p, dict):
            raise ValueError("a person is not an object")
        pid = p.get("id")
        if not _id_ok(pid) or js_string(pid) in seen:
            raise ValueError(f"bad or repeated id {dumps_js(pid)}")
        seen.add(js_string(pid))
        name = p.get("name")
        if not isinstance(name, str) or not trim(name):
            raise ValueError(f"{js_string(pid)} has no name")
        roles = p.get("roles")
        if not isinstance(roles, list) or any(r not in ROLES for r in roles) or len(set(roles)) != len(roles):
            raise ValueError(f"{js_string(pid)} has unknown roles")
        hashed = p.get("hash")
        if (p.get("hash") is not None) if p.get("revoked_at") else not (isinstance(hashed, str) and HASH.fullmatch(hashed)):
            raise ValueError(f"{js_string(pid)} has a bad secret hash")
    return raw


def check_membership(raw: Any) -> dict[str, list[str]]:
    if not isinstance(raw, dict):
        raise ValueError("membership is not an object")
    for slug, ids in raw.items():
        if not isinstance(ids, list) or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
            raise ValueError(f"membership of {slug} is not a list of ids")
    return raw


class _Cached:
    """A file re-read when it changes on disk, so a revocation takes effect on the next request."""

    def __init__(self, file: str | None, parse: Callable[[Any], dict[str, Any]], empty: dict[str, Any]) -> None:
        self.file, self.parse, self.empty = file, parse, empty
        self.stamp: Any = None
        self.value: dict[str, Any] = empty
        self.lock = threading.Lock()

    def __call__(self) -> dict[str, Any]:
        if self.file is None:
            return self.empty
        try:
            st = os.stat(self.file)
            now: Any = (st.st_mtime_ns, st.st_size, st.st_ino)
        except FileNotFoundError:
            st, now = None, "none"
        except OSError as error:
            return {"problem": f"{self.file} cannot be read: {error.strerror or error}"}
        with self.lock:
            if now != self.stamp:
                try:
                    value = self.parse(read_json(self.file) if st is not None else None)
                except (ValueError, OSError) as error:
                    value = {"problem": str(error)}
                self.stamp, self.value = now, value
            return self.value


class Membership:
    """Who can see each notebook. Used in every identity mode."""

    def __init__(self, desk: str | None) -> None:
        self.dir = desk_dir(desk) if desk else None
        self.file = os.path.join(self.dir, "membership.json") if self.dir else None
        self.history = journal(os.path.join(self.dir, "people.jsonl")) if self.dir else None
        self.read = _Cached(self.file, lambda raw: {"members": {} if raw is None else check_membership(raw)}, {"members": {}})
        self.write_lock = threading.Lock()

    def can_see(self, person: Person | None, slug: str) -> bool:
        """May this person open this notebook? The single check."""
        if person is None:
            return False
        if person.owner or "editor" in person.roles:
            return True
        state = self.read()
        if state.get("problem"):
            return False
        ids = state["members"].get(slug)
        return ids is None or person.id in ids

    def members(self, slug: str) -> list[str] | None:
        """The member ids of a notebook, or None when it is open to the whole desk."""
        state = self.read()
        if state.get("problem"):
            raise refuse(f"The membership file is not usable ({state['problem']}).", 409)
        return state["members"].get(slug)

    def set_members(self, slug: str, ids: list[str] | None, by: Person, *, known: Iterable[str],
                    everyone: Iterable[str] = ()) -> tuple[dict[str, Any], list[str]]:
        """Replace a notebook's members; None opens it to the whole desk. ``known`` is who is at
        the desk now; ``everyone`` is who could see the notebook while it was open. Returns the
        answer and the ids that lost access."""
        if self.file is None or self.history is None:
            raise refuse("This desk has no place to keep membership.", 409)
        with self.write_lock:
            state = self.read()
            if state.get("problem"):
                raise refuse(f"The membership file is not usable ({state['problem']}). Repair or remove it first.", 409)
            before = state["members"].get(slug)
            after = dict(state["members"])
            if ids is None:
                after.pop(slug, None)
            else:
                allowed = set(known)
                clean = list(dict.fromkeys(ids))
                # Only someone newly added must be at the desk now; a revoked member may stay listed.
                for i in clean:
                    if i not in allowed and not (before and i in before):
                        raise refuse(f'Nobody called "{i}" at this desk.', 404)
                after[slug] = clean
            write_json(self.file, after)
            self.history.append(by.actor, "members.set", {"notebook": slug, "members": None if ids is None else after[slug]})
        # Whoever lost access has their streams on this notebook closed.
        gone = list(everyone) if before is None else before
        lost = [i for i in gone if ids is not None and i not in after[slug]]
        return {"members": None if ids is None else after[slug]}, lost


class People:
    """The desk's people in local mode. ``seal_key`` is the key (or a function giving it);
    ``owner_hash`` gives the current hash of the owner's secret."""

    def __init__(self, desk: str | None, *, seal_key: bytes | Callable[[], bytes], owner_actor: str,
                 owner_hash: Callable[[], str | None], membership: Membership | None = None) -> None:
        oid = owner_actor.removeprefix("human:")
        self.owner = Person(actor=owner_actor, roles=list(ROLES), name=oid, owner=True)
        self.seal_key = seal_key
        self.owner_hash = owner_hash
        self.dir = desk_dir(desk) if desk else None
        self.file = os.path.join(self.dir, "people.json") if self.dir else None
        self.history = journal(os.path.join(self.dir, "people.jsonl")) if self.dir else None
        self.membership = membership or Membership(desk)
        self.read = _Cached(self.file, self._parse, {"people": []})
        self.write_lock = threading.Lock()
        self.listeners: list[Callable[[dict[str, Any]], None]] = []

    # --- the file ----------------------------------------------------------------------------

    def seal(self, people: list[dict[str, Any]]) -> str:
        key = self.seal_key() if callable(self.seal_key) else self.seal_key
        return hmac.new(key, dumps_js(people).encode(), hashlib.sha256).hexdigest()

    def _parse(self, raw: Any) -> dict[str, Any]:
        if raw is None:
            return {"people": []}
        listed = check_people(raw.get("people") if isinstance(raw, dict) else None)
        sealed = raw.get("seal")
        if not same_secret("" if sealed is None else js_string(sealed), self.seal(listed)):
            raise ValueError("its seal does not match: it was changed outside stringer, or by a server with a different key")
        return {"people": listed}

    def _save(self, people: list[dict[str, Any]]) -> None:
        check_people(people)
        assert self.file is not None
        write_json(self.file, {"people": people, "seal": self.seal(people)})

    def _editing(self) -> list[dict[str, Any]]:
        if self.file is None:
            raise refuse("This desk has no place to keep people.", 409)
        state = self.read()
        if state.get("problem"):
            raise refuse(UNUSABLE.format(problem=state["problem"]), 409)
        return [{**p, "roles": list(p["roles"])} for p in state["people"]]

    def on(self, fn: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self.listeners.append(fn)
        return lambda: self.listeners.remove(fn)

    def _tell(self, event: dict[str, Any]) -> None:
        for fn in list(self.listeners):
            try:
                fn(event)
            except Exception:  # noqa: BLE001 - a listener never stops a write
                pass

    @staticmethod
    def as_person(p: dict[str, Any]) -> Person:
        return Person(actor=f"human:{p['id']}", roles=list(p["roles"]), name=p["name"])

    def active(self) -> list[dict[str, Any]]:
        return [p for p in self.read().get("people") or [] if not p.get("revoked_at")]

    # --- signing in --------------------------------------------------------------------------

    def who_is(self, secret: Any) -> Person | None:
        """The person this secret signs in, or None."""
        if not isinstance(secret, str) or not secret:
            return None
        if matches_hash(secret, self.owner_hash()):
            return self.owner
        state = self.read()
        if state.get("problem"):
            return None
        found = None
        # Every stored hash is compared, so the time taken does not say which one matched.
        for p in state["people"]:
            if p.get("revoked_at"):
                continue
            if matches_hash(secret, p.get("hash")) and found is None:
                found = p
        return self.as_person(found) if found is not None else None

    def binding(self, pid: str) -> tuple[Person, str] | None:
        """A signed-in person as they are now, and the hash their sign-in rests on, or None when
        they are revoked, gone, or the people file is not usable."""
        if pid == self.owner.id:
            hashed = self.owner_hash()
            return (self.owner, hashed) if hashed else None
        state = self.read()
        if state.get("problem"):
            return None
        p = next((x for x in state["people"] if x.get("id") == pid and not x.get("revoked_at")), None)
        return (self.as_person(p), p["hash"]) if p is not None else None

    def can_see(self, person: Person | None, slug: str) -> bool:
        return self.membership.can_see(person, slug)

    # --- the roster --------------------------------------------------------------------------

    def list(self) -> list[Person]:
        """Everyone at the desk who can sign in, the owner first."""
        return [self.owner, *[self.as_person(p) for p in self.active()]]

    def roster(self) -> dict[str, Any]:
        """The desk's people as an editor sees them. Never a hash."""
        state = self.read()
        return {"problem": state.get("problem"), "people": [
            {"id": self.owner.id, "name": self.owner.name, "roles": list(self.owner.roles), "owner": True},
            *[{"id": p["id"], "name": p["name"], "roles": p["roles"], "added_by": p.get("added_by"), "added_at": p.get("added_at"),
               "issued_at": p.get("issued_at"), "revoked_at": p.get("revoked_at")} for p in state.get("people") or []]]}

    def _find(self, people: list[dict[str, Any]], pid: Any) -> dict[str, Any]:
        p = next((x for x in people if x.get("id") == pid), None)
        if p is None:
            raise refuse(f'Nobody called "{"" if pid is None else js_string(pid)}" at this desk.', 404)
        return p

    @staticmethod
    def _clean_roles(roles: Any) -> list[str]:
        if not isinstance(roles, list) or any(r not in ROLES for r in roles):
            raise refuse(f"Roles must be any of: {', '.join(ROLES)}.", 400)
        return [r for r in ROLES if r in roles]

    def add(self, name: Any, roles: Any, by: Person) -> tuple[Person, str]:
        """Add a person. Returns them with their secret, which is not kept and cannot be shown again."""
        with self.write_lock:
            people = self._editing()
            display = trim("" if name is None else js_string(name))
            display = re.sub(f"{S}+", " ", display)[:80]
            pid = slug_of(display)
            if not pid or not ID.fullmatch(pid):
                raise refuse("Give the person a name with letters or numbers in it.", 400)
            if pid == self.owner.id:
                raise refuse(f'"{pid}" is the desk owner\'s name here. Add this person with a fuller name.', 409)
            if any(p.get("id") == pid for p in people):
                raise refuse(f'There is already someone called "{pid}" at this desk. Reissue their link, or use a fuller name.', 409)
            secret = new_secret()
            at = now_iso()
            p = {"id": pid, "name": display, "roles": self._clean_roles([] if roles is None else roles), "hash": hash_secret(secret),
                 "added_by": by.actor, "added_at": at, "issued_at": at}
            self._save([*people, p])
            assert self.history is not None
            self.history.append(by.actor, "person.add", {"id": pid, "name": display, "roles": p["roles"]})
        return self.as_person(p), secret

    def reissue(self, pid: Any, by: Person) -> tuple[Person, str]:
        """A new sign-in link for a person. Their old one stops working. Reinstates a revoked person."""
        with self.write_lock:
            people = self._editing()
            p = self._find(people, pid)
            secret = new_secret()
            was = bool(p.get("revoked_at"))
            p["hash"] = hash_secret(secret)
            p["issued_at"] = now_iso()
            p.pop("revoked_at", None)
            self._save(people)
            assert self.history is not None
            self.history.append(by.actor, "person.reissue", {"id": p["id"], **({"reinstated": True} if was else {})})
        self._tell({"type": "signed-out", "id": p["id"]})
        return self.as_person(p), secret

    def revoke(self, pid: Any, by: Person) -> dict[str, Any]:
        """Revoke a person: their secret stops working at once and their open streams are closed."""
        with self.write_lock:
            people = self._editing()
            p = self._find(people, pid)
            if p.get("revoked_at"):
                return {"ok": True}
            p["revoked_at"] = now_iso()
            p["hash"] = None
            self._save(people)
            assert self.history is not None
            self.history.append(by.actor, "person.revoke", {"id": p["id"]})
        self._tell({"type": "signed-out", "id": p["id"]})
        return {"ok": True}

    def set_roles(self, pid: Any, roles: Any, by: Person) -> Person:
        with self.write_lock:
            people = self._editing()
            p = self._find(people, pid)
            after = self._clean_roles(roles)
            if p.get("revoked_at"):
                raise refuse(f"{p['name']} is revoked. Reissue their link first.", 409)
            p["roles"] = after
            self._save(people)
            assert self.history is not None
            self.history.append(by.actor, "person.roles", {"id": p["id"], "roles": after})
        self._tell({"type": "changed", "id": p["id"]})
        return self.as_person(p)

    # --- membership, with the desk's people as the known ids ---------------------------------

    def members(self, slug: str) -> list[str] | None:
        return self.membership.members(slug)

    def set_members(self, slug: str, ids: list[str] | None, by: Person) -> dict[str, Any]:
        active = [p["id"] for p in self.active()]
        out, lost = self.membership.set_members(slug, ids, by, known=[self.owner.id, *active], everyone=active)
        for pid in lost:
            self._tell({"type": "left", "id": pid, "slug": slug})
        return out

    def picture(self, slug: str, viewer: Person | None, here: Iterable[Person | None] | None) -> dict[str, Any]:
        return picture(self.membership, slug, viewer, here, {p.id: p.name or p.id for p in self.list()})


def picture(membership: Membership, slug: str, viewer: Person | None, here: Iterable[Person | None] | None,
            names: dict[str, str]) -> dict[str, Any]:
    """What one person sees of a notebook's people: its members, and who else has it open now
    (``here`` is None when that cannot be told)."""
    members, problem = None, None
    try:
        members = membership.members(slug)
    except AdminError as error:
        problem = error.message
    others: list[str] | None = None
    if here is not None:
        seen: dict[str, str] = {}
        for p in here:
            if p is not None and (viewer is None or p.id != viewer.id):
                seen[p.id] = p.name or p.id
        others = list(seen.values())
    return {"members": [{"id": i, "name": names.get(i, i)} for i in members] if members is not None else None,
            "here": others, "problem": problem}
