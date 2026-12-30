"""Every rule, with a case it settles and a case it does not."""

import pytest
from standards_helpers import NOTEBOOKS, check, claim, load, one, snap, source
from stringer.logic import standards as S

R = S.MappingReader

# ---- text primitives -------------------------------------------------------------------------


def test_quote_matches_word_for_word_ignoring_case_and_punctuation():
    held = "The Board adopted the budget,\non May 4 by a vote of seven to zero. Others abstained."
    assert S.quote_matches("the board adopted the budget on May 4", held)
    assert S.quote_matches("adopted the budget ... seven to zero", held)
    assert not S.quote_matches("the board approved the budget", held)
    assert not S.quote_matches("seven to zero ... adopted the budget", held)  # pieces out of order
    assert not S.quote_matches("", held)


def test_figures_are_canonical():
    assert S.figures_in("$3,418,905 versus 6.00% and 0.6B, ZIP 00417") == ["3418905", "6", "0.6", "417"]
    assert S.date_figures("May 12 2026, 06/30/2027 and FY2026-27") >= {"12", "2026", "6", "30", "2027", "27"}


def test_candidate_passages_are_cut_from_the_held_text():
    held = "Generated on May 12, 2026\nGeneral Fund Grand Total 48,212,660 51,377,940 52,604,185\nOther line 5\n"
    ps = S.candidate_passages("Spending rises from $51,377,940 to $52,604,185 in May 12 2026.", held)
    assert ps == ["General Fund Grand Total 48,212,660 51,377,940 52,604,185"]
    assert all(S.quote_matches(p, held) for p in ps)
    assert S.candidate_passages("It rose from 4 to 8.", held) == []          # nothing distinctive
    assert S.candidate_passages("It reached 999,999.", held) == []            # not in the text


def test_grade_derivation_matches_flip_on_every_source():
    for slug in NOTEBOOKS:
        snapshot, _, _ = load(slug)
        for s in snapshot["sources"]:
            assert S.derive_grade(s) == s["grade"], (slug, s["id"])


# ---- classification ---------------------------------------------------------------------------


@pytest.mark.parametrize("text,kinds", [
    ("NWDOE FY2027 district aid table lists aid of $3,418,905.", ["document"]),
    ("Fennimore documents a desktop implementation of Verbena.", ["document"]),
    ("US public EV charging ports grew from 21,480 to 24,905.", ["background"]),
    ("No public national dataset of measured uptime exists as of 2026.", ["absence", "background"]),
    ("This notebook analysis has not estimated traffic-visits associations.", ["absence", "background"]),
    ("MLX-Audio documents streaming APIs; this does not establish end-to-end performance.", ["document"]),
    ("Across 30 categories, FY27 minus FY26 appropriations total +$1,226,245.", ["number"]),
    ("The mayor said “we will not raise taxes this year at all” at the meeting.", ["quotation"]),
])
def test_classify_from_the_record(text, kinds):
    got = S.classify(claim("C1", text, sources=["A1"]), sources={"A1": source("A1")})
    assert got["kinds"] == kinds


def test_classify_uses_the_record_before_the_words():
    srcs = {"A1": source("A1"), "F1": source("F1", kind="dataset")}
    assert S.classify(claim("C1", "Any text at all.", about=["A1"]), sources=srcs)["kinds"] == ["document"]
    assert "number" in S.classify(claim("C1", "The cohort has 527 areas.", sources=["F1"]), sources=srcs)["kinds"]
    assert "number" in S.classify(claim("C1", "Plain words.", sources=["A1"]), sources=srcs, derivations={"C1": {"from": "figure:f1"}})["kinds"]
    assert "absence" in S.classify(claim("C1", "Ports grew.", sources=["A1"]), sources=srcs,
                                   page={"absence": {"scope": "corpus"}})["kinds"]


# ---- the background rule ----------------------------------------------------------------------

def _bg(sources, texts, text="Inspections reached 1,234 in 2025.", **kw):
    s = snap([claim("C1", text, sources=[x["id"] for x in sources], **kw)], sources)
    return one(S.assess(s, {}, reader=R(texts)), "C1")


def test_background_two_independent_origins_establish():
    a = _bg([source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r", basis="survey")],
            {"A1": "In 2025 inspections reached 1,234.", "A2": "1,234 inspections"})
    assert (a.way, a.standing, a.rule) == ("standard", "established", "background.v2")
    assert a.evidence["independent_origins"] == 2


def test_background_one_source_is_not_enough():
    a = _bg([source("A1", url="https://one.gov/r")], {"A1": "In 2025 inspections reached 1,234."})
    assert a.way == "default" and a.standing == "probable"
    assert check(a, "independent-origins").passed is False


def test_background_same_issuer_counts_once():
    a = _bg([source("A1", url="https://data.agency.gov/a"), source("A2", url="https://www.agency.gov/b")],
            {"A1": "2025: 1,234", "A2": "2025: 1,234"})
    assert a.way == "default" and a.evidence["independent_origins"] == 1
    assert "counted once" in check(a, "independent-origins").detail


def test_background_grade_c_and_derivative_sources_do_not_count():
    a = _bg([source("A1", url="https://one.gov/r", independence="self-reported"),
             source("A2", url="https://two.org/r", independence="derivative")],
            {"A1": "2025 1,234", "A2": "2025 1,234"})
    assert a.evidence["independent_origins"] == 0 and a.standing == "not established"


def test_background_figures_must_be_in_a_held_copy():
    a = _bg([source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")],
            {"A1": "In 2025 inspections reached 1,243.", "A2": "1,243"})
    assert a.way == "default" and check(a, "figures-in-sources").passed is False
    unread = _bg([source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")], {})
    assert unread.way == "default" and check(unread, "figures-in-sources").passed is None


def test_background_passage_from_a_grade_a_primary_establishes():
    s = snap([claim("C1", "Ports must average more than 97 percent uptime.", sources=["A1"])],
             [source("A1", basis="official-record")])
    story = {"passages": {"passages": [{"claim": "C1", "source": "A1", "text": "shall average greater than 97 percent uptime per port"}]}}
    a = one(S.assess(s, story, reader=R({"A1": "Each port shall average greater than 97 percent uptime per port, annually."})), "C1")
    assert (a.way, a.standing) == ("standard", "established")
    assert check(a, "primary-passage").passed is True


def test_background_recorded_contrary_evidence_contests_it():
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    texts = {"A1": "2025 1,234", "A2": "2025 1,234"}
    failed = {"probe": "substance", "result": "failed", "error": "x", "by": "agent:x", "at": "2026-01-01"}
    a = _bg(srcs, texts, tests=[failed])
    assert (a.way, a.standing, a.why_code) == ("exception", "contested", "contrary-evidence")
    for kw in ({"exposure": "refuted"}, {"stances": [{"stance": "rejecting", "holder": "notebook"}]},
               {"rivals": [{"claim": "C9"}]}):
        assert _bg(srcs, texts, **kw).standing == "contested"


# ---- the document rule ------------------------------------------------------------------------

HELD = "2026-27 Budget Summary\nGeneral Fund Grand Total 48,212,660 51,377,940 52,604,185\nOther\n"


def _doc(passages, *, about=True, text="The district budget lists general fund spending of $52,604,185.", held=HELD, src=None):
    src = src or source("A9", independence="self-reported")
    c = claim("C2", text, about=["A9"]) if about else claim("C2", text, sources=["A9"])
    story = {"passages": {"passages": [{"claim": "C2", "source": "A9", "text": p} for p in passages]}}
    return one(S.assess(snap([c], [src]), story, reader=R({"A9": held} if held else {})), "C2")


def test_document_matching_passage_establishes():
    a = _doc(["General Fund Grand Total 48,212,660 51,377,940 52,604,185"])
    assert (a.way, a.standing, a.rule) == ("standard", "established", "document.v2")


def test_document_passage_that_is_not_in_the_held_copy_is_contested():
    a = _doc(["General Fund Grand Total 48,212,660 51,377,940 173,944,430"])
    assert (a.way, a.standing, a.why_code) == ("exception", "contested", "document-check-failed")


def test_document_without_a_passage_waits_for_the_agent():
    a = _doc([])
    assert a.way == "default" and a.standing == "probable"
    assert a.next.startswith("agent: record the passage")


def test_document_cited_as_evidence_is_not_settled_by_the_document_rule():
    a = _doc(["General Fund Grand Total 48,212,660 51,377,940 52,604,185"], about=False)
    assert a.way == "default" and check(a, "subject-citation").passed is False
    assert "--about" in a.next


def test_document_passage_must_carry_the_figures():
    a = _doc(["2026-27 Budget Summary General Fund Grand Total"], text="The district budget lists general fund spending of $52,604,185.")
    assert a.way == "default" and check(a, "figures-in-passage").passed is False


def test_document_passage_must_be_relevant():
    a = _doc(["Other line of the budget with nothing in it"], text="The district budget lists spending; it is a plan.",
             held="Other line of the budget with nothing in it\n")
    assert check(a, "passage-relevant").passed is False and a.way == "default"


def test_document_needs_a_readable_held_copy():
    assert check(_doc(["x y z a b c"], held=None), "held-copy").passed is False
    thin = _doc(["General Fund Grand Total 48,212,660 51,377,940 52,604,185"],
                src=source("A9", independence="self-reported", fidelity="thin"))
    assert thin.way != "standard" and check(thin, "held-copy").passed is False


# ---- the number rule --------------------------------------------------------------------------

def _num(spec, value="9.4"):
    c = claim("C3", f"The rate is {value} percent in the cohort.", sources=["F1"], value=value)
    story = {"derivations": {"derivations": {"C3": spec}}}
    return one(S.assess(snap([c], [source("F1", kind="dataset")], kind="data-investigation"), story), "C3")


def test_number_reproduced_from_pinned_data_establishes():
    a = _num({"from": "dataset:places", "op": "median", "recomputed": 9.43, "pin": "sha256:abc", "rows": 587, "used": 587})
    assert (a.way, a.standing, a.rule) == ("standard", "established", "number.v1")


def test_number_that_does_not_reproduce_is_an_exception():
    a = _num({"from": "dataset:places", "op": "median", "recomputed": 9.5, "pin": "sha256:abc", "rows": 587, "used": 587})
    assert (a.way, a.standing, a.why_code) == ("exception", "contested", "number-check-failed")


def test_number_needs_pinned_data_and_a_derivation():
    assert _num({"from": "dataset:places", "op": "median", "recomputed": 9.4, "rows": 3, "used": 3}).way == "default"
    assert _num({"from": "figure:fig1", "op": "median", "recomputed": 9.4, "rows": 3, "used": 3}).way == "standard"
    c = claim("C3", "The cohort median is 9.4 percent.", sources=["F1"], value="9.4")
    a = one(S.assess(snap([c], [source("F1", kind="dataset")]), {}), "C3")
    assert a.way == "default" and a.standing == "not established" and "derivation" in a.next


# ---- the quotation rule -----------------------------------------------------------------------

def _quote(held, kind=None, basis="official-record"):
    c = claim("C4", "The plan says “no school will close before June 2027” in its summary.", about=["A1"])
    s = snap([c], [source("A1", independence="self-reported", kind=kind, basis=basis)])
    story = {"passages": {"passages": [{"claim": "C4", "source": "A1", "text": "No school will close before June 2027, the plan says."}]}}
    return one(S.assess(s, story, reader=R({"A1": held} if held else {})), "C4")


def test_quotation_matching_the_held_copy_establishes():
    a = _quote("Summary. No school will close before June 2027, the plan says.")
    assert a.way == "standard" and "quotation.v1" in a.rule


def test_quotation_that_differs_is_contested():
    a = _quote("Summary. No school will be closed before June 2027, the plan says.")
    assert a.way == "exception" and a.standing == "contested"


def test_quotation_from_speech_is_the_reporters():
    a = _quote(None, kind="interview")
    assert a.way == "person" and a.why_code == "interview-quotation"


# ---- the grade rule ---------------------------------------------------------------------------

def _src(s, claims=()):
    return one(S.assess(snap(list(claims), [s]), {}), s["id"])


def test_grade_that_follows_from_the_record_stands_by_standard():
    a = _src(source("A1"))
    assert (a.way, a.rule, a.grade) == ("standard", "grade.v1", "A")


def test_grade_drift_thin_capture_and_missing_bytes_are_exceptions():
    assert _src(source("A1", grade="A", independence="self-reported")).why_code == "rubric-check-failed"
    assert _src(source("A1", fidelity="thin")).why_code == "rubric-check-failed"
    assert _src(source("A1", fidelity="thin", independence="self-reported")).way == "standard"  # thin, held at C
    nobytes = source("A1")
    nobytes["custody"] = {}
    assert _src(nobytes).why_code == "rubric-check-failed"


def test_ungraded_source_is_the_agents_next_move():
    s = source("A1", independence=None)
    s["support"] = {}
    a = _src(s)
    assert a.grade == "?" and a.way == "default" and a.next.startswith("agent: grade")


def test_sole_support_of_a_load_bearing_claim_is_an_exception():
    a = _src(source("A1"), [claim("C1", "Ports grew.", sources=["A1"], load_bearing=True)])
    assert a.way == "exception" and a.why_code == "sole-support-load-bearing"


def test_a_source_graded_by_a_person_is_the_persons():
    s = snap([], [source("A1")])
    a = one(S.assess(s, {"flip_events": [{"op": "source.grade", "id": "A1", "actor": "human:editor", "ts": "2026-11-01"}]}), "A1")
    assert a.way == "person" and a.rule is None


# ---- what is always a person's ----------------------------------------------------------------

def _settles(text, **kw):
    """A claim that the background rule would settle, but for what its words or flags say."""
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    held = {"A1": "2025 1,234", "A2": "2025 1,234"}
    s = snap([claim("C1", text, sources=["A1", "A2"], **kw)], srcs)
    return one(S.assess(s, kw.pop("story", {}) if "story" in kw else {}, reader=R(held)), "C1")


def test_adverse_claims_go_to_a_person():
    a = _settles("Acme Corp illegally overcharged 1,234 customers in 2025.")
    assert (a.way, a.why_code, a.adverse) == ("person", "adverse", "adverse")
    assert a.standing == "probable" and any("but a person must read it" in r for r in a.reasons)


def test_cannot_tell_goes_to_a_person():
    a = _settles("The Acme Board failed 1,234 inspections in 2025.")
    assert (a.way, a.why_code, a.adverse) == ("person", "adverse-cannot-tell", "cannot-tell")


def test_unfavourable_words_about_no_one_are_not_adverse():
    a = _settles("Charging sessions failed 1,234 times in 2025 across the sample.")
    assert a.adverse == "not-adverse" and a.way == "standard"


def test_a_documents_own_words_about_its_issuer_are_not_adverse_on_weak_words():
    r, _ = S.adverse_reading(claim("C1", "NAFSD May 12 2026 budget projects its balance falling to $1,138,245."))
    assert r == "not-adverse"
    r, _ = S.adverse_reading(claim("C1", "NAFSD budget projects that the Acme Corp contract failed audit."))
    assert r == "cannot-tell"


def test_commission_parties_are_read_as_adverse_on_weak_words():
    r, why = S.adverse_reading(claim("C1", "Smith's office missed 1,234 deadlines in 2025."), parties=["Smith"])
    assert r == "adverse" and "commission" in why


def test_absence_claims_go_to_a_person():
    a = _settles("No inspection records exist for 1,234 sites in 2025.")
    assert a.way == "person" and a.why_code == "absence"
    s = snap([claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"])],
             [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")])
    rec = one(S.assess(s, {}, reader=R({"A1": "2025 1,234", "A2": "2025 1,234"}, {"C1": {"absence": {"scope": "corpus"}}})), "C1")
    assert rec.way == "person" and rec.why_code == "absence"


def test_a_caveat_is_not_an_absence():
    a = _settles("Inspections reached 1,234 in 2025; this does not establish compliance.")
    assert a.way == "standard" and "absence" not in a.kinds
    assert any("limits itself" in x for x in a.assumes)


def test_load_bearing_claims_go_to_a_person_and_say_why():
    flag = _settles("Inspections reached 1,234 in 2025.", load_bearing=True)
    assert flag.way == "person" and flag.load_bearing == ("flip records it as load-bearing",)
    s = snap([claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"])],
             [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")],
             questions=[{"id": "Q1", "answer": "Yes [C1]."}])
    held = R({"A1": "2025 1,234", "A2": "2025 1,234"})
    a = one(S.assess(s, {}, reader=held), "C1")
    assert a.way == "person" and a.load_bearing == ("the recorded answer to Q1 cites it",)
    s["questions"] = []
    story = {"outline": {"projections": [{"id": "P1", "beats": [{"id": "B1", "claims": ["C1"]}, {"id": "B2", "claims": []}]}]}}
    b = one(S.assess(s, story, reader=held), "C1")
    assert b.way == "person" and b.load_bearing == ("P1 leads with it (B1)",)
    assert one(S.assess(s, {"outline": {"projections": [{"id": "P1", "beats": [{"id": "B1", "claims": []},
               {"id": "B2", "claims": ["C1"]}]}]}}, reader=held), "C1").way == "standard"


# ---- people's rulings and audits -------------------------------------------------------------

def test_a_persons_status_ruling_is_the_persons():
    s = snap([claim("C1", "Ports grew.", sources=["A1"], status="verified")], [source("A1")])
    ev = [{"op": "claim.status", "id": "C1", "to": "verified", "actor": "human:reporter", "ts": "2026-11-18T03:17:44Z"}]
    a = one(S.assess(s, {"flip_events": ev}), "C1")
    assert (a.way, a.standing, a.awaiting) == ("person", "established", False)
    agent = one(S.assess(s, {"flip_events": [{**ev[0], "actor": "agent:x"}]}), "C1")
    assert agent.way == "exception" and agent.why_code == "verified-without-basis"


def test_contrary_evidence_after_a_ruling_reopens_it():
    failed = {"probe": "attribution", "result": "failed", "at": "2026-12-01", "by": "agent:x", "error": "e"}
    s = snap([claim("C1", "Ports grew.", sources=["A1"], status="verified", tests=[failed])], [source("A1")])
    ev = [{"op": "claim.status", "id": "C1", "to": "verified", "actor": "human:reporter", "ts": "2026-11-18"}]
    a = one(S.assess(s, {"flip_events": ev}), "C1")
    assert a.way == "exception" and a.why_code == "contrary-since-ruling" and a.standing == "contested"


def test_audits_turn_standard_into_sample_or_reopen_it():
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    s = snap([claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"])], srcs)
    held = R({"A1": "2025 1,234", "A2": "2025 1,234"})
    digest = S.effective(S.DEFAULT_STANDARDS, None)["digest"]
    row = {"act": "audit", "item": "C1", "rule": "background.v2", "standards": {"digest": digest}, "by": "human:ed", "at": "2026-11-20"}
    assert one(S.assess(s, {"settlements": [{**row, "result": "agree"}]}, reader=held), "C1").way == "sample"
    d = one(S.assess(s, {"settlements": [{**row, "result": "disagree", "note": "passage is about 2024"}]}, reader=held), "C1")
    assert (d.way, d.why_code, d.standing) == ("exception", "audit-disagreed", "not established")
    # an audit of another version of the standards does not carry over
    old = {**row, "result": "agree", "standards": {"digest": "older"}}
    assert one(S.assess(s, {"settlements": [old]}, reader=held), "C1").way == "standard"


# ---- origins ----------------------------------------------------------------------------------

def test_origin_grouping_is_conservative():
    srcs = [
        source("A1", url="https://www.news.com/story", sha="same"),
        source("A2", url="https://other.org/x", sha="same"),                                   # same bytes
        source("A3", url="https://web.archive.org/web/20250101000000/https://site.net/p/"),
        source("A4", url="http://site.net/p?utm_source=x"),                                   # same page, archived
        source("A5", url="https://github.com/alpha/one"), source("A6", url="https://github.com/beta/two"),
        source("A7", url="https://wire.org/a", notes="Wire copy of A8 run unchanged"), source("A8", url="https://press.net/b"),
        source("A9", url="https://arxiv.org/abs/1"), source("A10", url="https://arxiv.org/abs/2"),
    ]
    o = S.origins(srcs)
    assert o["A1"]["origin"] == o["A2"]["origin"]
    assert o["A3"]["origin"] == o["A4"]["origin"]
    assert o["A5"]["origin"] != o["A6"]["origin"]          # different owners on one platform
    assert o["A7"]["origin"] == o["A8"]["origin"]          # the record names its original
    assert o["A9"]["origin"] != o["A10"]["origin"]         # different papers on one archive
    assert S.canonical_url("https://web.archive.org/web/2025id_/https://www.Site.net/p/?utm_x=1#f") == "site.net/p"
