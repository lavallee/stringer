"""The synopsis rules: the cases, and recorded answers for a fuller notebook (the basis must
not drift, so a saved synopsis stays current)."""
import copy
import json

import pytest
from recorded import recorded
from stringer.logic.standing_evidence import standing_evidence
from stringer.standing import basis, compose, facts, needs_you, prompt, validate

SNAP = {
    "notebook": {"title": "T", "kind": "pursuit"},
    "questions": [{"id": "Q1", "status": "open", "text": "q?"}],
    "claims": [
        {"id": "C1", "status": "verified", "sources": ["A1"], "text": "banked"},
        {"id": "C2", "status": "asserted", "sources": ["A2"], "text": "not yet"},
    ],
    "sources": [
        {"id": "A1", "grade": "A", "title": "a"},
        {"id": "A2", "grade": "?", "title": "b"},
    ],
    "passed": [],
    "guidance": [],
    "leads": [{"url": "https://x.test"}],
    "opened": {},
    "events": [],
}


def snap(**changes):
    return {**copy.deepcopy(SNAP), **changes}


def answer(raw):
    async def ask(prompt_text, schema):
        return json.dumps(raw)
    return ask


def test_an_established_sentence_that_rests_on_an_unbanked_claim_is_demoted():
    out = validate({"headline": "h", "established": [{"text": "solid", "refs": ["C1"]}, {"text": "overreach", "refs": ["C1", "C2"]},
                                                      {"text": "no cite", "refs": []}, {"text": "source only", "refs": ["A1"]}],
                    "in_play": [], "unknown": [], "next": "n"}, SNAP)
    assert out["established"] == [{"text": "solid", "refs": ["C1"]}]
    assert [[i["text"], i.get("demoted")] for i in out["in_play"]] == [["overreach", True], ["no cite", True], ["source only", True]]


def test_ids_the_notebook_does_not_have_are_dropped_brackets_tolerated():
    out = validate({"headline": "h", "established": [], "in_play": [{"text": "x", "refs": ["[C2]", "C99", "Z1"]}], "unknown": [], "next": ""}, SNAP)
    assert out["in_play"][0]["refs"] == ["C2"]


def test_what_waits_on_the_reporter_is_counted_from_the_notebook():
    assert [n["text"] for n in needs_you(SNAP)] == ["1 claim waiting for your ruling", "1 captured source nobody has graded",
                                                    "1 lead to capture or rule out", "1 banked claim rests on sources you have not opened"]


def test_the_basis_moves_when_a_ruling_does_and_not_otherwise():
    ruled = snap(claims=[SNAP["claims"][0], {**SNAP["claims"][1], "status": "verified"}])
    assert basis(SNAP) != basis(ruled)
    assert basis(SNAP) == basis(snap(events=[{"op": "log.add"}]))


async def test_compose_carries_the_basis_it_was_written_from():
    s = await compose(SNAP, answer({"headline": "One finding is banked.", "established": [{"text": "solid", "refs": ["C1"]}],
                                    "in_play": [], "unknown": [], "next": "n"}))
    assert s["basis"] == basis(SNAP)
    assert len(s["established"]) == 1


def test_a_new_scoped_note_changes_the_synopsis_basis_even_when_the_question_stays_open():
    note = {"text": "Only two sites measured.", "date": "2026-11-17", "answers": "narrower", "sources": ["A1"]}
    following = snap(questions=[{**SNAP["questions"][0], "evidence": [note]}])
    assert basis(SNAP) != basis(following)
    assert "narrower: Only two sites measured. (A1)" in facts(following)


def test_an_unresolved_reference_cannot_disappear_and_leave_an_established_finding():
    result = validate({"established": [{"text": "Mixed references", "refs": ["C1", "C404"]}]}, SNAP)
    assert result["established"] == []
    assert result["in_play"][0] == {"text": "Mixed references", "refs": ["C1"], "demoted": True}


def test_a_changed_claim_caveat_or_cited_subject_invalidates_the_synopsis():
    for detail in [{"text": "Revised wording"}, {"notes": "Only two sites"}, {"about": ["A2"]}]:
        assert basis(SNAP) != basis(snap(claims=[{**SNAP["claims"][0], **detail}, SNAP["claims"][1]]))


def test_a_verified_status_cannot_override_a_recorded_refutation_in_the_synopsis():
    for exposure in ["misattributed", "refuted"]:
        current = snap(claims=[{**SNAP["claims"][0], "exposure": exposure}, SNAP["claims"][1]])
        result = validate({"established": [{"text": "Earlier finding", "refs": ["C1"]}]}, current)
        assert result["established"] == []
        assert result["in_play"][0]["demoted"] is True
        assert "CHALLENGED" in facts(current)
        assert needs_you(current)[0]["refs"] == ["C1"]
        assert current["claims"][0]["status"] == "verified"


async def test_a_synopsis_finding_retains_the_assessments_it_used_and_ignores_unrelated_edits():
    raw = {"headline": "Finding.", "established": [{"text": "Verified result.", "refs": ["C1"]}], "in_play": [], "unknown": [], "next": ""}
    saved = await compose(SNAP, answer(raw))
    receipt = json.loads(json.dumps(saved["established"][0]["evidence"]))

    def current(s):
        return json.loads(json.dumps(standing_evidence(s)(["C1"])))

    assert receipt == current(SNAP)
    assert receipt == current(snap(sources=[SNAP["sources"][0], {**SNAP["sources"][1], "grade": "D"}]))
    assert receipt != current(snap(sources=[{**SNAP["sources"][0], "grade": "D"}, SNAP["sources"][1]]))
    assert receipt != current(snap(claims=[{**SNAP["claims"][0], "text": "Different proposition"}, SNAP["claims"][1]]))


async def test_compose_refuses_an_empty_synopsis():
    with pytest.raises(ValueError, match="no synopsis"):
        await compose(SNAP, answer({"headline": "  ", "established": [], "in_play": [], "unknown": [], "next": ""}))


# --- recorded answers ---------------------------------------------------------

FULLER = {
    "notebook": {"title": "Lead pipes — “the count”", "kind": "pursuit"},
    "answers": {"Q1": "About 9,000 remain."},
    "questions": [
        {"id": "Q1", "status": "answered", "text": "How many lead lines remain?", "reopen_when": ["a new survey"],
         "evidence": [{"text": "x" * 300, "date": "2026-11-01", "zero_yield": "no rows", "sources": []},
                      {"text": "Survey", "date": "2026-11-02", "answers": "partly", "sources": ["A1", "A2"]}],
         "reporting": [{"step": 1.0, "kind": "asked"}]},
        {"id": "Q2", "status": "open", "text": "Who pays?", "answer": "The city, mostly."},
    ],
    "claims": [
        {"id": "C1", "status": "verified", "sources": ["A1"], "about": ["A3"], "text": "banked " * 80, "load_bearing": True,
         "notes": "Only the 2024 survey.", "citations": [{"ref": "A1§p2", "role": "evidence"}], "tests": [{"result": "held", "n": 2.0}]},
        {"id": "C2", "status": "asserted", "sources": ["A2", "A9"], "text": "not yet", "exposure": "refuted"},
        {"id": "C3", "status": "retracted", "sources": [], "text": "gone"},
        {"id": "C4", "status": "verified", "sources": ["A2"], "text": "challenged", "exposure": "misattributed"},
    ],
    "sources": [
        {"id": "A1", "grade": "A", "title": "Utility survey", "custody": {"sha256": "ab" * 32}, "independence": "primary",
         "support": {"record_authority": {"scope": "line counts", "limit": "2024 only"}}, "notes": "Draft numbers"},
        {"id": "A2", "grade": "?", "title": "Blog"},
        {"id": "A3", "grade": "C", "title": "Subject", "custody": None},
    ],
    "decisions": [{"id": "D1", "decision": "Use the survey"}],
    "passed": [{"text": "Old map", "reason": "superseded", "url": "https://old.test"}],
    "guidance": [{"id": "K1", "text": "Prefer primary records."}],
    "leads": [{"url": "https://a.test"}, {"url": "https://b.test"}],
    "opened": {"A1": {"at": "2026-11-03"}},
    "events": [{"ts": "2026-11-03T10:11:12.000Z", "actor": "human:ana", "op": "claim.status", "id": "C1", "from": "asserted", "to": "verified"},
               {"ts": "2026-11-03T10:12:00.000Z", "actor": "agent:codex", "op": "source.add", "id": "A2", "title": "Blog"},
               {"ts": "2026-11-03T10:13:00.000Z", "actor": "human:ana", "op": "pass.add", "text": "Old map", "reason": "superseded"}],
}
RAWS = [
    {"headline": " h ", "established": [{"text": "x", "refs": ["C1", "C1", "[A1]"]}, {"text": "y", "refs": ["C4"]}, "junk", {"text": 5, "refs": "C1"}],
     "in_play": [{"text": "a", "refs": ["C2", "Q9"]}] * 6, "unknown": None, "next": "n"},
    {"established": [], "in_play": [], "unknown": [{"text": "  ", "refs": []}, {"text": "u", "refs": ["D1"]}]},
]


def test_basis_facts_needs_and_validation_give_what_was_recorded():
    for case, want in zip((FULLER, SNAP), recorded("standing"), strict=True):
        assert basis(case) == want["basis"] and basis(case, True) == want["legacy"]
        assert facts(case) == want["facts"]
        assert prompt(case) == want["prompt"]
        assert needs_you(case) == want["needs"]
        assert [validate(r, case) for r in RAWS] == want["validated"]
