"""The audiences feature: its routes, and the standing of each reader
question's answer in the coverage."""
import json

import pytest
from stringer.features import audiences

from features.lane_support import Rig, answer_with, failing_ask

STATE = {
    "notebook": {"slug": "pipes", "title": "School start times", "kind": "pursuit"},
    "questions": [{"id": "Q1", "text": "one", "status": "open"}, {"id": "Q2", "text": "two", "status": "open"}],
    "claims": [{"id": "C1", "text": "The board voted 5 to 4.", "status": "verified"}, {"id": "C2", "text": "The cost is high.", "status": "asserted"},
               {"id": "C3", "text": "Gone.", "status": "retracted"}],
}
BRIEF = {"name": "Parents", "who": "Parents of teens", "wants": "A decision", "loses_them": "Jargon", "register": "plain", "knows": ["the vote"],
         "lacks": ["the cost"], "believes_wrongly": ["it is settled"], "outcome": "Attend the hearing", "form": "answer"}


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path, STATE)


def story_rows(rig):
    return rig.rows(rig.root / "story" / "journal.jsonl")


def err(got, status, pattern=""):
    assert got.status_code == status, got.text
    assert pattern in got.json()["error"], got.json()


def test_the_read_and_the_picture_are_ours(rig):
    with rig.client() as c:
        assert c.get("/api/nb/pipes/audiences").json() == {"audiences": [], "orphans": []}
        assert c.get("/api/nb/pipes/picture").json()["story"]["audiences"] == {"audiences": [], "orphans": []}
        assert c.get("/api/nb/pipes/other").status_code == 404
        assert c.get("/api/nb/nowhere/audiences").status_code == 404


def test_the_picture_reads_without_a_snapshot_and_with_files_missing(tmp_path):
    assert audiences.picture(str(tmp_path), None) == {"audiences": [], "orphans": []}


def test_adding_editing_and_removing_an_audience_journaled_with_the_person(rig):
    with rig.client() as c:
        added = c.post("audience-add", {"slug": "pipes", **BRIEF})
        assert added.status_code == 200 and added.json()["id"] == "AU1" and added.json()["ok"] is True
        assert added.json()["audiences"][0]["name"] == "Parents"
        assert rig.read_story("audiences.json")["audiences"][0]["knows"] == ["the vote"]
        edited = c.post("audience-edit", {"slug": "pipes", "audience": "AU1", "wants": "A clear answer", "form": "explainer"})
        assert edited.json()["audiences"][0]["wants"] == "A clear answer" and edited.json()["audiences"][0]["name"] == "Parents"
        err(c.post("audience-edit", {"slug": "pipes", "audience": "AU1", "form": "nope"}), 400, "not a form")
        err(c.post("audience-add", {"slug": "pipes", "who": "x"}), 400, "Name the audience")
        err(c.post("audience-edit", {"slug": "pipes", "audience": "AU7", "who": "x"}), 404, "no audience AU7")
        assert c.post("audience-remove", {"slug": "pipes", "audience": "AU1"}).json()["audiences"] == []
        rows = story_rows(rig)
        assert [r["event"] for r in rows] == ["audience.add", "audience.edit", "audience.remove"]
        assert [r["by"] for r in rows] == ["human:dev"] * 3
        assert rows[1]["fields"] == ["wants", "form"]


def test_ids_are_not_reused_after_a_removal(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        c.post("audience-add", {"slug": "pipes", **BRIEF, "name": "Officials"})
        c.post("audience-remove", {"slug": "pipes", "audience": "AU1"})
        assert c.post("audience-add", {"slug": "pipes", **BRIEF, "name": "Reporters"}).json()["id"] == "AU3"


def test_an_audience_with_questions_is_not_removed_unless_its_questions_go_too(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "What does it cost?"})
        err(c.post("audience-remove", {"slug": "pipes", "audience": "AU1"}), 409, "1 reader question")
        assert (rig.root / "story" / "audiences.json").exists()
        out = c.post("audience-remove", {"slug": "pipes", "audience": "AU1", "questions": True})
        assert out.status_code == 200 and out.json()["audiences"] == []
        assert rig.read_story("reader-questions.json")["questions"] == []


def test_reader_questions_add_edit_link_and_validate_ids_against_the_notebook(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        added = c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "  What does it cost? "})
        assert added.json()["id"] == "RQ1"
        q = lambda: rig.read_story("reader-questions.json")["questions"][0]  # noqa: E731
        assert q()["text"] == "What does it cost?" and q()["audience"] == "AU1" and q()["added_by"] == "human:dev"
        err(c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": " "}), 400, "Write the question")
        err(c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "question": "Q9"}), 400, "no question Q9")
        err(c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "claims": ["C9"]}), 400, "no claim C9")
        err(c.post("reader-question-add", {"slug": "pipes", "audience": "AU9", "text": "x"}), 404)
        err(c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ9", "text": "x"}), 404)
        linked = c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "question": "Q2", "claims": ["C1", "C2"]})
        assert linked.status_code == 200 and q()["question"] == "Q2" and q()["claims"] == ["C1", "C2"]
        assert linked.json()["audiences"][0]["questions"][0]["coverage"]["state"] == "in play"
        c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "claims": ["C1"]})
        assert c.get("/api/nb/pipes/audiences").json()["audiences"][0]["line"] == "1 of 1 question answered"
        c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "text": "What will it cost?", "question": ""})
        assert q()["text"] == "What will it cost?" and "question" not in q()
        rm = c.post("reader-question-remove", {"slug": "pipes", "audience": "AU1", "id": "RQ1"})
        assert rm.status_code == 200 and rm.json()["audiences"][0]["questions"] == []


def test_locking_fixes_the_wording_and_a_locked_question_is_only_withdrawn_with_a_reason_that_is_kept(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        err(c.post("audience-lock", {"slug": "pipes", "audience": "AU1"}), 409, "no questions to lock")
        c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "What does it cost?"})
        c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "Who decides?"})
        locked = c.post("audience-lock", {"slug": "pipes", "audience": "AU1"})
        assert locked.json()["audiences"][0]["counts"]["locked"] == 2
        q1 = locked.json()["audiences"][0]["questions"][0]
        assert q1["locked_at"] and q1["locked_by"] == "human:dev"
        err(c.post("audience-lock", {"slug": "pipes", "audience": "AU1"}), 409, "already locked")
        edit = c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "text": "What did it cost?"})
        err(edit, 409, "locked")
        # links may still change: that is the tracking
        assert c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "text": "What does it cost?", "claims": ["C1"]}).status_code == 200
        err(c.post("reader-question-remove", {"slug": "pipes", "audience": "AU1", "id": "RQ1"}), 400, "Say why")
        gone = c.post("reader-question-remove", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "reason": "Superseded by the hearing notice"})
        assert gone.status_code == 200
        kept = next(q for q in gone.json()["audiences"][0]["questions"] if q["id"] == "RQ1")
        assert kept["text"] == "What does it cost?" and kept["withdrawn"]["reason"] == "Superseded by the hearing notice"
        assert kept["withdrawn"]["by"] == "human:dev" and gone.json()["audiences"][0]["counts"]["total"] == 1
        err(c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "claims": []}), 409, "withdrawn")
        err(c.post("reader-question-remove", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "reason": "again"}), 409, "Already withdrawn")
        late = c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "Late one?"})
        assert "locked_at" not in late.json()["audiences"][0]["questions"][-1]
        assert any(r["event"] == "question.withdraw" and r["reason"] for r in story_rows(rig))
        assert any(r["event"] == "question.add" and r.get("late") is True for r in story_rows(rig))


def test_locking_is_a_persons_act_that_needs_a_role(tmp_path):
    rig = Rig(tmp_path, STATE)
    reader = {"x-authentik-uid": "human:rita", "x-authentik-groups": "stringer"}
    reporter = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}
    with rig.client(dev=False) as c:
        assert c.as_(reporter)("audience-add", {"slug": "pipes", **BRIEF}).status_code == 200
        got = c.as_(reader)("audience-lock", {"slug": "pipes", "audience": "AU1"})
        assert got.status_code == 403
        assert c.as_(reader)("audience-add", {"slug": "pipes", **BRIEF}).status_code == 403
        assert c.http.get("/api/nb/pipes/audiences", headers=reader).status_code == 200


def test_pursuing_opens_a_flip_question_as_the_person_and_links_it(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "What does it cost?"})
        out = c.post("reader-question-pursue", {"slug": "pipes", "audience": "AU1", "id": "RQ1"})
        assert out.status_code == 200, out.text
        assert out.json()["question"] == "Q3"
        from support import calls
        assert {"argv": ["question", "add", "What does it cost?"], "actor": "human:dev"} in calls(rig.root)
        assert out.json()["audiences"][0]["questions"][0]["question"] == "Q3"
        err(c.post("reader-question-pursue", {"slug": "pipes", "audience": "AU1", "id": "RQ1"}), 409, "Already pursued as Q3")
        assert any(r["event"] == "question.pursue" and r["question"] == "Q3" for r in story_rows(rig))


def test_drafting_returns_a_proposal_and_saves_nothing(rig):
    seen = {}

    async def ask(prompt, schema, *, cwd, timeout):
        seen.update(prompt=prompt, schema=schema, cwd=cwd)
        return json.dumps({"questions": ["  What is the cost? ", ""]} if "questions" in schema["properties"] else {**BRIEF, "knows": ["a"]})

    with rig.client(ask=ask) as c:
        b = c.post("audience-draft", {"slug": "pipes", "kind": "brief"}).json()
        assert b["by"] == "agent" and b["draft"]["name"] == "Parents"
        assert "School start times" in seen["prompt"] and seen["cwd"] == str(rig.root)
        assert not (rig.root / "story" / "audiences.json").exists()
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        q = c.post("audience-draft", {"slug": "pipes", "kind": "questions", "audience": "AU1"}).json()
        assert q["draft"] == {"questions": ["What is the cost?"]}
        assert not (rig.root / "story" / "reader-questions.json").exists()
        err(c.post("audience-draft", {"slug": "pipes", "kind": "questions", "audience": "AU9"}), 404)
        err(c.post("audience-draft", {"slug": "pipes", "kind": "poem"}), 400, "brief")


def test_with_no_agent_drafting_says_so_and_invents_nothing(rig):
    for ask in (None, failing_ask("no agent"), answer_with({"junk": 1})):
        with rig.client(ask=ask) as c:
            out = c.post("audience-draft", {"slug": "pipes", "kind": "brief"})
            assert out.status_code == 200
            assert out.json()["by"] == "none" and out.json()["draft"] is None and "nothing was saved" in out.json()["message"]


# --- design change: the standing of each reader question's answer -------------------------------


def test_coverage_reports_the_standing_of_each_questions_answer(rig):
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        for text in ("Cost?", "Vote?", "Nothing linked?"):
            c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": text})
        c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ1", "claims": ["C2"]})
        c.post("reader-question-edit", {"slug": "pipes", "audience": "AU1", "id": "RQ2", "claims": ["C1", "C3"]})
        qs = {q["id"]: q["coverage"] for q in c.get("/api/nb/pipes/audiences").json()["audiences"][0]["questions"]}
        vocab = {"established", "probable", "contested", "not established"}
        assert qs["RQ1"]["standing"] in vocab and set(qs["RQ1"]["standings"]) == {"C2"}
        assert qs["RQ2"]["standing"] in vocab and set(qs["RQ2"]["standings"]) == {"C1"}  # the retracted claim is set aside
        assert qs["RQ3"]["standing"] is None and qs["RQ3"]["standings"] == {} and qs["RQ3"]["state"] == "unlinked"
        assert qs["RQ1"]["state"] == "in play" and qs["RQ2"]["state"] == "answered"  # the old fields are untouched
        # The same standing travels in the notebook's picture.
        def in_picture():  # a command pokes the hub, which rebuilds the picture shortly after
            found = c.get("/api/nb/pipes/picture").json()["story"]["audiences"]["audiences"]
            return found and found[0]["questions"] and found[0]["questions"][0]["coverage"]

        assert c.wait_for(in_picture)["standing"] == qs["RQ1"]["standing"]


def test_the_weakest_linked_standing_is_the_questions_and_a_missing_claim_is_not_established():
    coverage = {"verified": ["C1"], "open": ["C2"], "aside": [], "missing": []}
    standings = {"C1": {"standing": "established", "set_aside": False}, "C2": {"standing": "probable", "set_aside": False}}
    assert audiences._standing_of(coverage, standings) == ("probable", {"C1": "established", "C2": "probable"})
    assert audiences._standing_of({**coverage, "missing": ["C9"]}, standings)[0] == "not established"
    assert audiences._standing_of({"verified": [], "open": [], "aside": ["C3"], "missing": []}, {})[0] is None


def test_when_the_standards_cannot_run_the_old_coverage_stands(rig, monkeypatch):
    def boom(root, snap):
        raise RuntimeError("no standards")

    monkeypatch.setattr(audiences, "claim_standings", boom)
    with rig.client() as c:
        c.post("audience-add", {"slug": "pipes", **BRIEF})
        c.post("reader-question-add", {"slug": "pipes", "audience": "AU1", "text": "Cost?", "claims": ["C1"]})
        cov = c.get("/api/nb/pipes/audiences").json()["audiences"][0]["questions"][0]["coverage"]
        assert cov["state"] == "answered" and "standing" not in cov
