"""The roles feature: the cache, one run for concurrent
asks, and its read and command on the app."""
import asyncio

from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.features import roles
from support import guard_headers, scratch  # noqa: F401


async def test_the_desk_reports_the_cache_and_a_check_runs_only_when_asked():
    assert roles.__name__.rsplit(".", 1)[1] == "roles"
    runs = 0

    async def check():
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.01)
        return [{"id": "flip", "state": "ready"}]

    checks = roles.RoleChecks(check)
    assert checks.desk()["states"] is None
    a, b = await asyncio.gather(checks.recheck(), checks.recheck())
    assert runs == 1  # concurrent asks share one run
    assert a == b
    assert checks.desk()["states"][0]["id"] == "flip"
    assert checks.desk()["checkedAt"]
    for _ in range(5):
        checks.desk()
    assert runs == 1
    await checks.recheck()
    assert runs == 2


async def test_a_failed_check_keeps_the_last_result():
    async def fails():
        raise RuntimeError("boom")

    checks = roles.RoleChecks(fails)
    assert (await checks.recheck())["states"] is None and checks.desk()["checking"] is False


def test_the_roles_check_command_reruns_and_answers_and_the_desk_carries_it(scratch):  # noqa: F811
    app = create_app(scratch.settings(), dev=True, watch=False)
    runs = []

    async def check():
        runs.append(1)
        return [{"id": "flip", "state": "ready"}]

    app.services.role_checks.check = check  # before startup, which runs a first check
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        got = client.post("/api/commands/roles-check", json={}, headers=guard_headers(csrf))
        assert got.status_code == 200 and got.json()["states"] == [{"id": "flip", "state": "ready"}] and got.json()["checkedAt"]
        assert len(runs) in (1, 2)  # the start's check, and this one unless they overlapped
        assert client.get("/api/roles").json()["states"] == [{"id": "flip", "state": "ready"}]
        assert client.get("/api/desk").json()["features"]["roles"]["states"][0]["id"] == "flip"
