"""Regression over the six invented notebooks of ``make_fixtures.py``: what the standards make of each
claim and source as the record stands, after the agent's default moves, and after a prepare run."""

import copy
import json
from collections import Counter

import pytest
from standards_helpers import FIXTURES, NOTEBOOKS, check, load, one
from stringer.logic import review as V
from stringer.logic import standards as S

CLINIC, FERRY, FARES, HOURS, SCHOOL, TOOLS = NOTEBOOKS
WAYS = S.WAYS

#: notebook: (claims by way, sources by way, queue open), ways in the order of S.WAYS
TABLE = {
    FERRY: ((0, 1, 0, 0, 5), (8, 0, 0, 3, 0), 8),
    FARES: ((0, 0, 0, 0, 0), (1, 0, 0, 0, 0), 0),
    CLINIC: ((0, 11, 0, 0, 1), (13, 0, 0, 0, 0), 1),
    HOURS: ((0, 0, 0, 0, 0), (0, 0, 0, 0, 0), 0),
    TOOLS: ((0, 7, 0, 0, 0), (9, 0, 0, 0, 0), 0),
    SCHOOL: ((0, 12, 0, 0, 2), (13, 1, 0, 0, 0), 1),
}


def _assess(slug, **kw):
    snapshot, story, reader = load(slug)
    return S.assess(snapshot, story, reader=reader, **kw)


def test_the_fixtures_are_the_six_notebooks():
    assert len(NOTEBOOKS) == 6
    assert sum(len(load(s)[0]["claims"]) for s in NOTEBOOKS) == 39
    assert sum(len(load(s)[0]["sources"]) for s in NOTEBOOKS) == 48


@pytest.mark.parametrize("slug", NOTEBOOKS)
def test_the_table(slug):
    out = _assess(slug)
    claims = Counter(a.way for a in out if a.item_type == "claim")
    sources = Counter(a.way for a in out if a.item_type == "source")
    want_claims, want_sources, want_queue = TABLE[slug]
    assert tuple(claims[w] for w in WAYS) == want_claims
    assert tuple(sources[w] for w in WAYS) == want_sources
    q = V.queue(out)
    assert q.open == want_queue and q.overflow == 0
    # nothing on the desk is established by a standard as the record stands today
    assert not [a for a in out if a.way in ("standard", "sample") and a.standing == "established" and a.item_type == "claim"]


def test_flips_bar_is_met_by_many_claims_nobody_has_verified():
    met = []
    for slug in NOTEBOOKS:
        snapshot = load(slug)[0]
        bar = S.FLIP_PROFILES.get(snapshot["notebook"]["kind"], S.FLIP_DEFAULT_PROFILE)
        grades = {s["id"]: s["grade"] for s in snapshot["sources"]}
        met += [(slug, c["id"]) for c in snapshot["claims"] if c["status"] != "verified" and (
            (c["corroboration"] or 0) >= bar["claim_min_independent"] or any(grades.get(i) == "A" for i in c["sources"]))]
    assert len(met) == 14


def test_what_the_standards_read_in_each_claim():
    kinds = Counter(k for s in NOTEBOOKS for a in _assess(s) if a.item_type == "claim" for k in a.kinds)
    assert kinds == {"document": 24, "number": 9, "background": 7, "absence": 3}
    adverse = [a.item for s in NOTEBOOKS for a in _assess(s) if a.item_type == "claim" and a.adverse != "not-adverse"]
    assert adverse == []


def test_the_items_written_to_be_hard():
    ferry = {a.item: a for a in _assess(FERRY)}
    # flip counts two independent sources for C4; both are the same federal data site
    assert ferry["C4"].evidence["independent_origins"] == 1 and ferry["C4"].evidence["flip_corroboration"] == 2
    # C1-C3 meet the background rule and are held for a person because they are load-bearing
    for c in ("C1", "C2", "C3"):
        assert ferry[c].way == "person" and any("Meets background.v2" in r for r in ferry[c].reasons)
    # C1 counts the Quayside Research studies once, and the Ports Laboratory as a second origin, though it quotes them
    assert ferry["C1"].evidence["independent_origins"] == 2
    assert ferry["C6"].why_code == "absence" and "named_surfaces" in ferry["C6"].why
    clinic = {a.item: a for a in _assess(CLINIC)}
    assert check(clinic["C7"], "figures-in-held-copy").passed is False       # the extraction dropped the ZIP column
    assert clinic["C11"].why_code == "absence"
    assert all("number" in clinic[c].kinds and clinic[c].standing == "not established" for c in ("C3", "C4", "C5", "C6", "C8"))
    school = {a.item: a for a in _assess(SCHOOL)}
    assert (school["C1"].way, school["C1"].standing) == ("person", "established")   # a person's status ruling
    assert "number" in school["C14"].kinds
    assert school["C8"].why_code == "absence"
    assert one(_assess(SCHOOL), "A8").next.startswith("agent: grade")


def _after_default_moves(slug):
    """The record as it would be after the agent's default moves on document claims: each cited
    source re-cited as the claim's subject, and the figure-anchored passages recorded."""
    snapshot, story, reader = load(slug)
    snap2 = copy.deepcopy(snapshot)
    passages, matched = [], []
    for a in S.assess(snapshot, story, reader=reader):
        if a.item_type != "claim" or "document" not in a.kinds:
            continue
        c = next(x for x in snap2["claims"] if x["id"] == a.item)
        found = {sid: S.candidate_passages(c["text"], reader.text(sid) or "") for sid in c["sources"]}
        if c["sources"] and all(found.values()):
            matched.append(a.item)
        passages += [{"claim": a.item, "source": sid, "text": p} for sid, ps in found.items() for p in ps]
        c["about"], c["sources"] = list(c["sources"]), []
    return S.assess(snap2, {**story, "passages": {"passages": passages}}, reader=reader), matched


def test_what_word_for_word_matching_could_settle():
    matched, settled = {}, {}
    for slug in NOTEBOOKS:
        out, m = _after_default_moves(slug)
        matched[slug] = m
        settled[slug] = [a.item for a in out if a.item_type == "claim" and a.way == "standard" and a.standing == "established"]
    assert sum(map(len, matched.values())) == 9
    # figure-anchored passages carry the figures; only two also carry what the claim says
    assert settled[TOOLS] == [] and settled[SCHOOL] == ["C2", "C3"]
    assert sum(map(len, settled.values())) == 2
    out = {a.item: a for a in _after_default_moves(SCHOOL)[0]}
    # C13's passage carries the figure, not the characterisation: no longer settled
    assert out["C13"].way == "exception" and out["C13"].why_code == "passage-short"
    assert "rather than discretionary litigation reserves" in out["C13"].why
    # C2's two command lines carry "0.6" and "82" and less than half of what the claim says
    tools = {a.item: a for a in _after_default_moves(TOOLS)[0]}
    assert tools["C2"].why_code == "passage-short" and tools["C2"].evidence["passage_coverage"] == 0.43


def _after_prepare(**kw):
    """The school notebook as the prepare run left it on a scratch copy (fixtures/<school>/
    prepare-passages.json): its claims re-cited as about their documents, and its 20 passages."""
    snapshot, story, reader = load(SCHOOL)
    rec = json.loads((FIXTURES / SCHOOL / "prepare-passages.json").read_text())
    snap2 = copy.deepcopy(snapshot)
    for c in snap2["claims"]:
        if c["id"] in rec["recite"]:
            c["about"], c["sources"] = list(c["sources"]), []
    return {a.item: a for a in S.assess(snap2, {**story, "passages": {"passages": rec["passages"]}}, reader=reader, **kw)}


def test_the_prepare_runs_passages_settle_only_what_they_carry():
    out = _after_prepare()
    settled = sorted((a.item for a in out.values() if a.way == "standard" and a.standing == "established"), key=lambda x: int(x[1:]))
    assert settled == ["C2", "C3", "C5", "C6", "C7", "C9", "C10", "C12"]
    # C4: the employee-benefits line and the grand total carry the figures, not "raises" or "spending"
    assert out["C4"].why_code == "passage-short" and out["C4"].evidence["passage_coverage"] == 0.3
    assert "under the standard's 60%" in out["C4"].why and out["C4"].awaiting
    # C13: "rather than discretionary litigation reserves" is the claim's own reading, not the report's
    assert out["C13"].why_code == "passage-short" and out["C13"].standing == "probable"
    assert "The passage does not carry: \u201crather than discretionary litigation reserves\u201d" in out["C13"].why
    # C6 passes every deterministic check (86%); only a reading of the passage can say it does
    # not state that the amounts need approval, and that reading routes it to a person
    assert out["C6"].evidence["passage_coverage"] == 0.86
    read = _after_prepare(routing={"C6": {"route": "exception", "by": "agent:reader", "supports": "part",
                                          "why": "machine reading (part): the passage does not state that the amounts require approval"}})
    assert read["C6"].way == "exception" and read["C6"].why_code == "routed" and read["C6"].standing == "probable"
    assert read["C6"].routed_by[0]["supports"] == "part"


def test_an_agents_caveat_sends_its_claim_to_a_person():
    snapshot, story, reader = load(SCHOOL)
    rec = json.loads((FIXTURES / SCHOOL / "prepare-passages.json").read_text())
    for p in rec["passages"]:
        if p["claim"] == "C6":
            p["caveat"] = "does not establish approval of a specific NAFSD amount"
    snap2 = copy.deepcopy(snapshot)
    for c in snap2["claims"]:
        if c["id"] in rec["recite"]:
            c["about"], c["sources"] = list(c["sources"]), []
    out = {a.item: a for a in S.assess(snap2, {**story, "passages": {"passages": rec["passages"]}}, reader=reader)}
    assert out["C6"].way == "exception" and out["C6"].why_code == "passage-caveat" and out["C6"].awaiting
    assert "approval of a specific NAFSD amount" in out["C6"].why and "Meets document.v2" in out["C6"].reasons[-1]


def test_a_reading_that_could_not_be_taken_holds_the_claim():
    out = _after_prepare(routing={"C2": {"route": "hold", "by": "stringer:routing", "why": "the agent did not answer"}})
    assert (out["C2"].way, out["C2"].standing, out["C2"].why_code, out["C2"].awaiting) == ("default", "probable", "awaiting-reading", False)
    assert out["C2"].next.startswith("stringer: take the machine reading")


def test_settlements_on_the_desk_write_nothing_to_flip_today():
    for slug in NOTEBOOKS:
        snapshot = load(slug)[0]
        acts = S.settlements(_assess(slug), snapshot)
        assert all(a.argv == [] for a in acts)
        assert all(a.journal["item_type"] == "source" for a in acts)


@pytest.mark.parametrize("slug", NOTEBOOKS)
def test_overview_on_the_desk(slug):
    out = V.overview(_assess(slug))
    assert len(out["next"]) <= 5
    if slug in (FERRY, CLINIC, TOOLS, SCHOOL):
        assert len(out["next"]) >= 3
