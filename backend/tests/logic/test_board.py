"""The assignment board's rules."""

import re

from stringer.logic.board import accept_proposals, board, column_of, editor_prompt, fold, gaps_of, kickoff, refusal


def proposed(id, **extra):
    return {"ts": "2026-01-01T00:00:00Z", "by": "agent:codex", "event": "proposed", "id": id, "question": "Q1", "route": "records", "holder": "Clerk", "ask": "Which record?", "test": "Read the signed copy", **extra}


def row(event, id, **extra):
    return {"ts": "2026-01-02T00:00:00Z", "by": "human:ana", "event": event, "id": id, **extra}


def snap(**over):
    return {
        "notebook": {"title": "Pipes"},
        "questions": [{"id": "Q1", "text": "Did the programme reach the wards it promised?", "status": "open", "evidence": [], "reporting": []}],
        "claims": [], "sources": [], "opened": {}, **over,
    }  # fmt: skip


def test_a_card_moves_proposed_approved_running_reported_done():
    rows = [proposed("AS1")]
    assert column_of(fold(rows)[0]) == "proposed"
    rows.append(row("approved", "AS1", assignment="R1"))
    assert column_of(fold(rows)[0]) == "approved"
    rows.append(row("run.started", "AS1", mode="quick"))
    assert column_of(fold(rows)[0]) == "running"
    rows.append(row("run.reported", "AS1", report="Found [F1]."))
    card = fold(rows)[0]
    assert column_of(card) == "reported"
    assert card["run"]["report"] == "Found [F1]."
    assert card["approved_by"] == "human:ana"
    rows.append(row("closed", "AS1", note="Banked C2."))
    assert column_of(fold(rows)[0]) == "done"
    assert fold(rows)[0]["closed"]["note"] == "Banked C2."


def test_a_stopped_or_failed_run_sends_the_card_back_to_approved_with_the_run_kept():
    base = [proposed("AS1"), row("approved", "AS1", assignment="R1"), row("run.started", "AS1")]
    stopped = fold([*base, row("run.stopped", "AS1", reason="Stopped by the reporter.")])[0]
    assert column_of(stopped) == "approved"
    assert stopped["run"]["state"] == "stopped"
    failed = fold([*base, row("run.stopped", "AS1", failed=True, reason="boom")])[0]
    assert failed["run"]["state"] == "failed"
    assert failed["runs"] == 1
    again = fold([*base, row("run.stopped", "AS1"), row("run.started", "AS1")])[0]
    assert column_of(again) == "running"
    assert again["runs"] == 2


def test_rows_that_cannot_apply_are_ignored_not_obeyed():
    rows = [
        row("approved", "AS9", assignment="R9"),  # no such card
        proposed("AS1"),
        proposed("AS1", ask="A second proposal under the same id"),
        row("run.started", "AS1"),  # not approved yet
        row("declined", "AS1", why="Already settled by F2."),
        row("approved", "AS1", assignment="R1"),  # declined stays declined
        row("closed", "AS1"),
        {"garbage": True},
        None,
    ]
    cards = fold(rows)
    assert len(cards) == 1
    assert cards[0]["ask"] == "Which record?"
    assert column_of(cards[0]) == "declined"
    assert cards[0]["run"] is None
    assert cards[0]["closed"] is None


def test_each_action_is_refused_with_a_reason_outside_its_column():
    def at(rows):
        return fold(rows)[0]

    p = at([proposed("AS1")])
    a = at([proposed("AS1"), row("approved", "AS1", assignment="R1")])
    r = at([proposed("AS1"), row("approved", "AS1", assignment="R1"), row("run.started", "AS1")])
    rep = at([proposed("AS1"), row("approved", "AS1", assignment="R1"), row("run.started", "AS1"), row("run.reported", "AS1")])
    assert refusal(p, "approve") is None
    assert re.search("editor has to approve", refusal(p, "start"))
    assert re.search("already approved", refusal(a, "approve"))
    assert refusal(a, "start") is None
    assert refusal(a, "close") is None
    assert re.search("No agent", refusal(a, "stop"))
    assert re.search("already being worked", refusal(r, "start"))
    assert re.search("Stop the run", refusal(r, "close"))
    assert refusal(r, "say") is None
    assert refusal(rep, "say") is None
    assert refusal(rep, "start") is None
    assert refusal(rep, "close") is None
    assert re.search("no such card", refusal(None, "approve"))


def test_the_board_joins_cards_with_the_notebook_and_with_live_runs():
    rows = [
        proposed("AS1"), row("approved", "AS1", assignment="R1"), row("run.started", "AS1"),
        proposed("AS2"), row("approved", "AS2", assignment="R2"), row("run.started", "AS2"),
        proposed("AS3", question="Q7"),
    ]  # fmt: skip
    s = snap(
        questions=[
            {
                "id": "Q1", "text": "Did it?", "status": "open",
                "reporting": [
                    {"id": "R1", "route": "records", "holder": "Clerk", "prompt": "Which record?", "test": "t", "by": "human:ana", "at": "x", "steps": [{"kind": "finding", "text": "Signed copy held.", "by": "agent:codex", "at": "y"}]},
                    {"id": "R2", "route": "records", "holder": "Clerk", "prompt": "Which record?", "test": "t", "by": "human:ana", "at": "x", "steps": []},
                    {"id": "R3", "route": "interview", "holder": "Foreman", "prompt": "What did you see?", "test": "Site log", "by": "human:ana", "at": "x", "steps": []},
                ],
            }
        ]
    )  # fmt: skip
    b = board(rows, s, {"AS1": "running", "AS2": "waiting"}, {"maxRuns": 1})
    assert [[c["id"], bool(c.get("waiting"))] for c in b["columns"]["running"]] == [["AS1", False], ["AS2", True]]
    assert b["working"] == 1
    assert b["waiting"] == 1
    assert b["max_runs"] == 1
    assert b["columns"]["running"][0]["steps"][0]["text"] == "Signed copy held."
    # R3 was made in the notebook and is on the board without a card of its own.
    orphan = next(c for c in b["columns"]["approved"] if c["assignment"] == "R3")
    assert orphan["id"] is None
    assert orphan["origin"] == "notebook"
    assert orphan["ask"] == "What did you see?"
    # A card whose question is gone says so.
    assert re.search("Q7 is no longer in the notebook", b["columns"]["proposed"][0]["notes"][0])


def test_a_run_the_journal_thinks_is_live_and_the_server_does_not_is_shown_as_cut_off():
    rows = [proposed("AS1"), row("approved", "AS1", assignment="R1"), row("run.started", "AS1")]
    b = board(rows, snap(), {})  # an empty dict is still "known": nothing is running
    assert len(b["columns"]["running"]) == 0
    assert b["columns"]["approved"][0]["run"]["state"] == "lost"
    assert re.search("cut off when the server restarted", " ".join(b["columns"]["approved"][0]["notes"]))
    # With no knowledge of live runs, the journal is taken at its word.
    assert len(board(rows, snap(), None)["columns"]["running"]) == 1


def test_gaps_unworked_questions_unverified_and_thin_claims_unanswered_reader_questions():
    s = snap(
        questions=[
            {"id": "Q1", "text": "Did it reach the wards? See C1 and C2.", "status": "open", "evidence": [], "reporting": []},
            {"id": "Q2", "text": "Worked already", "status": "open", "evidence": [{"text": "note"}], "reporting": []},
            {"id": "Q3", "text": "Closed", "status": "closed", "evidence": [], "reporting": []},
        ],
        claims=[
            {"id": "C1", "text": "Ward 4 got none.", "status": "asserted", "load_bearing": True, "sources": ["F1"]},
            {"id": "C2", "text": "Budget was cut.", "status": "verified", "load_bearing": True, "sources": ["F2", "F3"]},
            {"id": "C3", "text": "Old claim.", "status": "retracted", "load_bearing": True, "sources": []},
            {"id": "C4", "text": "No source at all.", "status": "asserted", "load_bearing": False, "sources": []},
        ],
        opened={"F2": {"at": "x"}},
    )  # fmt: skip
    gaps = gaps_of(s, {"readerQuestions": [{"id": "RQ1", "text": "Is my street next?", "claims": ["C1"]}, {"id": "RQ2", "text": "Was money cut?", "claims": ["C2"]}, {"id": "RQ3", "text": "Who decided?"}]})
    assert [f"{g['kind']}:{g['ref']}" for g in gaps] == [
        "question-unworked:Q1", "claim-unverified:C1", "claim-single-source:C1", "claim-unopened:C1",
        "claim-unsourced:C4", "reader-question-unanswered:RQ1", "reader-question-unanswered:RQ3",
    ]  # fmt: skip
    assert next(g for g in gaps if g["ref"] == "C1")["question"] == "Q1"
    assert gaps_of(snap(questions=[])) == []


def test_the_editor_is_told_the_gaps_and_what_is_already_afoot():
    s = snap(claims=[{"id": "C1", "text": "Ward 4 got none.", "status": "asserted", "load_bearing": True, "sources": ["F1"]}])
    prompt = editor_prompt(s, gaps_of(s), fold([proposed("AS1", ask="Find the ward list")]))
    assert re.search(r"\[Q1\] Did the programme reach", prompt)
    assert re.search(r"\[C1\] claim-unverified", prompt)
    assert re.search("Q1 records: Find the ward list", prompt)
    assert re.search("Do not invent", prompt)


def test_proposals_from_the_editor_are_kept_only_if_well_formed_on_an_open_question_and_new():
    cards = fold([proposed("AS1", ask="Find the ward list")])
    good = {"question": "Q1", "route": "replicate", "holder": "Water dept", "ask": "Recount the replacements", "test": "Compare with invoices", "why": "C1 rests on one table", "closes": "C1"}
    out = accept_proposals(
        {
            "proposals": [
                good,
                {**good},  # the same again
                {**good, "question": "Q9"},
                {**good, "route": "stakeout"},
                {**good, "ask": "Something else", "holder": " "},
                {**good, "route": "records", "ask": "  find the WARD list "},
            ]
        },
        snap(),
        cards,
    )
    assert len(out["accepted"]) == 1
    assert out["accepted"][0]["closes"] == "C1"
    assert [" ".join(d["reason"].split(" ")[:3]) for d in out["dropped"]] == ["The same assignment", "Q9 is not", '"stakeout" is not', "It did not", "The same assignment"]
    assert accept_proposals(None, snap(), []) == {"accepted": [], "dropped": []}


def test_a_run_is_told_its_assignment_and_that_it_contacts_nobody_on_a_person_route():
    card = {"assignment": "R2", "question": "Q1", "ask": "What did you see?", "holder": "Foreman", "test": "Site log", "route": "interview", "why": "No witness yet"}
    assert re.search(r"Work assignment R2 on Q1: What did you see\?", kickoff(card))
    assert re.search("do not contact anyone", kickoff(card))
    assert not re.search("contact", kickoff({**card, "route": "records"}))
