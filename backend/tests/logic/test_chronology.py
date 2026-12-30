"""logic/chronology.py: reading dates from the source's words, ordering mixed precision, grouping
one happening told by several sources (and taking it back), conflicts, gaps and residue."""
from __future__ import annotations

import pytest
from stringer.logic import chronology as C


def when(date, precision, as_stated, end=None):
    w = {"date": date, "precision": precision, "as_stated": as_stated}
    if end:
        w["end"] = end
    return w


def ev(i, what, w, *, source="A1", passage=None, cast=(), claims=(), status="kept", **extra):
    return {"id": i, "what": what, "when": w, "sources": [{"source": source, "passage": passage or what}],
            "cast": list(cast), "claims": list(claims), "status": status, **extra}


# --- the words for the time ---------------------------------------------------------------

@pytest.mark.parametrize("text, want", [
    ("May 4, 2026", [(2026, 5, 4)]),
    ("4 May 2026", [(2026, 5, 4)]),
    ("14 August 2024", [(2024, 8, 14)]),
    ("on May 4", [(None, 5, 4)]),
    ("2026-05-04", [(2026, 5, 4)]),
    ("06/30/2027", [(2027, 6, 30)]),
    ("June 2025", [(2025, 6, None)]),
    ("in 2024", [(2024, None, None)]),
    ("FY2026-27", [(2026, None, None), (2027, None, None)]),
    ("2011-12", [(2011, None, None), (2012, None, None)]),  # a school year, not December 2011
    ("FY27", [(2026, None, None), (2027, None, None)]),
    ("last spring", []),
    ("The board may adopt", []),  # the verb is not a month
    ("between February 12, 2022 and March 7, 2022", [(2022, 2, 12), (2022, 3, 7)]),
])
def test_stated_dates_reads_what_the_words_say(text, want):
    assert C.stated_dates(text) == want


@pytest.mark.parametrize("w, level", [
    (when("2026-05-04", "day", "May 4, 2026"), "stated"),
    (when("2026-05", "month", "May 2026"), "stated"),
    (when("2026", "year", "in 2026"), "stated"),
    (when("2026", "range", "FY2026-27", "2027"), "stated"),
    (when("2022-02-12", "range", "between February 12, 2022 and March 7, 2022", "2022-03-07"), "stated"),
    (when("2026-05-04", "day", "on May 4"), "inferred"),  # the year comes from context
    (when("2026", "year", "last year"), "inferred"),
    (when("2026-05-04", "day", "in 2026"), "over-precise"),  # never invent the day
    (when("2026-05", "month", "in 2026"), "over-precise"),
    (when("2026-05-14", "day", "May 4, 2026"), "contradicts"),
    (when("2025", "year", "in 2026"), "contradicts"),
    (when("2026-07", "range", "FY2027", "2027-06"), "over-precise"),  # the months are not in the words
    ({"date": None, "precision": "undated", "as_stated": ""}, "undated"),
])
def test_date_support_says_whether_the_date_is_the_sources_own(w, level):
    assert C.date_support(w)["level"] == level


def test_check_when_refuses_shapes_that_do_not_hold():
    assert C.check_when(when("2026-05-04", "day", "May 4, 2026"))[1] is None
    assert "YYYY-MM-DD" in C.check_when(when("2026-05", "day", "May 2026"))[1]
    assert "real date" in C.check_when(when("2026-02-30", "day", "February 30, 2026"))[1]
    assert "needs when.end" in C.check_when(when("2026", "range", "2026-27"))[1]
    assert "before" in C.check_when(when("2027", "range", "2026-27", "2026"))[1]
    assert "only a range" in C.check_when(when("2026", "year", "2026", "2027"))[1]
    assert "own words" in C.check_when(when("2026", "year", ""))[1]
    assert "no date" in C.check_when({"date": "2026", "precision": "undated", "as_stated": ""})[1]
    assert C.check_when({"date": None, "precision": "undated", "as_stated": "recently"})[0]["as_stated"] == "recently"
    assert "precision" in C.check_when(when("2026", "decade", "the 2020s"))[1]
    assert C.check_when("2026")[1].startswith("when must be an object")


def test_labels_show_the_precision_the_source_supports():
    assert C.date_label(when("2026-05-04", "day", "x")) == "4 May 2026"
    assert C.date_label(when("2026-05", "month", "x")) == "May 2026"
    assert C.date_label(when("2026", "year", "x")) == "2026"
    assert C.date_label(when("2026", "range", "x", "2027")) == "2026 to 2027"
    assert C.date_label({"precision": "undated"}) == "Undated"


# --- ordering with mixed precision ----------------------------------------------------------

def test_a_year_only_event_heads_its_year_and_a_month_only_its_month():
    events = [ev("E1", "a", when("2026-05-04", "day", "May 4, 2026")),
              ev("E2", "b", when("2026", "year", "2026")),
              ev("E3", "c", when("2026-05", "month", "May 2026")),
              ev("E4", "d", when("2025-12-31", "day", "December 31, 2025")),
              ev("E5", "e", {"date": None, "precision": "undated", "as_stated": ""}),
              ev("E6", "f", when("2026-01-02", "day", "January 2, 2026")),
              ev("E7", "g", when("2026-05", "range", "May to June 2026", "2026-06"))]
    assert [e["id"] for e in C.ordered(events)] == ["E4", "E2", "E6", "E3", "E7", "E1", "E5"]
    # newest first: years and days reverse, but the year-only and month-only events still head theirs
    assert [e["id"] for e in C.ordered(events, newest_first=True)] == ["E2", "E7", "E3", "E1", "E6", "E4", "E5"]


def test_ties_fall_back_to_the_id_number():
    events = [ev("E10", "a", when("2026", "year", "2026")), ev("E9", "b", when("2026", "year", "2026"))]
    assert [e["id"] for e in C.ordered(events)] == ["E9", "E10"]


# --- grouping and its reversal ----------------------------------------------------------------

ADOPT_A = ev("E1", "The Board of Education adopted a tentative budget.", when("2026-03-24", "day", "March 24, 2026"), source="A36")
ADOPT_B = ev("E2", "The Board of Education adopted the tentative budget.", when("2026-03-24", "day", "March 24, 2026"), source="A39")
ADOPT_YEAR = ev("E3", "The Board of Education adopted its tentative budget.", when("2026", "year", "in 2026"), source="A9")
HEARING = ev("E4", "The Board held a public hearing on the final budget.", when("2026-05-04", "day", "May 4, 2026"), source="A39")


def test_one_happening_told_by_several_sources_is_one_group_led_by_the_most_precise_date():
    groups = C.groups([ADOPT_YEAR, ADOPT_A, ADOPT_B, HEARING])
    assert ["E1", "E2", "E3"] in groups and ["E4"] in groups and len(groups) == 2


def test_a_shared_claim_alone_does_not_make_one_event_but_helps_close_wording():
    a = ev("E1", "Aid for FY27 was published.", when("2026-02", "month", "February 2026"), claims=["C1"], source="A4")
    b = ev("E2", "The state released district figures.", when("2026-02-26", "day", "February 26, 2026"), claims=["C1"], source="A2")
    assert sorted(map(sorted, C.groups([a, b]))) == [["E1"], ["E2"]]
    c = ev("E3", "The state published district aid figures.", when("2026-02-26", "day", "February 26, 2026"), claims=["C1"], source="A2")
    assert C.groups([a, c]) == [["E3", "E1"]]


def test_kept_apart_events_are_not_grouped_and_set_aside_or_merged_ones_not_shown():
    apart = [{"ids": ["E2", "E1"], "by": "human:ana"}]
    assert sorted(map(sorted, C.groups([ADOPT_A, ADOPT_B], apart))) == [["E1"], ["E2"]]
    gone = {**ADOPT_B, "status": "set aside"}
    merged = {**ADOPT_YEAR, "merged_into": "E1"}
    assert C.groups([ADOPT_A, gone, merged]) == [["E1"]]


def test_incompatible_dates_never_group():
    later = ev("E5", "The Board of Education adopted a tentative budget.", when("2025-03-25", "day", "March 25, 2025"))
    assert sorted(map(sorted, C.groups([ADOPT_A, later]))) == [["E1"], ["E5"]]


def test_undated_events_stand_alone():
    u = ev("E6", "The Board of Education adopted a tentative budget.", {"date": None, "precision": "undated", "as_stated": ""})
    assert sorted(map(sorted, C.groups([ADOPT_A, u]))) == [["E1"], ["E6"]]


# --- conflicts ------------------------------------------------------------------------------------

def test_two_dates_for_one_happening_are_a_conflict_not_a_group():
    other = ev("E7", "The Board of Education adopted a tentative budget.", when("2026-03-31", "day", "March 31, 2026"), source="A9")
    found = C.conflicts([ADOPT_A, other])
    assert len(found) == 1 and found[0]["kind"] == "date" and found[0]["ids"] == ["E1", "E7"]
    assert "24 March 2026" in found[0]["says"] and "31 March 2026" in found[0]["says"]
    assert C.groups([ADOPT_A, other]) in ([["E1"], ["E7"]], [["E7"], ["E1"]])


def test_two_figures_for_one_happening_are_a_conflict():
    a = ev("E1", "The board adopted a budget of $52,604,185.", when("2026-05-04", "day", "May 4, 2026"), source="A9")
    b = ev("E2", "The board adopted a budget of $174,100,000.", when("2026-05-04", "day", "May 4, 2026"), source="A39")
    found = C.conflicts([a, b])
    assert [c["kind"] for c in found] == ["figures"]


def test_a_yearly_event_a_year_apart_is_two_events_not_a_conflict():
    a = ev("E1", "The Board of Education adopted a tentative budget.", when("2025-03-25", "day", "March 25, 2025"))
    assert C.conflicts([ADOPT_A, a]) == []


def test_a_ruled_or_kept_apart_conflict_says_so():
    other = ev("E7", "The Board of Education adopted a tentative budget.", when("2026-03-31", "day", "March 31, 2026"))
    ruled = C.conflicts([ADOPT_A, other], rulings=[{"ids": ["E7", "E1"], "ruling": "both", "reason": "two votes"}])
    assert ruled[0]["ruled"]["ruling"] == "both"
    assert C.conflicts([ADOPT_A, other], apart=[{"ids": ["E1", "E7"]}]) == []
    ex = C.exceptions([ADOPT_A, other], ruled)
    assert ex["items"] == []


# --- gaps ---------------------------------------------------------------------------------------

def test_gaps_are_only_where_a_question_says_time_matters():
    events = [ev("E1", "a", when("2026-05-04", "day", "May 4, 2026"))]
    assert C.gaps(events, [{"id": "Q1", "status": "open", "text": "What is the budget?"}], "2026-11-18") == []
    q = [{"id": "Q1", "status": "open", "text": "What happens over the next couple of years, and the next three to five years?"}]
    found = C.gaps(events, q, "2026-11-18T00:00:00Z")
    assert len(found) == 1 and found[0]["question"] == "Q1" and found[0]["from"] == "2026-11" and found[0]["to"] == "2031-10"
    assert "next three to five years" in found[0]["says"]


def test_between_two_years_is_one_span_and_covered_years_are_not_gaps():
    q = [{"id": "Q1", "status": "open", "text": "Did the failure rate fall between 2023 and 2026?"}]
    events = [ev("E1", "a", when("2023-08-16", "day", "16 August 2023")), ev("E2", "b", when("2024-08-14", "day", "14 August 2024")),
              ev("E3", "c", when("2025-08-13", "day", "13 August 2025"))]
    found = C.gaps(events, q, "2026-11-18")
    assert [(g["from"], g["to"]) for g in found] == [("2025-08", "2026-12")]
    assert C.gaps(events, [{**q[0], "status": "closed"}], "2026-11-18") == []
    assert C.gaps(events, [{**q[0], "status": "answered"}], "2026-11-18") == found  # an answered question still says what matters
    # a whole year with nothing in it is a gap
    assert [(g["from"], g["to"]) for g in C.gaps(events, [{"id": "Q2", "text": "What did the 2026 report show?"}], "2026-11-18")] == [("2026-01", "2026-12")]


# --- residue --------------------------------------------------------------------------------------

def test_a_claim_naming_a_date_no_event_covers_is_residue():
    claims = [{"id": "C1", "text": "The board adopted the budget on May 4, 2026.", "status": "asserted"},
              {"id": "C2", "text": "The tentative budget was adopted March 24, 2026.", "status": "asserted"},
              {"id": "C3", "text": "Aid rose in 2026.", "status": "asserted"},  # a bare year names a period
              {"id": "C4", "text": "Approved on April 10, 2026.", "status": "retracted"},
              {"id": "C5", "text": "Advertised April 27, 2026.", "status": "asserted"}]
    events = [ADOPT_A, ev("E9", "x", when("2026-05", "month", "May 2026"), claims=["C5"])]
    # C1 is placed by the May 2026 event, C2 by E1, C5 is cited; C3 is a bare year; C4 is retracted
    assert C.claim_residue(claims, events) == []
    assert C.claim_residue(claims, [ADOPT_A]) == [{"claim": "C1", "dates": ["2026-05-04"]}, {"claim": "C5", "dates": ["2026-04-27"]}]
    lone = C.claim_residue([{"id": "C6", "text": "Notice went out April 29, 2026.", "status": "asserted"}], events)
    assert lone == [{"claim": "C6", "dates": ["2026-04-29"]}]


def test_date_mentions_skip_bare_years():
    assert C.date_mentions("On May 4, 2026 and in June 2025, and in 2024") == [
        {"date": "2026-05-04", "precision": "day"}, {"date": "2025-06", "precision": "month"}]


# --- holds and exceptions -------------------------------------------------------------------------

def test_holds_say_what_keeps_an_event_from_being_kept_by_default():
    fine = ev("E1", "The board adopted a tentative budget on March 24, 2026.", when("2026-03-24", "day", "March 24, 2026"),
              passage="the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 24, 2026")
    assert C.holds(fine) == []
    undated = {**fine, "when": {"date": None, "precision": "undated", "as_stated": ""}}
    assert [h["code"] for h in C.holds(undated)] == ["undated"]
    inferred = {**fine, "when": when("2026-03-24", "day", "on March 24")}
    assert [h["code"] for h in C.holds(inferred)] == ["date-inferred"]
    thin = {**fine, "sources": [{"source": "A1", "passage": "- July 30, 2026 - Regular Session"}]}
    assert C.holds(thin) == [] and C.thin(thin) and not C.thin(fine)  # shown, never held
    private = {**fine, "cast": ["PE2"]}
    assert [h["code"] for h in C.holds(private, sensitive=["PE2"])] == ["sensitive"]
    accused = {**fine, "what": "PE2 was accused of misconduct on March 24, 2026.", "cast": ["PE2"]}
    assert "adverse-private" in [h["code"] for h in C.holds(accused, sensitive=["PE2"])]


def test_exceptions_rank_by_consequence_and_cap():
    events = [ev(f"E{i}", f"event {i}", {"date": None, "precision": "undated", "as_stated": ""}, status="proposed",
                 held=[{"code": "undated", "says": "No date."}]) for i in range(1, 13)]
    events.append(ev("E20", "harm", when("2026", "year", "2026"), status="proposed", held=[{"code": "adverse-private", "says": "x"}]))
    out = C.exceptions(events, [], cap=10)
    assert out["open"] == 10 and out["overflow"] == 3 and out["items"][0]["ids"] == ["E20"]


# --- passages in the held copy --------------------------------------------------------------------

def test_locate_finds_the_passage_with_punctuation_and_line_breaks_aside():
    held = "WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget\non March 24, 2026, and submitted it"
    a, b = C.locate("the north alder fenwick board of education adopted a tentative budget on March 24 2026", held)
    assert held[a:b].startswith("the North") and held[a:b].endswith("2026")
    assert C.locate("adopted a FINAL budget", held) is None
    assert C.contiguous("adopted a TENTATIVE budget on March 24", held)
    assert not C.contiguous("adopted ... on March 24", held)  # an ellipsis does not join pieces


def test_utf16_offsets_count_as_the_browser_does():
    text = "a😀b"
    assert C.utf16(text, 2) == 3 and C.utf16(text, 1) == 1


def test_dotted_dates_as_minutes_and_file_names_write_them():
    assert C.stated_dates("2025.07.23") == [(2025, 7, 23)]
    assert C.date_support(when("2025-07-23", "day", "2025.07.23"))["level"] == "stated"


def test_a_word_cut_short_at_either_end_is_trimmed_and_nothing_else_is_forgiven():
    held = ("The first presentation was the delivery of the North Alder-Fenwick School District 2026-2031 Strategic Plan, "
            "facilitated by the New Westmark School Boards Association (NJSBA). Developed through collaborative community planning "
            "sessions involving board members, administrators, teachers")
    cut = "ting that the delivery of the North Alder-Fenwick School District 2026-2031 Strategic Plan, facilitated by the New Westmark"
    assert C.trim_cut_words(cut, held) is None  # "ting that" is not the end of the word before "the delivery"
    cut = "esentation was the delivery of the North Alder-Fenwick School District 2026-2031 Strategic Plan, facilitated by the New Westmark School Boards Association (NJSBA). Developed through collaborative community planning sessions involvin"
    got = C.trim_cut_words(cut, held)
    assert got.startswith("was the delivery") and got.endswith("planning sessions") and C.contiguous(got, held)
    assert C.trim_cut_words("the delivery of the North Alder-Fenwick School Distrikt 2026-2031", held) is None  # a wrong word inside
    assert C.trim_cut_words("planning sessions involvin", held) is None  # too short to trust


def test_the_real_run_s_false_conflicts_are_not_conflicts():
    """From the first real run on the school district: a source listing a meeting every month, one
    claim resting on several steps of a process, two adjustments in one resolution, and a
    preliminary vote against a final one. None is a conflict; three sources telling one step are
    one row."""
    agenda = [ev(f"E{i}", "The Board agenda lists a meeting.", when(d, "day", w), source="A27", passage=f"- {w} - Regular Session")
              for i, (d, w) in enumerate([("2026-07-30", "July 30, 2026"), ("2026-08-27", "August 27, 2026"), ("2026-09-24", "September 24, 2026")], 1)]
    steps = [ev("E10", "The Executive Regional Superintendent approved the tentative budget.", when("2026-04-10", "day", "April 10, 2026"), source="A39", claims=["C11"]),
             ev("E11", "The tentative budget was advertised in the Fenwick Courier.", when("2026-04-27", "day", "April 27, 2026"), source="A39", claims=["C11"])]
    levies = [ev("E20", "The Board authorized applying for a $12,480 enrollment levy adjustment.", when("2026", "range", "2026-27", "2027"), source="A39"),
              ev("E21", "The Board authorized applying for a $1,644,310 health care cost levy adjustment.", when("2026", "range", "2026-27", "2027"), source="A39")]
    votes = [ev("E30", "The Board listed a budget adoption meeting.", when("2026-05-04", "day", "May 4, 2026"), source="A38"),
             ev("E31", "The Board listed a preliminary budget adoption meeting.", when("2026-03-24", "day", "March 24, 2026"), source="A40")]
    told = [ev("E40", "The tentative budget was advertised in the Fenwick Courier.", when("2026-04-27", "day", "April 27, 2026"), source=s) for s in ("A33", "A36")]
    everything = [*agenda, *steps, *levies, *votes, *told]
    assert C.conflicts(everything) == []
    told[1]["id"] = "E41"
    assert ["E11", "E40", "E41"] in [sorted(g) for g in C.groups([*everything[:-2], *told])]
    # and a real dispute between two sources is still found
    other = ev("E50", "The tentative budget was advertised in the Fenwick Courier.", when("2026-04-29", "day", "April 29, 2026"), source="A9")
    assert [c["ids"] for c in C.conflicts([steps[1], other])] == [["E11", "E50"]]


def test_one_event_dated_a_day_apart_by_two_sources_is_found_though_the_words_differ():
    """The real run's one true dispute: A20 says the board retreat is on November 10, the agenda
    index A27 says November 11. The agent worded the two events differently."""
    a20 = ev("E26", "The Board announced a public retreat.", when("2026-11-10", "day", "November 10, 2026"), source="A20",
             passage="The Board of Education will hold a public Board Retreat on Tuesday, November 10, 2026, at 6:30 p.m.")
    a27 = ev("E64", "The Board agenda lists a meeting.", when("2026-11-11", "day", "November 11, 2026"), source="A27",
             passage="- November 11, 2026 - Board Retreat")
    names = ["alder", "birch", "cedar", "dogwood", "elm", "fir", "ginkgo", "hazel", "ivy", "juniper", "kapok", "larch", "maple", "nutmeg", "oak", "pine", "quince", "rowan", "spruce", "teak"]
    filler = [ev(f"E{30 + i}", f"The {n} committee met.", when(f"2025-{1 + i % 12:02d}-{1 + i:02d}", "day", "x"), source=f"A{30 + i}",
                 passage=f"the {n} committee met") for i, n in enumerate(names)]
    found = C.conflicts([a20, a27, *filler])
    assert [(c["ids"], c["kind"]) for c in found] == [(["E26", "E64"], "near-date")]
    assert "retreat" in found[0]["says"]
    # the same source, or dates a fortnight apart, or a word every event uses, is not enough
    assert C.conflicts([a20, {**a27, "sources": [{"source": "A20", "passage": "Board Retreat"}]}, *filler]) == []
    assert C.conflicts([a20, {**a27, "when": when("2026-11-25", "day", "November 25, 2026")}, *filler]) == []


def test_one_passage_recorded_twice_at_two_precisions_is_one_row():
    """The agent recorded 21 listings twice, dated to the day and to the year."""
    p = "| A. 2025.07.23 Special Meeting Minutes- Board Retreat.pdf Shared | Sep 9, 2025 | 127 KB | |"
    day = ev("E68", "The district minutes archive lists a record for this Board meeting.", when("2025-07-23", "day", "2025.07.23"), source="A30", passage=p)
    year = ev("E103", "The minutes archive lists a Board meeting record under its dated filename.", when("2025", "year", "2025"), source="A30", passage=p)
    other = ev("E69", "The district minutes archive lists a record for this Board meeting.", when("2025-07-24", "day", "2025.07.24"), source="A30",
               passage="| B. 2025.07.24 Regular Meeting Minutes (1).pdf Shared | Sep 9, 2025 |")
    assert C.groups([day, year, other]) == [["E68", "E103"], ["E69"]]
