"""The run scheduler, driven through the real Runner against the fake app-server in its own
process. A run's
transcript and state survive a new Runner, and a restart cuts off a working run cleanly."""
import asyncio
import json
import re

import pytest
from stringer.agent.prompts import assignment_instructions
from stringer.agent.runner import Runner, RunRefused
from stringer.agent.runs import CUT_OFF
from support import SLUG, codex_calls, codex_spawner, scratch  # noqa: F401


async def until(predicate, seconds=10.0, what="the condition"):
    for _ in range(int(seconds / 0.02)):
        value = predicate()
        if asyncio.iscoroutine(value):
            value = await value
        if value:
            return value
        await asyncio.sleep(0.02)
    raise AssertionError(f"timed out waiting for {what}")


class Desk:
    def __init__(self, scratch, max_runs=2, extra=None, **kw):  # noqa: F811
        self.scratch = scratch
        self.nb = {"slug": SLUG, "title": "Pipes", "path": str(scratch.root)}
        self.ended, self.seen, self.sent = [], [], []
        self.runner = Runner(state_dir=str(scratch.tmp / "config"), notebook_of=lambda s: self.nb if s == SLUG else None,
                             publish=lambda slug, e: self.sent.append(e), max_runs=max_runs,
                             spawn=codex_spawner({"FAKE_HOLD": "1", **(extra or {})}), environ=scratch.env,
                             on_turn_end=lambda slug, status: self.ended.append((slug, status)), **kw)
        self.runner.on_run(lambda e: self.seen.append(f"{e['id']}:{e['state']}"))

    def spec(self, assignment):
        return {"instructions": assignment_instructions(self.nb, {"question": "Q1", "assignment": assignment, "route": "records",
                                                                  "holder": "Clerk", "ask": "Which record?", "test": "Read it"}),
                "kickoff": f"Work {assignment}", "label": f"Work {assignment} on Q1", "mode": "quick"}

    async def fake(self, method, params=None):
        return await self.runner.server.call(method, params or {})

    async def thread_for(self, assignment):
        threads = (await self.fake("fake/threads"))["threads"]
        return next((t["id"] for t in threads if f"The assignment is {assignment} " in (t["instructions"] or "")), None)

    async def active(self):
        if not self.runner.server.running:
            return {}
        return (await self.fake("fake/threads"))["active"]

    async def end(self, assignment_or_thread, status="completed", text=None):
        thread = await self.thread_for(assignment_or_thread) or assignment_or_thread
        await self.fake("fake/end", {"threadId": thread, "status": status, **({"text": text} if text else {})})

    def states(self):
        return {r["id"]: r["state"] for r in self.runner.runs_of(SLUG)}

    def calls(self, method):
        return [c["params"] for c in codex_calls(self.scratch.tmp) if c["method"] == method]


@pytest.fixture
async def desk(scratch):  # noqa: F811
    made = []

    def make(**kw):
        d = Desk(scratch, **kw)
        made.append(d)
        return d
    yield make
    for d in made:
        await d.runner.stop()


async def test_runs_beyond_the_cap_wait_and_start_in_order_as_places_free_up(desk):
    d = desk(max_runs=2)
    r = d.runner
    assert r.start_run(SLUG, "AS1", d.spec("R1")) == "running"
    assert r.start_run(SLUG, "AS2", d.spec("R2")) == "running"
    assert r.start_run(SLUG, "AS3", d.spec("R3")) == "waiting"
    assert r.start_run(SLUG, "AS4", d.spec("R4")) == "waiting"
    await until(lambda: _len(d.active(), 2), what="two turns to start")
    assert await d.thread_for("R3") is None, "a waiting run has no conversation yet"

    await d.end("R1", "completed", "Found the signed copy [F1].")
    await until(lambda: d.states()["AS3"] == "running" and d.thread_for("R3"), what="the third run to take the free place")
    assert d.states() == {"AS1": "reported", "AS2": "running", "AS3": "running", "AS4": "waiting"}
    assert r.runs_of(SLUG)[0]["report"] == "Found the signed copy [F1]."

    await d.end("R2", "failed")
    await until(lambda: d.states()["AS4"] == "running", what="the fourth run to start")
    assert d.states()["AS2"] == "failed"
    assert [s for s in d.seen if s.startswith("AS1")] == ["AS1:waiting", "AS1:running", "AS1:reported"]


async def _len(active, n):
    return len(await active) == n


async def test_each_run_has_its_own_conversation_and_its_events_carry_its_id(desk):
    d = desk()
    r = d.runner
    await r.enqueue(SLUG, "Look into the ward list", "quick")
    r.start_run(SLUG, "AS1", d.spec("R1"))
    await until(lambda: _len(d.active(), 2), what="both conversations to be working")
    threads = (await d.fake("fake/threads"))["threads"]
    desk_thread = next(t["id"] for t in threads if "The assignment is" not in t["instructions"])
    run_thread = await d.thread_for("R1")
    assert desk_thread and run_thread and desk_thread != run_thread
    assert r.busy(SLUG)

    await d.fake("fake/say", {"message": {"method": "item/agentMessage/delta", "params": {"threadId": run_thread, "itemId": "x", "delta": "run text"}}})
    await d.fake("fake/say", {"message": {"method": "item/agentMessage/delta", "params": {"threadId": desk_thread, "itemId": "y", "delta": "desk text"}}})
    await d.end(run_thread, "completed", "Done.")
    await until(lambda: r.run_state(SLUG, "AS1") == "reported", what="the run to report")

    run = [e for e in d.sent if e.get("run") == "AS1"]
    plain = [e for e in d.sent if "run" not in e]
    assert any(e["type"] == "delta" and e["text"] == "run text" for e in run)
    assert any(e["type"] == "user" and e["text"] == "Work R1 on Q1" for e in run), "the kickoff shows under its label"
    assert [e["state"] for e in run if e["type"] == "run"] == ["waiting", "running", "reported"]
    assert any(e["type"] == "delta" and e["text"] == "desk text" for e in plain)
    assert not any(e.get("text") == "run text" for e in plain), "run output never lands in the desk conversation"
    # A run ending is not the desk conversation ending.
    assert d.ended == [] and r.busy(SLUG)
    await d.end(desk_thread, "completed", "Desk done.")
    await until(lambda: len(d.ended) == 1, what="the desk turn to end")
    assert d.ended[0] == (SLUG, "completed")
    # Every kept event has the notebook's next number, whichever conversation it is in.
    kept = [e["seq"] for e in d.sent if "seq" in e]
    assert kept == list(range(1, len(kept) + 1))


async def test_a_message_steers_a_working_run_and_restarts_a_reported_one_within_the_cap(desk):
    d = desk(max_runs=1)
    r = d.runner
    r.start_run(SLUG, "AS1", d.spec("R1"))
    await until(lambda: _len(d.active(), 1), what="the run to start")
    await r.say_run(SLUG, "AS1", "Only the 2023 list")
    assert [s["input"][0]["text"] for s in d.calls("turn/steer")] == ["Only the 2023 list"]

    r.start_run(SLUG, "AS2", d.spec("R2"))
    with pytest.raises(RunRefused, match="waiting for a free place"):
        await r.say_run(SLUG, "AS2", "hello")
    with pytest.raises(RunRefused, match="no run on this server"):
        await r.say_run(SLUG, "AS9", "hello")

    await d.end("R1", "completed", "First report.")
    await until(lambda: d.states()["AS2"] == "running", what="the second run to start")
    # The first has reported, the only place is taken: a follow-up has to wait.
    with pytest.raises(RunRefused, match="already being worked"):
        await r.say_run(SLUG, "AS1", "And 2024?")
    await until(lambda: d.thread_for("R2"), what="the second run's conversation")
    await until(lambda: _len(d.active(), 1), what="the second run's turn")
    await d.end("R2", "completed", "Second report.")
    await until(lambda: d.states()["AS2"] == "reported", what="the second run to report")
    await r.say_run(SLUG, "AS1", "And 2024?")
    run1 = await d.thread_for("R1")
    await until(lambda: _has(d.active(), run1), what="the follow-up turn")
    assert d.states()["AS1"] == "running"
    threads = (await d.fake("fake/threads"))["threads"]
    assert len([t for t in threads if "The assignment is R1 " in t["instructions"]]) == 1, "a follow-up stays in the same conversation"


async def _has(active, thread):
    return thread in await active


async def test_stopping_a_waiting_run_a_working_one_and_the_next_starts(desk):
    d = desk(max_runs=1)
    r = d.runner
    r.start_run(SLUG, "AS1", d.spec("R1"))
    r.start_run(SLUG, "AS2", d.spec("R2"))
    r.start_run(SLUG, "AS3", d.spec("R3"))
    await until(lambda: _len(d.active(), 1), what="the first run to start")
    assert await r.stop_run(SLUG, "AS2") == "stopped"
    assert d.states()["AS2"] == "stopped"
    assert d.calls("turn/interrupt") == [], "nothing to interrupt for a run that never started"

    run1 = await d.thread_for("R1")
    await r.stop_run(SLUG, "AS1")
    await until(lambda: d.states()["AS1"] == "stopped", what="the working run to stop")
    assert [c["threadId"] for c in d.calls("turn/interrupt")] == [run1]
    await until(lambda: d.states()["AS3"] == "running", what="the next in line to start")
    assert "AS2:running" not in d.seen
    assert await r.stop_run(SLUG, "AS9") is None


async def test_a_run_stopped_before_its_turn_exists_is_interrupted_as_soon_as_one_does(desk):
    d = desk(extra={"FAKE_START_DELAY": "0.3"})
    r = d.runner
    r.start_run(SLUG, "AS1", d.spec("R1"))
    # Nothing has reached the agent yet: the stop is remembered.
    assert await r.stop_run(SLUG, "AS1") == "running"
    await until(lambda: d.states()["AS1"] == "stopped", what="the early stop to land")
    assert len(d.calls("turn/interrupt")) == 1
    assert r.runs_of(SLUG)[0]["report"] is None


async def test_a_run_cannot_be_started_twice_and_needs_a_real_notebook(desk):
    d = desk()
    r = d.runner
    r.start_run(SLUG, "AS1", d.spec("R1"))
    with pytest.raises(RunRefused, match="already being worked") as refused:
        r.start_run(SLUG, "AS1", d.spec("R1"))
    assert refused.value.status == 409
    with pytest.raises(LookupError, match="No notebook"):
        r.start_run("nowhere", "AS1", d.spec("R1"))
    for bad in ("a#b", "AS1\n", ""):
        with pytest.raises(ValueError, match="letters, digits and dashes"):
            r.start_run(SLUG, bad, d.spec("R1"))


async def test_a_late_viewer_is_sent_each_runs_transcript_and_state(desk):
    d = desk()
    r = d.runner
    r.start_run(SLUG, "AS1", d.spec("R1"))
    await until(lambda: _len(d.active(), 1), what="the run to start")
    opening, last = r.connect(SLUG, None)
    events = [e for e, _ in opening]
    history = next(e for e in events if e["type"] == "history" and e.get("run") == "AS1")
    assert any(e["type"] == "user" for e in history["events"])
    assert next(e for e in events if e["type"] == "run") == {"type": "run", "run": "AS1", "state": "running"}
    assert len([e for e in events if e["type"] == "history" and "run" not in e]) == 1
    assert opening[0][1] == last and all(i is None for _, i in opening[1:])


def test_an_assignment_that_only_prepares_says_so_and_every_run_is_held_to_its_one_assignment():
    nb = {"slug": "pipes", "title": "Pipes", "path": "/nb"}
    a = {"question": "Q2", "questionText": "Who signed?", "assignment": "R3", "holder": "Deputy", "ask": "Did you sign?", "test": "The signed order"}
    interview = assignment_instructions(nb, {**a, "route": "interview"})
    assert re.search(r'The assignment is R3 on question Q2 \("Who signed\?"\)', interview)
    assert "do not conduct it. You contact nobody" in interview
    assert "Work only this assignment" in interview
    assert "flip question report Q2 R3 finding" in interview
    assert "do not send it. You contact nobody" in assignment_instructions(nb, {**a, "route": "response"})
    assert "Acquiring a dataset is this kind of work" in assignment_instructions(nb, {**a, "route": "records"})
    assert "Acquiring a dataset" in assignment_instructions(nb, {**a, "route": "unknown"})


async def test_a_runs_transcript_and_state_survive_a_new_runner(desk, scratch):  # noqa: F811
    d = desk()
    d.runner.start_run(SLUG, "AS1", d.spec("R1"))
    await until(lambda: _len(d.active(), 1), what="the run to start")
    await d.end("R1", "completed", "The list is signed [F1].")
    await until(lambda: d.states()["AS1"] == "reported", what="the report")
    before = d.runner.log(f"{SLUG}#AS1").after(0)
    await d.runner.stop()

    again = desk()
    r = again.runner
    assert r.runs_of(SLUG) == [{"id": "AS1", "state": "reported", "report": "The list is signed [F1].", "error": None}]
    assert r.log(f"{SLUG}#AS1").after(0) == before and r.recovered == []
    opening, last = r.connect(SLUG, None)
    events = [e for e, _ in opening]
    history = next(e for e in events if e["type"] == "history" and e.get("run") == "AS1")
    assert [e["seq"] for e in history["events"]] == [e["seq"] for e in before if e["type"] != "run"]
    assert {"type": "run", "run": "AS1", "state": "reported"} in events
    assert last == max(e["seq"] for e in before)
    # A follow-up goes on in the same conversation, resumed from threads.json.
    run_thread = json.loads((scratch.tmp / "config" / "threads.json").read_text())[f"{scratch.root}#AS1"]
    await r.say_run(SLUG, "AS1", "And 2024?")
    await until(lambda: _has(again.active(), run_thread), what="the follow-up turn")
    assert again.calls("thread/resume")[-1]["threadId"] == run_thread


async def test_a_restart_cuts_off_a_working_run_and_says_so(desk, scratch):  # noqa: F811
    d = desk(max_runs=1)
    d.runner.start_run(SLUG, "AS1", d.spec("R1"))
    d.runner.start_run(SLUG, "AS2", d.spec("R2"))
    await until(lambda: _len(d.active(), 1), what="the run to start")
    registry = scratch.tmp / "config" / "agent" / "runs.json"
    crashed = registry.read_text()
    assert {k: v["state"] for k, v in json.loads(crashed).items()} == {f"{SLUG}#AS1": "running", f"{SLUG}#AS2": "waiting"}
    await d.runner.stop()
    # The server died without shutting down: the registry on disk is as it was mid-run.
    registry.write_text(crashed)

    again = desk(max_runs=1)
    r = again.runner
    assert {x["id"]: x["state"] for x in r.runs_of(SLUG)} == {"AS1": "stopped", "AS2": "stopped"}
    assert r.recovered == [{"slug": SLUG, "id": "AS1", "state": "stopped", "error": CUT_OFF},
                           {"slug": SLUG, "id": "AS2", "state": "stopped", "error": CUT_OFF}]
    assert r.log(f"{SLUG}#AS1").after(0)[-1] == {**r.log(f"{SLUG}#AS1").after(0)[-1], "type": "run", "state": "stopped", "error": CUT_OFF}
    # Nothing starts on its own after a restart; started again, it runs.
    await asyncio.sleep(0.2)
    assert not r.server.running
    assert r.start_run(SLUG, "AS2", again.spec("R2")) == "running"


async def test_the_cap_comes_from_the_environment(scratch):  # noqa: F811
    nb = lambda s: None  # noqa: E731
    for raw, want in (("2", 2), ("2.0", 2), ("abc", 3), ("0", 3), ("-1", 3), ("1.5", 3)):
        r = Runner(state_dir=str(scratch.tmp / "config"), notebook_of=nb, publish=lambda *a: None,
                   environ={**scratch.env, "STRINGER_MAX_RUNS": raw})
        assert r.max_runs == want, raw
    assert Runner(state_dir=str(scratch.tmp / "config"), notebook_of=nb, publish=lambda *a: None, environ=scratch.env).max_runs == 3


def test_the_standing_instructions_name_every_file_drop_once_and_the_brief_carries_budget_and_scope():
    from stringer.agent.prompts import FILE_DROPS, desk_brief, instructions
    text = instructions({"slug": "pipes", "title": "Pipes", "path": "/nb"})
    for drop in ("passages.jsonl", "derivations.jsonl", "chronology.jsonl", "cast.jsonl"):
        assert drop in FILE_DROPS
    assert text.count("journals refusals") == 1 and "read and correct them" in text
    assert "give it its derivation: say in your report" not in text  # numbers are dropped, not described
    snap = {"notebook": {"title": "Pipes", "kind": "pursuit"}, "questions": [], "sources": [], "claims": [], "passed": []}
    brief = desk_brief({"snapshot": snap, "story": {"signals": {"budget": {"sources": 6, "runs": 2}, "scope": "Only the 2025 list."}}})
    assert "at most 6 sources captured and 2 agent runs" in brief and "Scope (what is in and out): Only the 2025 list." in brief
    assert "Budget" not in desk_brief({"snapshot": snap, "story": {"signals": None}})
