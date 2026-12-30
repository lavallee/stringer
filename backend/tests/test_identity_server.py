"""stringer's own sign-in against a real server process: uvicorn on a free port, a scratch desk on
the fake flip, local mode. The owner's link is printed once; the token is exchanged for a cookie
over plain http to a loopback address; a command runs under the cookie; a revoked person's stream
and a non-member's stream are refused; no secret reaches the server's output but the owner link."""
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient
from stringer.identity import COOKIE
from support import guard_headers
from test_identity_support import GUARD, PeopleDesk

BACKEND = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(tmp_path):
    desk = PeopleDesk(tmp_path)
    port = free_port()
    env = {**desk.env, "PYTHONPATH": os.pathsep.join([str(BACKEND), str(BACKEND / "tests")]),
           "STRINGER_URL": f"http://127.0.0.1:{port}"}
    env.pop("STRINGER_ADMIN_MODE", None)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "test_identity_support:served_app", "--host", "127.0.0.1",
                             "--port", str(port), "--workers", "1"], env=env, cwd=str(tmp_path),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out: list[str] = []
    reader = threading.Thread(target=lambda: out.extend(iter(proc.stdout.readline, "")), daemon=True)
    reader.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while True:
        try:
            if httpx.get(base + "/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if time.time() > deadline or proc.poll() is not None:
            proc.kill()
            raise RuntimeError("the server did not start:\n" + "".join(out))
        time.sleep(0.1)
    try:
        yield base, out, desk
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


class Person:
    """A browser, by hand: the session cookie and the CSRF cookie sent as a browser would."""

    def __init__(self, base: str):
        self.base, self.session, self.csrf = base, None, None

    def cookies(self) -> dict[str, str]:
        jar = {}
        if self.session:
            jar[COOKIE] = self.session
        if self.csrf:
            jar["stringer_csrf"] = self.csrf
        return {"Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())} if jar else {}

    def signin(self, token: str) -> httpx.Response:
        r = httpx.post(self.base + "/api/signin", json={"token": token}, headers={**GUARD, "Origin": self.base})
        if r.status_code == 200:
            self.session = r.cookies[COOKIE]
            self.csrf = httpx.get(self.base + "/api/session", headers=self.cookies()).json()["csrf"]
        return r

    def get(self, path: str) -> httpx.Response:
        return httpx.get(self.base + "/api" + path, headers=self.cookies())

    def do(self, name: str, body: dict) -> httpx.Response:
        return httpx.post(f"{self.base}/api/commands/{name}", json=body,
                          headers={**guard_headers(self.csrf or ""), **self.cookies(), "Origin": self.base})

    def stream_status(self, slug: str) -> int:
        with httpx.stream("GET", f"{self.base}/api/nb/{slug}/events", headers=self.cookies(), timeout=10) as r:
            if r.status_code == 200:
                first = next(r.iter_lines())
                assert first == ": open"
            return r.status_code


def test_a_real_server_signs_people_in_and_refuses_what_it_should(server):
    base, out, _desk = server
    printed = [line for line in out if "/#token=" in line]
    assert len(printed) == 1 and printed[0].strip().startswith("stringer: the owner's sign-in link, shown once: " + base + "/#token=")
    token = printed[0].split("/#token=")[1].strip()

    owner = Person(base)
    bad = owner.signin("not-a-secret")
    assert bad.status_code == 401 and "set-cookie" not in bad.headers
    good = owner.signin(token)
    assert good.status_code == 200 and good.json()["person"]["owner"] is True
    cookie = good.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie  # plain http to loopback

    added = owner.do("person-add", {"name": "Bo", "roles": ["reporter"]})
    assert added.status_code == 200, added.text
    bo_secret = added.json()["link"].removeprefix("/#token=")
    cy_secret = owner.do("person-add", {"name": "Cy", "roles": ["reporter"]}).json()["link"].removeprefix("/#token=")
    assert owner.do("members-set", {"slug": "closed-nb", "members": ["bo"]}).json() == {"members": ["bo"]}

    bo, cy = Person(base), Person(base)
    assert bo.signin(bo_secret).status_code == 200 and cy.signin(cy_secret).status_code == 200
    assert bo.stream_status("closed-nb") == 200
    assert cy.stream_status("closed-nb") == 404  # not a member
    assert cy.stream_status("open-nb") == 200
    act = bo.do("act", {"slug": "closed-nb", "action": "claim.status", "params": {"id": "C1", "status": "verified"}})
    assert act.status_code == 200, act.text

    assert owner.do("person-revoke", {"id": "bo"}).status_code == 200
    assert bo.stream_status("closed-nb") == 401  # reconnecting after revocation
    assert bo.get("/desk").status_code == 401

    time.sleep(0.3)
    text = "".join(out)
    for secret in [bo_secret, cy_secret, bo.session, cy.session, owner.session]:
        assert secret not in text
    assert text.count(token) == 1


def test_the_page_is_served_without_a_session_so_the_link_can_be_exchanged_but_nothing_else_is(tmp_path):
    from stringer.app import create_app
    from stringer.settings import Settings
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>stringer</title>")
    env = {"STRINGER_AUTH": "local", "STRINGER_DESK": str(tmp_path / "desk"), "STRINGER_CONFIG": str(tmp_path / "config"), "HOME": str(tmp_path)}
    app = create_app(Settings.from_env(env), web_dir=web, watch=False, dev=False)
    with TestClient(app) as c:
        page = c.get("/")
        assert page.status_code == 200 and "<title>stringer</title>" in page.text
        assert c.get("/api/desk").status_code == 401
        assert c.post("/api/commands/notebook-open", json={"title": "x"}).status_code in (401, 403)
