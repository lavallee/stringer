"""The standard set: data, versioned, and only ever tightened by a commission."""

import copy
import json

from standards_helpers import claim, one, snap, source
from stringer.logic import standards as S


def test_default_standards_are_plain_data_with_ids_and_versions():
    doc = json.loads(json.dumps(S.DEFAULT_STANDARDS))
    assert doc == S.DEFAULT_STANDARDS
    assert doc["id"] == "desk-default" and doc["version"] == 2
    for name, rule in doc["rules"].items():
        assert rule["id"] == name and isinstance(rule["version"], int) and rule["says"]
    assert doc["queue"]["cap"] == 10 and doc["sample"]["rate"] == 0.10


def test_digest_is_stable_and_ignores_who_adopted_it():
    a = copy.deepcopy(S.DEFAULT_STANDARDS)
    b = copy.deepcopy(S.DEFAULT_STANDARDS)
    b["adopted_by"], b["adopted_at"] = "human:editor", "2026-11-24T00:00:00Z"
    assert S.digest_of(a) == S.digest_of(b)
    b["rules"]["background"]["min_independent_origins"] = 3
    assert S.digest_of(a) != S.digest_of(b)


def test_no_commission_gives_the_desk_standard():
    eff = S.effective(S.DEFAULT_STANDARDS, None)
    assert eff["refused"] == [] and "tightened_by" not in eff
    assert eff["digest"] == S.digest_of(S.DEFAULT_STANDARDS)


def test_a_commission_may_tighten():
    com = {"id": "story/commission.json", "commissioned_by": "human:editor",
           "standards": {"rules": {"background": {"min_independent_origins": 3, "origin_min_grade": "A"},
                                   "document": {"min_passage_words": 12}},
                         "sample": {"rate": 0.5}, "thin_evidence": "exception"}}
    eff = S.effective(S.DEFAULT_STANDARDS, com)
    assert eff["refused"] == []
    assert eff["rules"]["background"]["min_independent_origins"] == 3
    assert eff["rules"]["background"]["origin_min_grade"] == "A"
    assert eff["rules"]["document"]["min_passage_words"] == 12
    assert eff["sample"]["rate"] == 0.5 and eff["thin_evidence"] == "exception"
    assert {c["param"] for c in eff["tightened_by"]["changes"]} == {
        "rules.background.min_independent_origins", "rules.background.origin_min_grade",
        "rules.document.min_passage_words", "sample.rate", "thin_evidence"}
    assert eff["digest"] != S.digest_of(S.DEFAULT_STANDARDS)
    # the desk's set is untouched
    assert S.DEFAULT_STANDARDS["rules"]["background"]["min_independent_origins"] == 2


def test_a_commission_may_not_loosen():
    com = {"standards": {"rules": {"background": {"min_independent_origins": 1, "origin_min_grade": "C",
                                                   "passage_bases": ["official-record", "synthesis"]},
                                   "document": {"require_subject_citation": False, "enabled": True}},
                         "always_person": {"adverse": False, "absence": False, "load_bearing": False},
                         "load_bearing": {"flip_flag": False}, "sample": {"rate": 0.01},
                         "thin_evidence": "default"}}
    eff = S.effective(S.DEFAULT_STANDARDS, com)
    assert eff["rules"]["background"]["min_independent_origins"] == 2
    assert eff["rules"]["background"]["origin_min_grade"] == "B"
    assert eff["rules"]["background"]["passage_bases"] == list(S.STRONG_BASES)
    assert eff["rules"]["document"]["require_subject_citation"] is True
    assert all(eff["always_person"][k] for k in ("adverse", "absence", "load_bearing"))
    assert eff["load_bearing"]["flip_flag"] is True and eff["sample"]["rate"] == 0.10
    refused = {r["param"] for r in eff["refused"]}
    assert {"rules.background.min_independent_origins", "rules.background.origin_min_grade",
            "rules.background.passage_bases", "rules.document.require_subject_citation",
            "always_person.adverse", "always_person.absence", "always_person.load_bearing",
            "load_bearing.flip_flag", "sample.rate"} <= refused
    # equal values are neither changes nor refusals
    assert "thin_evidence" not in refused and "rules.document.enabled" not in refused
    assert eff["tightened_by"]["changes"] == []
    assert eff["digest"] == S.digest_of(S.DEFAULT_STANDARDS)


def test_a_commission_cannot_touch_what_is_the_desks():
    com = {"standards": {"queue": {"cap": 50}, "id": "mine", "rules": {"background": {"says": "anything goes", "invented": 1}}}}
    eff = S.effective(S.DEFAULT_STANDARDS, com)
    assert eff["queue"]["cap"] == 10 and eff["id"] == "desk-default"
    assert eff["rules"]["background"]["says"] == S.DEFAULT_STANDARDS["rules"]["background"]["says"]
    assert {r["param"] for r in eff["refused"]} == {"queue.cap", "id", "rules.background.says", "rules.background.invented"}


def test_a_tightened_commission_changes_what_settles():
    s = snap([claim("C1", "There were 1,234 inspections in 2025.", sources=["A1", "A2"])],
             [source("A1", url="https://one.gov/a"), source("A2", url="https://two.org/b")])
    texts = S.MappingReader({"A1": "In 2025 there were 1,234 inspections.", "A2": "1,234 inspections were done"})
    assert one(S.assess(s, {}, reader=texts), "C1").way == "standard"
    tight = {"standards": {"rules": {"background": {"min_independent_origins": 3}}}}
    a = one(S.assess(s, {"commission": tight}, reader=texts), "C1")
    assert a.way == "default" and a.standing != "established"
    assert a.standards["digest"] == S.effective(S.DEFAULT_STANDARDS, tight)["digest"]
