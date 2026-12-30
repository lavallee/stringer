"""The agent client and runner against a fake app-server speaking the same JSON-RPC, and the
event stream's replay: nothing lost or duplicated across a dropped connection or a restart."""
import asyncio
import json

import httpx
from stringer.agent.runner import Runner, slim
from stringer.app import create_app
from support import SLUG, LiveServer, codex_calls, codex_spawner, guard_headers, read_events, scratch  # noqa: F401


def runner_for(scratch, published, **kw):  # noqa: F811
    nb = {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}
    return Runner(state_dir=str(scratch.tmp / "config"), notebook_of=lambda s: nb if s == SLUG else None,
                  publish=lambda slug, e: published.append(e), spawn=codex_spawner(kw.pop("extra", None)),
                  environ=scratch.env, **kw)


async def until(predicate, seconds=10.0):
    for _ in range(int(seconds / 0.02)):
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


async def test_a_turn_streams_in_the_old_shapes(scratch):  # noqa: F811
    published, ended = [], []
    runner = runner_for(scratch, published, on_turn_end=lambda key, status: ended.append((key, status)))
    try:
        await runner.enqueue(SLUG, "Look into the pipes", "quick")
        await until(lambda: ended)
        assert ended == [(SLUG, "completed")]
        types = [e["type"] for e in published]
        assert types[0] == "user" and published[0]["text"] == "Look into the pipes" and published[0]["steer"] is False
        assert types[1:3] == ["turn", "item"] and published[1] == {**published[1], "status": "inProgress"}
        assert types.count("delta") == 6 and types[-1] == "turn" and published[-1]["status"] == "completed"
        assert "error" not in published[-1]  # undefined fields are dropped, as JSON.stringify did
        completed = [e for e in published if e["type"] == "item" and e["phase"] == "completed"]
        assert [e["item"] for e in completed] == [{"id": f"u2-i{n}", "type": "agentMessage", "text": f"step {n} done"} for n in range(3)]
        # Deltas are live only; everything else is kept, numbered from 1.
        assert all("seq" not in e for e in published if e["type"] == "delta")
        kept = [e for e in published if "seq" in e]
        assert [e["seq"] for e in kept] == list(range(1, len(kept) + 1)) == [e["seq"] for e in runner.log(SLUG).after(0)]
        # The turn was started as the old server started it.
        start = next(c for c in codex_calls(scratch.tmp) if c["method"] == "turn/start")
        assert start["params"]["model"] == "fake-model" and start["params"]["effort"] == "low"
        assert start["params"]["sandboxPolicy"]["writableRoots"][0] == str(scratch.root)
        assert start["FLIP_ACTOR"] == "agent:codex" and start["FLIP_HOME"].endswith("flip-home")
        thread = next(c for c in codex_calls(scratch.tmp) if c["method"] == "thread/start")["params"]
        assert thread["sandbox"] == "workspace-write" and thread["approvalPolicy"] == "on-request"
        assert thread["config"]["shell_environment_policy"]["set"]["FLIP_ACTOR"] == "agent:codex"
        # threads.json keeps the first version's format: path -> thread id, two-space indent.
        saved = (scratch.tmp / "config" / "threads.json").read_text()
        assert saved == json.dumps({str(scratch.root): "t1"}, indent=2)
    finally:
        await runner.stop()


async def test_an_interrupt_stops_the_turn(scratch):  # noqa: F811
    published = []
    runner = runner_for(scratch, published)
    try:
        await runner.enqueue(SLUG, "a slow one")
        await until(lambda: any(e["type"] == "item" for e in published))
        assert runner.busy(SLUG)
        await runner.interrupt(SLUG)
        await until(lambda: published[-1]["type"] == "turn" and published[-1]["status"] == "interrupted")
        assert not runner.busy(SLUG)
    finally:
        await runner.stop()


async def test_a_message_mid_turn_steers_it(scratch):  # noqa: F811
    published = []
    runner = runner_for(scratch, published)
    try:
        await runner.enqueue(SLUG, "a slow one")
        await until(lambda: runner.busy(SLUG) and runner.turns.get(SLUG))
        await runner.enqueue(SLUG, "also check the 1990 survey")
        assert [e for e in published if e["type"] == "user"][-1]["steer"] is True
        steer = next(c for c in codex_calls(scratch.tmp) if c["method"] == "turn/steer")["params"]
        assert steer["input"][0]["text"] == "also check the 1990 survey" and steer["expectedTurnId"] == runner.turns[SLUG]
    finally:
        await runner.stop()


async def test_a_saved_conversation_resumes_and_a_lost_one_starts_again(scratch):  # noqa: F811
    config = scratch.tmp / "config"
    config.mkdir()
    (config / "threads.json").write_text(json.dumps({str(scratch.root): "t-from-node"}, indent=2))
    runner = runner_for(scratch, [])
    try:
        assert await runner.thread(SLUG) == "t-from-node"
        assert [c["method"] for c in codex_calls(scratch.tmp)][-1] == "thread/resume"
    finally:
        await runner.stop()
    (config / "threads.json").write_text(json.dumps({str(scratch.root): "gone"}))
    runner = runner_for(scratch, [])
    try:
        assert (await runner.thread(SLUG)).startswith("t")
        assert json.loads((config / "threads.json").read_text())[str(scratch.root)] != "gone"
    finally:
        await runner.stop()


async def test_the_transcript_survives_a_new_runner(scratch):  # noqa: F811
    ended = []
    first = runner_for(scratch, [], on_turn_end=lambda *a: ended.append(a))
    await first.enqueue(SLUG, "first")
    await until(lambda: ended)
    await first.stop()
    before = first.log(SLUG).after(0)
    published = []
    second = runner_for(scratch, published, on_turn_end=lambda *a: ended.append(a))
    try:
        assert second.log(SLUG).after(0) == before
        await second.enqueue(SLUG, "second")
        await until(lambda: len(ended) == 2)
        seqs = [e["seq"] for e in second.log(SLUG).after(0)]
        assert seqs == list(range(1, len(seqs) + 1)) and len(seqs) > len(before)
    finally:
        await second.stop()


async def test_the_agent_stopping_fails_the_turn(scratch):  # noqa: F811
    published = []
    runner = runner_for(scratch, published)
    await runner.enqueue(SLUG, "a slow one")
    await until(lambda: runner.busy(SLUG))
    runner.server.proc.kill()
    await until(lambda: published[-1].get("status") == "failed")
    assert published[-1]["error"] == "The agent stopped unexpectedly." and not runner.busy(SLUG)
    await runner.stop()


def test_slim_keeps_payloads_small():
    assert slim({"type": "userMessage", "id": "x"}) is None
    item = slim({"id": "c", "type": "commandExecution", "command": "flip next", "status": "completed", "exitCode": None,
                 "aggregatedOutput": "x" * 5000, "cwd": "/nb"})
    assert item == {"id": "c", "type": "commandExecution", "command": "flip next", "status": "completed", "exitCode": None, "output": "x" * 3000}
    assert slim({"id": "f", "type": "fileChange", "status": "completed", "changes": [{"path": "a.md", "kind": {"type": "update"}}]})["changes"] == [{"path": "a.md", "kind": "update"}]


def test_a_dropped_stream_resumes_with_after_and_loses_and_repeats_nothing(scratch):  # noqa: F811
    app = create_app(scratch.settings(), dev=True, watch=False, spawn=codex_spawner())
    with LiveServer(app) as live, httpx.Client(base_url=live.url, timeout=10) as client:
        csrf = client.get("/api/session").json()["csrf"]
        seen: list[dict] = []
        with client.stream("GET", f"/api/nb/{SLUG}/events") as response:
            opening = read_events(response, lambda es: any(e.get("data", {}).get("type") == "rev" for e in es))
            assert opening[0] == {"comment": "open"}
            assert opening[1] == {"id": "0", "data": {"type": "history", "events": []}}
            sent = client.post("/api/commands/agent-send", json={"slug": SLUG, "text": "a slow one", "mode": "quick"},
                               headers=guard_headers(csrf))
            assert sent.status_code == 200, sent.text
            seen += read_events(response, lambda es: sum(1 for e in es if e.get("data", {}).get("type") == "item") >= 6)
        # The connection is gone mid-turn. Resume from the last id it saw.
        last = max(int(e["id"]) for e in seen if "id" in e)
        with client.stream("GET", f"/api/nb/{SLUG}/events?after={last}") as response:
            resumed = read_events(response, lambda es: any(e.get("data", {}).get("type") == "turn" and e["data"].get("status") == "completed" for e in es), timeout=20)
        ids = [int(e["id"]) for e in seen + resumed if "id" in e]
        assert len(ids) == len(set(ids)), "an event was sent twice"
        assert sorted(ids) == list(range(1, max(ids) + 1)), "an event was lost"
        assert all(int(e["id"]) > last for e in resumed if "id" in e)
        assert [e["data"] for e in seen + resumed if "id" in e] == app.services.runner.log(SLUG).after(0)
        # A restart keeps the transcript: a new server replays it all.
        total = max(ids)
    app = create_app(scratch.settings(), dev=True, watch=False, spawn=codex_spawner())
    with LiveServer(app) as live, httpx.Client(base_url=live.url, timeout=10) as client:
        with client.stream("GET", f"/api/nb/{SLUG}/events?after=0") as response:
            replay = read_events(response, lambda es: any(e.get("id") == str(total) for e in es))
        assert [int(e["id"]) for e in replay if "id" in e] == list(range(1, total + 1))
        with client.stream("GET", f"/api/nb/{SLUG}/events") as response:
            fresh = read_events(response, lambda es: any("data" in e for e in es))
        history = next(e for e in fresh if "data" in e)
        assert history["id"] == str(total) and history["data"]["type"] == "history" and len(history["data"]["events"]) == total


def test_the_stream_sends_a_rev_when_the_picture_changes_and_keeps_alive(scratch):  # noqa: F811
    app = create_app(scratch.settings(), dev=True, watch=True, debounce=0.05, keepalive=0.3)
    with LiveServer(app) as live, httpx.Client(base_url=live.url, timeout=10) as client:
        with client.stream("GET", f"/api/nb/{SLUG}/events") as response:
            read_events(response, lambda es: any(e.get("data", {}).get("type") == "rev" for e in es))
            csrf = client.get("/api/session").json()["csrf"]
            assert client.post("/api/commands/act", json={"slug": SLUG, "action": "claim.add", "params": {"text": "x"}},
                               headers=guard_headers(csrf)).status_code == 200
            got = read_events(response, lambda es: any(e.get("data", {}).get("rev") == 2 for e in es)
                              and any(e.get("comment") == "keep-alive" for e in es))
            rev = next(e for e in got if e.get("data", {}).get("rev") == 2)
            # No id: a rev is never replayed. Features whose picture moved are named too (story/<feature>).
            assert set(rev) == {"data"} and rev["data"]["type"] == "rev" and rev["data"]["rev"] == 2
            assert {"picture", "trail", "mine"} <= set(rev["data"]["changed"])
        assert client.get("/api/nb/nowhere/events").status_code == 404
