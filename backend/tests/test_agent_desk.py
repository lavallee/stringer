"""The desk conversation's queue, steering, start-over, approvals and modes; the one-shot
``ask``; resuming a conversation the first version started; one ``Last-Event-ID`` resuming the
desk conversation and two runs together; and the agent's child dying, a slow viewer, two
notebooks on one child, and shutting down with work in flight. All against the fake
app-server in a process of its own."""
import asyncio
import json
import time

import pytest
from stringer.agent.log import ConversationLog, Transcripts
from stringer.agent.prompts import assignment_instructions, instructions
from stringer.agent.runner import AskTimeout, Runner
from stringer.agent.runs import SHUT_DOWN
from stringer.hub import Subscriber
from support import SLUG, codex_calls, codex_spawner, make_notebook, scratch  # noqa: F401

# threads.json as the first version wrote it (driven with an in-memory
# app-server for a notebook at /srv/desk/pipes: one desk message, then run AS1 started).
NODE_THREADS = '{\n  "/srv/desk/pipes": "019a0001-node-thread",\n  "/srv/desk/pipes#AS1": "019a0003-node-thread"\n}'


async def until(predicate, seconds=10.0, what="the condition"):
    for _ in range(int(seconds / 0.02)):
        value = predicate()
        if asyncio.iscoroutine(value):
            value = await value
        if value:
            return value
        await asyncio.sleep(0.02)
    raise AssertionError(f"timed out waiting for {what}")


@pytest.fixture
async def make(scratch):  # noqa: F811
    made = []

    def build(published=None, extra=None, notebooks=None, **kw):
        nbs = notebooks or {SLUG: {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}}
        out = published if published is not None else []
        r = Runner(state_dir=str(scratch.tmp / "config"), notebook_of=nbs.get,
                   publish=kw.pop("publish", lambda slug, e: out.append(e)),
                   spawn=codex_spawner(extra), environ={**scratch.env, **kw.pop("environ", {})}, **kw)
        made.append(r)
        return r
    yield build
    for r in made:
        await r.stop()


def calls(scratch, method):  # noqa: F811
    return [c["params"] for c in codex_calls(scratch.tmp) if c["method"] == method]


def turn_texts(scratch):  # noqa: F811
    return [" ".join(i["text"] for i in p["input"]) for p in calls(scratch, "turn/start")]


def last_turn(published, status):
    return lambda: any(e["type"] == "turn" and e.get("status") == status for e in published)


# --- the queue -----------------------------------------------------------------------------

async def test_a_held_message_waits_for_the_turn_and_can_be_dropped(make, scratch):  # noqa: F811
    published, ended = [], []
    r = make(published, on_turn_end=lambda slug, status: ended.append(status))
    await r.enqueue(SLUG, "hold on this one")
    await until(lambda: r.turns.get(SLUG), what="the turn")
    await r.hold(SLUG, "second", label="Second, briefly")
    await r.hold(SLUG, "third")
    assert r.queued(SLUG) == ["Second, briefly", "third"]
    queues = [e for e in published if e["type"] == "queue"]
    assert queues[-1]["items"] == ["Second, briefly", "third"] and "seq" not in queues[-1], "the queue is live-only"
    assert calls(scratch, "turn/steer") == [], "a held message does not steer"
    r.unhold(SLUG, 0)
    assert r.queued(SLUG) == ["third"]
    r.unhold(SLUG, 5)  # out of range: nothing changes
    assert r.queued(SLUG) == ["third"]

    thread = r.threads[SLUG]
    await r.server.call("fake/end", {"threadId": thread, "text": "first done"})
    await until(lambda: len(turn_texts(scratch)) == 2, what="the held message to go out")
    assert turn_texts(scratch)[1] == "third" and r.queued(SLUG) == []
    users = [e for e in published if e["type"] == "user"]
    assert [(u["text"], u["steer"]) for u in users] == [("hold on this one", False), ("third", False)]
    await until(lambda: ended, what="the second turn to end")
    assert ended == ["completed"], "on_turn_end only when nothing is held behind the turn"


async def test_a_held_message_waits_out_a_stopped_turn(make, scratch):  # noqa: F811
    published, ended = [], []
    r = make(published, on_turn_end=lambda slug, status: ended.append(status))
    await r.enqueue(SLUG, "hold on")
    await until(lambda: r.turns.get(SLUG), what="the turn")
    await r.hold(SLUG, "later")
    await r.interrupt(SLUG)
    await until(lambda: ended, what="the turn to stop")
    assert ended == ["interrupted"] and r.queued(SLUG) == ["later"] and len(turn_texts(scratch)) == 1


async def test_with_no_turn_a_held_message_goes_at_once(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    await r.hold(SLUG, "now")
    assert turn_texts(scratch) == ["now"] and r.queued(SLUG) == []


# --- steering ------------------------------------------------------------------------------

async def test_a_message_sent_while_the_turn_is_still_starting_steers_it(make, scratch):  # noqa: F811
    published = []
    r = make(published, extra={"FAKE_START_DELAY": "0.4"})
    first = asyncio.ensure_future(r.enqueue(SLUG, "hold the first"))
    await until(lambda: calls(scratch, "turn/start"), what="the turn to be asked for")
    assert SLUG not in r.turns, "the turn does not exist yet"
    await r.enqueue(SLUG, "and the second")
    await first
    assert len(calls(scratch, "turn/start")) == 1, "the second message did not start a turn of its own"
    steer = calls(scratch, "turn/steer")
    assert [s["input"][0]["text"] for s in steer] == ["and the second"]
    assert steer[0]["expectedTurnId"] == r.turns[SLUG]
    # As in the first version, the panel's mark says whether a turn was known to be working when it was sent.
    assert [(e["text"], e["steer"]) for e in published if e["type"] == "user"] == [("hold the first", False), ("and the second", False)]
    await r.enqueue(SLUG, "a third")
    assert [e for e in published if e["type"] == "user"][-1]["steer"] is True


async def test_a_steer_that_misses_the_turn_starts_the_next_one(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    await r.enqueue(SLUG, "hold")
    await until(lambda: r.turns.get(SLUG), what="the turn")
    r.turns[SLUG] = "a-turn-that-ended"
    await r.enqueue(SLUG, "next")
    assert turn_texts(scratch)[-1] == "next"


# --- starting over -------------------------------------------------------------------------

async def test_starting_over_gives_a_fresh_thread_and_keeps_the_old_one_on_disk(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    await r.enqueue(SLUG, "first")
    await until(last_turn(published, "completed"), what="the first turn")
    old = r.threads[SLUG]
    config = scratch.tmp / "config"
    before = r.log(SLUG).after(0)
    await r.enqueue(SLUG, "hold this")
    await until(lambda: r.turns.get(SLUG), what="the second turn")
    await r.hold(SLUG, "for the old conversation")
    await r.reset(SLUG)
    assert not r.busy(SLUG) and r.queued(SLUG) == []
    assert str(scratch.root) not in json.loads((config / "threads.json").read_text())
    marker = published[-1]
    assert marker["type"] == "history" and marker["events"] == [] and "seq" in marker
    assert r.log(SLUG).tail() == []
    opening, _ = r.connect(SLUG, None)
    assert opening[0][0]["events"] == []
    # A viewer resuming from before the start-over is told to clear, then sees what follows.
    assert r.log(SLUG).after(0)[: len(before)] == before and r.log(SLUG).after(0)[-1] == marker
    # The old conversation's lines are still in its file.
    lines = (config / "agent" / "transcripts" / f"{SLUG}.jsonl").read_text().splitlines()
    assert any(json.loads(line).get("text") == "first" for line in lines)

    await r.enqueue(SLUG, "fresh start")
    assert r.threads[SLUG] != old
    assert json.loads((config / "threads.json").read_text())[str(scratch.root)] == r.threads[SLUG]
    assert calls(scratch, "thread/start")[-1]["developerInstructions"] == instructions({"slug": SLUG, "title": "Pipes", "path": str(scratch.root)})
    await until(lambda: [e["text"] for e in r.log(SLUG).tail() if e["type"] == "user"] == ["fresh start"])


# --- approvals -----------------------------------------------------------------------------

async def test_an_approval_reaches_the_viewer_and_the_answer_reaches_the_agent(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    await r.enqueue(SLUG, "this needs approval")
    asked = await until(lambda: next((e for e in published if e["type"] == "approval"), None), what="the approval")
    assert asked["kind"] == "commandExecution" and asked["command"] == "curl https://example.org" and asked["reason"] == "needs the network"
    assert "seq" in asked, "an approval is kept, so a viewer who reconnects still sees it"
    assert await r.answer(asked["key"], "accept", "elsewhere") is False, "only the notebook it was asked in can answer it"
    assert await r.answer(asked["key"], "accept", SLUG) is True
    assert await r.answer(asked["key"], "accept", SLUG) is False, "answered once"
    await until(last_turn(published, "completed"), what="the turn to finish")
    assert any(e["type"] == "approved" and e["decision"] == "accept" for e in published)
    assert any(e["type"] == "item" and e["item"].get("text") == "decision: accept" for e in published)


async def test_requests_that_are_not_approvals_are_declined(make, scratch):  # noqa: F811
    r = make([])
    await r.enqueue(SLUG, "hold")
    thread = r.threads[SLUG]
    await r.server.call("fake/say", {"message": {"method": "item/tool/requestUserInput", "id": 77, "params": {"threadId": thread}}})
    await r.server.call("fake/say", {"message": {"method": "item/commandExecution/requestApproval", "id": 78, "params": {"threadId": "unknown"}}})
    replies = await until(lambda: _replies(r, {"77", "78"}), what="the declines")
    assert replies["77"] == {"decision": "decline"} and replies["78"] == {"decision": "decline"}


async def _replies(r, ids):
    got = (await r.server.call("fake/replies", {}))["replies"]
    return got if ids <= set(got) else None


# --- modes and the thread's parameters ------------------------------------------------------

async def test_modes_pick_model_and_effort_from_the_environment(make, scratch):  # noqa: F811
    published = []
    r = make(published, environ={"STRINGER_QUICK_MODEL": "small-model", "STRINGER_QUICK_EFFORT": "minimal",
                                 "STRINGER_THOROUGH_EFFORT": "high"})
    await r.enqueue(SLUG, "one", "quick")
    await until(last_turn(published, "completed"))
    await r.enqueue(SLUG, "two", "thorough")
    await r.enqueue(SLUG, "three", "nonsense")
    starts = calls(scratch, "turn/start")
    assert (starts[0]["model"], starts[0]["effort"]) == ("small-model", "minimal")
    assert (starts[1]["model"], starts[1]["effort"]) == ("fake-model", "high")
    policy = starts[0]["sandboxPolicy"]
    assert policy == {"type": "workspaceWrite", "networkAccess": True, "excludeTmpdirEnvVar": False, "excludeSlashTmp": False,
                      "writableRoots": [str(scratch.root), str(scratch.tmp / "config" / "flip-home"),
                                        str(scratch.tmp / "home" / ".cache" / "flip")]}
    assert starts[0]["cwd"] == str(scratch.root) and starts[0]["summary"] == "auto"
    thread = calls(scratch, "thread/start")[0]
    assert {k: thread[k] for k in ("cwd", "approvalPolicy", "sandbox", "serviceName")} == {
        "cwd": str(scratch.root), "approvalPolicy": "on-request", "sandbox": "workspace-write", "serviceName": "stringer"}
    assert thread["config"] == {"shell_environment_policy": {"set": {"FLIP_HOME": str(scratch.tmp / "config" / "flip-home"),
                                                                    "FLIP_ACTOR": "agent:codex"}}}


async def test_the_brief_goes_ahead_of_each_message(make, scratch):  # noqa: F811
    async def brief(slug):
        return f"<desk_brief>\n{slug}\n</desk_brief>"
    r = make([], brief=brief)
    await r.enqueue(SLUG, "go")
    assert [i["text"] for i in calls(scratch, "turn/start")[0]["input"]] == ["<desk_brief>\npipes\n</desk_brief>", "go"]


# --- the one-shot question -----------------------------------------------------------------

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}


async def test_ask_answers_in_the_schema_in_its_own_thread(make, scratch):  # noqa: F811
    published = []
    r = make(published, environ={"STRINGER_QUICK_MODEL": "small-model"})
    assert json.loads(await r.ask("Which kind?", SCHEMA, cwd=str(scratch.root))) == {"answer": "fake"}
    thread = calls(scratch, "thread/start")[0]
    assert thread["ephemeral"] is True and thread["sandbox"] == "read-only" and thread["approvalPolicy"] == "never"
    assert thread["cwd"] == str(scratch.root)
    start = calls(scratch, "turn/start")[0]
    assert start["outputSchema"] == SCHEMA and start["effort"] == "low" and start["model"] == "small-model"
    assert published == [] and r.threads == {} and r.oneshots == {}, "a one-shot touches no notebook's conversation"
    assert not (scratch.tmp / "config" / "threads.json").exists()


async def test_ask_gives_up_after_its_timeout(make, scratch):  # noqa: F811
    r = make([])
    started = time.monotonic()
    with pytest.raises(AskTimeout, match="took too long"):
        await r.ask("never answer this", SCHEMA, timeout=0.5)
    assert time.monotonic() - started < 3
    await until(lambda: calls(scratch, "turn/interrupt"), what="the abandoned turn to be interrupted")
    assert r.oneshots == {}


async def test_ask_and_the_desk_conversation_do_not_mix(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    await r.enqueue(SLUG, "hold")
    answer = await r.ask("Which kind?", SCHEMA)
    assert json.loads(answer) == {"answer": "fake"} and r.busy(SLUG)
    assert not any(e.get("text") == '{"answer": "fake"}' for e in published)


# --- resuming ------------------------------------------------------------------------------

async def test_a_conversation_the_node_server_started_resumes_here(scratch, make):  # noqa: F811
    config = scratch.tmp / "config"
    config.mkdir()
    (config / "threads.json").write_text(NODE_THREADS)
    nb = {"slug": SLUG, "title": "Pipes", "path": "/srv/desk/pipes"}
    r = make([], notebooks={SLUG: nb}, extra={"FAKE_HOLD": "1"})
    assert await r.thread(SLUG) == "019a0001-node-thread"
    r.start_run(SLUG, "AS1", {"instructions": assignment_instructions(nb, {"question": "Q1", "assignment": "R1", "route": "records",
                                                                            "holder": "Clerk", "ask": "Which?", "test": "Read it"}),
                              "kickoff": "Work R1", "mode": "quick"})
    await until(lambda: r.turns.get(f"{SLUG}#AS1"), what="the run's turn")
    resumed = calls(scratch, "thread/resume")
    assert [p["threadId"] for p in resumed] == ["019a0001-node-thread", "019a0003-node-thread"]
    assert calls(scratch, "thread/start") == []
    assert (config / "threads.json").read_text() == NODE_THREADS, "written back byte for byte as the first version wrote it"


# --- one stream, several conversations -------------------------------------------------------

async def test_one_last_event_id_resumes_the_desk_conversation_and_two_runs(make, scratch):  # noqa: F811
    published = []
    r = make(published, extra={"FAKE_STEPS": "6", "FAKE_DELAY": "0.03"})
    nb = {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}
    spec = lambda a: {"instructions": assignment_instructions(nb, {"question": "Q1", "assignment": a, "route": "records",  # noqa: E731
                                                                   "holder": "Clerk", "ask": "Which?", "test": "Read it"}),
                      "kickoff": f"Work {a}", "mode": "quick"}
    await r.enqueue(SLUG, "desk work")
    r.start_run(SLUG, "AS1", spec("R1"))
    r.start_run(SLUG, "AS2", spec("R2"))
    await until(lambda: len([e for e in published if e["type"] == "item" and e["phase"] == "completed"]) >= 6, what="work under way")
    # The viewer drops here, mid-way through all three.
    cut = max(e["seq"] for e in published if "seq" in e)
    seen = [e for e in published if "seq" in e]
    assert {e.get("run") for e in seen} == {None, "AS1", "AS2"}
    await until(lambda: r.run_state(SLUG, "AS1") == "reported" and r.run_state(SLUG, "AS2") == "reported"
                and not r.busy(SLUG), what="everything to finish")
    opening, last = r.connect(SLUG, cut)
    resumed = [e for e, i in opening if i is not None]
    assert all(i == e["seq"] for e, i in opening if i is not None)
    assert opening[-1] == ({"type": "queue", "items": []}, None)
    together = [e["seq"] for e in seen + resumed]
    assert together == list(range(1, last + 1)), "nothing lost, nothing sent twice, in order"
    assert {e.get("run") for e in resumed} == {None, "AS1", "AS2"}
    assert seen + resumed == r.replay(SLUG, 0) == r.log(SLUG).after(0)
    # The app's current stream reads the notebook-wide view through log(slug).
    assert r.log(SLUG).last_seq == last
    # A position ahead of the log (another server's numbers) gets the whole picture instead.
    ahead, _ = r.connect(SLUG, last + 50)
    assert ahead[0][0]["type"] == "history" and ahead[0][1] == last


async def test_a_slow_viewer_is_cut_off_and_catches_up_from_the_log(make, scratch):  # noqa: F811
    sub = Subscriber(limit=8)
    r = make(publish=lambda slug, e: sub.put(e), extra={"FAKE_STEPS": "10", "FAKE_DELAY": "0.01"})
    await r.enqueue(SLUG, "go")
    got = []
    while True:
        event = await asyncio.wait_for(sub.get(), 5)
        if event is sub.CLOSED:
            break
        got.append(event)
        await asyncio.sleep(0.05)  # slower than the agent
    assert sub.closed
    await until(lambda: not r.busy(SLUG), what="the turn to end")
    last_seen = max((e["seq"] for e in got if "seq" in e), default=0)
    rest = [e for e, i in r.connect(SLUG, last_seen)[0] if i is not None]
    kept = [e["seq"] for e in got if "seq" in e] + [e["seq"] for e in rest]
    assert kept == [e["seq"] for e in r.log(SLUG).after(0)]


# --- robustness ----------------------------------------------------------------------------

async def test_the_child_dying_mid_turn_fails_the_turn_and_the_next_message_respawns_it(make, scratch):  # noqa: F811
    published = []
    r = make(published)
    nb = {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}
    r.start_run(SLUG, "AS1", {"instructions": assignment_instructions(nb, {"question": "Q1", "assignment": "R1", "route": "records",
                                                                            "holder": "C", "ask": "A", "test": "T"}),
                              "kickoff": "Work R1 and hold", "mode": "quick"})
    await until(lambda: r.turns.get(f"{SLUG}#AS1"), what="the run's turn")
    await r.enqueue(SLUG, "this will die")
    await until(lambda: any(e["type"] == "turn" and e.get("status") == "failed" and "run" not in e for e in published), what="the failure")
    failed = next(e for e in published if e["type"] == "turn" and e.get("status") == "failed" and "run" not in e)
    assert failed["error"] == "The agent stopped unexpectedly." and "seq" in failed
    assert not r.busy(SLUG) and r.run_state(SLUG, "AS1") == "failed"
    first_pid = codex_calls(scratch.tmp)[0]["pid"]
    saved = r.saved[str(scratch.root)]

    await r.enqueue(SLUG, "again")
    await until(last_turn(published, "completed"), what="the next turn")
    assert codex_calls(scratch.tmp)[-1]["pid"] != first_pid, "a new child"
    assert calls(scratch, "thread/resume")[-1]["threadId"] == saved, "the conversation was resumed"


async def test_two_notebooks_turns_interleave_on_one_child(make, scratch):  # noqa: F811
    wells = make_notebook(scratch.desk, "wells", "Wells")
    nbs = {SLUG: {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}, "wells": {"slug": "wells", "title": "Wells", "path": str(wells)}}
    by_slug = {SLUG: [], "wells": []}
    r = make(notebooks=nbs, publish=lambda slug, e: by_slug[slug].append(e), extra={"FAKE_STEPS": "8", "FAKE_DELAY": "0.02"})
    await asyncio.gather(r.enqueue(SLUG, "pipes work"), r.enqueue("wells", "wells work"))
    await until(lambda: all(any(e["type"] == "turn" and e.get("status") == "completed" for e in es) for es in by_slug.values()))
    assert r.threads[SLUG] != r.threads["wells"]
    assert len({c["pid"] for c in codex_calls(scratch.tmp)}) == 1
    for slug, events in by_slug.items():
        turn_ids = {e["item"]["id"].split("-")[0] for e in events if e["type"] == "item"}
        assert len(turn_ids) == 1, f"{slug} saw another notebook's items"
        assert [e["seq"] for e in events if "seq" in e] == list(range(1, len([e for e in events if "seq" in e]) + 1)), "each notebook numbers its own"
    pipes_turn = {e["item"]["id"].split("-")[0] for e in by_slug[SLUG] if e["type"] == "item"}
    wells_turn = {e["item"]["id"].split("-")[0] for e in by_slug["wells"] if e["type"] == "item"}
    assert pipes_turn != wells_turn


async def test_shutdown_interrupts_turns_in_flight_and_records_the_runs(make, scratch):  # noqa: F811
    published = []
    r = make(published, max_runs=1)
    nb = {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}
    spec = lambda a: {"instructions": assignment_instructions(nb, {"question": "Q1", "assignment": a, "route": "records",  # noqa: E731
                                                                   "holder": "C", "ask": "A", "test": "T"}),
                      "kickoff": f"Work {a}, hold", "mode": "quick"}
    await r.enqueue(SLUG, "a slow one")
    r.start_run(SLUG, "AS1", spec("R1"))
    r.start_run(SLUG, "AS2", spec("R2"))
    await until(lambda: r.turns.get(SLUG) and r.turns.get(f"{SLUG}#AS1"), what="both turns")
    started = time.monotonic()
    await r.stop()
    assert time.monotonic() - started < 3
    assert len(calls(scratch, "turn/interrupt")) == 2
    assert any(e["type"] == "turn" and e.get("status") == "interrupted" and "run" not in e for e in published)
    assert r.run_state(SLUG, "AS1") == "stopped" and r.runs_of(SLUG)[0]["error"] == SHUT_DOWN
    assert r.run_state(SLUG, "AS2") == "waiting", "nothing new starts while shutting down"
    assert not r.server.running and r.turns == {}
    on_disk = json.loads((scratch.tmp / "config" / "agent" / "runs.json").read_text())
    assert on_disk[f"{SLUG}#AS1"]["state"] == "stopped"


async def test_shutdown_kills_a_child_that_ignores_the_interrupt(make, scratch):  # noqa: F811
    published = []
    r = make(published, extra={"FAKE_IGNORE_INTERRUPT": "1"}, shutdown_grace=0.3)
    await r.enqueue(SLUG, "hold forever")
    await until(lambda: r.turns.get(SLUG), what="the turn")
    started = time.monotonic()
    await r.stop()
    assert time.monotonic() - started < 3
    assert published[-1]["type"] == "turn" and published[-1]["status"] == "failed" and published[-1]["error"] == SHUT_DOWN
    assert not r.server.running


# --- the log -------------------------------------------------------------------------------

def test_a_log_holds_only_its_tail_and_reads_older_events_from_disk(tmp_path):
    t = Transcripts(str(tmp_path), hold=5)
    for n in range(12):
        t.append("pipes" if n % 3 else "pipes#AS1", {"type": "item", "n": n})
    desk, run = t.log("pipes"), t.log("pipes#AS1")
    assert len(desk._held) == 5 and desk.dropped
    assert [e["seq"] for e in t.after("pipes", 0)] == list(range(1, 13))
    assert [e["n"] for e in desk.after(2)] == [n for n in range(2, 12) if n % 3]
    assert [e["n"] for e in run.after(0)] == [0, 3, 6, 9]
    t.append("pipes", {"type": "history", "events": []})
    t.append("pipes", {"type": "item", "n": 99})
    assert [e["n"] for e in desk.tail()] == [99]
    # A new process carries on from the highest number in any of the notebook's logs.
    again = Transcripts(str(tmp_path), hold=5)
    assert again.last_seq("pipes") == 14 and again.keys("pipes") == ["pipes", "pipes#AS1"]
    assert again.append("pipes#AS1", {"type": "item"}) == 15
    assert [e["n"] for e in again.log("pipes").tail(600)] == [99]
    assert again.last_seq("pipesandmore") == 0


def test_a_line_cut_short_by_a_crash_is_skipped_and_the_next_starts_fresh(tmp_path):
    log = ConversationLog(str(tmp_path), "pipes")
    log.append({"type": "item"}, 1)
    with open(log.path, "a") as handle:
        handle.write('{"type": "item", "se')
    again = ConversationLog(str(tmp_path), "pipes")
    assert again.last_seq == 1
    again.append({"type": "turn"}, 2)
    assert [e["seq"] for e in ConversationLog(str(tmp_path), "pipes").after(0)] == [1, 2]


def test_a_late_viewer_sees_only_the_latest_plan_of_a_turn(tmp_path):
    t = Transcripts(str(tmp_path))
    t.append("pipes", {"type": "plan", "turnId": "u1", "steps": [1]})
    t.append("pipes", {"type": "item"})
    t.append("pipes", {"type": "plan", "turnId": "u1", "steps": [1, 2]})
    assert [e.get("steps") for e in t.log("pipes").tail()] == [None, [1, 2]]
    assert len(t.after("pipes", 0)) == 3, "a resuming stream still gets every event"
