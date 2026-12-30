"""Properties that must hold for every input: model opinions only route; adverse and absence
claims are never established by a standard."""

import random

import pytest
from standards_helpers import NOTEBOOKS, claim, load, one, snap, source
from stringer.logic import standards as S

R = S.MappingReader
ORDER = {"not established": 0, "contested": 1, "probable": 2, "established": 3}


def _random_opinion(rng: random.Random):
    vocab = ["exception", "person", "standard", "established", "agree", "supports", "settle", "default", "sample", "hold",
             "all", "part", "none", "", None, 7]
    op = {}
    for key in rng.sample(["route", "why", "by", "score", "standing", "way", "settle", "established", "supports", "missing"],
                          rng.randint(0, 7)):
        op[key] = rng.choice([*vocab, rng.random(), {"route": "standard"}, ["established"]])
    return op if rng.random() < 0.8 else [op, {"route": rng.choice(vocab)}]


def _cases():
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    held = {"A1": "2025 1,234 General Fund Grand Total 48,212,660 51,377,940 52,604,185",
            "A2": "2025 1,234"}
    claims = [
        claim("C1", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"]),                  # standard
        claim("C2", "Inspections reached 1,234 in 2025.", sources=["A1"]),                        # default
        claim("C3", "Acme Corp illegally hid 1,234 inspections in 2025.", sources=["A1", "A2"]),  # adverse
        claim("C4", "No inspection records exist for 2025.", sources=["A1", "A2"]),               # absence
        claim("C5", "The budget lists $52,604,185.", about=["A1"]),                              # document
        claim("C6", "Inspections reached 1,234 in 2025.", sources=["A1", "A2"], exposure="refuted"),
    ]
    story = {"passages": {"passages": [{"claim": "C5", "source": "A1", "text": "General Fund Grand Total 48,212,660 51,377,940 52,604,185"}]}}
    yield snap(claims, srcs), story, R(held)
    for slug in NOTEBOOKS:
        snapshot, st, reader = load(slug)
        yield snapshot, st, reader


@pytest.mark.parametrize("seed", range(40))
def test_no_routing_input_can_raise_a_standing_or_settle_anything(seed):
    rng = random.Random(seed)
    for snapshot, story, reader in _cases():
        base = {a.item: a for a in S.assess(snapshot, story, reader=reader)}
        routing = {item: _random_opinion(rng) for item in base if rng.random() < 0.7}
        routing["NOT-AN-ITEM"] = {"route": "standard"}
        routed = S.assess(snapshot, story, reader=reader, routing=routing)
        for a in routed:
            b = base[a.item]
            if a.standing is not None:
                assert ORDER[a.standing] <= ORDER[b.standing], (a.item, b.standing, a.standing, routing.get(a.item))
                if a.standing == "established":
                    assert b.standing == "established" and a.way == b.way
            # routing never makes something settled that was not, and never takes it from a person
            if a.way in ("standard", "sample"):
                assert b.way == a.way
            if b.way in ("person", "exception"):
                assert a.way == b.way
            # a reading that says the passage carries all of the claim changes nothing
            if all(isinstance(o, dict) and o.get("route") in ("agree", "all") for o in
                   (routing.get(a.item) if isinstance(routing.get(a.item), list) else [routing.get(a.item) or {"route": "agree"}])):
                assert (a.way, a.standing) == (b.way, b.standing)


def test_routing_can_send_a_settled_claim_to_a_person():
    snapshot, story, reader = next(_cases())
    a = one(S.assess(snapshot, story, reader=reader, routing={"C1": {"route": "exception", "by": "model:entail", "why": "passage may be about 2024"}}), "C1")
    assert a.way == "exception" and a.why_code == "routed" and a.standing == "probable" and a.awaiting
    assert a.routed_by[0]["by"] == "model:entail"


ADVERSE = ["Acme Corp fraudulently reported 1,234 inspections in 2025.",
           "The Board of Health concealed 1,234 inspections in 2025.",
           "Dr Jones was accused of faking 1,234 inspections in 2025.",
           "Mayor Smith's office failed 1,234 inspections in 2025."]
ABSENT = ["No records of the 1,234 inspections exist from 2025.",
          "There is no public dataset of the 1,234 inspections in 2025.",
          "The agency has not published the 1,234 inspections from 2025."]


@pytest.mark.parametrize("text", ADVERSE + ABSENT)
@pytest.mark.parametrize("commission", [None, {"standards": {"always_person": {"adverse": False, "absence": False, "adverse_cannot_tell": False}}}])
def test_adverse_and_absence_claims_are_never_established_by_a_standard(text, commission):
    srcs = [source("A1", url="https://one.gov/r"), source("A2", url="https://two.org/r")]
    held = R({"A1": "2025 1,234 inspections", "A2": "2025 1,234"})
    s = snap([claim("C1", text, sources=["A1", "A2"]), claim("C2", text, about=["A1"])], srcs)
    story = {"commission": commission} if commission else {}
    story["passages"] = {"passages": [{"claim": "C2", "source": "A1", "text": "2025 1,234 inspections"}]}
    for a in S.assess(s, story, reader=held):
        if a.item_type == "claim":
            assert a.way == "person" and a.standing != "established", (text, a.item, a.way, a.standing)
            settled = S.settlements([a], s)
            assert not any(x.act == "settle" for x in settled)
