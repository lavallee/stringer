"""The board feature: first with the policy switched off, then the default: research approved and started by
policy, reports closed by policy, the digest, reopening and the editor's own proposing.

The notebook is a scratch directory driven by a small fake flip (below); the agent runner's
run methods and its one-shot ask are stand-ins."""
import json
import os
import stat
import sys
import time
import uuid
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.features import board
from stringer.settings import Settings

SLUG = "pipes"
ANA = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters|stringer-editors"}
BEN = {"x-authentik-uid": "human:ben", "x-authentik-groups": "stringer-reporters"}
RITA = {"x-authentik-uid": "human:rita", "x-authentik-groups": "stringer"}

FAKE_FLIP = r'''
import json, os, sys
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def main(argv):
    root = actor = None
    while argv and argv[0] in ("--notebook", "--actor"):
        if argv[0] == "--notebook":
            root = argv[1]
        else:
            actor = argv[1]
        argv = argv[2:]
    if argv[:1] == ["--version"]:
        print("flip, version 0.0-fake"); return 0
    if argv[:2] == ["kind", "list"]:
        print(json.dumps([{"id": "pursuit", "summary": "A question pursued"}])); return 0
    path = os.path.join(root, "state.json")
    state = json.load(open(path))
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({"argv": argv, "actor": actor}) + "\n")
    if argv[:1] == ["snapshot"]:
        print(json.dumps({"schema": "flip-snapshot/1", "generated": now(), "root": root, "notebook": state["notebook"],
                          "sources": state.get("sources", []), "claims": state["claims"], "questions": state["questions"],
                          "decisions": [], "sessions": [], "forecasts": [], "commissions": [], "passed": [], "leads": [],
                          "directives": [], "log": []}))
        return 0
    if argv[:2] == ["events", "--json"]:
        print(json.dumps({"events": state.get("events", [])})); return 0
    if argv[:2] == ["question", "assign"]:
        q = next(x for x in state["questions"] if x["id"] == argv[2])
        opts = {}
        rest = argv[3:]
        i = 0
        while i < len(rest):
            a = rest[i]
            if "=" in a and a.startswith("--"):
                k, v = a.split("=", 1); opts[k] = v; i += 1
            else:
                opts[a] = rest[i + 1]; i += 2
        rid = "R%d" % (len(q.setdefault("reporting", [])) + 1)
        task = {"id": rid, "route": opts["--route"], "holder": opts["--holder"], "prompt": opts["--ask"], "test": opts["--test"],
                "by": actor, "at": now(), "steps": []}
        if "--terms" in opts:
            task["terms"] = opts["--terms"]
        q["reporting"].append(task)
        json.dump(state, open(path, "w"))
        print("%s · %s planned" % (q["id"], rid)); return 0
    print("Error: No such command '%s'." % (argv[0] if argv else ""), file=sys.stderr)
    return 2

sys.exit(main(sys.argv[1:]))
'''

STATE = {
    "notebook": {"title": "Pipes", "kind": "pursuit"},
    "questions": [
        {"id": "Q1", "text": "Did the programme reach the wards it promised?", "status": "open", "evidence": [], "reporting": []},
        {"id": "Q2", "text": "Settled long ago", "status": "answered", "evidence": [], "reporting": []},
    ],
    "claims": [{"id": "C1", "text": "Ward 4 got none.", "status": "asserted", "load_bearing": True, "sources": ["F1"]}],
    "sources": [],
    "events": [],
}
GOOD = {"question": "Q1", "route": "records", "holder": "City clerk", "ask": "Which wards are on the signed list?",
        "test": "Read the signed schedule", "why": "C1 rests on one table"}


class Runs:
    """Stands in for the runner's run methods and its one-shot ask, on the real runner object."""

    def __init__(self, runner) -> None:
        self.live: dict[str, str] = {}
        self.calls: list = []
        self.answer = None
        self.listeners: list = []
        runner.max_runs = 2
        runner.start_run = self.start_run
        runner.stop_run = self.stop_run
        runner.say_run = self.say_run
        runner.run_state = lambda slug, id: self.live.get(id)
        runner.runs_of = lambda slug: [{"id": k, "state": v} for k, v in self.live.items()]
        runner.on_run = self.listeners.append
        runner.ask = self.ask
        runner.recovered = []

    def start_run(self, slug, id, spec):
        self.calls.append(("start", id, spec))
        self.live[id] = "running"
        return "running"

    async def stop_run(self, slug, id):
        self.calls.append(("stop", id))
        if id not in self.live:
            return None
        self.live[id] = "stopped"
        self.fire({"slug": slug, "id": id, "state": "stopped", "report": None})
        return "stopped"

    async def say_run(self, slug, id, text, mode=None):
        self.calls.append(("say", id, text))
        self.live[id] = "running"

    async def ask(self, prompt, schema, *, cwd=None, timeout=45.0):
        self.calls.append(("ask", prompt))
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.dumps(self.answer)

    def fire(self, event):
        for fn in self.listeners:
            fn(event)


class Desk:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.root = self.desk / SLUG
        self.root.mkdir(parents=True)
        (self.root / "index.md").write_text(f"---\nflip: '0.9'\nslug: {SLUG}\ntitle: Pipes\nkind: pursuit\nupdated: '2026-11-20'\n---\n\n# Pipes\n")
        self.save(json.loads(json.dumps(STATE)))
        flip = tmp / "flip"
        script = tmp / "fake_flip_board.py"
        script.write_text(FAKE_FLIP)
        flip.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(script)!r}\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        flip.chmod(flip.stat().st_mode | stat.S_IXUSR)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**base, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(tmp / "config"), "STRINGER_FLIP": str(flip),
                    "HOME": str(tmp / "home")}
        self.app = create_app(Settings.from_env(self.env), dev=False, watch=False)
        self.app.services.role_checks.check = _no_checks
        self.runs = Runs(self.app.services.runner)
        self.client: TestClient | None = None
        self.csrf: dict[str, str] = {}

    def state(self) -> dict:
        return json.loads((self.root / "state.json").read_text())

    def save(self, state: dict) -> None:
        (self.root / "state.json").write_text(json.dumps(state))

    def calls(self) -> list[dict]:
        path = self.root / "calls.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def acted(self) -> list[dict]:
        return [c for c in self.calls() if c["argv"][:2] == ["question", "assign"]]

    def journal(self) -> list[dict]:
        path = self.root / "story" / "board.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def post(self, name: str, body: dict | None = None, who: dict = ANA):
        if who["x-authentik-uid"] not in self.csrf:
            self.csrf[who["x-authentik-uid"]] = self.client.get("/api/session", headers=who).json()["csrf"]
        headers = {"X-Requested-With": "stringer-admin", "X-CSRF-Token": self.csrf[who["x-authentik-uid"]], "Idempotency-Key": uuid.uuid4().hex, **who}
        return self.client.post(f"/api/commands/{name}", json={"slug": SLUG, **(body or {})}, headers=headers)

    def ok(self, name: str, body: dict | None = None, who: dict = ANA) -> dict:
        r = self.post(name, body, who)
        assert r.status_code == 200, r.text
        return r.json()

    def get(self, path: str = "", who: dict = ANA, **query):
        return self.client.get(f"/api/nb/{SLUG}/board{path}", headers=who, params=query)

    def board(self) -> dict:
        r = self.get()
        assert r.status_code == 200, r.text
        return r.json()

    def fire(self, event: dict) -> None:
        """A run changes state, delivered on the server's event loop as the runner would."""
        self.client.portal.call(self.runs.fire, {"slug": SLUG, **event})

    def job(self, record: dict) -> dict:
        deadline = time.time() + 10
        while time.time() < deadline:
            got = self.client.get(f"/api/jobs/{record['id']}", headers=ANA).json()
            if got["state"] != "running":
                return got
            time.sleep(0.02)
        raise AssertionError("the job did not finish")

    def until(self, check, timeout: float = 5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.02)
        raise AssertionError("timed out")


async def _no_checks():
    return []


@pytest.fixture
def d(tmp_path):
    desk = Desk(tmp_path)
    with TestClient(desk.app, base_url="https://testserver") as client:
        desk.client = client
        yield desk


@pytest.fixture
def old(monkeypatch):
    """The first version's board: every proposal waits for an editor, nothing starts or closes itself."""
    monkeypatch.setattr(board, "AUTO_APPROVE_ROUTES", ())
    monkeypatch.setattr(board, "AUTO_START", False)
    monkeypatch.setattr(board, "AUTO_CLOSE_REPORTED", False)
    monkeypatch.setattr(board, "AUTO_SUGGEST", False)


def refused(r, status: int, pattern: str) -> None:
    import re
    assert r.status_code == status, r.text
    assert re.search(pattern, r.json()["error"]), r.json()["error"]


# --- the old behaviour, case for case ------------------------------------------------------------

def test_the_feature_only_answers_its_own_paths(d, old):
    assert d.post("board-promote", {"id": "AS1"}).status_code == 404
    empty = d.board()
    assert list(empty["columns"]) == ["proposed", "approved", "running", "reported", "done"]
    assert d.get("/AS1").status_code == 404


def test_a_proposal_is_checked_journalled_under_the_person_and_waits_for_an_editor(d, old):
    assert d.ok("board-propose", GOOD, BEN) == {"id": "AS1"}
    assert d.journal()[0]["by"] == "human:ben"
    assert d.journal()[0]["event"] == "proposed"
    refused(d.post("board-propose", {**GOOD, "question": "Q9"}), 400, "no question Q9")
    refused(d.post("board-propose", {**GOOD, "question": "Q2"}), 409, "Q2 is answered")
    refused(d.post("board-propose", {**GOOD, "route": "stakeout"}), 400, "kind of reporting")
    refused(d.post("board-propose", {**GOOD, "test": "  "}), 400, "The test is required")
    # The pursuit's own journal records the change too.
    assert '"event":"board.proposed"' in (d.root / "story" / "journal.jsonl").read_text()
    assert d.board()["columns"]["proposed"][0]["waits"] == "Every proposal waits for an editor on this desk."


def test_only_an_editor_approves_and_approving_makes_the_assignment_in_the_notebook(d, old):
    d.ok("board-propose", GOOD, BEN)
    refused(d.post("board-approve", {"id": "AS1"}, BEN), 403, "editor role")
    refused(d.post("board-start", {"id": "AS1"}), 409, "editor has to approve")
    assert d.acted() == []
    assert d.ok("board-approve", {"id": "AS1", "note": "Go"}) == {"id": "AS1", "assignment": "R1"}
    assert d.acted() == [{"argv": ["question", "assign", "Q1", "--route", "records", "--holder=City clerk", "--ask=Which wards are on the signed list?",
                                   "--test=Read the signed schedule"], "actor": "human:ana"}]
    refused(d.post("board-approve", {"id": "AS1"}), 409, "already approved")
    refused(d.post("board-approve", {"id": "AS7"}), 404, "no such card")
    b = d.board()
    assert b["columns"]["approved"][0]["assignment"] == "R1"
    assert b["columns"]["approved"][0]["approved_by"] == "human:ana"
    assert d.get("/AS1").json()["approve_note"] == "Go"


def test_declining_needs_a_reason_and_an_editor_and_ends_the_proposal(d, old):
    d.ok("board-propose", GOOD)
    refused(d.post("board-decline", {"id": "AS1", "why": "x"}, BEN), 403, "editor role")
    refused(d.post("board-decline", {"id": "AS1"}), 400, "Why it is declined is required")
    d.ok("board-decline", {"id": "AS1", "why": "F2 already settles it."})
    refused(d.post("board-approve", {"id": "AS1"}), 409, "already declined")
    assert d.board()["declined"][0]["declined"]["why"] == "F2 already settles it."
    assert d.acted() == []


def test_start_hands_the_run_its_assignment_the_report_moves_the_card_and_a_person_closes_it(d, old):
    d.ok("board-propose", GOOD)
    d.ok("board-approve", {"id": "AS1"})
    assert d.ok("board-start", {"id": "AS1", "mode": "quick"}, BEN)["state"] == "running"
    _, id, spec = next(c for c in d.runs.calls if c[0] == "start")
    assert id == "AS1" and spec["mode"] == "quick"
    assert "The assignment is R1 on question Q1" in spec["instructions"]
    assert "Work assignment R1 on Q1" in spec["kickoff"]
    assert len(d.board()["columns"]["running"]) == 1
    refused(d.post("board-close", {"id": "AS1"}), 409, "Stop the run")

    d.ok("board-say", {"id": "AS1", "text": "Only 2023"})
    assert d.runs.calls[-1] == ("say", "AS1", "Only 2023")

    d.runs.live["AS1"] = "reported"
    d.fire({"id": "AS1", "state": "reported", "report": "The signed list omits ward 4 [F3]."})
    d.fire({"id": "AS1", "state": "reported", "report": "again"})  # a repeat changes nothing
    b = d.board()
    assert b["columns"]["reported"][0]["run"]["report"] == "The signed list omits ward 4 [F3]."
    assert len([r for r in d.journal() if r["event"] == "run.reported"]) == 1
    assert next(r for r in d.journal() if r["event"] == "run.reported")["by"] == "agent:codex"

    # A follow-up sets it working again, and that is on the record.
    d.ok("board-say", {"id": "AS1", "text": "And 2024?"})
    assert d.journal()[-1]["follow_up"] is True
    d.fire({"id": "AS1", "state": "reported", "report": "Ward 4 is on the 2024 list [F4]."})
    d.ok("board-close", {"id": "AS1", "note": "Banked C1."})
    b = d.board()
    assert b["columns"]["done"][0]["closed"]["note"] == "Banked C1."
    assert b["columns"]["done"][0]["runs"] == 2
    refused(d.post("board-start", {"id": "AS1"}), 409, "closed")


def test_stop_ends_a_live_run_and_tidies_a_run_the_server_no_longer_has(d, old):
    d.ok("board-propose", GOOD)
    d.ok("board-approve", {"id": "AS1"})
    refused(d.post("board-stop", {"id": "AS1"}), 409, "No agent is working")
    d.ok("board-start", {"id": "AS1"})
    d.ok("board-stop", {"id": "AS1"})
    assert d.journal()[-1]["event"] == "run.stopped"
    assert d.journal()[-1]["by"] == "human:ana"  # the person who asked, not the agent that obeyed
    assert "stopped before it reported" in " ".join(d.board()["columns"]["approved"][0]["notes"])

    # Started again, then the server "restarts": the journal says running, the runner knows nothing.
    d.ok("board-start", {"id": "AS1"})
    d.runs.live.clear()
    assert d.board()["columns"]["approved"][0]["run"]["state"] == "lost"
    d.ok("board-start", {"id": "AS1"})
    assert [r["event"] for r in d.journal()][-2:] == ["run.stopped", "run.started"]
    assert "cut off when the server restarted" in d.journal()[-2]["reason"]


def test_an_assignment_made_in_the_notebook_can_be_put_on_the_board_and_worked(d, old):
    s = d.state()
    s["questions"][0]["reporting"].append({"id": "R1", "route": "interview", "holder": "Foreman", "prompt": "What did you see?", "test": "Site log",
                                           "by": "human:ana", "at": "x", "steps": []})
    d.save(s)
    d.ok("board-propose", GOOD, BEN) and None  # refreshes the notebook's picture
    d.ok("board-decline", {"id": "AS1", "why": "Not now."})
    assert d.board()["columns"]["approved"][0]["id"] is None
    assert d.ok("board-adopt", {"question": "Q1", "assignment": "R1"}) == {"id": "AS2"}
    assert d.ok("board-adopt", {"question": "Q1", "assignment": "R1"}) == {"id": "AS2"}, "adopting twice makes one card"
    refused(d.post("board-adopt", {"question": "Q1", "assignment": "R8"}), 404, "no such assignment")
    d.ok("board-start", {"id": "AS2"})
    assert "do not conduct it" in next(c for c in d.runs.calls if c[0] == "start")[2]["instructions"]
    assert d.acted() == [], "adopting does not make a second assignment"


def test_the_editor_proposes_from_the_gaps_by_the_agent_never_approved_and_bad_proposals_are_dropped(d, old):
    d.runs.answer = {"proposals": [
        {"question": "Q1", "route": "replicate", "holder": "Water department", "ask": "Recount replacements by ward", "test": "Compare with invoices",
         "why": "C1 rests on one table", "closes": "C1"},
        {"question": "Q2", "route": "records", "holder": "x", "ask": "y", "test": "z", "why": "w", "closes": "Q2"},
    ]}
    job = d.job(d.ok("board-suggest", {}, BEN))
    assert job["state"] == "done", job
    assert job["result"]["proposed"] == ["AS1"]
    assert len(job["result"]["dropped"]) == 1
    assert "[C1] single-source" in editor_asks(d)[0]
    row = d.journal()[0]
    assert row["by"] == "agent:codex"
    assert row["requested_by"] == "human:ben"
    assert len(d.board()["columns"]["proposed"]) == 1
    assert d.acted() == [], "nothing is assigned until a person approves"

    d.runs.answer = RuntimeError("The agent took too long.")
    failed = d.job(d.ok("board-suggest"))
    assert failed["state"] == "failed"
    assert "could not propose anything: The agent took too long" in failed["error"]


def test_with_nothing_missing_the_editor_is_not_asked(d, old):
    s = d.state()
    s["claims"] = []
    s["questions"][0]["evidence"] = [{"text": "worked"}]
    s["questions"][0]["reporting"] = [{"id": "R1", "route": "records", "holder": "x", "prompt": "y", "test": "z", "by": "human:ana", "at": "x", "steps": []}]
    d.save(s)
    out = d.ok("board-suggest")
    assert out["proposed"] == [] and "nothing missing" in out["note"]
    assert not any(c[0] == "ask" for c in d.runs.calls)
    s["questions"][0]["status"] = "closed"
    d.save(s)
    refused(d.post("board-suggest"), 409, "no open question")


def test_the_live_picture_carries_the_cap_and_which_runs_wait(d, old):
    d.ok("board-propose", GOOD)
    d.ok("board-approve", {"id": "AS1"})
    d.ok("board-start", {"id": "AS1"})
    d.runs.live["AS1"] = "waiting"
    hub = d.app.services.hubs.get(SLUG)
    p = board.picture(str(d.root), hub.snap)
    assert p["max_runs"] == 2
    assert p["waiting"] == 1
    assert p["columns"]["running"][0]["waiting"] is True


def test_a_reader_may_look_but_not_propose(d):
    assert d.get(who=RITA).status_code == 200
    assert d.post("board-propose", GOOD, RITA).status_code == 403


# --- research goes ahead by default ------------------------------------------------

def test_research_in_scope_is_approved_by_policy_assigned_and_started(d):
    out = d.ok("board-propose", GOOD, BEN)
    assert out == {"id": "AS1", "approved_by": "policy:research-in-scope@1", "assignment": "R1", "run": "running"}
    # flip records the tool that acted; stringer's own rows keep the policy as the basis.
    assert d.acted()[0]["actor"] == "tool:stringer-policy"
    rows = d.journal()
    assert [(r["event"], r["by"], r.get("basis")) for r in rows] == [
        ("proposed", "human:ben", None), ("approved", "tool:stringer-policy", "policy:research-in-scope@1"),
        ("run.started", "tool:stringer-policy", "policy:research-in-scope@1")]
    assert rows[1]["proposed_by"] == "human:ben" and rows[1]["policy"] == "policy:research-in-scope@1"
    story = [json.loads(x) for x in (d.root / "story" / "journal.jsonl").read_text().splitlines()]
    assert {(r["by"], r.get("basis")) for r in story if r["event"] == "board.approved"} == {("tool:stringer-policy", "policy:research-in-scope@1")}
    _, id, spec = next(c for c in d.runs.calls if c[0] == "start")
    assert id == "AS1" and spec["mode"] == "thorough" and "Work assignment R1 on Q1" in spec["kickoff"]
    b = d.board()
    assert b["columns"]["running"][0]["approved_by"] == "policy:research-in-scope@1"  # the board names the rule that acted
    assert b["columns"]["running"][0]["run"]["started_by"] == "policy:research-in-scope@1"
    assert b["policy"]["budget"] == {"runs": board.DESK_RUN_BUDGET, "used": 1}


def test_contact_with_a_person_waits_for_an_editor_exactly_as_before(d):
    out = d.ok("board-propose", {**GOOD, "route": "interview", "holder": "Foreman"}, BEN)
    assert out["id"] == "AS1" and "prepares contact with a person" in out["waits"]
    assert d.acted() == [] and not d.runs.calls
    assert "editor approves it" in d.board()["columns"]["proposed"][0]["waits"]
    refused(d.post("board-approve", {"id": "AS1"}, BEN), 403, "editor role")
    assert d.ok("board-approve", {"id": "AS1"})["assignment"] == "R1"
    assert not any(c[0] == "start" for c in d.runs.calls), "an editor's approval does not start the run"


def test_over_budget_or_outside_the_scope_waits_for_an_editor(d):
    (d.root / "story").mkdir(exist_ok=True)
    (d.root / "story" / "commission.json").write_text(json.dumps({"question": "Q1?", "budget": {"runs": 1}, "scope": ["Q1"]}))
    assert d.ok("board-propose", GOOD)["run"] == "running"
    second = d.ok("board-propose", {**GOOD, "ask": "Which wards are on the 2024 list?"})
    assert second["waits"] == "The budget of 1 run is spent (1 started)."
    s = d.state()
    s["questions"].append({"id": "Q3", "text": "Who paid?", "status": "open", "evidence": [], "reporting": []})
    d.save(s)
    (d.root / "story" / "commission.json").write_text(json.dumps({"question": "Q1?", "budget": 5, "scope": {"questions": ["Q1"]}}))
    assert d.ok("board-propose", {**GOOD, "question": "Q3"})["waits"] == "Q3 is outside the commission's scope (Q1)."
    assert d.ok("board-propose", {**GOOD, "ask": "Anything else?", "out_of_scope": True})["waits"] == "It was marked as outside the commission's scope."
    assert len(d.acted()) == 1


def _report_finding(d, rid="R1", text="Ward 4 is missing from the signed list."):
    s = d.state()
    task = next(t for t in s["questions"][0]["reporting"] if t["id"] == rid)
    task["steps"].append({"kind": "finding", "text": text, "by": "agent:codex", "at": "now"})
    d.save(s)


REPORT = """The signed schedule omits ward 4 [C1]; the plan was covered.

Claims: [C2] rests on [A3], grade B: "Ward 4 is not listed."

Questions for the reporter:
- Should the 2022 list count too? Default: no, I kept to 2023.
- Is the clerk's annotated copy usable? (I went ahead without it.)
"""


def test_a_report_with_a_finding_is_closed_by_policy_and_put_in_the_digest(d):
    t0 = "2000-01-01T00:00:00Z"
    d.ok("board-propose", GOOD)
    _report_finding(d)
    d.runs.live["AS1"] = "reported"
    d.fire({"id": "AS1", "state": "reported", "report": REPORT})
    closed = d.until(lambda: next((r for r in d.journal() if r["event"] == "closed"), None))
    assert closed["by"] == "tool:stringer-policy" and closed["basis"] == "policy:reported@1" and closed["assignment"] == "R1"
    assert d.board()["columns"]["done"][0]["closed"]["by"] == "policy:reported@1"
    digest = d.get("/digest", since=t0).json()
    assert [a["by_policy"] for a in digest["assigned"]] == [True]
    rep = digest["reported"][0]
    assert rep["first_paragraph"] == "The signed schedule omits ward 4 [C1]; the plan was covered."
    assert rep["questions"] == [{"text": "Should the 2022 list count too?", "default": "no, I kept to 2023."},
                                {"text": "Is the clerk's annotated copy usable?", "default": "I went ahead without it."}]
    assert digest["counts"] | {} == {**digest["counts"], "assigned": 1, "assigned_by_policy": 1, "started": 1, "started_by_policy": 1,
                                      "reported": 1, "closed": 1, "closed_by_policy": 1, "questions": 2, "exceptions": 0}
    assert digest["exceptions"] == []
    later = d.get("/digest", since="2999-01-01T00:00:00Z").json()
    assert later["counts"]["assigned"] == 0 and later["reported"] == []
    refused(d.get("/digest", since="yesterday"), 400, "ISO date")


def test_a_report_that_asks_without_a_default_or_has_no_finding_stays_open_as_an_exception(d):
    d.ok("board-propose", GOOD)
    d.runs.live["AS1"] = "reported"
    d.fire({"id": "AS1", "state": "reported", "report": "Nothing settled.\n\n## Questions\n1. Which clerk should I trust?\n"})
    d.until(lambda: any(r["event"] == "run.reported" for r in d.journal()))
    time.sleep(0.2)  # the policy has had its chance
    card = d.board()["columns"]["reported"][0]
    assert card["held"] == ["R1 has no finding recorded on it in the notebook.", "The report asks you: Which clerk should I trust?"]
    exceptions = d.get("/digest").json()["exceptions"]
    assert [(e["id"], e["column"]) for e in exceptions] == [("AS1", "reported")]
    assert exceptions[0]["questions"] == [{"text": "Which clerk should I trust?", "default": None}]
    # A person closes it, as before.
    d.ok("board-close", {"id": "AS1", "note": "Read it."}, BEN)
    assert d.board()["columns"]["done"][0]["closed"]["by"] == "human:ben"


def test_a_failed_run_is_an_exception_and_a_spent_budget_keeps_the_card_open(d):
    d.ok("board-propose", GOOD)
    d.runs.live["AS1"] = "failed"
    d.fire({"id": "AS1", "state": "failed", "error": "The agent stopped unexpectedly."})
    ex = d.get("/digest").json()["exceptions"]
    assert ex[0]["id"] == "AS1" and "failed" in ex[0]["why"][0]
    d.ok("board-start", {"id": "AS1"})
    _report_finding(d)
    d.fire({"id": "AS1", "state": "reported", "report": "Half done: the budget was spent before the ward lists were read."})
    d.until(lambda: any(r["event"] == "run.reported" for r in d.journal()))
    time.sleep(0.2)
    assert d.board()["columns"]["reported"][0]["held"] == ["The run says its budget ran out before the work was done."]


def test_a_closed_card_or_a_declined_proposal_can_be_reopened_by_an_editor(d):
    d.ok("board-propose", GOOD)
    _report_finding(d)
    d.fire({"id": "AS1", "state": "reported", "report": "Found it [C1]."})
    d.until(lambda: any(r["event"] == "closed" for r in d.journal()))
    refused(d.post("board-reopen", {"id": "AS1"}, BEN), 403, "editor role")
    assert d.ok("board-reopen", {"id": "AS1", "why": "The list was revised."}) == {"id": "AS1", "column": "reported"}
    card = d.get("/AS1").json()
    assert card["column"] == "reported" and card["reopened"][0]["why"] == "The list was revised."
    refused(d.post("board-reopen", {"id": "AS1"}), 409, "Only a closed card")
    d.ok("board-close", {"id": "AS1"})
    assert d.board()["columns"]["done"][0]["closed"]["by"] == "human:ana"

    d.ok("board-propose", {**GOOD, "route": "response", "holder": "The utility", "ask": "Your account of C1?"})
    d.ok("board-decline", {"id": "AS2", "why": "Too early."})
    assert d.ok("board-reopen", {"id": "AS2"})["column"] == "proposed"
    assert d.ok("board-approve", {"id": "AS2"})["assignment"] == "R2"
    refused(d.post("board-reopen", {"id": "AS9"}), 404, "no such card")


def test_runs_a_restart_cut_off_are_closed_on_the_board_at_start(tmp_path):
    first = Desk(tmp_path)
    with TestClient(first.app, base_url="https://testserver") as client:
        first.client = client
        first.ok("board-propose", GOOD)
    assert first.journal()[-1]["event"] == "run.started"
    second = Desk.__new__(Desk)
    second.__dict__.update(first.__dict__)
    second.app = create_app(Settings.from_env(first.env), dev=False, watch=False)
    second.app.services.role_checks.check = _no_checks
    second.runs = Runs(second.app.services.runner)
    second.app.services.runner.recovered = [{"slug": SLUG, "id": "AS1", "state": "stopped", "error": "The run was cut off when the server restarted."}]
    with TestClient(second.app, base_url="https://testserver") as client:
        second.client = client
        last = second.journal()[-1]
        assert (last["event"], last["by"], last["reason"]) == ("run.stopped", "agent:codex", "The run was cut off when the server restarted.")
        assert second.board()["columns"]["approved"][0]["run"]["state"] == "stopped"


def editor_asks(d) -> list[str]:
    """The editor's prompts (the synopsis is asked for too, after a run)."""
    return [c[1] for c in d.runs.calls if c[0] == "ask" and "assigning editor" in c[1]]


def test_the_editor_proposes_on_its_own_after_a_report_within_the_cap(d, monkeypatch):
    monkeypatch.setattr(board, "AUTO_SUGGEST", True)
    monkeypatch.setattr(board, "SUGGEST_EVERY", 0.0)
    d.runs.answer = {"proposals": [
        {"question": "Q1", "route": "rival", "holder": "Ward records", "ask": "Did ward 4 get a later batch?", "test": "Batch invoices",
         "why": "A rival explanation", "closes": "C1"},
        {"question": "Q1", "route": "records", "holder": "Clerk", "ask": "Get the 2024 list", "test": "Read it", "why": "Next year", "closes": "C1"},
    ]}
    d.ok("board-propose", GOOD)
    _report_finding(d)
    d.runs.live["AS1"] = "reported"
    d.fire({"id": "AS1", "state": "reported", "report": "Found it."})
    d.until(lambda: len([r for r in d.journal() if r["event"] == "proposed"]) >= 3)
    rows = [r for r in d.journal() if r["event"] == "proposed"][1:]
    assert all(r["by"] == "agent:codex" and r["requested_by"] == "policy:auto-suggest@1" for r in rows)
    # Both research proposals went ahead by policy, filling the cap of two open cards.
    d.until(lambda: len([r for r in d.journal() if r["event"] == "run.started"]) == 3)
    asked = len(editor_asks(d))
    assert "at most 2" in editor_asks(d)[0]
    # With the cap full, a further report on another card does not ask again.
    d.fire({"id": "AS2", "state": "reported", "report": "Nothing yet."})
    time.sleep(0.3)
    assert len(editor_asks(d)) == asked


def test_the_editor_does_not_propose_on_its_own_while_the_setting_is_off(d):
    assert board.AUTO_SUGGEST is False
    d.runs.answer = {"proposals": []}
    d.ok("board-propose", GOOD)
    _report_finding(d)
    d.fire({"id": "AS1", "state": "reported", "report": "Found it."})
    d.until(lambda: any(r["event"] == "closed" for r in d.journal()))
    time.sleep(0.2)
    assert editor_asks(d) == []


# --- reading a report ------------------------------------------------------------------------------

def test_report_questions_are_read_leniently():
    assert board.report_questions(None) == []
    assert board.report_questions("Found it. No questions section here.") == []
    assert board.report_questions("Lead.\n\n**Questions:** none.") == []
    md = "Lead.\n\n### Questions for you\n\n1. Use the 2023 list?\n   Default: yes.\n2. Call the clerk?\n\n## Sources\n- A1"
    assert board.report_questions(md) == [{"text": "Use the 2023 list?", "default": "yes."}, {"text": "Call the clerk?", "default": None}]
    prose = "Lead.\n\nQuestions: Should I widen to 2022? I assumed not."
    assert board.report_questions(prose) == [{"text": "Should I widen to 2022?", "default": "I assumed not."}]
    assert board.first_paragraph("# Report\n\nThe lead line\ncontinues.\n\nMore.") == "The lead line continues."
    assert board.budget_spent("Stopped: budget exhausted.") and not board.budget_spent("The plan was covered.")


def test_a_policy_step_reads_as_the_policy_whether_written_before_or_after_it_had_its_own_actor(tmp_path):
    (tmp_path / "story").mkdir()
    rows = [{"ts": "2026-01-01T00:00:00Z", "by": "policy:reported@1", "event": "closed", "id": "AS1"},
            {"ts": "2026-01-02T00:00:00Z", "by": "tool:stringer-policy", "basis": "policy:reported@1", "event": "closed", "id": "AS2"},
            {"ts": "2026-01-03T00:00:00Z", "by": "tool:stringer-policy", "event": "closed", "id": "AS3"}]
    (tmp_path / "story" / "board.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert [r["by"] for r in board._rows(str(tmp_path))] == ["policy:reported@1", "policy:reported@1", "tool:stringer-policy"]
