"""The signals feature: journal, drafts, commissioning with the real flip, the agent's triage draft, and the commission's standards,
budget and scope."""
import asyncio
import json
import shutil
import subprocess

import pytest
from stringer.features import signals

from features.lane_support import Rig, answer_with, failing_ask

HAS_FLIP = shutil.which("flip") is not None
REPORTER = {"x-authentik-uid": "human:ben", "x-authentik-groups": "stringer-reporters"}
EDITOR = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters|stringer-editors"}


@pytest.fixture(autouse=True)
def hand_drafts_only(monkeypatch):
    """Most tests count journal rows, so the background draft is off unless a test turns it on."""
    monkeypatch.setattr(signals, "AUTO_DRAFT_TRIAGE", False)


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def journal_rows(rig):
    return rig.rows(rig.desk / ".desk" / "signals.jsonl")


def signals_of(c):
    return c.get("/api/signals").json()["signals"]


def error(got, status, pattern):
    assert got.status_code == status, got.text
    assert pattern in got.json()["error"] or __import__("re").search(pattern, got.json()["error"]), got.json()


def test_signals_are_added_triaged_watched_routed_closed_and_reopened_each_by_a_named_person(rig):
    with rig.client() as c:
        r = c.post("signal-add", {"text": "Water bills doubled on one street", "source": {"url": "https://example.org/thread", "note": "a reader"}})
        assert r.status_code == 200 and r.json()["id"] == "S1" and r.json()["draft_job"] is None
        r = c.post("signal-add", {"text": "A second lead"})
        assert r.json()["id"] == "S2"
        r = c.post("signal-triage", {"id": "S1", "dimension": "consequence", "mark": "strong", "note": "Hundreds of households"})
        assert r.json()["signals"][0]["triage"]["consequence"]["mark"] == "strong"
        error(c.post("signal-triage", {"id": "S1", "dimension": "overall", "mark": "strong"}), 400, "Unknown triage dimension")
        r = c.post("signal-watch", {"id": "S1", "note": "the utility files its rate case", "until": "2026-12-15"})
        assert r.json()["signals"][0]["state"] == "watching"
        r = c.post("signal-route", {"id": "S1", "to": "the business desk"})
        assert r.json()["signals"][0]["routed"]["to"] == "the business desk"
        r = c.post("signal-close", {"id": "S1", "reason": "The business desk has it"})
        assert r.json()["signals"][0]["state"] == "closed"
        error(c.post("signal-watch", {"id": "S1", "note": "x"}), 409, "closed")
        r = c.post("signal-reopen", {"id": "S1", "note": "A new filing"})
        assert r.json()["signals"][0]["state"] == "observed"
        r = c.post("signal-edit", {"id": "S2", "text": "A second lead, sharpened"})
        assert r.json()["signals"][1]["text"] == "A second lead, sharpened"

        error(c.post("signal-close", {"id": "S9", "reason": "x"}), 404, "No signal S9")
        error(c.post("signal-add", {"text": ""}), 400, "Say what")

        rows = journal_rows(rig)
        assert [x["event"] for x in rows] == ["signal.add", "signal.add", "signal.triage", "signal.watch", "signal.route", "signal.close",
                                              "signal.reopen", "signal.edit"]
        assert [x["by"] for x in rows] == ["human:dev"] * 8
        got = c.get("/api/signals").json()
        assert len(got["signals"]) == 2 and got["today"]
        assert [s["id"] for s in c.get("/api/desk").json()["features"]["signals"]["signals"]] == ["S1", "S2"]
        assert c.get("/api/elsewhere").status_code == 404
        assert c.post("signal-promote", {"id": "S1"}).status_code == 404


def test_writes_are_attributed_to_the_signed_in_person(tmp_path):
    rig = Rig(tmp_path)
    with rig.client(dev=False) as c:
        assert c.as_(REPORTER)("signal-add", {"text": "From Ben"}).status_code == 200
        assert c.as_(EDITOR)("signal-triage", {"id": "S1", "dimension": "harm", "mark": "weak"}).status_code == 200
        assert [r["by"] for r in journal_rows(rig)] == ["human:ben", "human:ana"]


def test_the_agent_drafts_triage_and_commissions_as_proposals_and_saves_nothing(rig):
    asked = []

    async def ask(prompt, schema, *, cwd, timeout):
        asked.append((prompt, schema, cwd, timeout))
        if "harm" in schema["properties"]:
            return json.dumps({"harm": {"mark": "some", "note": "Families named"}, "novelty": {"mark": "brilliant", "note": "dropped"}})
        return json.dumps({"question": "Did the county undercount overdose deaths in 2025?", "reader_change": "Know the true count",
                           "smallest_answer": "Yes or no, with a range", "answer_standard": "Death certificates",
                           "rivals": ["Coding change"], "stop_when": [], "reopen_when": []})

    with rig.client(ask=ask) as c:
        c.post("signal-add", {"text": "Did the county undercount overdose deaths?"})
        before = (rig.desk / ".desk" / "signals.jsonl").read_text()
        r = c.post("signal-draft", {"id": "S1", "what": "triage"}).json()
        assert r["by"] == "agent"
        assert r["proposals"] == {"harm": {"mark": "some", "note": "Families named"}}  # a mark outside the vocabulary is dropped
        assert asked[0][2] == str(rig.desk) and "Do not combine them" in asked[0][0]
        r = c.post("signal-draft", {"id": "S1", "what": "commission"}).json()
        assert r["draft"]["question"] == "Did the county undercount overdose deaths in 2025?"
        assert r["draft"]["rivals"] == ["Coding change"]
        assert (rig.desk / ".desk" / "signals.jsonl").read_text() == before  # drafting wrote nothing


def test_without_an_agent_the_person_is_told_and_the_form_starts_from_the_signal(rig):
    with rig.client(ask=failing_ask()) as c:
        c.post("signal-add", {"text": "Did the county undercount overdose deaths?"})
        r = c.post("signal-draft", {"id": "S1", "what": "triage"}).json()
        assert r["by"] == "none" and r["proposals"] == {} and "no agent configured" in r["why"]
        r = c.post("signal-draft", {"id": "S1", "what": "commission"}).json()
        assert r["by"] == "none" and r["draft"]["question"] == "Did the county undercount overdose deaths?"
        assert r["draft"]["reader_change"] == "" and r["draft"]["budget"] == {} and r["draft"]["standards"] == {}
        error(c.post("signal-draft", {"id": "S1", "what": "story"}), 400, "triage.*commission")
    with rig.client(ask=None) as c:  # no agent at all
        assert c.post("signal-draft", {"id": "S1", "what": "triage"}).json()["by"] == "none"


FIELDS = {
    "question": "Did the city replace the lead pipes it promised to?",
    "reader_change": "Residents know whether their street was done",
    "smallest_answer": "A count of promised against replaced lines",
    "answer_standard": "The utility’s own replacement records, checked against permits",
    "rivals": "Records lag the work\nThe promise was redefined",
    "stop_when": ["The utility publishes a full line inventory"],
    "reopen_when": "A new federal deadline",
}


def test_commissioning_needs_the_editor_role_and_every_required_field(tmp_path):
    rig = Rig(tmp_path)
    with rig.client(dev=False) as c:
        as_editor, as_reporter = c.as_(EDITOR), c.as_(REPORTER)

        def send(name, body, who=None):
            return (as_reporter if who is REPORTER else as_editor)(name, body)

        send("signal-add", {"text": "x"})
        error(send("signal-commission", {"id": "S1", "question": "Q?"}, REPORTER), 403, "editor role")
        error(send("signal-commission", {"id": "S1", "question": "Q?", "reader_change": "r", "smallest_answer": "s"}), 400, "answer standard")
        send("signal-close", {"id": "S1", "reason": "no"})
        error(send("signal-commission", {"id": "S1", "question": "Q?", "reader_change": "r", "smallest_answer": "s", "answer_standard": "a"}), 409, "Reopen S1")
        error(send("commission-save", {"slug": "pipes", **FIELDS}, REPORTER), 403, "editor role")


needs_flip = pytest.mark.skipif(not HAS_FLIP, reason="flip is not installed")


@needs_flip
def test_commissioning_a_signal_opens_a_pursuit_with_its_commission_in_flips_terms(tmp_path):
    rig = Rig(tmp_path, real_flip=True)
    with rig.client() as c:
        c.post("signal-add", {"text": "Pipe crews skipped our block"})
        r = c.post("signal-commission", {"id": "S1", **FIELDS})
        assert r.status_code == 200, r.text
        got = r.json()
        slug = got["slug"]
        assert slug == "did-the-city-replace-the-lead-pipes-it-promised"
        root = rig.desk / slug
        assert (root / "index.md").exists()
        nb = next(n for n in c.get("/api/desk").json()["notebooks"] if n["slug"] == slug)
        assert nb["kind"] == "pursuit" and nb["title"] == FIELDS["question"]

        commission = json.loads((root / "story" / "commission.json").read_text())
        assert commission["signal"] == "S1" and commission["commissioned_by"] == "human:dev"
        assert commission["rivals"] == ["Records lag the work", "The promise was redefined"]
        assert commission["reopen_when"] == ["A new federal deadline"]
        assert signals.picture(str(root)) == commission
        assert list(commission)[:2] == ["signal", "question"]
        story = rig.rows(root / "story" / "journal.jsonl")
        assert [(x["event"], x["by"], x["signal"]) for x in story] == [("commission.write", "human:dev", "S1")]

        assert got["flip"]["question"] == "Q1"  # the pursuit's seeded question is the commissioned one
        assert got["flip"]["directive"].startswith("DR")
        snap = json.loads(subprocess.run(["flip", "--notebook", str(root), "snapshot"], capture_output=True, text=True, check=True).stdout)
        assert len(snap["questions"]) == 1  # the question is not asked twice
        assert "Records lag the work" in snap["directives"][0]["text"] and snap["directives"][0]["actor"] == "human:dev"
        assert any("commissioned from signal S1" in x["text"] and x["actor"] == "human:dev" for x in snap["log"])

        s = got["signals"][0]
        assert s["state"] == "commissioned" and s["notebook"] == slug
        error(c.post("signal-commission", {"id": "S1", **FIELDS}), 409, "already commissioned")
        error(c.post("signal-triage", {"id": "S1", "dimension": "harm", "mark": "weak"}), 409, "notebook now")
        c.post("signal-add", {"text": "Same lead, other street"})
        again = c.post("signal-commission", {"id": "S2", **FIELDS}).json()
        assert again["slug"] == "did-the-city-replace-the-lead-pipes-it-promi-2"  # names stay within 48 characters


@needs_flip
def test_a_notebook_opened_without_a_commission_can_be_given_one_and_revised_only_on_purpose(tmp_path):
    rig = Rig(tmp_path, real_flip=True)
    root = rig.desk / "lead"
    subprocess.run(["flip", "--actor", "human:ana", "new", "lead", "--kind", "pursuit", "--title", "Lead pipes", "--dest", str(root)],
                   cwd=rig.desk, check=True, capture_output=True, env=rig.env)
    with rig.client() as c:
        assert signals.picture(str(root)) is None
        r = c.post("commission-save", {"slug": "lead", **FIELDS})
        assert r.status_code == 200, r.text
        assert "signal" not in r.json()["commission"]
        assert r.json()["flip"]["question"] == "Q2"  # the commissioned question is added beside the seeded one
        error(c.post("commission-save", {"slug": "lead", **FIELDS}), 409, "already has a commission")
        r = c.post("commission-save", {"slug": "lead", **FIELDS, "smallest_answer": "A yes or no for each street", "revise": True}).json()
        assert r["commission"]["smallest_answer"] == "A yes or no for each street"
        assert "directive" not in r["flip"]  # a revision does not add a second directive
        story = rig.rows(root / "story" / "journal.jsonl")
        assert [x["event"] for x in story] == ["commission.write", "commission.revise"]
        assert story[1]["previous"]["smallest_answer"] == FIELDS["smallest_answer"]  # the old terms stay on record
        snap = json.loads(subprocess.run(["flip", "--notebook", str(root), "snapshot"], capture_output=True, text=True, check=True).stdout)
        assert len(snap["questions"]) == 2 and len(snap["directives"]) == 1


def test_the_notebook_draft_reads_the_notebook_and_falls_back_to_its_question(tmp_path):
    rig = Rig(tmp_path, {"questions": [{"id": "Q1", "text": "Were the pipes replaced?", "status": "open"}]})
    with rig.client() as c:
        r = c.post("commission-draft", {"slug": "pipes"}).json()
        assert r["by"] == "none" and r["draft"]["question"] == "Were the pipes replaced?"
    prompts = []

    async def ask(prompt, schema, *, cwd, timeout):
        prompts.append((prompt, cwd))
        return json.dumps({**FIELDS, "rivals": [], "stop_when": [], "reopen_when": [], "scope": "", "budget": {"sources": 0, "runs": 0}, "standards": []})

    with rig.client(ask=ask) as c:
        r = c.post("commission-draft", {"slug": "pipes"}).json()
        assert r["by"] == "agent" and "Question Q1 (open): Were the pipes replaced?" in prompts[0][0]
        assert prompts[0][1] == str(rig.root)
        assert c.post("commission-draft", {"slug": "nowhere"}).status_code == 404


# --- design change: the agent drafts the triage, a person accepts, edits or ignores it -----------

DRAFT = {
    "audience": {"mark": "strong", "note": "Residents of the street"}, "consequence": {"mark": "strong", "note": "Bills doubled"},
    "novelty": {"mark": "some", "note": "One thread"}, "timing": {"mark": "some", "note": "Rate case in December"},
    "distinctive": {"mark": "weak", "note": "Others cover it"}, "evidence": {"mark": "some", "note": "Utility filings"},
    "burden": {"mark": "weak", "note": "Little upkeep"}, "harm": {"mark": "unknown", "note": "Not stated"},
    "recommendation": {"action": "watch", "reason": "Wait for the rate case; the evidence path is clear but timing is not."},
}


def wait_for_draft(c, id="S1"):
    return c.wait_for(lambda: next((s.get("draft") for s in signals_of(c) if s["id"] == id), None))


def test_adding_a_signal_drafts_its_triage_in_the_background_as_the_agents(rig, monkeypatch):
    monkeypatch.setattr(signals, "AUTO_DRAFT_TRIAGE", True)
    gate = {}

    async def ask(prompt, schema, *, cwd, timeout):
        gate.setdefault("event", asyncio.Event())
        assert "recommendation" in schema["properties"] and "watch, route, close or commission" in prompt
        await asyncio.wait_for(gate["event"].wait(), 5)
        return json.dumps(DRAFT)

    app = rig.app(ask=ask)
    from features.lane_support import Cmd
    with Cmd(app) as c:
        added = c.post("signal-add", {"text": "Water bills doubled on one street"})
        assert added.status_code == 200 and added.json()["draft_job"]["state"] == "running"  # the add did not wait
        assert "draft" not in signals_of(c)[0]
        c.http.portal.call(lambda: gate.setdefault("event", asyncio.Event()).set())
        draft = wait_for_draft(c)
        assert draft["by"] == "agent:codex" and set(draft["triage"]) == set(signals.tidy_triage(DRAFT))
        assert draft["recommendation"]["action"] == "watch"
        s = signals_of(c)[0]
        assert s["triage"] == {}  # a draft is not a mark
        rows = journal_rows(rig)
        assert [r["event"] for r in rows] == ["signal.add", "signal.triage.draft"]
        assert [r["by"] for r in rows] == ["human:dev", "agent:codex"]
        job = c.get(f"/api/jobs/{added.json()['draft_job']['id']}").json()
        assert job["state"] == "done" and job["result"]["drafted"] is True


def test_with_no_agent_or_a_failing_one_the_draft_is_simply_absent(rig, monkeypatch):
    monkeypatch.setattr(signals, "AUTO_DRAFT_TRIAGE", True)
    with rig.client(ask=None) as c:
        r = c.post("signal-add", {"text": "No agent here"}).json()
        assert r["draft_job"] is None and r["id"] == "S1" and "draft" not in r["signals"][0]
        assert c.post("signal-draft", {"id": "S1", "what": "triage", "save": True}).status_code == 503
    with rig.client(ask=failing_ask("down")) as c:
        added = c.post("signal-add", {"text": "Agent down"}).json()
        job = c.wait_for(lambda: (j := c.get(f"/api/jobs/{added['draft_job']['id']}").json())["state"] != "running" and j)
        assert job["state"] == "failed" and "down" in job["error"]
        assert all("draft" not in s for s in signals_of(c))
    with rig.client(ask=answer_with({k: {"mark": "nonsense", "note": ""} for k in DRAFT if k != "recommendation"} | {"recommendation": DRAFT["recommendation"]})) as c:
        added = c.post("signal-add", {"text": "Garbled"}).json()
        job = c.wait_for(lambda: (j := c.get(f"/api/jobs/{added['draft_job']['id']}").json())["state"] != "running" and j)
        assert job["state"] == "failed"
    monkeypatch.setattr(signals, "AUTO_DRAFT_TRIAGE", False)
    with rig.client(ask=answer_with(DRAFT)) as c:
        assert c.post("signal-add", {"text": "Policy off"}).json()["draft_job"] is None


def test_accepting_the_draft_makes_the_marks_the_persons_and_never_overwrites_theirs(rig):
    with rig.client(ask=answer_with(DRAFT)) as c:
        c.post("signal-add", {"text": "A lead"})
        error(c.post("signal-triage", {"id": "S1", "accept_draft": True}), 409, "no draft")
        started = c.post("signal-draft", {"id": "S1", "what": "triage", "save": True}).json()["job"]
        assert started["name"] == "signal-triage-draft"
        wait_for_draft(c)
        c.post("signal-triage", {"id": "S1", "dimension": "harm", "mark": "strong", "note": "Named people"})  # a mark of their own first
        r = c.post("signal-triage", {"id": "S1", "accept_draft": True})
        got = r.json()
        assert got["skipped"] == ["harm"] and len(got["accepted"]) == 7
        s = got["signals"][0]
        assert s["triage"]["harm"] == {"mark": "strong", "note": "Named people", "by": "human:dev", "at": s["triage"]["harm"]["at"]}
        assert s["triage"]["consequence"]["by"] == "human:dev" and s["triage"]["consequence"]["note"] == "Bills doubled"
        assert "draft" not in s  # settled by the person
        rows = journal_rows(rig)
        accepted = [r for r in rows if r["event"] == "signal.triage" and r["dimension"] != "harm"]
        assert accepted and all(r["by"] == "human:dev" for r in accepted)
        assert rows[-1]["event"] == "signal.triage.accept" and rows[-1]["draft_by"] == "agent:codex"
        error(c.post("signal-triage", {"id": "S1", "accept_draft": True}), 409, "no draft")
        # A newer draft is pending again, and ignoring it is one act that marks nothing.
        c.post("signal-draft", {"id": "S1", "what": "triage", "save": True})
        wait_for_draft(c)
        assert c.post("signal-triage", {"id": "S1", "dismiss_draft": True}).status_code == 200
        assert "draft" not in signals_of(c)[0]
        assert signals_of(c)[0]["triage"]["consequence"]["note"] == "Bills doubled"
        c.post("signal-close", {"id": "S1", "reason": "x"})
        assert c.post("signal-draft", {"id": "S1", "what": "triage", "save": True}).status_code == 200  # a closed one may still be drafted


# --- design change: the commission carries standards, budget and scope ---------------------------


def test_a_commission_may_only_tighten_the_desks_standards(tmp_path):
    rig = Rig(tmp_path)
    with rig.client() as c:
        tighter = {"rules": {"background": {"min_independent_origins": 3}}, "sample": {"rate": 0.2}}
        r = c.post("commission-save", {"slug": "pipes", **FIELDS, "standards": tighter, "budget": {"sources": 8, "runs": 3}, "scope": "Pipes on Elm Street.\nNot the water tower."})
        assert r.status_code == 200, r.text
        saved = rig.read_story("commission.json")
        assert saved["standards"] == tighter and saved["budget"] == {"sources": 8, "runs": 3}
        assert saved["scope"] == "Pipes on Elm Street.\nNot the water tower."
        from stringer.logic.standards import DEFAULT_STANDARDS, effective
        assert effective(DEFAULT_STANDARDS, saved)["rules"]["background"]["min_independent_origins"] == 3
        # Revising without them carries them; clearing is explicit.
        c.post("commission-save", {"slug": "pipes", **FIELDS, "revise": True, "smallest_answer": "New"})
        kept = rig.read_story("commission.json")
        assert kept["standards"] == tighter and kept["budget"] == {"sources": 8, "runs": 3} and kept["smallest_answer"] == "New"
        c.post("commission-save", {"slug": "pipes", **FIELDS, "revise": True, "standards": {}, "scope": ""})
        cleared = rig.read_story("commission.json")
        assert "standards" not in cleared and "scope" not in cleared and cleared["budget"] == {"sources": 8, "runs": 3}


def test_a_loosening_is_refused_with_every_refused_parameter_listed(tmp_path):
    rig = Rig(tmp_path)
    with rig.client() as c:
        loosening = {"rules": {"background": {"min_independent_origins": 1, "origin_min_grade": "D"}}, "queue": {"cap": 99}}
        r = c.post("commission-save", {"slug": "pipes", **FIELDS, "standards": loosening})
        assert r.status_code == 400
        said = r.json()["error"]
        for param in ("rules.background.min_independent_origins", "rules.background.origin_min_grade", "queue.cap"):
            assert param in said
        assert not (rig.root / "story" / "commission.json").exists()
        error(c.post("commission-save", {"slug": "pipes", **FIELDS, "standards": "strict"}), 400, "object")
        error(c.post("commission-save", {"slug": "pipes", **FIELDS, "budget": {"sources": -1}}), 400, "whole number")
        error(c.post("commission-save", {"slug": "pipes", **FIELDS, "budget": {"coffee": 1}}), 400, "sources, runs")
        error(c.post("commission-save", {"slug": "pipes", **FIELDS, "scope": 5}), 400, "scope is text")


def test_signal_commission_validates_the_same_extras_before_opening_anything(tmp_path):
    rig = Rig(tmp_path)
    with rig.client() as c:
        c.post("signal-add", {"text": "x"})
        error(c.post("signal-commission", {"id": "S1", **FIELDS, "standards": {"sample": {"rate": 0.01}}}), 400, "sample.rate")
        assert [p.name for p in rig.desk.iterdir()] == ["pipes", ".desk"] or sorted(p.name for p in rig.desk.iterdir()) == [".desk", "pipes"]
        ok = c.post("signal-commission", {"id": "S1", **FIELDS, "standards": {"sample": {"rate": 0.2}}, "budget": {"runs": 2}, "scope": "Narrow."})
        assert ok.status_code == 200, ok.text
        commission = ok.json()["commission"]
        assert commission["standards"] == {"sample": {"rate": 0.2}} and commission["budget"] == {"runs": 2} and commission["scope"] == "Narrow."
        assert list(commission)[-5:] == ["standards", "budget", "scope", "commissioned_by", "commissioned_at"]


def test_the_commission_draft_proposes_standards_budget_and_scope_but_only_lawful_ones(tmp_path):
    rig = Rig(tmp_path, {"questions": [{"id": "Q1", "text": "Were the pipes replaced?", "status": "open"}]})
    raw = {**FIELDS, "rivals": ["a"], "stop_when": [], "reopen_when": [], "scope": "  Elm Street only.  ", "budget": {"sources": 6, "runs": 2},
           "standards": [{"param": "rules.background.min_independent_origins", "value_json": "3"},
                         {"param": "rules.background.origin_min_grade", "value_json": "\"D\""},
                         {"param": "queue.cap", "value_json": "50"}, {"param": "x", "value_json": "not json"}]}
    seen = []

    async def ask(prompt, schema, *, cwd, timeout):
        seen.append(prompt)
        return json.dumps(raw)

    with rig.client(ask=ask) as c:
        draft = c.post("commission-draft", {"slug": "pipes"}).json()["draft"]
        assert draft["standards"] == {"rules": {"background": {"min_independent_origins": 3}}}
        assert draft["budget"] == {"sources": 6, "runs": 2} and draft["scope"] == "Elm Street only."
        assert "rules.background.min_independent_origins" in seen[0] and "queue.cap" not in seen[0]
        c.post("signal-add", {"text": "x"})
        got = c.post("signal-draft", {"id": "S1", "what": "commission"}).json()
        assert got["draft"]["standards"] == draft["standards"]
