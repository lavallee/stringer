"""Dataset specs, caveats and derivations."""

import copy
import re

from stringer.logic.data import caveats_for, claim_numbers, draft_form, redistribution_words, spec_problems, spec_toml
from stringer.logic.package import dataset_rows, derivation_list, matches_where, run_derivation, source_of, stated_number

PICTURE = {
    "datasets": [
        {
            "id": "lunch",
            "title": "School lunch eligibility",
            "release_id": "r1",
            "redistribution": "restricted",
            "redistribute_to": ["the desk"],
            "prohibited_uses": ["Do not present a lunch count as a count of students in poverty."],
            "issues": [{"id": "cep-2017", "title": "Community eligibility changed the count", "severity": "warning", "effect": "Schools stopped collecting forms.", "misuse": "Reading a five-point fall in eligibility as a fall in need.", "instead": "Compare schools on the same basis.", "fields": ["eligible"]}],
        },
        {"id": "clean", "title": "A clean table", "release_id": "r2", "redistribution": "allowed", "prohibited_uses": [], "issues": []},
    ],
}


def test_caveats_for_gives_prohibited_uses_and_issues_for_each_dataset_and_says_what_it_could_not_find():
    c = caveats_for(["dataset:lunch", "clean", "lunch", "nowhere"], PICTURE)
    assert [x["id"] for x in c] == ["lunch", "clean", "nowhere"]
    assert c[0]["known"] is True
    assert c[0]["prohibited"] == ["Do not present a lunch count as a count of students in poverty."]
    assert c[0]["issues"][0]["misuse"] == "Reading a five-point fall in eligibility as a fall in need."
    assert c[0]["words"] == "may be shared only with the desk"
    assert len(c[1]["issues"]) == 0
    assert c[2]["known"] is False
    assert caveats_for([], PICTURE) == []
    assert caveats_for(["x"], None)[0]["known"] is False
    assert redistribution_words("prohibited") == "may not be republished"
    assert redistribution_words(None) == "not known whether it may be republished"


def test_a_draft_form_decides_nothing_for_the_person_and_the_spec_is_refused_until_they_do():
    adopt = {"dataset_id": "tiny", "format": "csv", "encoding": "utf-8", "skip_rows": 0, "rows": 4, "key": "county", "thousands": False, "missing": {"suppressed": ["*"], "not_collected": ["NC"]}, "fields": [{"name": "county", "source": "county", "type": "string", "tokens": {}}, {"name": "visits", "source": "visits", "type": "integer", "tokens": {"*": "suppressed"}}]}
    form = draft_form(adopt, {"id": "tiny", "url": "../../sources/raw/F1/t.csv", "title": "t  # REVIEW", "delimiter": "|"})
    assert form["rights"]["redistribution"] == "", "redistribution starts unchosen"
    assert form["title"] == "", "a REVIEW title is not taken as the title"
    assert form["shape"]["key"] == ["county"]
    assert form["source"]["delimiter"] == "|"
    problems = spec_problems(form)
    assert any(re.search("redistributed", p) for p in problems)
    assert any(re.search("title", p) for p in problems)
    assert any(re.search("Label the edition", p) for p in problems)
    form.update({"title": "Tiny", "description": "One row per county.", "publisher": "A county", "cadence": "one-off"})
    form["rights"]["license"] = "CC0-1.0"
    form["rights"]["redistribution"] = "restricted"
    form["source"]["editions"][0]["label"] = "2024"
    assert spec_problems(form) == ["Say who it may be shared with, since redistribution is restricted."]
    form["rights"]["redistribution"] = "allowed"
    form["rights"]["prohibited_uses"] = ["Do not present visits as people."]
    form["shape"]["fields"][1]["unit"] = "visits"
    form["shape"]["fields"][1]["missing"] = {"suppressed": ["*", "<5"]}
    assert spec_problems(form) == []
    toml = spec_toml(form)
    assert re.search(r'^redistribution = "allowed"$', toml, re.MULTILINE)
    assert re.search(r'^prohibited_uses = \["Do not present visits as people\."\]$', toml, re.MULTILINE)
    assert re.search(r'^delimiter = "\|"$', toml, re.MULTILINE)
    assert re.search(r'^url = "\.\./\.\./sources/raw/F1/t\.csv"$', toml, re.MULTILINE)
    assert re.search(r'^missing = \{ suppressed = \["\*", "<5"\] \}$', toml, re.MULTILINE)
    assert re.search(r'^key = \["county"\]$', toml, re.MULTILINE)
    assert not re.search(r"draft = true", toml)
    form = copy.deepcopy(form)
    form["shape"]["fields"][0]["keep"] = False
    assert any(re.search("key county is not a kept field", p) for p in spec_problems(form))


CSV = "county,year,visits,visits__state,rate,rate__state\nA,2023,12,reported,1.5,reported\nB,2023,,suppressed,2.5,reported\nC,2024,30,reported,,not_collected\nD,2024,40,reported,4.0,reported\n"


def test_a_pinned_release_reads_with_its_value_states_a_suppressed_cell_is_no_value_never_a_zero():
    d = dataset_rows(CSV)
    rows = d["rows"]
    assert d["fields"] == ["county", "year", "visits", "rate"]
    assert d["stateFields"] == ["visits", "rate"]
    assert rows[1]["values"]["visits"] is None
    assert rows[1]["states"]["visits"] == "suppressed"
    assert rows[0]["values"]["year"] == 2023, "a field with no state column is reported"
    sources = {"dataset": lambda id: rows if id == "tiny" else None, "figure": lambda id: None}
    s = run_derivation({"from": "dataset:tiny", "op": "sum", "metric": "visits"}, sources)
    assert s["value"] == 82
    assert s["used"] == 3
    assert s["excluded"] == {"suppressed": 1}
    mean = run_derivation({"from": "dataset:tiny", "op": "mean", "metric": "visits"}, sources)
    assert mean["value"] == 82 / 3, "the suppressed row is not averaged in as zero"
    filtered = run_derivation({"from": "dataset:tiny", "op": "sum", "metric": "rate", "where": {"year": "2024"}}, sources)
    assert filtered["value"] == 4
    assert filtered["excluded"] == {"not_collected": 1}
    assert run_derivation({"from": "dataset:tiny", "op": "count"}, sources)["value"] == 4
    assert re.search("not available", run_derivation({"from": "dataset:none", "op": "count"}, sources)["error"])
    assert re.search("figure:<id> or dataset:<id>", run_derivation({"from": "sheet:x", "op": "count"}, sources)["error"])
    assert re.search("not an operation", run_derivation({"from": "dataset:tiny", "op": "divide"}, sources)["error"])


def test_filters_sources_and_stated_numbers():
    assert matches_where({"id": "a", "region": "g", "values": {"x": 1}}, {"region": "g"}) is True
    assert matches_where({"id": "a", "region": "g", "values": {}}, {"id": ["b", "a"]}) is True
    assert matches_where({"fields": {"year": "2023"}, "values": {}}, {"year": 2024}) is False
    assert source_of("figure:town-air") == {"kind": "figure", "id": "town-air"}
    assert source_of("figure:../x") is None
    assert len(derivation_list({"op": "count"})) == 1
    assert len(derivation_list([{"op": "count"}, {"op": "nope"}])) == 1
    assert stated_number("−0.032") == -0.032
    assert stated_number("$144,280") == 144280
    assert stated_number("9.4%") == 9.4
    assert [n["text"] for n in claim_numbers({"text": "Visits is 9.4% and 9.5% in 2023."})] == ["9.4", "9.5"]
    assert claim_numbers({"text": "x", "value": "2.50"}) == [{"value": 2.5, "digits": 2, "text": "2.50", "recorded": True}]
