"""The cast over HTTP, on the invented school-district notebook: the drop file (the passage
must name the entry, word for word), adding to an entry the source means, relationships,
protected people put to a person, every command with its role, merges and their undo (never
across a person and an organisation), the detail read and the build run. The drop files are
written by hand from the notebook's held text."""
from __future__ import annotations

import pytest
from stringer.features import cast as feature

from features.test_chronology_support import AGENT, EDITOR, READER, REPORTER, SCHOOL, Client, Frozen, check_extract, cmd, drop, record, refresh, step

LINDQVIST = "Board President Lindqvist called the meeting to order at 6:30 p.m."
BOARD = ("WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 17, 2026, and submitted it "
         "to the Executive Regional Superintendent of Schools for approval")
ESTIMATE = ("The Board of Levy Review for North Alder & Fenwick is a governing entity that approves the school budget's "
            "tax levy.")
ESTIMATE_MEMBERS = ("It is comprised of three (3) members from the Governing Body of North Alder Village, three (3) members of the "
                    "Township Committee of Fenwick, and two (2) members from the North Alder & Fenwick Board of Education.")
MINUTES_BOARD = "A Special Meeting of the Board of Education of North Alder-Fenwick"


def entry(kind, name, role, source, passage, **extra):
    return {"kind": kind, "name": name, "role": role, "source": source, "passage": passage, **extra}


P_LINDQVIST = entry("person", "Board President Lindqvist", "President of the Board of Education, who chaired the May 5, 2026 meeting", "A36", LINDQVIST,
                also_known_as=["Lindqvist"])
O_BOARD = entry("organisation", "North Alder Fenwick Board of Education", "The school board that adopts the district budget", "A39", BOARD)
O_COUNTY = entry("organisation", "Executive Regional Superintendent of Schools", "County office that approves the tentative budget", "A39", BOARD)
O_ESTIMATE = entry("organisation", "Board of Levy Review", "Approves the school budget's tax levy", "A24", ESTIMATE)


@pytest.fixture
def school(tmp_path):
    return Frozen(tmp_path, slugs=[SCHOOL])


def client(f: Frozen) -> Client:
    return Client(f.app(dev=False), dev=False)


def entries(f):
    return {e["id"]: e for e in record(f, SCHOOL, "cast.json").get("entries", [])}


def journal(f, event):
    return [j for j in f.journal(SCHOOL) if j["event"] == event]


def test_named_entries_are_recorded_and_kept_by_default(school):
    drop(school, SCHOOL, "cast", [P_LINDQVIST, O_BOARD, O_COUNTY, O_ESTIMATE])
    with client(school) as c:
        out = step(c, SCHOOL)
        assert out["cast"] == {"recorded": 4, "refused": 0, "already": 0}
        got = entries(school)
        assert list(got) == ["PE1", "OG1", "OG2", "OG3"]
        assert {e["status"] for e in got.values()} == {"kept"} and {e["by"] for e in got.values()} == {AGENT}
        assert got["PE1"]["also_known_as"] == ["Lindqvist"] and got["OG1"]["relationships"] == []
        view = c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()
        assert view["built"] == {**view["built"], "entries": 4, "people": 1, "organisations": 3, "kept_by_default": 4, "need_you": 0}
        assert view["exceptions"]["items"] == []
    assert len(journal(school, "cast.record")) == 4


def test_a_passage_that_does_not_name_the_entry_is_refused(school):
    lines = [entry("person", "Superintendent Quill", "Superintendent", "A36", LINDQVIST),
             entry("person", "Board President Lindqvist", "x", "A36", "Board President Lindqvists called the meeting"),
             entry("company", "Lindqvist", "x", "A36", LINDQVIST),
             entry("person", "Board President Lindqvist", "x", "A36", LINDQVIST, sensitivity="celebrity"),
             entry("person", "Board President Lindqvist", "x\nsecond line", "A36", LINDQVIST),
             {"type": "relationship", "from": "Lindqvist", "to": "Nobody", "how": "chairs", "source": "A36", "passage": LINDQVIST},
             {**P_LINDQVIST, "id": "PE9"}]
    drop(school, SCHOOL, "cast", lines)
    with client(school) as c:
        out = step(c, SCHOOL)
    assert out["cast"]["refused"] == len(lines)
    why = [j["why"] for j in [*journal(school, "cast.refused"), *journal(school, "relationship.refused")]]
    assert "does not name Superintendent Quill" in why[0]
    assert "not word for word" in why[1] and journal(school, "cast.refused")[1]["nearest"]["matched_words"] >= 2
    assert why[2] == "kind is person or organisation." and "sensitivity is one of" in why[3] and "one line" in why[4]
    assert "PE9 is not in the cast" in why[5] and "is not in the cast yet" in why[6]
    assert entries(school) == {}


def test_the_same_entry_from_another_source_is_added_to_not_duplicated(school):
    again = entry("organisation", "Board of Education of North Alder-Fenwick", "x", "A36", MINUTES_BOARD, id="OG1")
    same_name = {**O_BOARD, "source": "A24", "passage": ESTIMATE_MEMBERS, "name": "North Alder & Fenwick Board of Education"}
    drop(school, SCHOOL, "cast", [O_BOARD, again, O_BOARD])
    with client(school) as c:
        out = step(c, SCHOOL)
        assert out["cast"] == {"recorded": 2, "refused": 0, "already": 1}
        board = entries(school)["OG1"]
        assert [s["source"] for s in board["sources"]] == ["A39", "A36"] and "Board of Education of North Alder-Fenwick" in board["also_known_as"]
        # a name the entry is listed as finds it too
        drop(school, SCHOOL, "cast", [{**same_name, "also_known_as": ["Board of Education of North Alder-Fenwick"]}])
        step(c, SCHOOL)
    assert list(entries(school)) == ["OG1"] and len(entries(school)["OG1"]["sources"]) == 3


def test_relationships_carry_their_source(school):
    rel = {"type": "relationship", "from": "Board of Levy Review", "to": "OG1", "how": "includes two members of",
           "source": "A24", "passage": ESTIMATE_MEMBERS}
    drop(school, SCHOOL, "cast", [O_BOARD, O_ESTIMATE, rel, rel])
    with client(school) as c:
        out = step(c, SCHOOL)
        assert out["cast"] == {"recorded": 3, "refused": 0, "already": 1}
        est = entries(school)["OG2"]
        assert est["relationships"][0] == {**est["relationships"][0], "id": "RL1", "to": "OG1", "how": "includes two members of"}
        assert est["relationships"][0]["sources"][0]["source"] == "A24"
        one = c.get(f"/nb/{SCHOOL}/cast/OG1", REPORTER).json()
        assert [(r["from"], r["how"]) for r in one["relationships"]] == [("OG2", "includes two members of")]
        check_extract(school, SCHOOL, one["relationships"][0]["sources"][0]["extract"], ESTIMATE_MEMBERS)
        # removing one is a person's, with a reason
        assert cmd(c, "relationship-remove", {"slug": SCHOOL, "id": "OG2", "relationship": "RL1"}).status_code == 422
        assert cmd(c, "relationship-remove", {"slug": SCHOOL, "id": "OG2", "relationship": "RL1", "reason": "misread"}).status_code == 200
        assert c.get(f"/nb/{SCHOOL}/cast/OG1", REPORTER).json()["relationships"] == []
        # and adding one by hand rests on a passage too
        bad = cmd(c, "relationship-add", {"slug": SCHOOL, "from": "OG2", "to": "OG1", "how": "x", "source": "A36", "passage": LINDQVIST})
        assert bad.status_code == 422 and "names neither" in bad.json()["error"]
        ok = cmd(c, "relationship-add", {"slug": SCHOOL, "from": "OG2", "to": "OG1", "how": "includes members of", "source": "A24",
                                         "passage": ESTIMATE_MEMBERS}).json()
        assert ok["how"] == "new" and ok["relationship"]["id"] == "RL2"  # ids are never reused


def test_a_private_individual_is_a_persons_and_first_when_unfavourable(school):
    private = {**P_LINDQVIST, "sensitivity": "private individual"}
    drop(school, SCHOOL, "cast", [private])
    drop(school, SCHOOL, "chronology", [{"what": "Board President Lindqvist was accused of misconduct at the meeting.",
                                         "when": {"date": "2026-05-05", "precision": "day", "as_stated": "May 5, 2026"}, "source": "A36",
                                         "passage": "conference platform on May 5, 2026. Board President Lindqvist called the meeting to order",
                                         "cast": ["PE1"]}])
    with client(school) as c:
        step(c, SCHOOL)
        lindqvist = entries(school)["PE1"]
        assert lindqvist["status"] == "proposed" and lindqvist["held"][0]["code"] == "sensitive"
        view = c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()
        assert [i["code"] for i in view["exceptions"]["items"]] == ["adverse-private"]
        one = c.get(f"/nb/{SCHOOL}/cast/PE1", REPORTER).json()
        assert one["protected"] and one["adverse"][0]["event"] == "E1" and one["adverse"][0]["seen"] is False
        # keeping it, and changing a sensitivity, are a reporter's
        assert cmd(c, "cast-edit", {"slug": SCHOOL, "id": "PE1", "keep": True}, EDITOR).status_code == 403
        assert cmd(c, "cast-edit", {"slug": SCHOOL, "id": "PE1", "sensitivity": "official"}, EDITOR).status_code == 403
        kept = cmd(c, "cast-edit", {"slug": SCHOOL, "id": "PE1", "keep": True, "reason": "named in public minutes"}).json()["entry"]
        assert kept["status"] == "kept" and kept["ruled"]["seen"] == ["E1"]
        assert c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()["exceptions"]["items"] == []
        refresh(c, SCHOOL)
        assert c.get(f"/nb/{SCHOOL}/story/cast", REPORTER).json()["protected"] == 1
    assert entries(school)["PE1"]["ruled"]["reason"] == "named in public minutes"


def test_the_agent_cannot_lower_a_protected_flag(school):
    drop(school, SCHOOL, "cast", [{**P_LINDQVIST, "sensitivity": "minor"}, {**P_LINDQVIST, "sensitivity": "public figure", "source": "A36",
                                                                      "passage": "Board Member Pryce, Board President Lindqvist"}])
    with client(school) as c:
        step(c, SCHOOL)
    assert entries(school)["PE1"]["sensitivity"] == "minor" and len(entries(school)["PE1"]["sources"]) == 2


def test_candidate_merges_are_proposed_never_made_and_never_across_kinds(school):
    drop(school, SCHOOL, "cast", [O_BOARD, entry("organisation", "Board of Education", "x", "A36", MINUTES_BOARD),
                                  P_LINDQVIST, entry("organisation", "Lindqvist", "a firm", "A36", LINDQVIST)])
    with client(school) as c:
        step(c, SCHOOL)
        view = c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()
        assert [m["ids"] for m in view["merges"]] == [["OG1", "OG2"]] and "contains" in view["merges"][0]["why"]
        assert view["clashes"] == [] and len(entries(school)) == 4  # "Lindqvist" the firm is not PE1's name
        assert cmd(c, "cast-merge", {"slug": SCHOOL, "ids": ["PE1", "OG3"]}).status_code == 409
        merged = cmd(c, "cast-merge", {"slug": SCHOOL, "ids": ["OG1", "OG2"]}).json()["entry"]
        assert "Board of Education" in merged["also_known_as"] and len(merged["sources"]) == 2 and merged["merged_from"] == ["OG2"]
        assert entries(school)["OG2"]["merged_into"] == "OG1"
        assert cmd(c, "cast-edit", {"slug": SCHOOL, "id": "OG2", "role": "y"}).status_code == 409
        split = cmd(c, "cast-split", {"slug": SCHOOL, "id": "OG1"}).json()
        assert split["split"] == ["OG2"] and split["entry"]["also_known_as"] == [] and len(split["entry"]["sources"]) == 1
        # split after a merge keeps them apart, so they are not proposed again
        assert c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()["merges"] == []
        assert cmd(c, "cast-split", {"slug": SCHOOL, "id": "PE1"}).status_code == 409
        assert cmd(c, "cast-split", {"slug": SCHOOL, "id": "PE1", "from": "OG3"}).json()["apart"] == ["OG3", "PE1"]


def test_add_edit_and_set_aside_by_hand(school):
    with client(school) as c:
        added = cmd(c, "cast-add", {"slug": SCHOOL, **O_ESTIMATE}).json()
        assert added["new"] and added["entry"]["id"] == "OG1" and added["entry"]["status"] == "kept" and added["entry"]["by"] == "human:ana"
        assert cmd(c, "cast-add", {"slug": SCHOOL, **O_ESTIMATE, "passage": "approves the levy"}).status_code == 422
        assert cmd(c, "cast-add", {"slug": SCHOOL, **P_LINDQVIST, "sensitivity": "minor"}, EDITOR).status_code == 403
        assert cmd(c, "cast-edit", {"slug": SCHOOL, "id": "OG1"}).status_code == 422
        e = cmd(c, "cast-edit", {"slug": SCHOOL, "id": "OG1", "role": "Approves the school tax levy", "also_known_as": ["BOLR"]}).json()["entry"]
        assert e["role"] == "Approves the school tax levy" and e["also_known_as"] == ["BOLR"] and e["edited"]["by"] == "human:ana"
        assert cmd(c, "cast-edit", {"slug": SCHOOL, "id": "OG1", "kind": "person", "name": "Board of Levy Review"}).json()["entry"]["kind"] == "organisation"
        assert cmd(c, "cast-set-aside", {"slug": SCHOOL, "id": "OG1"}).status_code == 422
        gone = cmd(c, "cast-set-aside", {"slug": SCHOOL, "id": "OG1", "reason": "not in this story"}).json()["entry"]
        assert gone["status"] == "set aside"
        view = c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()
        assert view["entries"] == [] and [s["id"] for s in view["set_aside"]] == ["OG1"]
        # ids are never reused
        assert cmd(c, "cast-add", {"slug": SCHOOL, **O_BOARD}).json()["entry"]["id"] == "OG2"


def test_every_command_needs_a_role(school):
    with client(school) as c:
        for name in ("cast-build", "cast-add", "cast-edit", "cast-set-aside", "cast-merge", "cast-split", "relationship-add",
                     "relationship-remove"):
            assert cmd(c, name, {"slug": SCHOOL}, READER).status_code == 403, name


def test_the_detail_read_has_the_entrys_chronology_passages_claims_and_company(school):
    drop(school, SCHOOL, "cast", [O_BOARD, O_COUNTY, P_LINDQVIST])
    drop(school, SCHOOL, "chronology", [{"what": "The Board of Education adopted a tentative budget and sent it to the regional superintendent.",
                                         "when": {"date": "2026-03-17", "precision": "day", "as_stated": "March 17, 2026"}, "source": "A39",
                                         "passage": BOARD, "cast": ["OG1", "Executive Regional Superintendent of Schools"], "claims": ["C11"]}])
    with client(school) as c:
        step(c, SCHOOL)
        one = c.get(f"/nb/{SCHOOL}/cast/OG1", REPORTER).json()
        assert [e["id"] for e in one["events"]] == ["E1"] and one["events"][0]["label"] == "17 March 2026"
        assert one["appears_with"][0]["id"] == "OG2" and one["appears_with"][0]["events"] == ["E1"]
        assert {m["source"] for m in one["mentions"]} >= {"A39"}
        for m in one["mentions"][:3]:
            assert m["name"].lower().replace("-", " ").startswith("north alder")
        claims = {x["claim"]: x for x in one["claims"]}
        assert claims["C11"]["via_event"] and claims["C11"]["adverse"] in ("not-adverse", "cannot-tell", "adverse")
        check_extract(school, SCHOOL, one["entry"]["sources"][0]["extract"], BOARD)
        # the event's name for the county office resolved to its entry
        assert c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()["events"][0]["cast"] == ["OG1", "OG2"]
        assert c.get(f"/nb/{SCHOOL}/cast/OG9", REPORTER).status_code == 404
        listed = c.get(f"/nb/{SCHOOL}/cast", REPORTER, kind="person").json()["entries"]
        assert [e["id"] for e in listed] == ["PE1"] and c.get(f"/nb/{SCHOOL}/cast", REPORTER, kind="thing").status_code == 422
        assert [e["id"] for e in c.get(f"/nb/{SCHOOL}/cast", REPORTER, q="county").json()["entries"]] == ["OG2"]


def test_names_in_claims_that_no_entry_holds_are_listed(school):
    drop(school, SCHOOL, "cast", [O_BOARD])
    with client(school) as c:
        step(c, SCHOOL)
        names = [r["name"] for r in c.get(f"/nb/{SCHOOL}/cast", REPORTER).json()["residue"]["names"]]
    # the names come from the standards' party heuristic, which reads names lexically (so it reads some that are not parties)
    assert "NAFSD" in names and "Board of Levy Review" in names and "FHS" in names


def test_the_build_starts_one_run_with_a_kickoff_for_this_notebook(school):
    app = school.app(dev=False)
    started = []

    def start_run(slug, run_id, spec):
        started.append((slug, run_id, spec))
        return "running"
    app.services.runner.start_run = start_run
    app.services.runner.runs_of = lambda slug: [{"id": r[1]} for r in started]
    school.story(SCHOOL, "cast.json", {"entries": [{"id": "OG1", "kind": "organisation", "name": "North Alder Fenwick Board of Education",
                                                    "also_known_as": ["NAFSD board"], "role": "adopts the budget", "sources": [],
                                                    "relationships": [], "status": "kept"}]})
    with Client(app, dev=False) as c:
        got = cmd(c, "cast-build", {"slug": SCHOOL}).json()
        assert got["id"] == "CAST1" and got["counts"]["cast"] == 1
    k = started[0][2]["kickoff"]
    assert "story/proposals/cast.jsonl" in k and "OG1 North Alder Fenwick Board of Education (also NAFSD board): adopts the budget" in k
    assert "private individual" in k and "Never record or guess" in k and "A36 “minutes.nafsd.example" in k
    assert [j["id"] for j in journal(school, "cast.build")] == ["CAST1"]
    assert feature.KEEP_MATCHED_BY_DEFAULT is True


def test_a_relationship_id_opens_the_entry_it_is_recorded_on(school):
    school.story(SCHOOL, "cast.json", {"entries": [
        {"id": "OG1", "kind": "organisation", "name": "North Alder Fenwick Board of Education", "role": "adopts the budget", "sources": [],
         "relationships": [{"id": "RL1", "to": "OG2", "how": "sends its budget to", "sources": []}], "status": "kept"},
        {"id": "OG2", "kind": "organisation", "name": "Board of Levy Review", "role": "approves the levy", "sources": [], "relationships": [],
         "status": "kept"}]})
    with client(school) as c:
        got = c.get(f"/nb/{SCHOOL}/cast/RL1", REPORTER)
        assert got.status_code == 200 and got.json()["entry"]["id"] == "OG1"
        assert c.get(f"/nb/{SCHOOL}/cast/RL9", REPORTER).status_code == 404
