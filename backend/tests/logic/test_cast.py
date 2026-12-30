"""logic/cast.py: candidate merges (never across a person and an organisation), who appears with
whom, claims about an entry and whether they may be adverse, residue, and the exceptions."""
from __future__ import annotations

from stringer.logic import cast as K


def entry(i, name, kind=None, *, aka=(), sources=(), status="kept", **extra):
    kind = kind or ("person" if i.startswith("PE") else "organisation")
    return {"id": i, "kind": kind, "name": name, "also_known_as": list(aka), "role": "", "sources": list(sources),
            "relationships": [], "status": status, **extra}


def pairs(found):
    return sorted(tuple(m["ids"]) for m in found)


def test_names_are_compared_without_case_punctuation_titles_or_a_leading_the():
    assert K.name_key("Dr. Dana Quill") == "dana quill"
    assert K.name_key("The North Alder-Fenwick School District") == "north alder fenwick school district"
    assert K.name_key("Superintendent Quill") == "quill"


def test_an_organisation_and_its_abbreviation_are_a_candidate():
    es = [entry("OG1", "North Alder-Fenwick School District"), entry("OG2", "NAFSD"),
          entry("OG3", "New Westmark Department of Education"), entry("OG4", "NWDOE"), entry("OG5", "NWDE")]
    found = K.merge_candidates(es)
    assert pairs(found) == [("OG1", "OG2"), ("OG3", "OG4"), ("OG3", "OG5")]
    assert "initials" in found[0]["why"]


def test_name_variants_and_initials_of_a_person_are_candidates():
    es = [entry("PE1", "Dr. Dana Quill"), entry("PE2", "D. Quill"), entry("PE3", "Dana Quill"),
          entry("PE4", "Dora Quill"), entry("PE5", "Quill")]
    found = pairs(K.merge_candidates(es))
    assert ("PE1", "PE2") in found and ("PE1", "PE3") in found and ("PE2", "PE4") in found
    assert ("PE1", "PE4") not in found and ("PE3", "PE4") not in found  # two first names: two people
    assert ("PE1", "PE5") in found  # a surname alone may be either


def test_a_listed_alias_is_a_candidate():
    es = [entry("OG1", "Board of Education", aka=["BOE"]), entry("OG2", "BOE")]
    assert pairs(K.merge_candidates(es)) == [("OG1", "OG2")]


def test_never_across_a_person_and_an_organisation_but_the_clash_is_shown():
    es = [entry("PE1", "Lindqvist", "person"), entry("OG1", "Lindqvist", "organisation")]
    assert K.merge_candidates(es) == []
    clash = K.kind_clashes(es)
    assert clash and clash[0]["ids"] == ["PE1", "OG1"] and "both as a person" in clash[0]["says"]


def test_kept_apart_set_aside_and_merged_entries_are_not_proposed():
    es = [entry("OG1", "NAFSD"), entry("OG2", "North Alder-Fenwick School District")]
    assert K.merge_candidates(es, [{"ids": ["OG2", "OG1"]}]) == []
    assert K.merge_candidates([es[0], {**es[1], "status": "set aside"}]) == []
    assert K.merge_candidates([es[0], {**es[1], "merged_into": "OG1"}]) == []


def test_resolve_follows_merges_and_find_uses_aliases():
    es = [entry("OG1", "North Alder-Fenwick School District", aka=["NAFSD"]), entry("OG2", "the district", merged_into="OG1")]
    assert K.resolve(es, "OG2") == "OG1" and K.resolve(es, "OG9") is None
    assert K.find(es, "nafsd") == "OG1" and K.find(es, "NAFSD", "person") is None


def test_appears_with_counts_events_and_passages_each_with_where():
    es = [entry("PE1", "Lindqvist", sources=[{"source": "A36", "passage": "Board President Lindqvist called the meeting to order"}]),
          entry("OG1", "Board of Education"), entry("PE2", "Quill"),
          entry("PE3", "Chang", sources=[{"source": "A1", "passage": "Chang spoke"}])]
    events = [{"id": "E1", "status": "kept", "cast": ["PE1", "OG1"], "what": "x",
               "sources": [{"source": "A39", "passage": "Superintendent Quill presented; the Board of Education adopted"}]},
              {"id": "E2", "status": "set aside", "cast": ["PE1", "PE3"], "what": "y", "sources": []}]
    got = {r["id"]: r for r in K.appears_with("PE1", es, events)}
    assert got["OG1"]["events"] == ["E1"] and "A39" in got["OG1"]["sources"]
    assert got["PE2"]["events"] == [] and got["PE2"]["sources"] == ["A39"]
    assert "PE3" not in got  # only in a set-aside event


def test_claims_about_an_entry_carry_whether_they_may_be_adverse():
    e = entry("PE1", "Dana Quill")
    claims = [{"id": "C1", "text": "Dana Quill presented the budget.", "status": "asserted"},
              {"id": "C2", "text": "Dana Quill concealed the deficit from the board.", "status": "asserted"},
              {"id": "C3", "text": "The district's aid rose.", "status": "asserted"}]
    events = [{"id": "E1", "status": "kept", "cast": ["PE1"], "claims": ["C3"], "what": "x"}]
    got = {c["claim"]: c for c in K.claims_about(e, claims, events, [e])}
    assert got["C1"]["adverse"] == "not-adverse" and got["C2"]["adverse"] == "adverse"
    assert got["C3"]["via_event"] and not got["C3"]["named"]


def test_names_in_claims_that_no_entry_holds_are_residue():
    es = [entry("OG1", "New Westmark Department of Education", aka=["NWDOE"])]
    claims = [{"id": "C1", "text": "NWDOE lists aid for North Alder-Fenwick School District.", "status": "asserted"},
              {"id": "C2", "text": "Superintendent Quill's office said so.", "status": "retracted"}]
    events = [{"id": "E1", "status": "kept", "names": ["Board President Lindqvist"], "what": "x"}]
    got = K.name_residue(claims, es, events)
    names = [r["name"] for r in got]
    assert "NWDOE" not in names and any("School District" in n for n in names) and "Board President Lindqvist" in names
    assert not any("Quill" in n for n in names)  # a retracted claim is not residue
    longer = [entry("OG2", "Board of Levy Review for North Alder & Fenwick")]
    assert K.name_residue([{"id": "C7", "text": "The Board of Levy Review approves the levy.", "status": "asserted"}], longer) == []


def test_a_protected_entry_is_always_a_persons_and_first_when_adverse():
    es = [entry("PE1", "Jane Roe", sensitivity="private individual"), entry("PE2", "Dana Quill", sensitivity="official"),
          entry("OG1", "NAFSD"), entry("OG2", "North Alder-Fenwick School District")]
    assert K.holds(es[1]) == [] and K.holds(es[0])[0]["code"] == "sensitive"
    assert K.holds(es[0], adverse=[{"event": "E1"}])[0]["code"] == "adverse-private"
    ex = K.exceptions(es, K.merge_candidates(es), K.kind_clashes(es), {"PE1": [{"event": "E1"}]})
    assert [i["code"] for i in ex["items"]] == ["adverse-private", "merge"]
    # a person kept it after seeing what was unfavourable: no longer an exception
    ruled = {**es[0], "ruled": {"by": "human:ana", "status": "kept"}}
    ex2 = K.exceptions([ruled, *es[1:]], [], [], {})
    assert ex2["items"] == []


def test_adverse_contexts_read_events_and_claims():
    e = entry("PE1", "Jane Roe", sensitivity="private individual")
    events = [{"id": "E1", "status": "kept", "cast": ["PE1"], "what": "Jane Roe was accused of fraud by the district."},
              {"id": "E2", "status": "kept", "cast": ["PE1"], "what": "Jane Roe spoke at the meeting."}]
    claims = [{"id": "C1", "text": "Jane Roe sued the district.", "status": "asserted"}]
    got = K.adverse_contexts(e, claims, events, [e])
    assert [a.get("event") or a.get("claim") for a in got] == ["E1", "C1"]


def test_initials_skip_stop_words_and_company_suffixes():
    assert K.initials("New Westmark Department of Education", False) == "NWDE"
    assert K.initials("New Westmark Department of Education", True) == "NWDOE"
    assert K.initials("Quaymaster Holdings, Inc.", False) == "QH"


def test_a_surname_one_letter_off_is_a_possible_spelling_variant():
    """One source spells a board member Merradale, two others Merridale."""
    es = [entry("PE27", "Bevan Merradale"), entry("PE40", "Board Member Merridale"), entry("PE5", "Murphy"), entry("PE6", "Murphey Jones"),
          entry("PE7", "Una Smith"), entry("PE8", "Una Smyth")]
    found = {tuple(m["ids"]): m["why"] for m in K.merge_candidates(es)}
    assert "spelling variant" in found[("PE27", "PE40")]
    assert ("PE7", "PE8") not in found  # too short a surname to call a variant
    assert ("PE5", "PE6") not in found


def test_a_place_inside_an_organisations_name_is_not_a_candidate():
    """The district, its board and the board of levy review all carry the
    towns' names, and were proposed as one."""
    es = [entry("OG1", "North Alder & Fenwick School District", aka=["North Alder-Fenwick"]),
          entry("OG2", "North Alder & Fenwick Board of Education"), entry("OG18", "Board of Levy Review for North Alder & Fenwick"),
          entry("OG22", "North Alder:"), entry("OG19", "Governing Body of North Alder Village"), entry("OG30", "Board of Education")]
    assert pairs(K.merge_candidates(es)) == [("OG2", "OG30")]


def test_an_event_involves_whom_its_words_or_passages_name():
    es = [entry("OG1", "North Alder & Fenwick Board of Education", aka=["Board of Education", "NAFSD"]), entry("PE1", "Lindqvist"),
          entry("OG2", "Township of Fenwick", aka=["Fenwick"]),  # a town's name alone is in everything there
          entry("OG3", "North Alder Village", aka=["North Alder"])]  # and is part of other entries' names
    events = [{"id": "E1", "what": "The board adopted a budget.", "sources": [{"source": "A36", "passage": "Board President Lindqvist called the meeting; the Board of Education adopted"}]},
              {"id": "E2", "what": "NAFSD met in Fenwick, North Alder.", "sources": []}]
    assert K.named_in(events, es) == {"E1": ["OG1", "PE1"], "E2": ["OG1"]}
