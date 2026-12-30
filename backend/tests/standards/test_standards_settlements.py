"""Settlements: flip commands as data, idempotent, attributable and reversible."""

import copy

from standards_helpers import claim, one, snap, source
from stringer.logic import standards as S

R = S.MappingReader
HELD = "2026-27 Budget\nGeneral Fund Grand Total 48,212,660 51,377,940 52,604,185\n"
PASSAGE = "General Fund Grand Total 48,212,660 51,377,940 52,604,185"


def _doc_case():
    s = snap([claim("C2", "The 2026-27 budget lists general fund spending of $52,604,185.", about=["A9"])],
             [source("A9", independence="self-reported")])
    story = {"passages": {"passages": [{"claim": "C2", "source": "A9", "text": PASSAGE}]}}
    return s, story, R({"A9": HELD})


def _apply(s, actions, at="2026-11-24T00:00:00Z"):
    """What flip would hold after running the actions (a stand-in for flip, for idempotency)."""
    s = copy.deepcopy(s)
    rows = []
    for a in actions:
        c = next((x for x in s["claims"] if x["id"] == a.item), None)
        argv = a.argv
        if c is not None and argv:
            verb = argv[4]
            note = argv[argv.index("--note") + 1] if "--note" in argv else None
            if verb == "test":
                c["tests"].append({"probe": "attribution", "result": "survived", "against": [argv[argv.index("--against") + 1]], "note": note})
            elif verb == "verify":
                c["verified"].append({"method": argv[argv.index("--method") + 1], "note": note, "by": S.ACTOR})
            elif verb == "status":
                c["status"] = argv[6]
        if a.journal:
            rows.append({**a.journal, "at": at})
    return s, rows


def test_a_document_settlement_is_an_attribution_test_then_a_status():
    s, story, reader = _doc_case()
    [a] = [x for x in S.assess(s, story, reader=reader) if x.item == "C2"]
    acts = S.settlements([a], s)
    assert [x.argv[3:5] for x in acts] == [["claim", "test"], ["claim", "status"]]
    test, status = acts
    assert test.argv[:3] == ["flip", "--actor", "tool:stringer-standard"]
    for flag in ("--probe", "--error", "--would-detect", "--if-absent", "--against", "--result"):
        assert flag in test.argv                     # all four severity conditions: flip derives "severe"
    assert test.argv[test.argv.index("--result") + 1] == "survived"
    note = test.argv[test.argv.index("--note") + 1]
    assert "desk-default v2" in note and "document.v2" in note and a.standards["digest"][:12] in note
    assert status.argv[5:7] == ["C2", "verified"]
    assert status.undo == [["flip", "--actor", "tool:stringer-standard", "claim", "status", "C2", "asserted",
                            "--because", status.undo[0][-1]]]
    row = status.journal
    assert row["schema"] == "stringer-settlement/1" and row["act"] == "settle" and row["rule"] == "document.v2"
    assert row["standards"]["id"] == "desk-default" and row["by"] == "tool:stringer-standard" and row["at"] is None
    assert row["flip"] == [test.argv, status.argv] and row["id"].startswith("ST")


def test_settlements_are_idempotent():
    s, story, reader = _doc_case()
    acts = S.settlements(S.assess(s, story, reader=reader), s)
    after, rows = _apply(s, acts)
    again = S.settlements(S.assess(after, {**story, "settlements": rows}, reader=reader), after, rows)
    assert [x for x in again if x.item == "C2"] == []
    # if flip lost the status but kept the test, only the status is re-proposed
    lost = copy.deepcopy(after)
    lost["claims"][0]["status"] = "asserted"
    redo = S.settlements(S.assess(lost, {**story, "settlements": rows}, reader=reader), lost, rows)
    assert [x.argv[4] for x in redo if x.item == "C2"] == ["status"]


def test_a_settlement_that_no_longer_holds_is_reopened_and_the_undo_redoes_it():
    s, story, reader = _doc_case()
    acts = S.settlements(S.assess(s, story, reader=reader), s)
    after, rows = _apply(s, acts)
    broken = copy.deepcopy(story)
    broken["passages"]["passages"][0]["text"] = PASSAGE.replace("185", "158")
    a = one(S.assess(after, {**broken, "settlements": rows}, reader=reader), "C2")
    assert a.way == "exception"
    [reopen] = [x for x in S.settlements([a], after, rows) if x.item == "C2"]
    assert reopen.act == "reopen" and reopen.argv[4:7] == ["status", "C2", "asserted"]
    assert reopen.undo == [x.argv for x in acts if x.argv]
    assert reopen.journal["act"] == "reopen" and reopen.journal["rule"] == "document.v2"


def test_number_and_background_settlements_use_flips_own_methods():
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r"), source("F1", kind="dataset")]
    s = snap([claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"]),
              claim("C3", "The cohort median is 9.4 percent.", sources=["F1"], value="9.4")], srcs)
    story = {"derivations": {"derivations": {"C3": {"from": "dataset:x", "op": "median", "recomputed": 9.4, "pin": "p", "rows": 5, "used": 5}}}}
    acts = S.settlements(S.assess(s, story, reader=R({"A1": "2025 1,234", "A2": "2025 1,234"})), s)
    by = {(x.item, x.argv[4]): x for x in acts if x.argv}
    bg = by[("C1", "verify")].argv
    assert bg[bg.index("--method") + 1] == "independent-sources" and bg.count("--against") == 2
    num = by[("C3", "verify")].argv
    assert num[num.index("--method") + 1] == "recomputation"
    assert num[num.index("--against") + 1] == "story/derivations.json#C3"   # locatable: doctor's rule
    assert ("C1", "status") in by and ("C3", "status") in by


def test_sources_settled_by_the_grade_rule_get_a_journal_row_only():
    s = snap([], [source("A1")])
    [act] = S.settlements(S.assess(s, {}), s)
    assert act.argv == [] and act.journal["rule"] == "grade.v1" and act.journal["grade"] == "A"
    assert S.settlements(S.assess(s, {}), s, [{**act.journal, "at": "2026-11-24"}]) == []


def test_nothing_is_settled_for_items_a_person_holds():
    s = snap([claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"], load_bearing=True)],
             [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")])
    a = one(S.assess(s, {}, reader=R({"A1": "2025 1,234", "A2": "2025 1,234"})), "C1")
    assert a.way == "person" and S.settlements([a], s) == []
