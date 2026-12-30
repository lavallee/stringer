"""The chronology over HTTP, on two invented notebooks: the drop file (word-for-word
passages, refusals with the nearest miss, shape errors, taken once), keep-by-default against the
exceptions, every command with its role, the build run, and the read's filters. The drop files
are written by hand from the notebooks' held text."""
from __future__ import annotations

import pytest
from stringer.features import chronology as feature

from features.test_chronology_support import AGENT, EDITOR, FERRY, READER, REPORTER, SCHOOL, Client, Frozen, check_extract, cmd, drop, held, record, refresh, step

# The school district's adoption resolution (A39) and the minutes of the meeting
# that passed it (A36) both report the tentative budget of March 17, 2026.
A39_TENTATIVE = ("WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 17, 2026, "
                 "and submitted it to the Executive Regional Superintendent of Schools for approval")
A36_TENTATIVE = ("4964A. WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 17, 2026, "
                 "and submitted it to the Executive Regional Superintendent of Schools for approval")
A39_APPROVED = "WHEREAS, the TENTATIVE budget was approved by the Executive Regional Superintendent of Schools on April 9, 2026"
A39_ADVERTISED = "WHEREAS, the TENTATIVE budget was advertised in the legal section of the Fenwick Courier on April 23, 2026"
A20_RETREAT = ("The Board of Education will hold a public Board Retreat on Tuesday, November 17, 2026, at 6:30 p.m. in the "
               "District Meeting Room, 12 Quarry Lane, Fenwick, NW.")
A39_GENERAL = "General Fund        $52,690,500           $8,480,915              $44,209,585"


def line(what, date, precision, as_stated, source, passage, **extra):
    return {"what": what, "when": {"date": date, "precision": precision, "as_stated": as_stated}, "source": source,
            "passage": passage, **extra}


TENTATIVE_39 = line("The Board of Education adopted a tentative budget and sent it to the regional superintendent.", "2026-03-17", "day",
                    "March 17, 2026", "A39", A39_TENTATIVE, claims=["C11"])
TENTATIVE_36 = line("The Board of Education adopted the tentative budget and submitted it to the regional superintendent.", "2026-03-17", "day",
                    "March 17, 2026", "A36", A36_TENTATIVE)
APPROVED = line("The Executive Regional Superintendent of Schools approved the tentative budget.", "2026-04-09", "day", "April 9, 2026",
                "A39", A39_APPROVED)
ADVERTISED = line("The tentative budget was advertised in the Fenwick Courier.", "2026-04-23", "day", "April 23, 2026", "A39", A39_ADVERTISED)
RETREAT = line("The Board of Education scheduled a public Board Retreat.", "2026-11-17", "day", "Tuesday, November 17, 2026", "A20", A20_RETREAT)


@pytest.fixture
def school(tmp_path):
    return Frozen(tmp_path, slugs=[SCHOOL])


@pytest.fixture
def both(tmp_path):
    return Frozen(tmp_path, slugs=[SCHOOL, FERRY])


def client(f: Frozen) -> Client:
    return Client(f.app(dev=False), dev=False)


def journal(f, slug, event):
    return [j for j in f.journal(slug) if j["event"] == event]


def events(f, slug=SCHOOL):
    return {e["id"]: e for e in record(f, slug, "chronology.json").get("events", [])}


# --- the drop file -------------------------------------------------------------------------------

def test_the_passages_really_are_in_the_held_copies(school):
    for sid, text in (("A39", A39_TENTATIVE), ("A36", A36_TENTATIVE), ("A39", A39_APPROVED), ("A20", A20_RETREAT)):
        assert feature.C.contiguous(text, held(school, SCHOOL, sid)), sid


def test_matching_lines_are_recorded_kept_by_default_and_two_sources_read_as_one_event(school):
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, TENTATIVE_36, APPROVED, ADVERTISED, RETREAT])
    with client(school) as c:
        out = step(c, SCHOOL)
        assert out["events"] == {"recorded": 5, "refused": 0, "already": 0}
        rec = events(school)
        assert [e["status"] for e in rec.values()] == ["kept"] * 5 and {e["by"] for e in rec.values()} == {AGENT}
        assert rec["E1"]["claims"] == ["C11"] and rec["E1"]["sources"] == [{"source": "A39", "passage": " ".join(A39_TENTATIVE.split())}]
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        rows = got["events"]
        assert [r["label"] for r in rows] == ["17 March 2026", "9 April 2026", "23 April 2026", "17 November 2026"]
        first = rows[0]
        assert {s["source"] for s in first["sources"]} == {"A39", "A36"} and [m["id"] for m in first["members"]] == ["E2"]
        for s in first["sources"]:
            check_extract(school, SCHOOL, s["extract"], s["passage"])
        assert got["built"]["events"] == 5 and got["built"]["kept_by_default"] == 5 and got["built"]["need_you"] == 0
        assert got["exceptions"]["items"] == []
        rows_j = journal(school, SCHOOL, "event.record")
        assert len(rows_j) == 5 and rows_j[0]["via"] == "story/proposals/chronology.jsonl" and rows_j[0]["by"] == AGENT


def test_lines_that_do_not_hold_are_refused_with_why_and_the_nearest_miss(school):
    near = line("The board adopted a tentative budget.", "2026-03-17", "day", "March 17, 2026", "A39",
                "WHEREAS, the North Alder Fenwick Board of Education adopted a FINAL budget on March 17, 2026")
    over = line("The board adopted a tentative budget.", "2026-03-17", "day", "2026", "A39", A39_TENTATIVE)
    wrong = line("The board adopted a tentative budget.", "2026-03-25", "day", "March 17, 2026", "A39", A39_TENTATIVE)
    off_passage = line("The board adopted a tentative budget.", "2026-04-09", "day", "April 9, 2026", "A39", A39_TENTATIVE)
    figure = line("The board adopted a tentative budget of $52,604,185.", "2026-03-17", "day", "March 17, 2026", "A39", A39_TENTATIVE)
    lines = [near, over, wrong, off_passage, figure, "not json", {"what": "x"},
             {**TENTATIVE_39, "source": "A99"}, {**TENTATIVE_39, "claims": ["C99"]}, {**TENTATIVE_39, "cast": ["PE7"]},
             {**TENTATIVE_39, "when": {"date": "2026-03", "precision": "day", "as_stated": "March 2026"}}]
    drop(school, SCHOOL, "chronology", lines)
    with client(school) as c:
        out = step(c, SCHOOL)
    assert out["events"] == {"recorded": 0, "refused": len(lines), "already": 0}
    why = [j["why"] for j in journal(school, SCHOOL, "event.refused")]
    assert "not word for word in the held copy of A39" in why[0]
    miss = journal(school, SCHOOL, "event.refused")[0]["nearest"]
    assert miss["matched_words"] >= 10 and miss["first_missing"] == "final" and miss["held"]
    assert "the words give the year, not the day" in why[1] and "precision the words give" in why[1]
    assert "the words give a different date" in why[2]
    assert "are not in the passage" in why[3]
    assert "52604185" in why[4] and "does not carry" in why[4]
    assert why[5] == "A line is one JSON object." and why[6].startswith("When must be an object")
    assert "A99 is not a source" in why[7] and "C99 is not a claim" in why[8] and "PE7 is not in the cast" in why[9]
    assert "YYYY-MM-DD" in why[10]
    assert events(school) == {}


def test_lines_are_taken_once_and_a_half_written_line_waits(school):
    path = drop(school, SCHOOL, "chronology", [TENTATIVE_39], tail='{"what": "The tentative budget was app')
    with client(school) as c:
        assert step(c, SCHOOL)["events"]["recorded"] == 1
        assert step(c, SCHOOL)["events"] == {"recorded": 0, "refused": 0, "already": 0}
        with open(path, "a") as h:
            rest = {k: v for k, v in APPROVED.items() if k != "what"}
            h.write('roved."' + ", " + ", ".join(f'"{k}": {__import__("json").dumps(v)}' for k, v in rest.items()) + "}\n")
        assert step(c, SCHOOL)["events"]["recorded"] == 1
        # the file rewritten from the start: what is already recorded is kept once
        path.write_text(__import__("json").dumps(TENTATIVE_39) + "\n")
        assert step(c, SCHOOL)["events"] == {"recorded": 0, "refused": 0, "already": 1}
    assert len(events(school)) == 2


# --- by default, by exception ------------------------------------------------------------------------

def test_what_cannot_be_kept_by_default_goes_to_the_exceptions(school):
    inferred = line("The tentative budget was advertised.", "2026-04-23", "day", "April 23", "A39", A39_ADVERTISED)
    undated = {"what": "The Executive Regional Superintendent of Schools approved the tentative budget.",
               "when": {"date": None, "precision": "undated", "as_stated": ""}, "source": "A39", "passage": A39_APPROVED}
    clash = line("The Board of Education adopted a tentative budget and sent it to the regional superintendent.", "2026-03-31", "day",
                 "March 17, 2026", "A39", A39_TENTATIVE)
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, inferred, undated, clash])
    with client(school) as c:
        step(c, SCHOOL)
        rec = events(school)
        assert rec["E1"]["status"] == "kept"
        assert rec["E2"]["status"] == "proposed" and rec["E2"]["held"][0]["code"] == "date-inferred"
        assert rec["E3"]["status"] == "proposed" and rec["E3"]["held"][0]["code"] == "undated"
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert [e["code"] for e in got["exceptions"]["items"]] == ["date-inferred", "undated"]
        assert [r["id"] for r in got["undated"]] == ["E3"]
        refresh(c, SCHOOL)
        picture = c.get(f"/nb/{SCHOOL}/story/chronology", REPORTER).json()
        assert picture["events"] == 3 and picture["kept"] == 1 and picture["proposed"] == 2 and picture["exceptions"] == 2
    # the clashing line was refused: its date is not the one its words give
    assert "different date" in journal(school, SCHOOL, "event.refused")[0]["why"]


def test_two_sources_disagreeing_on_a_date_are_a_conflict_never_merged(school):
    a36_other = line("The Board of Education adopted the tentative budget and submitted it to the regional superintendent.", "2026-04-09", "day",
                     "April 9, 2026", "A36", A36_TENTATIVE + ", and WHEREAS, the TENTATIVE budget was approved by the Executive Regional Superintendent of Schools on April 9, 2026")
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, a36_other])
    with client(school) as c:
        step(c, SCHOOL)
        rec = events(school)
        assert rec["E2"]["status"] == "proposed" and [h["code"] for h in rec["E2"]["held"]] == ["conflict"]
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert [r["id"] for r in got["events"]] == ["E1", "E2"]  # two rows, not one
        assert got["conflicts"][0]["kind"] == "date" and got["conflicts"][0]["ids"] == ["E1", "E2"]
        assert [e["code"] for e in got["exceptions"]["items"]] == ["conflict"]
        # a person's call, with a reason; an editor without the reporter role cannot make it
        body = {"slug": SCHOOL, "ids": ["E1", "E2"], "ruling": "E1", "reason": "A36 and A39 both give March 17."}
        assert cmd(c, "event-conflict-rule", body, EDITOR).status_code == 403
        assert cmd(c, "event-conflict-rule", {**body, "reason": ""}).status_code == 422
        assert cmd(c, "event-conflict-rule", {**body, "ruling": "E3"}).status_code == 422
        assert cmd(c, "event-conflict-rule", body).status_code == 200
        rec = events(school)
        assert rec["E1"]["status"] == "kept" and rec["E2"]["status"] == "set aside" and "E1 ruled right" in rec["E2"]["ruled"]["reason"]
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert got["exceptions"]["items"] == [] and [r["id"] for r in got["events"]] == ["E1"]
    assert journal(school, SCHOOL, "event.conflict")[0]["by"] == "human:ana"


def test_keep_both_as_reported_keeps_both(school):
    other = line("The Board of Education adopted the tentative budget and submitted it to the regional superintendent.", "2026-04-09", "day",
                 "April 9, 2026", "A36", A36_TENTATIVE + ", and WHEREAS, the TENTATIVE budget was approved by the Executive Regional Superintendent of Schools on April 9, 2026")
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, other])
    with client(school) as c:
        step(c, SCHOOL)
        assert cmd(c, "event-conflict-rule", {"slug": SCHOOL, "ids": ["E2", "E1"], "ruling": "both", "reason": "Two steps."}).status_code == 200
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert {r["status"] for r in got["events"]} == {"kept"} and got["conflicts"][0]["ruled"]["ruling"] == "both"
        assert got["exceptions"]["items"] == []


def test_with_keeping_by_default_off_every_proposal_waits(school, monkeypatch):
    monkeypatch.setattr(feature, "KEEP_MATCHED_BY_DEFAULT", False)
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, APPROVED])
    with client(school) as c:
        step(c, SCHOOL)
        assert {e["status"] for e in events(school).values()} == {"proposed"}
        assert c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()["exceptions"]["open"] == 2


def test_an_event_touching_a_private_individual_is_held(school):
    school.story(SCHOOL, "cast.json", {"entries": [{"id": "PE1", "kind": "person", "name": "Board President Lindqvist", "also_known_as": [],
                                                    "role": "x", "sources": [], "relationships": [], "status": "kept",
                                                    "sensitivity": "private individual", "by": AGENT, "at": "t"}]})
    drop(school, SCHOOL, "chronology", [{**TENTATIVE_39, "cast": ["PE1"]}])
    with client(school) as c:
        step(c, SCHOOL)
        assert events(school)["E1"]["held"][0]["code"] == "sensitive"
        # keeping it is a reporter's
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "keep": True}, EDITOR).status_code == 403
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "keep": True}).json()["event"]["status"] == "kept"


# --- commands ------------------------------------------------------------------------------------

def test_a_person_adds_one_event_by_hand_and_it_must_rest_on_a_passage(school):
    with client(school) as c:
        bad = cmd(c, "event-add", {"slug": SCHOOL, **APPROVED, "passage": "approved on April 9"})
        assert bad.status_code == 422 and "not word for word" in bad.json()["error"]
        got = cmd(c, "event-add", {"slug": SCHOOL, **APPROVED}).json()
        assert got["new"] and got["event"]["status"] == "kept" and got["event"]["by"] == "human:ana"
        assert cmd(c, "event-add", {"slug": SCHOOL, **APPROVED}).json()["new"] is False  # kept once
        assert cmd(c, "event-add", {"slug": SCHOOL, **APPROVED}, READER).status_code == 403
    assert journal(school, SCHOOL, "event.add")[0]["by"] == "human:ana"


def test_edit_set_aside_and_keep(school):
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, line("The tentative budget was advertised.", "2026-04-23", "day", "April 23", "A39", A39_ADVERTISED)])
    with client(school) as c:
        step(c, SCHOOL)
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1"}).status_code == 422
        moved = cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "what": "The Board adopted a tentative 2026-27 budget."}).json()["event"]
        assert moved["what"].startswith("The Board adopted") and moved["edited"]["fields"] == ["what"]
        # an edit must still point at a passage
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "passage": "nothing like this", "source": "A39"}).status_code == 422
        # correcting the date's words answers why E2 was held
        fixed = cmd(c, "event-edit", {"slug": SCHOOL, "id": "E2", "when": {"date": "2026-04-23", "precision": "day", "as_stated": "April 23, 2026"}}).json()
        assert fixed["event"]["status"] == "kept" and fixed["event"]["ruled"]["by"] == "human:ana"
        assert cmd(c, "event-set-aside", {"slug": SCHOOL, "id": "E1"}).status_code == 422
        gone = cmd(c, "event-set-aside", {"slug": SCHOOL, "id": "E1", "reason": "duplicate of the minutes"}).json()["event"]
        assert gone["status"] == "set aside" and gone["ruled"]["reason"] == "duplicate of the minutes"
        assert cmd(c, "event-set-aside", {"slug": SCHOOL, "id": "E1", "reason": "again"}).status_code == 409
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert [r["id"] for r in got["set_aside"]] == ["E1"] and [r["id"] for r in got["events"]] == ["E2"]
        back = cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "keep": True}).json()["event"]
        assert back["status"] == "kept"
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E9", "keep": True}).status_code == 404


def test_merge_and_split_are_each_others_undo(school):
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, APPROVED, TENTATIVE_36])
    with client(school) as c:
        step(c, SCHOOL)
        assert cmd(c, "event-merge", {"slug": SCHOOL, "ids": ["E1"]}).status_code == 422
        merged = cmd(c, "event-merge", {"slug": SCHOOL, "ids": ["E1", "E2"]}).json()["event"]
        assert merged["merged_from"] == ["E2"] and len(merged["sources"]) == 2
        assert events(school)["E2"]["merged_into"] == "E1"
        assert cmd(c, "event-edit", {"slug": SCHOOL, "id": "E2", "keep": True}).status_code == 409
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert [r["id"] for r in got["events"]] == ["E1"]  # E3 groups in by derivation too
        split = cmd(c, "event-split", {"slug": SCHOOL, "id": "E1"}).json()
        assert split["split"] == ["E2"] and "merged_from" not in split["event"] and len(split["event"]["sources"]) == 1
        assert "merged_into" not in events(school)["E2"]
        # E1 and E3 are one row by derivation; keeping them apart is a split too
        apart = cmd(c, "event-split", {"slug": SCHOOL, "id": "E1", "from": "E3", "reason": "two documents"}).json()
        assert apart["apart"] == ["E1", "E3"]
        assert cmd(c, "event-split", {"slug": SCHOOL, "id": "E1", "from": "E3"}).status_code == 409
        assert cmd(c, "event-split", {"slug": SCHOOL, "id": "E3"}).status_code == 409
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert sorted(r["id"] for r in got["events"]) == ["E1", "E2", "E3"]
    names = [j["event"] for j in school.journal(SCHOOL)]
    assert names.count("event.merge") == 1 and names.count("event.split") == 1 and names.count("event.apart") == 1


def test_every_command_needs_a_role(school):
    with client(school) as c:
        for name in ("chronology-build", "event-add", "event-edit", "event-set-aside", "event-merge", "event-split", "event-conflict-rule"):
            assert cmd(c, name, {"slug": SCHOOL}, READER).status_code == 403, name


def test_the_build_starts_one_run_with_a_kickoff_for_this_notebook(school):
    app = school.app(dev=False)
    started = []

    def start_run(slug, run_id, spec):
        started.append((slug, run_id, spec))
        return "running"
    app.services.runner.start_run = start_run
    app.services.runner.runs_of = lambda slug: [{"id": r[1]} for r in started]
    with Client(app, dev=False) as c:
        got = cmd(c, "chronology-build", {"slug": SCHOOL}).json()
        assert got["id"] == "CHRON1" and got["state"] == "running" and got["mode"] == "quick"
        assert cmd(c, "chronology-build", {"slug": SCHOOL, "mode": "thorough"}).json()["id"] == "CHRON2"
    _slug, _run_id, spec = started[0]
    k = spec["kickoff"]
    assert "story/proposals/chronology.jsonl" in k and "A39 “minutes.nafsd.example" in k and "sources/text/A39.txt" in k
    assert "A8 “www.nwsba.example" in k and "No readable copy" in k  # a source with no text is named, not hidden
    assert "C11: “NAFSD Board of Education adopted" in k and '"precision": "day"' in k and "undated" in k
    assert "story/proposals/chronology.jsonl" in spec["instructions"] and "nothing else" in spec["instructions"]
    assert [j["id"] for j in journal(school, SCHOOL, "chronology.build")] == ["CHRON1", "CHRON2"]
    assert not events(school)


def test_the_read_filters_and_orders(school):
    school.story(SCHOOL, "cast.json", {"entries": [{"id": "OG1", "kind": "organisation", "name": "Executive Regional Superintendent of Schools",
                                                    "also_known_as": [], "role": "approves", "sources": [], "relationships": [], "status": "kept"}]})
    drop(school, SCHOOL, "chronology", [TENTATIVE_39, {**APPROVED, "cast": ["OG1"]}, ADVERTISED, RETREAT])
    with client(school) as c:
        step(c, SCHOOL)
        base = f"/nb/{SCHOOL}/chronology"
        ids = lambda **q: [r["id"] for r in c.get(base, REPORTER, **q).json()["events"]]  # noqa: E731
        assert ids() == ["E1", "E2", "E3", "E4"] and ids(order="newest") == ["E4", "E3", "E2", "E1"]
        # E2 names OG1 in its cast; E1's passage names it too, so it is in E1 as well (derived)
        assert ids(cast="OG1") == ["E1", "E2"] and ids(source="A20") == ["E4"]
        assert ids(**{"from": "2026-04", "to": "2026-04"}) == ["E2", "E3"] and ids(**{"from": "2026-05"}) == ["E4"]
        assert ids(q="retreat") == ["E4"] and ids(q="E3") == ["E3"] and ids(q="fenwick courier") == ["E3"]
        got = c.get(base, REPORTER).json()
        assert got["cast"]["OG1"]["name"].startswith("Executive")
        for bad in ({"order": "sideways"}, {"from": "May"}, {"status": "banked"}):
            assert c.get(base, REPORTER, **bad).status_code == 422


def test_residue_and_gaps(school):
    drop(school, SCHOOL, "chronology", [TENTATIVE_39])
    with client(school) as c:
        step(c, SCHOOL)
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
    # C2, C3 and C14 name May 12 2026 (the budget summary's date), which no event places yet
    loose = {r["claim"]: r["dates"] for r in got["residue"]["claims"]}
    assert "2026-05-12" in loose.get("C2", []) and "C11" not in loose
    assert "A9" in got["residue"]["sources"] and "A39" not in got["residue"]["sources"]
    # Q1 asks about "the next couple of years" and "the next three to five years"
    assert got["gaps"] and got["gaps"][0]["question"] == "Q1" and "next" in got["gaps"][0]["words"]


def test_the_ferry_notebook_chronology_from_its_press_releases(both):
    releases = [("A31", "16 August 2023", "2023-08-16"), ("A30", "14 August 2024", "2024-08-14"), ("A4", "13 August 2025", "2025-08-13")]
    lines = []
    for sid, words, iso in releases:
        text = held(both, FERRY, sid)
        assert words in text, sid
        lines.append(line("Quayside Research published its Passenger Crossing Study.", iso, "day", words, sid, words))
    p1 = "visited between February 12, 2022\nand March 7, 2022"
    assert p1 in held(both, FERRY, "P1")
    lines.append({"what": "Researchers visited the open public piers of the Outer Sound.",
                  "when": {"date": "2022-02-12", "precision": "range", "end": "2022-03-07",
                           "as_stated": "between February 12, 2022 and March 7, 2022"}, "source": "P1", "passage": p1})
    drop(both, FERRY, "chronology", lines)
    with client(both) as c:
        out = step(c, FERRY)
        assert out["events"]["recorded"] == 4, [j["why"] for j in journal(both, FERRY, "event.refused")]
        got = c.get(f"/nb/{FERRY}/chronology", REPORTER).json()
    assert [r["label"] for r in got["events"]] == ["12 February 2022 to 7 March 2022", "16 August 2023", "14 August 2024", "13 August 2025"]
    # three releases of one study a year apart are three events, and not a conflict
    assert got["conflicts"] == [] and len(got["events"]) == 4
    # Q1 asks about "between 2023 and 2026"; nothing is dated after August 2025
    assert any(g["from"] == "2025-08" and g["to"] == "2026-12" for g in got["gaps"])


def test_a_passage_cut_mid_word_at_its_ends_is_recorded_trimmed(school):
    cut = "ARD of Education will hold a public Board Retreat on Tuesday, November 17, 2026, at 6:30 p.m. in the District Meet"
    drop(school, SCHOOL, "chronology", [line("The Board of Education scheduled a public Board Retreat.", "2026-11-17", "day",
                                             "Tuesday, November 17, 2026", "A20", cut)])
    with client(school) as c:
        assert step(c, SCHOOL)["events"]["recorded"] == 1
    passage = events(school)["E1"]["sources"][0]["passage"]
    assert passage.startswith("of Education will hold") and passage.endswith("in the District")
    assert feature.C.contiguous(passage, held(school, SCHOOL, "A20"))


def test_an_event_whose_passage_names_a_private_individual_goes_to_a_person_though_its_cast_does_not_say(school):
    """An event's passage named a private individual (written with an
    underscore, as a user name) while its cast was empty, so it was kept by default."""
    school.story(SCHOOL, "cast.json", {"entries": [{"id": "PE1", "kind": "person", "name": "Board President Lindqvist", "also_known_as": [],
                                                    "role": "x", "sources": [], "relationships": [], "status": "kept",
                                                    "sensitivity": "private individual", "by": AGENT, "at": "t"}]})
    drop(school, SCHOOL, "chronology", [line("The Board met for its budget hearing.", "2026-05-05", "day", "May 5, 2026", "A36",
                                             "conference platform on May 5, 2026. Board President Lindqvist called the meeting to order")])
    with client(school) as c:
        step(c, SCHOOL)
        assert events(school)["E1"]["status"] == "kept"  # nothing in its cast said so when it was taken
        got = c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()
        assert [(i["code"], i["ids"]) for i in got["exceptions"]["items"]] == [("sensitive", ["E1"])]
        assert got["events"][0]["cast"] == ["PE1"]
        cmd(c, "event-edit", {"slug": SCHOOL, "id": "E1", "keep": True})
        assert c.get(f"/nb/{SCHOOL}/chronology", REPORTER).json()["exceptions"]["items"] == []
