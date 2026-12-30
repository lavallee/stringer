"""The command guard in front of flip: CSRF, idempotency, attribution, validation, and the
one-worker rule."""
import pytest
from starlette.testclient import TestClient
from stringer.actions import ActionError, argv_for
from stringer.app import create_app
from support import SLUG, calls, guard_headers, scratch  # noqa: F401


@pytest.fixture
def client(scratch):  # noqa: F811
    with TestClient(create_app(scratch.settings(), dev=True, watch=False), base_url="http://testserver") as c:
        c.csrf = c.get("/api/session").json()["csrf"]
        yield c


def claim_adds(scratch):  # noqa: F811
    return [c for c in calls(scratch.root) if c["argv"][:2] == ["claim", "add"]]


def test_a_command_without_the_csrf_token_is_refused(client, scratch):  # noqa: F811
    body = {"slug": SLUG, "action": "claim.add", "params": {"text": "Pipes are lead"}}
    headers = guard_headers(client.csrf)
    del headers["X-CSRF-Token"]
    response = client.post("/api/commands/act", json=body, headers=headers)
    assert response.status_code == 403 and response.json() == {"error": "CSRF check failed"}
    assert claim_adds(scratch) == []


def test_a_repeated_idempotency_key_replays_and_flip_runs_once(client, scratch):  # noqa: F811
    body = {"slug": SLUG, "action": "claim.add", "params": {"text": "Pipes are lead", "sources": ["A1"], "load_bearing": True}}
    headers = guard_headers(client.csrf, key="same-key")
    first = client.post("/api/commands/act", json=body, headers=headers)
    again = client.post("/api/commands/act", json=body, headers=headers)
    assert first.status_code == 200 and first.json() == {"ok": True, "output": "C1"}
    assert again.status_code == 200 and again.json() == first.json()
    assert again.headers.get("idempotent-replay") == "true"
    assert claim_adds(scratch) == [{"argv": ["claim", "add", "Pipes are lead", "--source", "A1", "--load-bearing"], "actor": "human:dev"}]


def test_bad_parameters_are_refused_before_flip_runs(client, scratch):  # noqa: F811
    for params, message in [({}, "The claim is required."), ({"text": "x", "sources": ["../etc"]}, '"../etc" is not a valid id here.')]:
        response = client.post("/api/commands/act", json={"slug": SLUG, "action": "claim.add", "params": params}, headers=guard_headers(client.csrf))
        assert response.status_code == 422 and response.json() == {"error": message}
    unknown = client.post("/api/commands/act", json={"slug": SLUG, "action": "rm"}, headers=guard_headers(client.csrf))
    assert unknown.status_code == 422 and unknown.json()["error"] == 'Unknown action "rm".'
    nowhere = client.post("/api/commands/act", json={"slug": "nope", "action": "log", "params": {"text": "x"}}, headers=guard_headers(client.csrf))
    assert nowhere.status_code == 404
    assert claim_adds(scratch) == []


def test_a_flip_failure_is_a_422_with_flips_message(client, scratch):  # noqa: F811
    response = client.post("/api/commands/act", json={"slug": SLUG, "action": "question.add", "params": {"text": "Why?"}},
                           headers=guard_headers(client.csrf))
    assert response.status_code == 422 and "No such command" in response.json()["error"]


def test_the_action_table():
    assert argv_for("question.add", {"text": " Why? "}) == ["question", "add", "Why?"]
    assert argv_for("claim.add", {"text": "x", "notes": "n"}) == ["claim", "add", "x", "--notes", "n"]
    with pytest.raises(ActionError, match="That is not a URL"):
        argv_for("source.add", {"url": "--help"})
    with pytest.raises(ActionError, match="reviewed step count"):
        argv_for("question.report", {"id": "Q1", "rid": "R1", "kind": "asked", "expected": True, "text": "x"})


async def test_a_second_server_on_the_same_config_will_not_start(scratch):  # noqa: F811
    first = create_app(scratch.settings(), dev=True, watch=False).services
    second = create_app(scratch.settings(), dev=True, watch=False).services
    await first.startup()
    with pytest.raises(RuntimeError, match="Another stringer process holds"):
        await second.startup()
    await first.shutdown()
    await second.startup()  # the lock went with the first server
    await second.shutdown()


async def test_more_than_one_worker_is_refused(scratch):  # noqa: F811
    from stringer.settings import Settings
    services = create_app(Settings.from_env({**scratch.env, "WEB_CONCURRENCY": "4"}), dev=True, watch=False).services
    with pytest.raises(RuntimeError, match="one worker"):
        await services.startup()
