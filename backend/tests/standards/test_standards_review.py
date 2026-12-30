"""The exception queue, the sampled audit and its switching rules, escapes, the digest and the
overview."""

import pytest
from standards_helpers import claim, snap, source
from stringer.logic import review as V
from stringer.logic import standards as S

R = S.MappingReader


def _wide(n_lb=0, n_adverse=0, n_plain=0, n_absent=0):
    claims, srcs = [], [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    i = 0
    for kind, count in (("lb", n_lb), ("adverse", n_adverse), ("plain", n_plain), ("absent", n_absent)):
        for _ in range(count):
            i += 1
            text = {"lb": "Inspections reached 1,234 in 2025.", "adverse": "Acme Corp illegally hid 1,234 inspections in 2025.",
                    "plain": "Inspections reached 1,234 in 2025.", "absent": "No records of 1,234 inspections exist from 2025."}[kind]
            claims.append(claim(f"C{i}", text, sources=["A1", "A2"], load_bearing=kind == "lb"))
    return snap(claims, srcs), R({"A1": "2025 1,234", "A2": "2025 1,234"})


# ---- the queue --------------------------------------------------------------------------------

def test_queue_ranks_adverse_then_load_bearing_then_reach():
    s, reader = _wide(n_lb=2, n_adverse=1)
    s["claims"][1]["derives_from"] = []
    s["claims"].append(claim("C9", "Growth continued from 1,234 in 2025.", sources=["A1", "A2"], derives_from=["C2"]))
    q = V.queue(S.assess(s, {}, reader=reader))
    # adverse first (the claim, then the sources that decide it); then C2, which C9 rests on; then C1
    assert [a.item for a in q.items][:5] == ["C3", "A1", "A2", "C2", "C1"]
    assert {a.why_code for a in q.items[1:3]} == {"decides-adverse"}
    assert q.overflow == 0 and q.diagnosis == []


def test_queue_is_capped_and_says_why():
    s, reader = _wide(n_lb=9, n_absent=4, n_plain=5)
    q = V.queue(S.assess(s, {}, reader=reader))
    assert q.cap == 10 and len(q.items) == 10 and q.open == 13 and q.overflow == 3
    assert len(q.held_back) == 3
    summary, top = q.diagnosis[0], q.diagnosis[1]
    assert summary["cause"] == "summary" and "13 items wait" in summary["detail"]
    assert top["cause"] == "load-bearing" and top["count"] == 9
    assert "flip's flag" in top["detail"] and top["remedy"]


def test_queue_names_the_commission_part_producing_the_overflow():
    s, reader = _wide(n_plain=12)
    com = {"id": "story/commission.json", "standards": {"rules": {"background": {"min_independent_origins": 3}}, "thin_evidence": "exception"}}
    eff = S.effective(S.DEFAULT_STANDARDS, com)
    q = V.queue(S.assess(s, {"commission": com}, reader=reader), eff)
    parts = [d.get("part", "") for d in q.diagnosis]
    assert any("commission: rules.background.min_independent_origins = 3" in p for p in parts)
    assert q.overflow == 2


def test_queue_cap_comes_from_the_desk():
    s, reader = _wide(n_lb=4)
    std = {**S.DEFAULT_STANDARDS, "queue": {"cap": 3}}
    q = V.queue(S.assess(s, {}, std, reader=reader), std)
    assert len(q.items) == 3 and q.overflow == 1


# ---- the sample -------------------------------------------------------------------------------

def _settled(n=200):
    s, reader = _wide(n_plain=n)
    return [a for a in S.assess(s, {}, reader=reader) if a.item_type == "claim"]


def test_sample_is_reproducible_from_its_seed():
    pool = _settled()
    a = V.choose_sample(pool, seed="nb-1:2026-11-24")
    b = V.choose_sample(pool, seed="nb-1:2026-11-24")
    c = V.choose_sample(pool, seed="nb-1:2026-11-25")
    assert a == b and [x["item"] for x in a] != [x["item"] for x in c]
    assert 8 <= len(a) <= 35                       # about one in ten of 200
    assert all(x["u"] < x["rate"] for x in a) and all(x["seed"] == "nb-1:2026-11-24" for x in a)
    rows = V.sample_rows(a, "2026-11-24T00:00:00Z")
    assert rows[0]["act"] == "sampled" and rows[0]["seed"] == "nb-1:2026-11-24"


def test_sample_takes_a_minimum_per_pursuit_and_skips_what_is_waiting():
    pool = _settled(5)
    chosen = V.choose_sample(pool, seed="s")
    assert len(chosen) >= 3
    again = V.choose_sample(pool, seed="s", already=[x["item"] for x in chosen])
    assert not {x["item"] for x in again} & {x["item"] for x in chosen}


def test_sample_rate_follows_the_rules_state():
    pool = _settled(400)
    normal = V.choose_sample(pool, seed="x")
    tight = V.choose_sample(pool, seed="x", states={"background.v2": {"mode": "tightened"}})
    susp = V.choose_sample(pool, seed="x", states={"background.v2": {"mode": "suspended"}})
    assert len(normal) < len(tight) < len(susp) == 400
    assert {x["item"] for x in normal} <= {x["item"] for x in tight}  # same u, higher bar


def test_low_coverage_passages_are_sampled_harder():
    a = _settled(1)[0]
    a.evidence["passage_coverage"] = 0.1
    [x] = V.choose_sample([a], seed="s", standards={**S.DEFAULT_STANDARDS, "sample": {**S.DEFAULT_STANDARDS["sample"], "minimum": 1}})
    assert x["rate"] == 0.25 and x["stratum"] == "low passage coverage"


def test_rate_stays_within_floor_and_ceiling():
    std = {**S.DEFAULT_STANDARDS, "sample": {"rate": 0.01, "tightened": 2.0, "reduced": 0.0, "floor": 0.05}}
    assert V.rate({"mode": "normal"}, std) == 0.05
    assert V.rate({"mode": "reduced"}, std) == 0.05
    assert V.rate({"mode": "tightened"}, std) == 1.0
    assert V.rate({"mode": "suspended"}, std) == 1.0


# ---- switching rules --------------------------------------------------------------------------

def _run(results, start="normal"):
    st = {**V.initial_state("r.v1"), "mode": start}
    for r in results:
        st = V.next_state(st, r)
    return st


def test_normal_to_tightened_after_two_disagreements_in_five():
    assert _run(["agree", "disagree", "agree", "agree", "disagree"])["mode"] == "tightened"
    assert _run(["disagree", "agree", "agree", "agree", "agree", "agree", "disagree"])["mode"] == "normal"


def test_tightened_back_to_normal_after_five_agreements():
    st = _run(["agree"] * 4, start="tightened")
    assert st["mode"] == "tightened"
    assert V.next_state(st, "agree")["mode"] == "normal"


def test_normal_to_reduced_after_ten_agreements_and_back_on_one_disagreement():
    st = _run(["agree"] * 10)
    assert st["mode"] == "reduced"
    assert V.next_state(st, "disagree")["mode"] == "normal"
    assert _run(["agree"] * 9)["mode"] == "normal"


def test_tightened_to_suspended_after_five_disagreements_and_it_stays():
    st = _run(["disagree", "agree"] * 4 + ["disagree"], start="tightened")
    assert st["mode"] == "suspended"
    assert _run(["agree"] * 20, start="suspended")["mode"] == "suspended"
    assert [s["to"] for s in _run(["disagree", "disagree"] + ["agree"] * 5 + ["agree"] * 10)["switches"]] == ["tightened", "normal", "reduced"]


def test_next_state_refuses_other_results():
    with pytest.raises(ValueError):
        V.next_state(V.initial_state("r.v1"), "maybe")


def test_a_suspended_rule_stops_settling():
    s, reader = _wide(n_plain=1)
    states = {"background.v2": {"mode": "suspended"}}
    std = V.with_suspensions(S.effective(S.DEFAULT_STANDARDS, None), states)
    assert std["rules"]["background"]["enabled"] is False and std["digest"] != S.digest_of(S.DEFAULT_STANDARDS)
    a = next(a for a in S.assess(s, {}, std, reader=reader) if a.item == "C1")
    assert a.way != "standard" and a.standing != "established"
    other_version = V.with_suspensions(S.effective(S.DEFAULT_STANDARDS, None), {"background.v1": {"mode": "suspended"}})
    assert other_version["rules"]["background"]["enabled"] is True


# ---- audits -----------------------------------------------------------------------------------

def _settlement():
    s, reader = _wide(n_plain=1)
    acts = S.settlements(S.assess(s, {}, reader=reader), s)
    return {**next(x.journal for x in acts if x.item == "C1" and x.journal), "at": "2026-11-20T00:00:00Z"}


def test_an_audit_is_a_persons_act():
    with pytest.raises(ValueError):
        V.record_audit(_settlement(), result="agree", by="agent:x", at="2026-11-21")
    with pytest.raises(ValueError):
        V.record_audit(_settlement(), result="fine", by="human:ed", at="2026-11-21")


def test_agreement_is_recorded_and_disagreement_reopens_and_counts_against_the_rule():
    st = _settlement()
    ok = V.record_audit(st, result="agree", by="human:ed", at="2026-11-21")
    assert [r["act"] for r in ok["rows"]] == ["audit"] and ok["actions"] == []
    bad = V.record_audit(st, result="disagree", by="human:ed", at="2026-11-22", note="the passage is a different year")
    assert [r["act"] for r in bad["rows"]] == ["audit", "reopen"]
    assert bad["rows"][1]["counts_against"] == "background.v2"
    assert bad["actions"] == st["undo"] and bad["actions"][0][4:7] == ["status", "C1", "asserted"]
    rec = V.rule_record([st, *ok["rows"], *bad["rows"]])["background.v2"]
    assert (rec["settled"], rec["audited"], rec["agreed"], rec["disagreed"], rec["error_rate"]) == (1, 2, 1, 1, 0.5)
    states = V.fold_states([*ok["rows"], *bad["rows"]])
    assert states["background.v2"]["results"] == ["agree", "disagree"]


# ---- escapes ----------------------------------------------------------------------------------

def test_an_escape_is_traced_to_the_rule_the_sample_and_the_audit():
    st = _settlement()
    sampled = {"act": "sampled", "item": "C1", "rule": st["rule"], "seed": "s", "at": "2026-11-20T01:00:00Z"}
    audit = V.record_audit(st, result="agree", by="human:ed", at="2026-11-21T00:00:00Z")["rows"]
    t = V.trace_escape({"item": "C1", "at": "2026-12-05T00:00:00Z", "by": "human:ed", "note": "wrong year"}, [st, sampled, *audit])
    assert t["way"] == "sample" and t["rule"] == "background.v2" and t["sampled"] and t["audit"]["result"] == "agree"
    assert "audited by human:ed, who agreed" in t["summary"]
    assert t["row"]["act"] == "escape" and t["row"]["rule"] == "background.v2"
    assert V.rule_record([st, *audit, t["row"]])["background.v2"]["escapes"] == 1


def test_an_escape_from_a_persons_ruling_or_from_nothing_says_so():
    person = {"act": "person", "item": "C2", "standing": "established", "by": "human:rep", "at": "2026-11-01", "reason": "read it"}
    t = V.trace_escape({"item": "C2", "at": "2026-12-01"}, [person])
    assert t["way"] == "person" and "human:rep" in t["summary"]
    none = V.trace_escape({"item": "C7", "at": "2026-12-01"}, [person])
    assert none["way"] == "unrecorded" and none["settled"] is None
    later = V.trace_escape({"item": "C2", "at": "2026-10-01"}, [person])   # settled after the correction
    assert later["way"] == "unrecorded"


# ---- the digest and the overview --------------------------------------------------------------

def test_digest_groups_by_way_and_rule_since_a_time():
    s, reader = _wide(n_plain=3, n_lb=1)
    assessments = S.assess(s, {}, reader=reader)
    acts = S.settlements(assessments, s)
    rows = [{**x.journal, "at": "2026-11-23T10:00:00Z"} for x in acts if x.journal]
    old = {**rows[0], "at": "2026-11-01T00:00:00Z", "id": "old"}
    dis = V.record_audit(rows[0], result="disagree", by="human:ed", at="2026-11-23T12:00:00Z")["rows"]
    d = V.digest([old, *rows, *dis], "2026-11-22T00:00:00Z", assessments=assessments)
    assert d["by_way"]["standard"]["background.v2"] == 3 and d["by_way"]["standard"]["grade.v1"] == 2
    assert d["total"] == 5 and d["reopened"] == ["C2"] and d["audits"] == {"agree": 0, "disagree": 1}
    assert d["glance"][0] == {"item": "C2", "why": "human:ed disagreed with background.v2"}
    assert len(d["glance"]) <= 5


def test_overview_gives_three_to_five_next_actions():
    s, reader = _wide(n_plain=2, n_adverse=1, n_lb=1)
    s["claims"].append(claim("C9", "The budget lists $52,604,185.", sources=["A1"]))
    out = V.overview(S.assess(s, {}, reader=reader), [{"text": "Nobody has asked the district for its audit", "refs": ["Q1"]}])
    assert {k["item"] for k in out["know"]} == {"C3", "C4"}
    assert any(u.get("gap") for u in out["unknown"]) and any(u.get("item") == "C9" for u in out["unknown"])
    assert 3 <= len(out["next"]) <= 5
    assert out["next"][0]["who"] == "person" and out["next"][0]["refs"] == ["C2"]
    assert any(n["who"] == "agent" and "C9" in n["refs"] for n in out["next"])
    assert any(n["text"].startswith("Close a gap") for n in out["next"])


def test_overview_says_when_there_is_little_to_do():
    s, reader = _wide(n_plain=1)
    out = V.overview(S.assess(s, {}, reader=reader))
    assert len(out["next"]) < 3 and "Fewer than three" in out["note"]


def test_a_gap_is_never_split_as_if_its_refs_were_claims():
    # one claim and one gap with several refs: too few actions, and the gap's refs are not claims
    s, reader = _wide(n_plain=1)
    out = V.overview(S.assess(s, {}, reader=reader), [{"text": "C1 rests on a source only the agent read", "refs": ["C1", "A4", "Q1"]}])
    gap = next(n for n in out["next"] if n["text"].startswith("Close a gap"))
    assert gap["refs"] == ["C1", "A4", "Q1"] and gap["gap"] is True
