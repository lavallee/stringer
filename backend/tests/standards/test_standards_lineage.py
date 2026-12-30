"""The family-history rule: a parent link takes its standing from its grade. Off unless a desk adopts it."""

from __future__ import annotations

import copy

import pytest
from standards_helpers import claim, one, snap, source
from stringer import standards_io as io
from stringer.logic import standards as S

TEXT = "Tobias Reed is the father of Mary Reed"


def desk(**changes) -> dict:
    std = copy.deepcopy(S.DEFAULT_STANDARDS)
    std["rules"]["lineage"] = {**copy.deepcopy(S.LINEAGE_RULE), **changes}
    return S.effective(std, None)


def judged(grade: str, conflicts: str = "none", std: dict | None = None, **extra):
    link = {"id": "mary-reed--father", "grade": grade, "conflicts": conflicts, "sources": ["F1"]}
    s = snap([claim("C1", TEXT, sources=["F1"], **extra)], [source("F1")])
    return one(S.assess(s, {"lineage": {"C1": link}}, std or desk()), "C1")


@pytest.mark.parametrize(("grade", "standing"), [
    ("documented", "established"), ("probable", "probable"), ("inferred", "probable"),
    ("candidate", "not established"), ("compiled-only", "not established"), ("made-up", "not established"),
    ("resolved", "established"), ("rejected", "not established")])
def test_standing_follows_the_grade(grade, standing):
    a = judged(grade)
    assert a.standing == standing
    assert (a.way, a.rule) == (("standard", "lineage.v1") if standing == "established" else ("default", None))


def test_an_unresolved_conflict_goes_to_a_person_whatever_the_grade():
    a = judged("documented", "unresolved")
    assert (a.standing, a.way, a.why_code) == ("contested", "exception", "lineage-check-failed")
    assert "nobody has resolved it" in a.why


def test_without_the_rule_the_grade_counts_for_nothing():
    assert judged("documented", std=S.effective(S.DEFAULT_STANDARDS, None)).standing != "established"
    assert judged("documented", std=desk(enabled=False)).standing != "established"


def test_a_load_bearing_link_is_still_a_persons():
    a = judged("documented", load_bearing=True)
    assert (a.way, a.standing) == ("person", "probable")


def test_other_claims_keep_their_own_rules():
    s = snap([claim("C1", TEXT, sources=["F1"]), claim("C2", "Mary Reed was a weaver in Dover", sources=["F1"])], [source("F1")])
    got = S.assess(s, {"lineage": {"C1": {"id": "x", "grade": "documented", "sources": ["F1"]}}}, desk())
    assert one(got, "C2").kinds != ("lineage",) and one(got, "C2").rule != "lineage.v1"


def test_settling_writes_no_flip_command_once():
    s = snap([claim("C1", TEXT, sources=["F1"])], [source("F1")])
    story = {"lineage": {"C1": {"id": "x", "grade": "documented", "sources": ["F1"]}}}
    mine = [a for a in S.settlements(S.assess(s, story, desk()), s) if a.item == "C1"]
    assert [a.argv for a in mine] == [[]]
    rows = [{**mine[0].journal, "at": "2026-01-01T00:00:00Z"}]
    assert not [a for a in S.settlements(S.assess(s, story, desk()), s, rows) if a.item == "C1"]


def test_a_commission_can_switch_the_rule_off_but_not_on():
    std = copy.deepcopy(S.DEFAULT_STANDARDS)
    std["rules"]["lineage"] = copy.deepcopy(S.LINEAGE_RULE)
    assert S.effective(std, {"standards": {"rules": {"lineage": {"enabled": False}}}})["rules"]["lineage"]["enabled"] is False
    std["rules"]["lineage"]["enabled"] = False
    assert S.effective(std, {"standards": {"rules": {"lineage": {"enabled": True}}}})["rules"]["lineage"]["enabled"] is False


def test_links_are_read_from_the_notebook(tmp_path):
    folder = tmp_path / "genealogy" / "relationships"
    folder.mkdir(parents=True)
    (folder / "a.toml").write_text('id = "a"\ntype = "parent"\nclaim = "C7"\ngrade = "inferred"\nconflicts = "none"\n'
                                   '[[citation]]\nsource = "F2"\nevidence = "indirect"\n[[citation]]\nsource = "F3"\nevidence = "negative"\n')
    (folder / "b.toml").write_text("not toml =")
    problems: list[str] = []
    assert io.read_lineage(str(tmp_path), problems) == {"C7": {"id": "a", "grade": "inferred", "conflicts": "none", "sources": ["F2"]}}
    assert len(problems) == 1 and "b.toml" in problems[0]
    same = tmp_path / "genealogy" / "identities"
    same.mkdir()
    (same / "c.toml").write_text('id = "c"\nclaim = "C8"\nconclusion = "resolved"\n[[record]]\nlabel = "will"\nsources = ["F4", "F5"]\n')
    assert io.read_lineage(str(tmp_path))["C8"] == {"id": "c", "grade": "resolved", "conflicts": "none", "sources": ["F4", "F5"]}
    before = io.fingerprint(str(tmp_path))
    (folder / "a.toml").write_text("changed")
    assert io.fingerprint(str(tmp_path)) != before
    assert io.read_lineage(str(tmp_path / "nowhere")) == {}
