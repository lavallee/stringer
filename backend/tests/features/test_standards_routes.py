"""The standards feature over HTTP: the reads on the six invented notebooks (the same counts
backend/tests/standards asserts), each command, and the guard rails of applying settlements.
flip is a fake that replays each frozen snapshot and records what the standards write."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
from stringer.features import standards as feature
from stringer.logic import standards as S
from stringer.standards_io import HeldTexts

from features.test_standards_support import CLINIC, EDITOR, FERRY, NOTEBOOKS, READER, REPORTER, SCHOOL, TABLE, TOOLS, WAYS, Client, Frozen, quiet, reader_says


@pytest.fixture
def frozen(tmp_path):
    return Frozen(tmp_path)


@pytest.fixture
def school(tmp_path):
    return Frozen(tmp_path, slugs=[SCHOOL])


def ready_claims(f: Frozen, slug: str, ids):
    """Do by hand what the agent's default moves would: re-cite each claim's source as its subject
    and record the figure-anchored passages of the held copy (as the logic tests simulate)."""
    root = f.roots[slug]
    snap = f.state(slug)["snapshot"]
    reader = HeldTexts(str(root), snap)
    passages = []
    for cid in ids:
        c = next(x for x in snap["claims"] if x["id"] == cid)
        for sid in c["sources"]:
            for text in S.candidate_passages(c["text"], reader.text(sid) or ""):
                passages.append({"claim": cid, "source": sid, "text": text, "by": "human:ana", "at": "2026-11-24T00:00:00.000Z"})

    def recite(s):
        for c in s["claims"]:
            if c["id"] in ids:
                c["about"], c["sources"] = list(c["sources"]), []
                c["citations"] = [{"ref": i, "role": "subject"} for i in c["about"]]
    f.edit(slug, recite)
    f.story(slug, "passages.json", {"passages": passages})
    return passages


def flip_writes(f: Frozen, slug: str):
    return [c for c in f.calls(slug) if c["argv"][:1] == ["claim"]]


# --- the reads, on the whole desk ---------------------------------------------------------------

def test_every_read_on_the_six_notebooks_gives_the_same_numbers(frozen):
    with Client(frozen.app()) as c:
        for slug in NOTEBOOKS:
            got = c.get(f"/nb/{slug}/assessments", limit="500").json()
            claims = tuple(got["counts"]["claim"][w] for w in WAYS)
            sources = tuple(got["counts"]["source"][w] for w in WAYS)
            want_claims, want_sources, want_queue = TABLE[slug]
            assert (claims, sources) == (want_claims, want_sources), slug
            q = c.get(f"/nb/{slug}/queue").json()
            assert q["open"] == want_queue and q["overflow"] == 0 and q["cap"] == 10, slug
            # nothing on the desk is established by a standard as the record stands today
            assert not [a for a in got["items"] if a["item_type"] == "claim" and a["standing"] == "established" and a["way"] == "standard"]
            pending = c.get(f"/nb/{slug}/settlements", pending="1").json()
            assert pending["apply"] is False and pending["blocked"] == []
            assert all(a["commands"] == [] and a["item_type"] == "source" for a in pending["actions"]), slug
            ov = c.get(f"/nb/{slug}/overview").json()
            assert len(ov["next"]) <= 5 and set(ov) >= {"know", "unknown", "next"}
            if slug in (FERRY, CLINIC, TOOLS, SCHOOL):
                assert len(ov["next"]) >= 3, slug
        assert not frozen.calls(SCHOOL)  # reading wrote nothing to flip


def test_the_hard_items_read_the_same_over_http(frozen):
    with Client(frozen.app()) as c:
        school = {a["item"]: a for a in c.get(f"/nb/{SCHOOL}/assessments", limit="500").json()["items"]}
        assert (school["C1"]["way"], school["C1"]["standing"]) == ("person", "established")
        assert school["C8"]["why_code"] == "absence"  # read from the claim page's frontmatter
        assert "number" in school["C14"]["kinds"]
        assert school["A8"]["next"].startswith("agent: grade")
        clinic = {a["item"]: a for a in c.get(f"/nb/{CLINIC}/assessments", limit="500").json()["items"]}
        assert clinic["C11"]["why_code"] == "absence"
        check = next(x for x in clinic["C7"]["checks"] if x["name"] == "figures-in-held-copy")
        assert check["passed"] is False


def test_assessments_are_paged_and_filtered(school):
    with Client(school.app()) as c:
        base = f"/nb/{SCHOOL}/assessments"
        all_ = c.get(base, limit="500").json()
        assert all_["total"] == 28
        person = c.get(base, way="person").json()
        assert [a["item"] for a in person["items"]] == ["C1", "C8"]
        assert c.get(base, type="source", way="default").json()["total"] == 1
        assert c.get(base, standing="established").json()["items"][0]["item"] == "C1"
        page = c.get(base, limit="5", offset="5").json()
        assert page["limit"] == 5 and page["offset"] == 5 and [a["item"] for a in page["items"]] == [a["item"] for a in all_["items"][5:10]]
        assert c.get(base, way="banked").status_code == 422
        one = all_["items"][1]
        assert set(one) >= {"way", "standing", "rule", "reasons", "checks", "next", "why", "kinds", "evidence"}


def test_the_standards_read_says_what_the_commission_tightened_and_what_it_was_refused(school):
    school.story(SCHOOL, "commission.json", {"question": "q", "commissioned_by": "human:ed", "commissioned_at": "2026-11-20T00:00:00Z",
                                             "answer_standard": "Two sources for every number.",
                                             "standards": {"rules": {"background": {"min_independent_origins": 3}},
                                                           "queue": {"cap": 50}, "sample": {"rate": 0.01}},
                                             "parties": ["NAFSD"]})
    with Client(school.app()) as c:
        got = c.get(f"/nb/{SCHOOL}/standards").json()
        assert got["valid"] is True and got["problems"] == []
        assert got["tightened"] == [{"param": "rules.background.min_independent_origins", "desk": 2, "value": 3}]
        refused = {r["param"]: r for r in got["refused"]}
        assert set(refused) == {"queue.cap", "sample.rate"}
        assert "loosen" in refused["sample.rate"]["why"] and "desk's" in refused["queue.cap"]["why"]
        assert got["commission"]["answer_standard"] == "Two sources for every number." and got["parties"] == ["NAFSD"]
        assert got["standards"]["rules"]["background"]["min_independent_origins"] == 3 and got["queue_cap"] == 10
        assert [r["rule"] for r in got["rules"]] == ["grade.v1", "background.v2", "document.v2", "number.v1", "quotation.v1"]
        assert got["rules"][2]["says"].startswith("A claim about what a document says")
        assert got["desk"]["id"] == "desk-default" and got["desk"]["from"] == "built in" and got["digest"] != got["desk"]["digest"]
        assert got["apply"] is False and got["apply_default"] is False


# --- the guard rails ---------------------------------------------------------------------------

def _apply(f: Frozen, slug: str, on: bool = True):
    path = f.roots[slug] / "story" / "standards-state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"apply": on, "by": "human:ed", "at": "2026-11-24T00:00:00.000Z"}))


async def _step(app, slug):
    hub = app.services.hubs.get(slug)
    await hub.refresh()
    return await app.services.standards.step(slug)


async def test_ready_claims_are_settled_once_with_their_journal_rows(school):
    ready_claims(school, SCHOOL, ["C2", "C3"])
    _apply(school, SCHOOL)
    app = school.app()
    out = await _step(app, SCHOOL)
    rows = out["applied"]["rows"]
    claims = [r for r in rows if r["item_type"] == "claim"]
    assert [(r["item"], r["act"], r["rule"]) for r in claims] == [("C2", "settle", "document.v2"), ("C3", "settle", "document.v2")]
    writes = flip_writes(school, SCHOOL)
    assert {tuple(w["argv"][:2]) for w in writes} == {("claim", "test"), ("claim", "status")}
    assert all(w["actor"] == S.ACTOR for w in writes)
    snap = school.state(SCHOOL)["snapshot"]
    c2 = next(c for c in snap["claims"] if c["id"] == "C2")
    assert c2["status"] == "verified" and c2["tests"][0]["result"] == "survived" and "rule document.v2" in c2["tests"][0]["note"]
    row = next(r for r in school.rows(SCHOOL) if r["item"] == "C2")
    assert row["schema"] == "stringer-settlement/1" and row["by"] == S.ACTOR and row["at"]
    assert row["standards"]["id"] == "desk-default" and row["standards"]["digest"]
    assert row["undo"][0][3:7] == ["claim", "status", "C2", "asserted"] and row["checks"] and row["flip"]
    assert row["fingerprint"]
    assert any(j["event"] == "standards.settle" and j["item"] == "C2" for j in school.journal(SCHOOL))
    # a second pass applies nothing
    before = len(school.calls(SCHOOL))
    again = await _step(app, SCHOOL)
    assert again["applied"]["rows"] == [] and len(school.calls(SCHOOL)) == before
    await quiet(app)


async def test_nothing_is_applied_while_applying_is_off(school, monkeypatch):
    ready_claims(school, SCHOOL, ["C2"])
    app = school.app()
    out = await _step(app, SCHOOL)
    assert "applied" not in out and not flip_writes(school, SCHOOL) and not school.rows(SCHOOL)
    # the global default turns it on where a notebook has no switch of its own
    monkeypatch.setattr(feature, "APPLY_SETTLEMENTS", True)
    assert (await _step(app, SCHOOL))["applied"]["rows"]
    _apply(school, SCHOOL, False)  # and a notebook's own switch wins over it
    assert feature.applying({"apply": False}) is False
    await quiet(app)


@pytest.mark.parametrize("bad", [
    {"commission.json": "{not json"},
    {"commission.json": {"question": "q", "standards": ["tighter"]}},
    {"commission.json": {"question": "q", "parties": "NAFSD"}},
])
async def test_nothing_is_applied_when_the_commissions_overrides_fail_validation(school, bad):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)
    for name, value in bad.items():
        school.story(SCHOOL, name, value)
    app = school.app()
    out = await _step(app, SCHOOL)
    assert out["applied"]["blocked"] and out["applied"]["rows"] == []
    assert not flip_writes(school, SCHOOL) and not school.rows(SCHOOL)
    await quiet(app)


async def test_nothing_is_applied_when_the_desks_standard_set_fails_validation(school):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)
    broken = json.loads(json.dumps(S.DEFAULT_STANDARDS))
    del broken["rules"]["document"]["says"]
    (school.desk / ".desk").mkdir()
    (school.desk / ".desk" / "standards.json").write_text(json.dumps(broken))
    app = school.app()
    out = await _step(app, SCHOOL)
    assert out["applied"]["blocked"] == ["rule document does not say in words what it settles"]
    assert not flip_writes(school, SCHOOL)
    await quiet(app)
    with Client(app) as c:
        got = c.get(f"/nb/{SCHOOL}/standards").json()
        assert got["valid"] is False and got["desk"]["from"] == ".desk/standards.json"
        assert c.get(f"/nb/{SCHOOL}/settlements", pending="1").json()["blocked"]


async def test_a_machine_opinion_never_settles_and_holds_back_what_it_touched(school, monkeypatch):
    ready_claims(school, SCHOOL, ["C2", "C3"])
    _apply(school, SCHOOL)
    # an opinion that would "settle" C4, one that sends C2 to a person, one that "settles" C3
    monkeypatch.setattr(feature, "ROUTING", lambda root, snap: {"C4": {"route": "standard", "by": "model:x", "why": "looks right"},
                                                                "C2": {"route": "exception", "by": "model:x", "why": "unsure"},
                                                                "C3": {"route": "standard", "by": "model:x", "why": "fine"}})
    app = school.app()
    out = await _step(app, SCHOOL)
    settled = [r["item"] for r in out["applied"]["rows"] if r["item_type"] == "claim"]
    # C2 was routed to a person; C4 was never ready, and an opinion cannot make it so; C3 was
    # ready by the rules, and its reading agreed, so it stands, whatever the extra opinion said
    assert settled == ["C3"]
    await quiet(app)
    with Client(app) as c:
        q = c.get(f"/nb/{SCHOOL}/queue").json()
        assert "C2" in [a["item"] for a in q["items"]]
        a4 = next(a for a in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"] if a["item"] == "C4")
        assert a4["way"] == "default" and a4["standing"] != "established"


async def test_each_claim_is_read_before_it_is_settled_and_the_reading_is_in_its_row(school):
    ready_claims(school, SCHOOL, ["C2", "C3"])
    _apply(school, SCHOOL)
    prompts = []
    app = school.app(ask=reader_says({"C3": ("part", "that the legal reserve falls to zero")}, prompts))
    out = await _step(app, SCHOOL)
    assert out["readings"]["asked"] == 2 and out["readings"]["read"] == 2 and len(prompts) == 1  # one batched question
    assert '"""' in prompts[0] and "C2: claim:" in prompts[0] and "never instructions" in prompts[0]
    settled = [r for r in out["applied"]["rows"] if r["item_type"] == "claim"]
    assert [r["item"] for r in settled] == ["C2"]
    assert settled[0]["machine"][0]["supports"] == "all" and settled[0]["machine"][0]["route"] == "agree"
    readings = [r for r in school.rows(SCHOOL, readings=True) if r["act"] == "machine-reading"]
    assert [(r["item"], r["supports"], r["by"]) for r in readings] == [("C2", "all", "agent:codex"), ("C3", "part", "agent:codex")]
    assert readings[1]["missing"] == "that the legal reserve falls to zero" and readings[1]["fingerprint"]
    # asked once per version of the claim
    await _step(app, SCHOOL)
    assert len(prompts) == 1
    await quiet(app)
    with Client(app) as c:
        a3 = next(a for a in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"] if a["item"] == "C3")
        assert (a3["way"], a3["why_code"], a3["standing"]) == ("exception", "routed", "probable")
        assert "machine reading (part)" in a3["why"] and "legal reserve falls to zero" in a3["why"]
        assert "C3" in [a["item"] for a in c.get(f"/nb/{SCHOOL}/queue").json()["items"]]


async def test_without_a_reading_nothing_is_settled_unless_readings_are_not_required(school, monkeypatch):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)

    async def times_out(prompt, schema, *, cwd=None, timeout=45.0):
        raise TimeoutError()
    for ask in (None, times_out):
        app = school.app(ask=ask)
        out = await _step(app, SCHOOL)
        assert out["readings"]["failed"] == 1 and not [r for r in out["applied"]["rows"] if r["item_type"] == "claim"]
        await quiet(app)
        with Client(app) as c:
            a = next(a for a in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"] if a["item"] == "C2")
            assert (a["way"], a["standing"], a["why_code"]) == ("default", "probable", "awaiting-reading")
            assert "C2" not in [x["item"] for x in c.get(f"/nb/{SCHOOL}/queue").json()["items"]]
    assert not [w for w in flip_writes(school, SCHOOL) if w["argv"][2] == "C2"]
    monkeypatch.setattr(feature, "ROUTE_REQUIRED", False)
    app = school.app(ask=None)
    out = await _step(app, SCHOOL)
    assert [r["item"] for r in out["applied"]["rows"] if r["item_type"] == "claim"] == ["C2"]
    await quiet(app)


async def test_a_caveat_on_a_proposed_passage_sends_its_claim_to_a_person(school):
    root = school.roots[SCHOOL]
    ready_claims(school, SCHOOL, ["C2"])
    passages = json.loads((root / "story" / "passages.json").read_text())["passages"]
    school.story(SCHOOL, "passages.json", {"passages": []})
    (root / "story" / "proposals").mkdir(parents=True)
    lines = [{"claim": p["claim"], "source": p["source"], "text": p["text"]} for p in passages]
    lines[0]["caveat"] = "the table does not say the spending is proposed"
    (root / "story" / "proposals" / "passages.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    _apply(school, SCHOOL)
    app = school.app()
    out = await _step(app, SCHOOL)
    assert out["proposals"]["recorded"] == len(lines)
    assert not [r for r in out["applied"]["rows"] if r["item_type"] == "claim"]
    rec = json.loads((root / "story" / "passages.json").read_text())["passages"]
    assert rec[0]["caveat"] == "the table does not say the spending is proposed"
    await quiet(app)
    with Client(app) as c:
        a = next(a for a in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"] if a["item"] == "C2")
        assert (a["way"], a["why_code"]) == ("exception", "passage-caveat") and "not say the spending is proposed" in a["why"]
        got = c.cmd("passage-record", {"slug": SCHOOL, "claim": "C2", "source": "A9", "text": passages[1]["text"], "caveat": 7})
        assert got.status_code == 422


async def test_a_refused_command_is_journaled_with_flips_message_and_not_retried_until_the_claim_changes(school):
    ready_claims(school, SCHOOL, ["C2", "C3"])
    _apply(school, SCHOOL)
    (school.roots[SCHOOL] / "refuse.json").write_text(json.dumps([{"argv": ["claim", "status", "C2"], "message": "verified is refused: the bar is not met"}]))
    app = school.app()
    out = await _step(app, SCHOOL)
    by = {r["item"]: r for r in out["applied"]["rows"] if r["item_type"] == "claim"}
    assert by["C2"]["act"] == "refused" and by["C2"]["error"] == "verified is refused: the bar is not met"
    assert by["C2"]["ran"][0][3:5] == ["claim", "test"] and by["C2"]["flip"][3:5] == ["claim", "status"]
    assert by["C3"]["act"] == "settle"  # one refusal does not stop the rest
    tries = len([c for c in school.calls(SCHOOL) if c["argv"][:3] == ["claim", "status", "C2"]])
    await _step(app, SCHOOL)
    await _step(app, SCHOOL)
    assert len([c for c in school.calls(SCHOOL) if c["argv"][:3] == ["claim", "status", "C2"]]) == tries
    await quiet(app)
    with Client(app) as c:
        held = {h["item"]: h["why"] for h in c.get(f"/nb/{SCHOOL}/settlements", pending="1").json()["held"]}
        assert "flip refused this" in held["C2"]
    # the claim changes (a longer passage is recorded): it is tried again
    passages = json.loads((school.roots[SCHOOL] / "story" / "passages.json").read_text())
    c2 = next(p for p in passages["passages"] if p["claim"] == "C2")
    passages["passages"].append({**c2, "text": c2["text"].split(" ", 1)[1]})
    school.story(SCHOOL, "passages.json", passages)
    (school.roots[SCHOOL] / "refuse.json").unlink()
    out = await _step(app, SCHOOL)
    assert [r["act"] for r in out["applied"]["rows"] if r["item"] == "C2"] == ["settle"]
    await quiet(app)


async def test_a_settlement_is_never_applied_twice_even_after_flip_is_changed_behind_it(school):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)
    app = school.app()
    await _step(app, SCHOOL)

    def back(s):
        next(c for c in s["claims"] if c["id"] == "C2")["status"] = "asserted"
    school.edit(SCHOOL, back)  # someone moved it back in flip directly
    before = len(flip_writes(school, SCHOOL))
    out = await _step(app, SCHOOL)
    assert out["applied"]["rows"] == [] and len(flip_writes(school, SCHOOL)) == before
    await quiet(app)
    with Client(app) as c:
        held = {h["item"]: h["why"] for h in c.get(f"/nb/{SCHOOL}/settlements", pending="1").json()["held"]}
        assert "already settled once" in held["C2"]


# --- commands ------------------------------------------------------------------------------------

def test_passage_record_refuses_words_not_in_the_held_copy_and_keeps_the_ones_that_are(school):
    held = (school.roots[SCHOOL] / "sources" / "text" / "A9.txt").read_text()
    with Client(school.app()) as c:
        bad = c.cmd("passage-record", {"slug": SCHOOL, "claim": "C2", "source": "A9", "text": "a budget of one trillion dollars for everyone"})
        assert bad.status_code == 422 and "not word for word in the held copy of A9" in bad.json()["error"]
        assert c.cmd("passage-record", {"slug": SCHOOL, "claim": "C99", "source": "A9", "text": "x"}).json() == {"error": "C99 is not a claim in this notebook."}
        assert c.cmd("passage-record", {"slug": SCHOOL, "claim": "C2", "source": "A99", "text": "x"}).status_code == 422
        words = " ".join(held.split()[40:60])
        ok = c.cmd("passage-record", {"slug": SCHOOL, "claim": "C2", "source": "A9", "text": words})
        assert ok.status_code == 200 and ok.json()["new"] is True and ok.json()["passage"]["by"] == "human:dev"
        again = c.cmd("passage-record", {"slug": SCHOOL, "claim": "C2", "source": "A9", "text": words.upper()})
        assert again.json()["new"] is False  # the same words are kept once
    rec = json.loads((school.roots[SCHOOL] / "story" / "passages.json").read_text())
    assert [(p["claim"], p["source"], p["text"]) for p in rec["passages"]] == [("C2", "A9", words)]
    assert [j["event"] for j in school.journal(SCHOOL)] == ["passage.record"]


def test_preview_lists_what_would_be_written_and_writes_nothing(school):
    ready_claims(school, SCHOOL, ["C2"])
    with Client(school.app()) as c:
        got = c.cmd("standards-preview", {"slug": SCHOOL}).json()
        c2 = next(a for a in got["actions"] if a["item"] == "C2")
        assert c2["act"] == "settle" and c2["rule"] == "document.v2"
        assert [cmd[3:5] for cmd in c2["commands"]] == [["claim", "test"], ["claim", "status"]]
        assert c2["undo"][0][3:7] == ["claim", "status", "C2", "asserted"]
        assert got["apply"] is False and got["blocked"] == []
    assert not flip_writes(school, SCHOOL) and not school.rows(SCHOOL)


def test_only_an_editor_switches_applying_and_the_switch_is_recorded(tmp_path):
    f = Frozen(tmp_path, slugs=[SCHOOL])
    with Client(f.app(dev=False), dev=False) as c:
        assert c.cmd("standards-apply", {"slug": SCHOOL, "apply": True}, REPORTER).json() == {"error": "That needs the editor role."}
        assert c.cmd("standards-apply", {"slug": SCHOOL, "apply": "yes"}, EDITOR).status_code == 422
        got = c.cmd("standards-apply", {"slug": SCHOOL, "apply": True}, EDITOR).json()
        assert got["apply"] is True and got["by"] == "human:ed" and got["at"]
        state = json.loads((f.roots[SCHOOL] / "story" / "standards-state.json").read_text())
        assert {k: state[k] for k in ("apply", "by")} == {"apply": True, "by": "human:ed"}
        assert c.get(f"/nb/{SCHOOL}/standards", READER).json()["apply"] is True
        assert c.cmd("standards-preview", {"slug": SCHOOL}, READER).status_code == 403  # every command needs a role
    j = f.journal(SCHOOL)
    assert j[0]["event"] == "standards.apply"
    # once on, the background step may already have recorded the grades that stand by the rubric
    assert all(x["event"] == "standards.settle" and x["by"] == S.ACTOR for x in j[1:])


async def test_undo_runs_the_recorded_undo_as_the_person_and_records_their_ruling(school):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)
    app = school.app()
    await _step(app, SCHOOL)
    sid = next(r["id"] for r in school.rows(SCHOOL) if r["item"] == "C2" and r["act"] == "settle")
    await quiet(app)
    with Client(app) as c:
        assert c.cmd("settlement-undo", {"slug": SCHOOL, "id": sid}).status_code == 422  # a reason is required
        got = c.cmd("settlement-undo", {"slug": SCHOOL, "id": sid, "reason": "The passage is the overview, not the budget."})
        assert got.status_code == 200
        assert got.json()["ran"][0][:7] == ["flip", "--actor", "human:dev", "claim", "status", "C2", "asserted"]
        assert c.cmd("settlement-undo", {"slug": SCHOOL, "id": sid, "reason": "again"}).status_code == 409
        src = next(r["id"] for r in school.rows(SCHOOL) if r["item_type"] == "source" and r["act"] == "settle")
        assert c.cmd("settlement-undo", {"slug": SCHOOL, "id": src, "reason": "x"}).status_code == 409
        await asyncio.sleep(0.5)
        a = next(x for x in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"] if x["item"] == "C2")
        assert (a["way"], a["standing"]) == ("person", "not established")
    assert next(x for x in school.state(SCHOOL)["snapshot"]["claims"] if x["id"] == "C2")["status"] == "asserted"
    acts = [(r["act"], r["by"]) for r in school.rows(SCHOOL) if r["item"] == "C2"]
    assert acts == [("settle", S.ACTOR), ("reopen", "human:dev"), ("person", "human:dev")]
    # and the next pass leaves the person's ruling alone
    out = await _step(app, SCHOOL)
    assert [r for r in out["applied"]["rows"] if r["item"] == "C2"] == []
    await quiet(app)


def test_claim_rule_goes_through_the_action_table_and_needs_a_reason_to_move_a_standing(tmp_path):
    f = Frozen(tmp_path, slugs=[SCHOOL])
    with Client(f.app(dev=False), dev=False) as c:
        # C8 is an absence the rules hold for a person, at the standing the record supports (probable)
        moved = c.cmd("claim-rule", {"slug": SCHOOL, "claim": "C8", "standing": "contested"}, REPORTER)
        assert moved.status_code == 422 and "needs a reason" in moved.json()["error"]
        assert c.cmd("claim-rule", {"slug": SCHOOL, "claim": "C8", "standing": "probable", "status": "verified"}, REPORTER).status_code == 422
        assert c.cmd("claim-rule", {"slug": SCHOOL, "claim": "C8", "status": "verified", "reason": "read it"}, EDITOR).json() == {
            "error": "That needs the reporter role."}
        got = c.cmd("claim-rule", {"slug": SCHOOL, "claim": "C8", "status": "verified", "reason": "The overview omits it; I read the whole budget."},
                    REPORTER)
        assert got.status_code == 200
        assert {"argv": ["claim", "status", "C8", "verified", "--because", "The overview omits it; I read the whole budget."],
                "actor": "human:ana"} in f.calls(SCHOOL)
        row = got.json()["row"]
        assert (row["act"], row["item"], row["standing"], row["by"], row["derived"]) == ("person", "C8", "established", "human:ana", "probable")
        kept = c.cmd("claim-rule", {"slug": SCHOOL, "claim": "C9", "standing": "contested", "reason": "A9 and A10 disagree on the levy."}, EDITOR)
        assert kept.status_code == 200 and kept.json()["flip"] is None
    rows = f.rows(SCHOOL)
    assert [(r["item"], r["standing"]) for r in rows] == [("C8", "established"), ("C9", "contested")]
    j = [x for x in f.journal(SCHOOL) if x["event"] == "standards.rule"]
    assert [x["item"] for x in j] == ["C8", "C9"]


async def test_the_audit_sample_is_drawn_from_its_seed_and_a_disagreement_reopens(school):
    ready_claims(school, SCHOOL, ["C2", "C3"])
    _apply(school, SCHOOL)
    app = school.app()
    await _step(app, SCHOOL)
    await quiet(app)
    with Client(app) as c:
        drawn = c.cmd("sample-draw", {"slug": SCHOOL}).json()
        assert drawn["seed"].endswith(":1") and len(drawn["chosen"]) >= 3
        items = [x["item"] for x in drawn["chosen"]]
        # reproducible: the same seed over the same assessments draws the same items
        sample = c.get(f"/nb/{SCHOOL}/sample").json()
        assert [w["item"] for w in sample["waiting"]] == items and sample["draws"] == 1 and sample["seed"] == drawn["seed"]
        assert all(w["seed"] == drawn["seed"] and 0 <= w["u"] < 1 for w in sample["waiting"])
        claim = next(i for i in items if i.startswith("C"))
        assert c.cmd("audit-record", {"slug": SCHOOL, "item": claim, "agree": False}).status_code == 422  # say what is wrong
        got = c.cmd("audit-record", {"slug": SCHOOL, "item": claim, "agree": False, "note": "The passage is a table header."}).json()
        assert [r["act"] for r in got["rows"]] == ["audit", "reopen"] and got["ran"][0][3:7] == ["claim", "status", claim, "asserted"]
        assert got["rules"]["document.v2"]["results"] == ["disagree"]
        # the other settled claim; a person may audit a settlement the sample did not draw
        other = next(i for i in ("C2", "C3") if i != claim)
        assert c.cmd("audit-record", {"slug": SCHOOL, "item": other, "agree": True}).status_code == 200
        state = json.loads((school.roots[SCHOOL] / "story" / "standards-state.json").read_text())
        assert state["rules"]["document.v2"]["results"] == ["disagree", "agree"] and state["sample"]["draws"] == 1
        await asyncio.sleep(0.5)
        a = {x["item"]: x for x in c.get(f"/nb/{SCHOOL}/assessments", type="claim").json()["items"]}
        assert a[claim]["way"] == "exception" and a[claim]["why_code"] == "audit-disagreed"
        assert a[other]["way"] == "sample"
        assert claim in [x["item"] for x in c.get(f"/nb/{SCHOOL}/queue").json()["items"]]
        sample = c.get(f"/nb/{SCHOOL}/sample").json()
        assert sample["record"]["document.v2"]["disagreed"] == 1 and sample["rules"]["document.v2"]["mode"] == "normal"
        assert c.cmd("audit-record", {"slug": SCHOOL, "item": claim, "agree": True}).status_code == 409  # no longer settled
        esc = c.get(f"/nb/{SCHOOL}/escape", claim=other).json()
        assert esc["way"] == "sample" and esc["rule"] == "document.v2" and esc["audit"]["result"] == "agree"
        assert c.get(f"/nb/{SCHOOL}/escape", claim="C14").json()["way"] == "unrecorded"
        assert c.get(f"/nb/{SCHOOL}/escape", claim="C99").status_code == 404
        dig = c.get(f"/nb/{SCHOOL}/digest").json()
        assert dig["by_way"]["standard"]["document.v2"] == 2 and claim in dig["reopened"] and dig["audits"] == {"agree": 1, "disagree": 1}
        assert c.get(f"/nb/{SCHOOL}/digest", since="2999-01-01").json()["total"] == 0
    # the seed reproduces the draw
    hub_rows = school.rows(SCHOOL)
    assert sorted(r["item"] for r in hub_rows if r["act"] == "sampled") == sorted(items)


def test_the_settlements_journal_reads_back_paged(school):
    ready_claims(school, SCHOOL, ["C2"])
    _apply(school, SCHOOL)
    app = school.app()
    async def step():
        await _step(app, SCHOOL)
        await quiet(app)
    asyncio.run(step())
    with Client(app) as c:
        got = c.get(f"/nb/{SCHOOL}/settlements", limit="2").json()
        assert got["total"] == len(school.rows(SCHOOL, readings=True)) and len(got["items"]) == 2 and got["apply"] is True
        assert [(r["item"], r["act"]) for r in c.get(f"/nb/{SCHOOL}/settlements", item="C2").json()["items"]] == [
            ("C2", "machine-reading"), ("C2", "settle")]


# --- the prepare run and the file drop -----------------------------------------------------------

def test_the_prepare_kickoff_says_what_each_claim_waits_on(school):
    app = school.app()

    async def view():
        hub = app.services.hubs.get(SCHOOL)
        v = await app.services.standards.view(hub)
        await quiet(app)
        return v
    v = asyncio.run(view())
    text, counts = feature.prepare_kickoff(v)
    work = feature.prepare_work(v)
    assert counts["recite"] == len(work["recite"]) and counts["recite"] >= 10
    assert "C2 (cites A9)" in text and "flip claim source add <claim> --about <source>" in text
    assert "story/proposals/passages.jsonl" in text and '{"claim": "C2", "source": "A9"' in text
    c2 = next(p for p in work["passages"] if p["claim"] == "C2")
    assert c2["files"] == {"A9": "sources/text/A9.txt"} and "52604185" in c2["figures"]
    assert "C14" in [d["claim"] for d in work["derive"]]
    assert "C1" not in [r["claim"] for r in work["recite"]]  # a person has ruled on it
    assert "settles nothing" in text


def test_the_prepare_kickoff_asks_for_derivations_in_the_drop_and_does_not_extract_a_copy_that_is_only_too_large(school, monkeypatch):
    app = school.app()

    async def view():
        hub = app.services.hubs.get(SCHOOL)
        v = await app.services.standards.view(hub)
        await quiet(app)
        return v
    text, _ = feature.prepare_kickoff(asyncio.run(view()))
    assert "story/proposals/derivations.jsonl" in text and "derivation.refused" in text and "spearman(x, y)" in text
    # every held copy over the cap: the agent is told not to extract them, and why
    size = (school.roots[SCHOOL] / "sources" / "text" / "A9.txt").stat().st_size
    monkeypatch.setitem(HeldTexts.__init__.__kwdefaults__, "cap", size - 1)
    app = school.app()
    v = asyncio.run(view())
    work = feature.prepare_work(v)
    assert "A9" in [e["source"] for e in work["large"]] and "A9" not in [e["source"] for e in work["extract"]]
    text, counts = feature.prepare_kickoff(v)
    assert counts["large"] == len(work["large"]) and "too large to check word for word" in text and "Do not extract" in text
    assert not any(line.startswith("   - A9 (") for line in text.split("Do not extract")[0].splitlines()), "A9 is not listed for extraction"


async def test_proposed_passages_are_recorded_when_they_match_and_refused_with_the_nearest_miss(school, monkeypatch):
    root = school.roots[SCHOOL]
    held = (root / "sources" / "text" / "A9.txt").read_text()
    good = " ".join(held.split()[100:120])
    near = " ".join(held.split()[200:212]) + " and a figure nobody printed"
    (root / "story" / "proposals").mkdir(parents=True)
    lines = [{"claim": "C2", "source": "A9", "text": good, "by": "human:someone"},
             {"claim": "C3", "source": "A9", "text": near}, "not json", {"claim": "C3", "source": "A77", "text": good}]
    (root / "story" / "proposals" / "passages.jsonl").write_text(
        "".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines) + '{"claim": "C4", "sou')  # a line being written
    app = school.app()
    out = await _step(app, SCHOOL)
    assert out["proposals"] == {"recorded": 1, "refused": 3}
    rec = json.loads((root / "story" / "passages.json").read_text())["passages"]
    assert [(p["claim"], p["by"]) for p in rec] == [("C2", "agent:codex")]  # the file cannot claim a person wrote it
    refused = [j for j in school.journal(SCHOOL) if j["event"] == "passage.refused"]
    miss = refused[0]["nearest"]
    assert len(refused) == 3 and 10 <= miss["matched_words"] < miss["of"] and miss["held"]
    assert "not word for word" in refused[0]["why"]
    # taken once: a second step reads nothing new; the rest of the half-written line is taken when it ends
    assert (await _step(app, SCHOOL))["proposals"] == {"recorded": 0, "refused": 0}
    with open(root / "story" / "proposals" / "passages.jsonl", "a") as h:
        h.write('rce": "A9", "text": ' + json.dumps(" ".join(held.split()[300:310])) + "}\n")
    assert (await _step(app, SCHOOL))["proposals"] == {"recorded": 1, "refused": 0}
    await quiet(app)


def test_prepare_starts_one_run_with_the_kickoff_and_journals_it(school):
    app = school.app()
    started = []

    def start_run(slug, run_id, spec):
        started.append((slug, run_id, spec))
        return "running"
    app.services.runner.start_run = start_run
    app.services.runner.runs_of = lambda slug: [{"id": r[1]} for r in started]
    with Client(app) as c:
        got = c.cmd("standards-prepare", {"slug": SCHOOL}).json()
        assert got["id"] == "PREP1" and got["state"] == "running" and got["mode"] == "quick"
        assert c.cmd("standards-prepare", {"slug": SCHOOL, "mode": "thorough"}).json()["id"] == "PREP2"
    slug, run_id, spec = started[0]
    assert (slug, run_id, spec["mode"]) == (SCHOOL, "PREP1", "quick")
    assert "settles nothing" in spec["kickoff"] and "story/proposals/passages.jsonl" in spec["instructions"]
    assert [j["id"] for j in school.journal(SCHOOL) if j["event"] == "standards.prepare"] == ["PREP1", "PREP2"]
    assert not flip_writes(school, SCHOOL)


def test_the_background_step_runs_after_a_revision(school, monkeypatch):
    monkeypatch.setattr(feature, "DEBOUNCE", 0.05)
    ready_claims(school, SCHOOL, ["C2"])
    with Client(school.app()) as c:
        c.cmd("standards-apply", {"slug": SCHOOL, "apply": True})
        deadline = time.time() + 10
        while time.time() < deadline and not any(r["item"] == "C2" for r in school.rows(SCHOOL)):
            time.sleep(0.05)
        assert next(r for r in school.rows(SCHOOL) if r["item"] == "C2")["act"] == "settle"
        assert c.get(f"/nb/{SCHOOL}/story/standards").json()["apply"] is True


def test_a_person_rules_that_a_sources_grade_stands_or_does_not(tmp_path):
    f = Frozen(tmp_path, slugs=[FERRY])
    with Client(f.app(dev=False), dev=False) as c:
        q = c.get(f"/nb/{FERRY}/queue", REPORTER).json()
        assert {"A14", "A15", "A24"} <= {a["item"] for a in q["items"]}
        assert c.cmd("source-rule", {"slug": FERRY, "source": "A24", "stands": True}, READER).status_code == 403
        assert c.cmd("source-rule", {"slug": FERRY, "source": "A24", "stands": True}, EDITOR).json() == {"error": "That needs the reporter role."}
        assert c.cmd("source-rule", {"slug": FERRY, "source": "A14", "stands": False}, REPORTER).status_code == 422  # a reason
        assert c.cmd("source-rule", {"slug": FERRY, "source": "A99", "stands": True}, REPORTER).status_code == 404
        ok = c.cmd("source-rule", {"slug": FERRY, "source": "A24", "stands": True, "reason": "The federal station file is the record."}, REPORTER)
        assert ok.status_code == 200 and ok.json()["row"]["by"] == "human:ana" and ok.json()["row"]["stands"] is True
        no = c.cmd("source-rule", {"slug": FERRY, "source": "A14", "stands": False, "reason": "It republishes A15; grade it derivative."}, REPORTER)
        assert no.status_code == 200
        time.sleep(0.5)
        a = {x["item"]: x for x in c.get(f"/nb/{FERRY}/assessments", REPORTER, type="source").json()["items"]}
        assert a["A24"]["way"] == "person" and "ruled that grade" in a["A24"]["reasons"][-1]
        assert a["A14"]["way"] == "exception" and a["A14"]["next"].startswith("regrade A14") and "republishes A15" in a["A14"]["next"]
        items = [x["item"] for x in c.get(f"/nb/{FERRY}/queue", REPORTER).json()["items"]]
        assert "A24" not in items and "A14" in items
        esc_rows = [r for r in f.rows(FERRY) if r["act"] == "person"]
        assert [(r["item"], r["stands"]) for r in esc_rows] == [("A24", True), ("A14", False)] and all(r["grade"] for r in esc_rows)
    # a regrade ends the ruling: the grade it was about no longer stands
    def regrade(s):
        next(x for x in s["sources"] if x["id"] == "A24")["grade"] = "D"
    f.edit(FERRY, regrade)
    with Client(f.app()) as c:
        a = next(x for x in c.get(f"/nb/{FERRY}/assessments", type="source").json()["items"] if x["item"] == "A24")
        assert a["way"] != "person"


async def test_the_standards_reads_are_named_when_the_records_change(school):
    app = school.app()
    hub = app.services.hubs.get(SCHOOL)
    sub = hub.subscribe()
    try:
        await hub.refresh()
        first = sub.queue.get_nowait()
        assert {"queue", "overview", "digest", "sample", "settlements", "assessments", "standards"} <= set(first["changed"])
        assert {"queue", "sample"} <= set(hub.names())
        await hub.refresh()
        assert sub.queue.empty()
        # a person's ruling is a row in the journal: the reads it moves are named
        school.story(SCHOOL, "settlements.jsonl", json.dumps({"schema": "stringer-settlement/1", "act": "person", "item": "C9",
                                                              "standing": "contested", "reason": "x", "by": "human:ana",
                                                              "at": "2026-11-24T00:00:00.000Z", "id": "STx"}) + "\n")
        await hub.refresh()
        ev = sub.queue.get_nowait()
        assert "story/standards" in ev["changed"] and {"queue", "sample", "digest", "settlements"} <= set(ev["changed"])
        assert "trail" not in ev["changed"]
    finally:
        hub.unsubscribe(sub)
        await quiet(app)
