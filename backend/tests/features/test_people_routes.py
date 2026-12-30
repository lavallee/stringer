"""The people feature's reads and commands, and membership applied to every notebook route. Also
proxy mode."""
import json

import pytest
from starlette.testclient import TestClient
from stringer.identity import MANAGED_ELSEWHERE
from support import guard_headers
from test_identity_support import GUARD, PeopleDesk

HTTPS = "https://testserver"


class Browser:
    """One person's browser: signed in with their link, holding their CSRF token."""

    def __init__(self, app, secret=None, headers=None):
        self.client = TestClient(app, base_url=HTTPS)
        self.headers = headers or {}
        if secret is not None:
            r = self.client.post("/api/signin", json={"token": secret}, headers=GUARD)
            assert r.status_code == 200, r.text
        got = self.client.get("/api/session", headers=self.headers)
        self.csrf = got.json().get("csrf") if got.status_code == 200 else ""

    def get(self, path):
        return self.client.get("/api" + path, headers=self.headers)

    def do(self, name, body):
        return self.client.post(f"/api/commands/{name}", json=body, headers={**guard_headers(self.csrf), **self.headers})


@pytest.fixture
def desk(tmp_path):
    return PeopleDesk(tmp_path)


@pytest.fixture
def at(desk):
    """The app running, the owner signed in, and Ana Ruiz, Bo, Ed and Rita added."""
    token = desk.owner_token()
    with TestClient(desk.app(), base_url=HTTPS) as running:
        app = running.app
        owner = Browser(app, token)
        people = {"owner": owner}
        for name, roles in [("Ana Ruiz", ["reporter"]), ("Bo", ["reporter"]), ("Ed", ["editor"]), ("Rita", [])]:
            r = owner.do("person-add", {"name": name, "roles": roles})
            assert r.status_code == 200, r.text
            assert r.json()["link"].startswith("/#token=") and len(r.json()["link"]) == len("/#token=") + 32
            people[r.json()["person"]["id"]] = Browser(app, r.json()["link"].removeprefix("/#token="))
        people["app"] = app
        people["token"] = token
        yield people


def actors(desk, slug, op):
    rows = [json.loads(line) for line in (desk.desk / slug / "calls.jsonl").read_text().splitlines()]
    return [r["actor"] for r in rows if r["argv"][:2] == op]


def test_the_owner_token_works_on_a_desk_with_no_people_file_and_nothing_else_does(desk):
    token = desk.owner_token()
    with TestClient(desk.app(), base_url=HTTPS) as running:
        assert not (desk.desk / ".desk" / "people.json").exists()
        owner = Browser(running.app, token)
        d = owner.get("/desk")
        assert d.status_code == 200
        assert d.json()["person"] == {"id": "owner", "name": "owner", "roles": ["reporter", "editor"], "owner": True}
        assert sorted(n["slug"] for n in d.json()["notebooks"]) == ["closed-nb", "open-nb"]
        assert d.json()["features"]["people"] == {"manage": True, "auth": "local"}
        assert Browser(running.app).get("/desk").status_code == 401
        assert running.post("/api/signin", json={"token": "not-a-secret"}, headers=GUARD).status_code == 401
        assert Browser(running.app).get("/nb/open-nb/events").status_code == 401


def test_an_editor_adds_people_and_each_link_signs_them_in_as_themselves(at, desk):
    stored = (desk.desk / ".desk" / "people.json").read_text()
    assert "/#token=" not in stored
    assert at["ana-ruiz"].get("/desk").json()["person"] == {"id": "ana-ruiz", "name": "Ana Ruiz", "roles": ["reporter"], "owner": False}
    # A non-editor cannot see or manage the roster.
    assert at["ana-ruiz"].get("/people").status_code == 403
    assert at["ana-ruiz"].do("person-add", {"name": "Zed", "roles": ["editor"]}).status_code == 403
    assert at["ana-ruiz"].do("person-revoke", {"id": "bo"}).status_code == 403
    assert at["rita"].do("person-add", {"name": "Zed", "roles": []}).status_code == 403
    assert at["ana-ruiz"].get("/desk").json()["features"]["people"]["manage"] is False
    # An editor can.
    roster = at["ed"].get("/people").json()
    assert roster["mode"] == "local" and roster["problem"] is None and len(roster["people"]) == 5
    assert not any("hash" in p for p in roster["people"])
    assert at["ed"].do("person-roles", {"id": "rita", "roles": ["superuser"]}).status_code == 400
    assert at["ed"].do("person-revoke", {"id": "nobody"}).status_code == 404


def test_roles_are_enforced_on_the_server_and_writes_are_attributed_to_the_person(at, desk):
    def act(who, action, params):
        return at[who].do("act", {"slug": "open-nb", "action": action, "params": params})
    assert act("ana-ruiz", "claim.status", {"id": "C1", "status": "verified"}).status_code == 200
    assert act("ed", "claim.status", {"id": "C1", "status": "verified"}).status_code == 403
    assert act("ed", "directive.add", {"text": "primary sources only"}).status_code == 403
    assert act("ed", "claim.status", {"id": "C1", "status": "needs-2nd"}).status_code == 200
    assert act("rita", "claim.status", {"id": "C1", "status": "needs-2nd"}).status_code == 403
    assert act("rita", "source.read", {"id": "A1"}).status_code == 200
    assert at["rita"].do("notebook-open", {"title": "Mine"}).status_code == 403
    assert at["rita"].get("/desk").json()["actions"] == ["source.read"]
    assert actors(desk, "open-nb", ["claim", "status"]) == ["human:ana-ruiz", "human:ed"]
    assert actors(desk, "open-nb", ["source", "read"]) == ["human:rita"]
    assert actors(desk, "open-nb", ["directive", "add"]) == []


def test_each_person_reads_their_own_marks_and_who_else_is_here(at):
    assert list(at["ana-ruiz"].get("/nb/open-nb/mine").json()["opened"]) == ["A1"]
    assert at["bo"].get("/nb/open-nb/mine").json()["opened"] == {}
    hub = at["app"].services.hubs.get("open-nb")
    # Until the hub records who opened each stream, who is here cannot be told (null); once it
    # does, a stream that names nobody is not counted.
    plain = hub.subscribe()
    try:
        assert at["bo"].get("/nb/open-nb/people").json()["here"] == ([] if hasattr(plain, "actor") else None)
    finally:
        hub.unsubscribe(plain)
    # With it recorded, the others' names are listed and the reader's own is not.
    subs = []
    for actor, name in [("human:ana-ruiz", "Ana Ruiz"), ("human:bo", "Bo"), ("human:ana-ruiz", "Ana Ruiz")]:
        sub = hub.subscribe()
        sub.actor, sub.name = actor, name
        subs.append(sub)
    try:
        assert at["bo"].get("/nb/open-nb/people").json()["here"] == ["Ana Ruiz"]
        assert sorted(at["ed"].get("/nb/open-nb/people").json()["here"]) == ["Ana Ruiz", "Bo"]
    finally:
        for sub in subs:
            hub.unsubscribe(sub)
    assert at["bo"].get("/nb/open-nb/people").json()["here"] == []


def test_membership_hides_a_notebook_from_non_members_on_the_desk_list_reads_streams_and_commands(at, desk):
    on = at["ana-ruiz"].do("members-set", {"slug": "closed-nb", "on": True})
    assert on.status_code == 200 and on.json() == {"members": ["ana-ruiz"]}

    def slugs(who):
        return sorted(n["slug"] for n in at[who].get("/desk").json()["notebooks"])
    assert slugs("bo") == ["open-nb"]
    assert slugs("rita") == ["open-nb"]
    assert slugs("ana-ruiz") == slugs("ed") == slugs("owner") == ["closed-nb", "open-nb"]
    hidden = {"error": 'No notebook "closed-nb" on this desk.'}
    for path in ["/nb/closed-nb/page?path=index.md", "/nb/closed-nb/people", "/nb/closed-nb/picture", "/nb/closed-nb/mine",
                 "/nb/closed-nb/trail", "/nb/closed-nb/standing", "/nb/closed-nb/events", "/nb/closed-nb/story/people"]:
        r = at["bo"].get(path)
        assert r.status_code == 404 and r.json() == hidden, path
    assert at["bo"].get("/nb/no-such-nb/picture").json() == {"error": 'No notebook "no-such-nb" on this desk.'}  # the same answer
    assert at["bo"].do("act", {"slug": "closed-nb", "action": "question.add", "params": {"text": "x"}}).status_code == 404
    assert at["rita"].do("act", {"slug": "closed-nb", "action": "source.read", "params": {"id": "A1"}}).status_code == 404
    assert at["bo"].do("members-set", {"slug": "closed-nb", "add": "bo"}).status_code == 404
    assert at["bo"].do("standing-rewrite", {"slug": "closed-nb"}).status_code == 404
    assert at["ana-ruiz"].get("/nb/closed-nb/page?path=index.md").status_code == 200
    assert at["ed"].get("/nb/closed-nb/picture").status_code == 200
    # A member adds Bo; Bo is in. Removing Bo closes Bo's open stream on it.
    assert at["ana-ruiz"].do("members-set", {"slug": "closed-nb", "add": "bo"}).status_code == 200
    assert at["bo"].get("/nb/closed-nb/picture").status_code == 200
    assert [m["name"] for m in at["bo"].get("/nb/closed-nb/people").json()["members"]] == ["Ana Ruiz", "Bo"]
    hub = at["app"].services.hubs.get("closed-nb")
    stream = hub.subscribe()
    stream.actor = "human:bo"
    assert at["ana-ruiz"].do("members-set", {"slug": "closed-nb", "remove": "bo"}).status_code == 200
    assert stream.closed
    assert at["bo"].get("/nb/closed-nb/events").status_code == 404
    # A reader cannot switch membership on.
    assert at["rita"].do("members-set", {"slug": "open-nb", "on": True}).status_code == 403
    rows = [json.loads(line) for line in (desk.desk / ".desk" / "people.jsonl").read_text().splitlines()]
    assert [(r["by"], r["members"]) for r in rows if r["event"] == "members.set"] == [
        ("human:ana-ruiz", ["ana-ruiz"]), ("human:ana-ruiz", ["ana-ruiz", "bo"]), ("human:ana-ruiz", ["ana-ruiz"])]


def test_members_set_takes_a_whole_list_and_null_opens_the_notebook(at, desk):
    assert at["ed"].do("members-set", {"slug": "open-nb", "members": ["bo", "rita"]}).json() == {"members": ["bo", "rita"]}
    assert at["ana-ruiz"].get("/nb/open-nb/picture").status_code == 404
    assert at["ana-ruiz"].do("members-set", {"slug": "open-nb", "members": None}).status_code == 404  # not a member: hidden
    assert at["bo"].do("members-set", {"slug": "open-nb", "members": ["bo", "nobody"]}).status_code == 404
    assert at["bo"].do("members-set", {"slug": "open-nb", "members": "bo"}).status_code == 400
    assert at["bo"].do("members-set", {"slug": "open-nb"}).status_code == 400
    assert at["bo"].do("members-set", {"slug": "open-nb", "members": None}).json() == {"members": None}
    assert at["ana-ruiz"].get("/nb/open-nb/picture").status_code == 200
    assert json.loads((desk.desk / ".desk" / "membership.json").read_text()) == {}


def test_switching_on_names_the_opener_and_whoever_switched_it_on(at):
    assert at["bo"].do("members-set", {"slug": "open-nb", "on": True}).json() == {"members": ["ana-ruiz", "bo"]}
    assert at["bo"].do("members-set", {"slug": "open-nb", "on": True}).json() == {"members": ["ana-ruiz", "bo"]}  # already on
    assert at["ana-ruiz"].do("members-set", {"slug": "open-nb", "off": True}).json() == {"members": None}
    assert at["owner"].do("members-set", {"slug": "open-nb", "on": True}).json() == {"members": ["ana-ruiz"]}
    assert at["ana-ruiz"].do("members-set", {"slug": "closed-nb", "add": "bo"}).status_code == 409  # open to the desk
    people = at["ana-ruiz"].get("/nb/open-nb/people").json()
    assert people["canManage"] is True and [p["id"] for p in people["people"]] == ["owner", "ana-ruiz", "bo", "ed", "rita"]
    assert at["rita"].get("/nb/closed-nb/people").json()["canManage"] is False


def test_revoking_a_person_refuses_their_session_at_once_and_closes_their_streams(at):
    hub = at["app"].services.hubs.get("open-nb")
    stream = hub.subscribe()
    stream.actor = "human:bo"
    assert at["ed"].do("person-revoke", {"id": "bo"}).status_code == 200
    assert stream.closed
    assert at["bo"].get("/desk").status_code == 401
    assert at["bo"].get("/nb/open-nb/events").status_code == 401


def test_reissuing_a_link_invalidates_the_old_secret(at):
    r = at["owner"].do("person-reissue", {"id": "rita"})
    assert r.status_code == 200 and r.json()["person"]["id"] == "rita"
    assert at["rita"].get("/desk").status_code == 401
    assert Browser(at["app"], r.json()["link"].removeprefix("/#token=")).get("/desk").status_code == 200


# --- proxy mode ------------------------------------------------------------------------------------

ED = {"x-authentik-uid": "human:ed", "x-authentik-groups": "stringer-editors"}
BO = {"x-authentik-uid": "human:bo", "x-authentik-groups": "stringer|stringer-reporters"}
RITA = {"x-authentik-uid": "human:rita", "x-authentik-groups": "stringer"}


def test_behind_a_proxy_people_are_read_only_and_membership_still_applies(tmp_path):
    desk = PeopleDesk(tmp_path, STRINGER_AUTH="proxy")
    with TestClient(desk.app(), base_url=HTTPS) as running:
        ed, bo, rita = (Browser(running.app, headers=h) for h in (ED, BO, RITA))
        for name, body in [("person-add", {"name": "Zed", "roles": []}), ("person-reissue", {"id": "bo"}),
                           ("person-revoke", {"id": "bo"}), ("person-roles", {"id": "bo", "roles": []})]:
            r = ed.do(name, body)
            assert r.status_code == 409 and r.json() == {"error": MANAGED_ELSEWHERE}, name
        roster = ed.get("/people").json()
        assert roster["mode"] == "proxy" and roster["readOnly"] is True
        assert {p["id"]: p["roles"] for p in roster["people"]} == {"ana-ruiz": None, "ed": ["editor"]}
        assert roster["people"][0]["notebooks"] == ["closed-nb", "open-nb"]
        assert bo.get("/people").status_code == 403
        assert not (desk.config / "owner.json").exists() and not (desk.desk / ".desk" / "people.json").exists()
        assert ed.get("/desk").json()["features"]["people"] == {"manage": False, "auth": "proxy"}
        # Membership is stringer's own: only someone seen at the desk can be named.
        assert bo.do("members-set", {"slug": "closed-nb", "on": True}).json() == {"members": ["ana-ruiz", "bo"]}
        assert bo.get("/nb/closed-nb/picture").status_code == 200
        assert rita.get("/nb/closed-nb/picture").status_code == 404
        assert [n["slug"] for n in rita.get("/desk").json()["notebooks"]] == ["open-nb"]
        assert ed.get("/nb/closed-nb/picture").status_code == 200
        assert ed.do("members-set", {"slug": "closed-nb", "add": "zed"}).status_code == 404
        assert ed.do("members-set", {"slug": "closed-nb", "add": "ed"}).json() == {"members": ["ana-ruiz", "bo", "ed"]}
