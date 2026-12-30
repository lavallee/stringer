"""stringer's own sign-in (``STRINGER_AUTH=local``) and the proxy mode, refusals first: the token
exchange, the session cookie, expiry, revocation, the limiter, the command guard under the
cookie, a people file that fails closed, and a proxy that ignores cookies and tokens."""
import contextlib
import json
import os
import stat

import pytest
from starlette.testclient import TestClient
from stringer import identity
from stringer.identity import COOKIE, FixedWindow, Owner, Sessions
from stringer.people import hash_secret
from support import guard_headers
from test_identity_support import GUARD, PeopleDesk, session

HTTPS = "https://testserver"


@pytest.fixture
def desk(tmp_path):
    return PeopleDesk(tmp_path)


@contextlib.contextmanager
def also(client):
    """Another browser on the same running app (its lifespan is already running)."""
    yield TestClient(client.app, base_url=HTTPS)


def signin(client, token, **headers):
    return client.post("/api/signin", json={"token": token}, headers={**GUARD, **headers})


def command(client, name, body, *, csrf=None, **extra):
    csrf = csrf or session(client)
    return client.post(f"/api/commands/{name}", json=body, headers={**guard_headers(csrf), **extra})


@pytest.fixture
def local(desk):
    token = desk.owner_token()
    with TestClient(desk.app(), base_url=HTTPS) as client:
        client.token = token
        yield client


def owner_in(client):
    r = signin(client, client.token)
    assert r.status_code == 200, r.text
    return r


def add(client, name, roles):
    r = command(client, "person-add", {"name": name, "roles": roles})
    assert r.status_code == 200, r.text
    return r.json()["link"].removeprefix("/#token=")


# --- refusals --------------------------------------------------------------------------------------

def test_nothing_is_open_without_a_session(local):
    for path in ["/api/desk", "/api/session", "/api/people", "/api/nb/open-nb/picture", "/api/nb/open-nb/events"]:
        r = local.get(path)
        assert r.status_code == 401 and r.json() == {"error": "Sign-in required"}, path
    assert local.get("/healthz").status_code == 200


def test_a_bad_token_gets_401_and_no_cookie(local):
    for body in [{"token": "not-a-secret"}, {"token": ""}, {"token": None}, {"token": 5}, {}, {"token": "x" * 500}]:
        r = local.post("/api/signin", json=body, headers=GUARD)
        assert r.status_code == 401, body
        assert r.json() == {"error": identity.BAD_LINK}
        assert "set-cookie" not in r.headers
    r = local.post("/api/signin", content=b"not json", headers=GUARD)
    assert r.status_code == 401 and "set-cookie" not in r.headers
    assert local.get("/api/desk").status_code == 401


def test_the_exchange_refuses_a_cross_site_or_unmarked_request(local):
    assert local.post("/api/signin", json={"token": local.token}).status_code == 403
    assert signin(local, local.token, Origin="https://elsewhere.example").status_code == 403
    assert signin(local, local.token, **{"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert local.post("/api/signin", json={"token": local.token}, headers={"X-Requested-With": "other"}).status_code == 403
    assert not local.cookies.get(COOKIE)


def test_the_token_is_only_taken_from_the_body(local):
    assert local.get(f"/api/desk?token={local.token}").status_code == 401
    assert local.get("/api/desk", headers={"Authorization": f"Bearer {local.token}"}).status_code == 401
    assert local.get("/api/signin").status_code == 401  # only POST is public


def test_failed_sign_ins_are_limited_per_source_address(desk):
    token = desk.owner_token()
    app = desk.app()
    with TestClient(app, base_url=HTTPS) as client:
        app.services.identity.limiter = FixedWindow(limit=3, window=600)
        for _ in range(3):
            assert signin(client, "wrong").status_code == 401
        r = signin(client, token)  # even the right token waits out the window
        assert r.status_code == 429 and "Too many failed sign-ins" in r.json()["error"]
        assert int(r.headers["retry-after"]) > 0
        assert "set-cookie" not in r.headers


def test_the_limiter_counts_per_key_in_fixed_windows():
    now = [1000.0]
    lim = FixedWindow(limit=2, window=60, clock=lambda: now[0])
    lim.fail("a")
    lim.fail("a")
    assert lim.blocked("a") is not None and lim.blocked("b") is None
    now[0] = 1021.0  # same window [960, 1020) ended
    assert lim.blocked("a") is None
    lim.fail("a")
    assert lim.blocked("a") is None
    small = FixedWindow(limit=1, window=60, clock=lambda: now[0], max_keys=10)
    for i in range(50):
        small.fail(str(i))
    assert len(small.counts) <= 10


def test_a_revoked_persons_token_gets_401(local):
    owner_in(local)
    secret = add(local, "Bo", ["reporter"])
    assert command(local, "person-revoke", {"id": "bo"}).status_code == 200
    with also(local) as other:
        r = signin(other, secret)
        assert r.status_code == 401 and "set-cookie" not in r.headers


# --- the exchange ----------------------------------------------------------------------------------

def test_a_good_token_sets_the_cookie_and_returns_the_person(local):
    r = owner_in(local)
    assert r.json()["person"] == {"id": "owner", "name": "owner", "roles": ["reporter", "editor"], "owner": True, "actor": "human:owner"}
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    for flag in ["HttpOnly", "SameSite=strict", "Secure", "Path=/"]:
        assert flag.lower() in cookie.lower(), flag
    raw = local.cookies.get(COOKIE)
    assert raw and raw != local.token
    desk = local.get("/api/desk").json()
    assert desk["person"] == {"id": "owner", "name": "owner", "roles": ["reporter", "editor"], "owner": True}
    assert desk["actor"] == "human:owner"
    assert local.get("/api/session").json()["display_name"] == "owner"
    assert local.get("/api/session").json()["auth"] == "links"
    # Only a hash of the session id is kept, readable by this user only.
    file = os.path.join(local.app.services.settings.config_dir, "sessions.json")
    text = open(file).read()
    assert raw not in text and local.token not in text
    assert stat.S_IMODE(os.stat(file).st_mode) == 0o600
    owner_file = os.path.join(local.app.services.settings.config_dir, "owner.json")
    assert local.token not in open(owner_file).read() and hash_secret(local.token) in open(owner_file).read()
    assert stat.S_IMODE(os.stat(owner_file).st_mode) == 0o600


def test_the_owner_token_can_be_exchanged_again(local):
    first = owner_in(local).headers["set-cookie"]
    with also(local) as other:
        second = signin(other, local.token)
        assert second.status_code == 200 and second.headers["set-cookie"] != first
        assert other.get("/api/desk").status_code == 200
    assert local.get("/api/desk").status_code == 200  # the first session is still good


def test_signing_in_again_replaces_the_old_session(local):
    owner_in(local)
    old = local.cookies.get(COOKIE)
    owner_in(local)
    assert local.cookies.get(COOKIE) != old
    with also(local) as stale:
        stale.cookies.set(COOKIE, old)
        assert stale.get("/api/desk").status_code == 401


def test_the_cookie_is_not_secure_only_over_plain_http_to_a_loopback_host(desk):
    token = desk.owner_token()
    app = desk.app()
    for base, secure in [("http://127.0.0.1:8900", False), ("http://localhost:8900", False), ("http://[::1]:8900", False),
                         ("https://127.0.0.1:8900", True), ("http://desk.example", True), ("https://desk.example", True)]:
        with TestClient(app, base_url=base) as client:
            r = signin(client, token)
            assert r.status_code == 200, base
            assert ("secure" in r.headers["set-cookie"].lower()) is secure, base


def test_sign_out_ends_the_session(local):
    owner_in(local)
    raw = local.cookies.get(COOKIE)
    r = local.post("/api/signout", headers=GUARD)
    assert r.status_code == 200 and f'{COOKIE}=""' in r.headers["set-cookie"]
    with also(local) as stale:
        stale.cookies.set(COOKIE, raw)
        assert stale.get("/api/desk").status_code == 401
    assert local.post("/api/signout").status_code == 403  # unmarked


def test_a_session_expires_and_is_pruned_on_start(desk, monkeypatch):
    token = desk.owner_token()
    now = [1_000_000.0]
    monkeypatch.setattr(identity.time, "time", lambda: now[0])
    app = desk.app()
    with TestClient(app, base_url=HTTPS) as client:
        assert signin(client, token).status_code == 200
        now[0] += 29 * 86400
        assert client.get("/api/desk").status_code == 200  # used: the expiry slides
        now[0] += 29 * 86400
        assert client.get("/api/desk").status_code == 200
        now[0] += 31 * 86400
        assert client.get("/api/desk").status_code == 401
    sessions = Sessions(os.path.join(desk.config, "sessions.json"), clock=lambda: now[0])
    sessions.create("owner", "h")
    now[0] += 31 * 86400
    assert Sessions(sessions.file, clock=lambda: now[0]).load() == 1
    assert json.load(open(sessions.file)) == {"sessions": {}}


def test_session_days_are_a_setting(tmp_path, monkeypatch):
    desk = PeopleDesk(tmp_path, STRINGER_SESSION_DAYS="1")
    token = desk.owner_token()
    now = [1_000_000.0]
    monkeypatch.setattr(identity.time, "time", lambda: now[0])
    with TestClient(desk.app(), base_url=HTTPS) as client:
        assert signin(client, token).status_code == 200
        now[0] += 2 * 86400
        assert client.get("/api/desk").status_code == 401


# --- revocation and reissue end sessions ----------------------------------------------------------

def test_revoke_and_reissue_kill_sessions(local):
    owner_in(local)
    bo_secret, rita_secret = add(local, "Bo", ["reporter"]), add(local, "Rita", [])
    with also(local) as bo, also(local) as rita:
        assert signin(bo, bo_secret).status_code == 200 and signin(rita, rita_secret).status_code == 200
        assert bo.get("/api/desk").json()["person"]["id"] == "bo"
        assert command(local, "person-revoke", {"id": "bo"}).status_code == 200
        assert bo.get("/api/desk").status_code == 401
        assert bo.get("/api/nb/open-nb/events").status_code == 401  # a stream reconnecting is refused
        r = command(local, "person-reissue", {"id": "rita"})
        assert r.status_code == 200
        assert rita.get("/api/desk").status_code == 401
        assert signin(rita, rita_secret).status_code == 401
        assert signin(rita, r.json()["link"].removeprefix("/#token=")).status_code == 200
        assert rita.get("/api/desk").json()["person"]["id"] == "rita"
    rows = json.load(open(os.path.join(local.app.services.settings.config_dir, "sessions.json")))["sessions"]
    assert sorted(r["who"] for r in rows.values()) == ["owner", "rita"]


def test_a_session_resting_on_an_old_secret_ends_even_if_the_store_is_restored(local, desk):
    owner_in(local)
    secret = add(local, "Bo", ["reporter"])
    before = (desk.desk / ".desk" / "people.json").read_text()
    with also(local) as bo:
        assert signin(bo, secret).status_code == 200
        command(local, "person-reissue", {"id": "bo"})
        (desk.desk / ".desk" / "people.json").write_text(before)  # a backup put back
        assert bo.get("/api/desk").status_code == 401  # its session was deleted at the reissue
        assert signin(bo, secret).status_code == 200  # the restored file is what it is: its link works


def test_roles_change_on_the_next_request(local):
    owner_in(local)
    secret = add(local, "Bo", [])
    with also(local) as bo:
        signin(bo, secret)
        assert bo.get("/api/desk").json()["roles"] == []
        assert command(local, "person-roles", {"id": "bo", "roles": ["reporter"]}).status_code == 200
        assert bo.get("/api/desk").json()["roles"] == ["reporter"]


def test_rotating_the_owner_link_ends_owner_sessions(local, desk):
    owner_in(local)
    fresh = identity.reset_owner_link(desk.settings())
    assert local.get("/api/desk").status_code == 401
    assert signin(local, local.token).status_code == 401
    with also(local) as again:
        assert signin(again, fresh).status_code == 200
        assert command(again, "person-add", {"name": "Cy", "roles": []}).status_code == 200  # the seal key is kept


# --- the command guard under the cookie -----------------------------------------------------------

def test_the_command_guard_still_holds_under_the_cookie(local):
    owner_in(local)
    csrf = session(local)
    body = {"name": "Dee", "roles": []}
    path = "/api/commands/person-add"
    bad = [({**guard_headers(csrf), "X-CSRF-Token": "wrong"}, 403),
           ({k: v for k, v in guard_headers(csrf).items() if k != "X-CSRF-Token"}, 403),
           ({**guard_headers(csrf), "X-Requested-With": "XMLHttpRequest"}, 403),
           ({**guard_headers(csrf), "Origin": "https://elsewhere.example"}, 403),
           ({**guard_headers(csrf), "Sec-Fetch-Site": "cross-site"}, 403),
           ({k: v for k, v in guard_headers(csrf).items() if k != "Idempotency-Key"}, 400)]
    for headers, code in bad:
        assert local.post(path, json=body, headers=headers).status_code == code, headers
    assert not (local.app.services.identity.people.read().get("people"))
    key = guard_headers(csrf)
    first = local.post(path, json=body, headers=key)
    again = local.post(path, json=body, headers=key)
    assert first.status_code == again.status_code == 200
    assert again.headers.get("idempotent-replay") == "true" and again.json() == first.json()
    assert len(local.app.services.identity.people.read()["people"]) == 1
    assert local.post(path, json={"name": "Other", "roles": []}, headers=key).status_code == 422


# --- the people file fails closed -----------------------------------------------------------------

def test_a_tampered_or_unreadable_people_file_lets_nobody_but_the_owner_in(local, desk):
    owner_in(local)
    secret = add(local, "Rita", [])
    with also(local) as rita:
        assert signin(rita, secret).status_code == 200
        file = desk.desk / ".desk" / "people.json"
        good = file.read_text()
        file.write_text(good.replace('"roles": []', '"roles": ["editor"]'))
        assert rita.get("/api/desk").status_code == 401
        assert signin(rita, secret).status_code == 401
        assert local.get("/api/desk").status_code == 200
        assert "seal" in local.get("/api/people").json()["problem"]
        assert command(local, "person-add", {"name": "Cy", "roles": []}).status_code == 409
        file.write_text("garbage")
        assert signin(rita, secret).status_code == 401
        assert local.get("/api/desk").status_code == 200
        file.write_text(good)
        assert signin(rita, secret).status_code == 200


def test_a_missing_owner_file_lets_nobody_in(local, desk):
    owner_in(local)
    os.remove(desk.config / "owner.json")
    assert local.get("/api/desk").status_code == 401
    assert signin(local, local.token).status_code == 401


# --- the owner's link ------------------------------------------------------------------------------

def test_the_owner_link_is_printed_once_and_only_its_hash_kept(desk, capsys):
    with TestClient(desk.app(), base_url=HTTPS):
        pass
    out = capsys.readouterr().out
    assert out.count("/#token=") == 1
    token = out.split("/#token=")[1].split()[0]
    assert hash_secret(token) == json.load(open(desk.config / "owner.json"))["hash"]
    with TestClient(desk.app(), base_url=HTTPS) as client:
        assert "/#token=" not in capsys.readouterr().out
        assert signin(client, token).status_code == 200


def test_the_node_servers_token_is_taken_over_silently(desk, capsys):
    desk.config.mkdir()
    (desk.config / "token").write_text("legacy-owner-token\n")
    with TestClient(desk.app(), base_url=HTTPS) as client:
        assert "/#token=" not in capsys.readouterr().out
        assert signin(client, "legacy-owner-token").status_code == 200
    assert Owner(str(desk.config)).seal_key() == identity.seal_key_from("legacy-owner-token")


# --- proxy mode ------------------------------------------------------------------------------------

def test_proxy_mode_ignores_any_cookie_and_any_token(tmp_path):
    local_desk = PeopleDesk(tmp_path / "a")
    token = local_desk.owner_token()
    with TestClient(local_desk.app(), base_url=HTTPS) as c:
        signin(c, token)
        cookie = c.cookies.get(COOKIE)
    proxied = PeopleDesk(tmp_path / "b", STRINGER_AUTH="proxy")
    proxied.config.mkdir()
    for f in ["owner.json", "sessions.json"]:
        (proxied.config / f).write_text((local_desk.config / f).read_text())
    with TestClient(proxied.app(), base_url=HTTPS) as client:
        client.cookies.set(COOKIE, cookie)
        assert client.get("/api/desk").status_code == 401
        assert client.get(f"/api/desk?token={token}").status_code == 401
        assert client.get("/api/desk", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert signin(client, token).status_code in (401, 404)
        ana = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer|stringer-reporters|stringer:owner"}
        me = client.get("/api/desk", headers=ana).json()
        assert me["person"] == {"id": "ana", "name": "ana", "roles": ["reporter"], "owner": False}
        assert me["features"]["people"] == {"manage": False, "auth": "proxy"}


def test_local_mode_ignores_proxy_headers(local):
    ed = {"x-authentik-uid": "human:ed", "x-authentik-groups": "stringer-editors"}
    assert local.get("/api/desk", headers=ed).status_code == 401


def test_proxy_header_names_are_settings(tmp_path):
    desk = PeopleDesk(tmp_path, STRINGER_AUTH="proxy", STRINGER_PROXY_UID_HEADER="x-user", STRINGER_PROXY_GROUPS_HEADER="x-groups",
                      STRINGER_PROXY_NAME_HEADER="x-name", STRINGER_PROXY_GROUP_SEPARATOR=",")
    with TestClient(desk.app(), base_url=HTTPS) as client:
        assert client.get("/api/desk", headers={"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer"}).status_code == 401
        me = client.get("/api/desk", headers={"x-user": "human:ana", "x-groups": "stringer,stringer-editors", "x-name": "Ana R"}).json()
        assert me["person"] == {"id": "ana", "name": "Ana R", "roles": ["editor"], "owner": False}


def test_an_unknown_mode_is_refused(tmp_path):
    with pytest.raises(ValueError):
        identity.configure(PeopleDesk(tmp_path, STRINGER_AUTH="open").settings())


def test_development_mode_overrides_both(desk):
    with TestClient(desk.app(dev=True)) as client:
        me = client.get("/api/desk").json()
        assert me["actor"] == "human:dev" and me["roles"] == ["reporter", "editor"]
        assert me["features"]["people"]["auth"] == "dev"
