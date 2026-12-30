"""The rules for audiences and their questions."""

import pytest
from stringer.logic.audiences import AudienceError, clean_audience, clean_links, coverage, headline, summarize

claims = [
    {"id": "C1", "status": "verified"}, {"id": "C2", "status": "verified"}, {"id": "C3", "status": "asserted"},
    {"id": "C4", "status": "retracted"}, {"id": "C5", "status": "false-positive"}, {"id": "C6", "status": "superseded"},
    {"id": "C7", "status": "needs-2nd"},
]  # fmt: skip


def state(ids):
    return coverage({"claims": ids}, claims)["state"]


def test_a_question_with_no_claims_is_unlinked():
    assert state([]) == "unlinked"
    assert coverage({}, claims)["state"] == "unlinked"


def test_answered_needs_every_linked_claim_verified():
    assert state(["C1"]) == "answered"
    assert state(["C1", "C2"]) == "answered"
    assert state(["C1", "C3"]) == "in play"
    assert state(["C1", "C7"]) == "in play"


def test_unverified_claims_are_in_play():
    assert state(["C3"]) == "in play"
    assert coverage({"claims": ["C1", "C3"]}, claims)["open"] == ["C3"]


def test_set_aside_only_when_every_linked_claim_was_set_aside():
    assert state(["C4"]) == "set aside"
    assert state(["C4", "C5", "C6"]) == "set aside"
    assert state(["C4", "C3"]) == "in play"


def test_a_set_aside_claim_does_not_hold_back_an_answer_the_others_give():
    c = coverage({"claims": ["C1", "C4"]}, claims)
    assert c["state"] == "answered"
    assert c["aside"] == ["C4"]


def test_a_claim_the_notebook_does_not_have_keeps_the_question_in_play_and_is_reported():
    c = coverage({"claims": ["C1", "C99"]}, claims)
    assert c["state"] == "in play"
    assert c["missing"] == ["C99"]
    assert coverage({"claims": ["C99"]}, claims)["state"] == "in play"
    assert coverage({"claims": ["C1"]}, None)["state"] == "in play"


def test_summarize_counts_per_audience_and_leaves_withdrawn_questions_out_of_the_counts():
    audiences = [{"id": "AU1", "name": "Residents"}, {"id": "AU2", "name": "Officials"}]
    questions = [
        {"id": "RQ1", "audience": "AU1", "text": "a", "claims": ["C1"], "locked_at": "t"},
        {"id": "RQ2", "audience": "AU1", "text": "b", "claims": ["C3"]},
        {"id": "RQ3", "audience": "AU1", "text": "c", "claims": []},
        {"id": "RQ4", "audience": "AU1", "text": "d", "claims": ["C4"]},
        {"id": "RQ5", "audience": "AU1", "text": "e", "claims": ["C1"], "locked_at": "t", "withdrawn": {"reason": "x"}},
        {"id": "RQ6", "audience": "AU9", "text": "orphan", "claims": []},
    ]
    out = summarize(audiences, questions, {"claims": claims})
    a, b = out["audiences"]
    assert a["counts"] == {"answered": 1, "in play": 1, "set aside": 1, "unlinked": 1, "total": 4, "locked": 1, "withdrawn": 1}
    assert a["line"] == "1 of 4 questions answered"
    assert len(a["questions"]) == 5
    assert a["questions"][0]["coverage"]["state"] == "answered"
    assert b["counts"]["total"] == 0
    assert b["line"] == "No questions yet"
    assert [q["id"] for q in out["orphans"]] == ["RQ6"]


def test_headline_reads_naturally():
    assert headline(0, 0) == "No questions yet"
    assert headline(0, 1) == "0 of 1 question answered"
    assert headline(4, 7) == "4 of 7 questions answered"


def test_clean_audience_tidies_text_and_lists_and_checks_the_form():
    a = clean_audience({"name": "  Parents  ", "who": "a  b", "knows": " x \n\ny", "lacks": ["z", ""], "form": "answer"})
    assert a["name"] == "Parents"
    assert a["who"] == "a b"
    assert a["knows"] == ["x", "y"]
    assert a["lacks"] == ["z"]
    assert a["believes_wrongly"] == []
    with pytest.raises(AudienceError, match="not a form"):
        clean_audience({"name": "A", "form": "sonnet"})
    with pytest.raises(AudienceError, match="Name the audience"):
        clean_audience({"name": " "})
    assert clean_audience({"wants": "x"}, {"partial": True}) == {"wants": "x"}
    with pytest.raises(AudienceError, match="Name"):
        clean_audience({"name": ""}, {"partial": True})


def test_clean_links_validates_ids_against_the_notebook():
    snap = {"questions": [{"id": "Q1"}, {"id": "Q2"}], "claims": claims}
    assert clean_links({"question": "Q2", "claims": ["C1", "C1", "C3"]}, snap) == {"question": "Q2", "claims": ["C1", "C3"]}
    assert clean_links({"question": ""}, snap) == {"question": None}
    assert clean_links({}, snap) == {}
    with pytest.raises(AudienceError, match="no question Q9"):
        clean_links({"question": "Q9"}, snap)
    with pytest.raises(AudienceError, match="no claim C42"):
        clean_links({"claims": ["C1", "C42"]}, snap)
