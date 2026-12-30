"""Choosing the kind of work."""
import json

from recorded import recorded
from stringer.kind import by_rules, choose_kind, prompt, schema

KINDS = [{"id": i, "summary": i} for i in ["data-investigation", "decision-packet", "forward-set", "ledger", "lit-review", "pursuit", "scout"]]


async def test_the_agent_picks_when_it_answers_in_shape():
    async def ask(p, s):
        return json.dumps({"kind": "lit-review", "why": "You are asking what studies have found."})
    got = await choose_kind("What does the research say about four-day weeks?", KINDS, ask)
    assert got == {"kind": "lit-review", "why": "You are asking what studies have found.", "by": "agent"}


async def test_falls_back_to_rules_when_the_agent_fails_or_names_a_kind_that_does_not_exist():
    q = "Should we switch the newsroom to a new CMS?"

    async def fails(p, s):
        raise RuntimeError("no agent")

    async def nonsense(p, s):
        return json.dumps({"kind": "nonsense", "why": "x"})

    assert (await choose_kind(q, KINDS, fails))["kind"] == "decision-packet"
    bad = await choose_kind(q, KINDS, nonsense)
    assert bad["kind"] == "decision-packet"
    assert bad["by"] == "rules"
    assert (await choose_kind(q, KINDS, None))["by"] == "rules"  # no agent at all


def test_rules_wording_then_pursuit_by_default():
    assert by_rules("Will the city finish replacing lead pipes by 2030?", KINDS)["kind"] == "forward-set"
    assert by_rules("What do studies show about school phone bans?", KINDS)["kind"] == "lit-review"
    assert by_rules("Did the programme reach the neighbourhoods it promised?", KINDS)["kind"] == "pursuit"
    assert by_rules("anything", [{"id": "ledger"}])["kind"] == "ledger"


QUESTIONS = [
    "Will the city finish replacing lead pipes by 2030?", "Will it rain by next week?", "What are the ODDS of a strike?",
    "What do studies show about school phone bans?", "META-ANALYSIS of sleep", "Which vendor should we pick?",
    "Is there a story in the school budget?", "Analyse the spreadsheet of permits", "the dataset shows nothing",
    "predictable outcomes", "Did the programme reach the neighbourhoods it promised?", "  spaced  out\tquestion  ",
]


def test_rules_and_prompt_give_what_was_recorded():
    kinds = [*KINDS, {"id": "engagement", "summary": "Client\n  work,  confidential", "aka": ["client", "brief"]}]
    want = recorded("kind")
    assert [by_rules(q, kinds) for q in QUESTIONS] == want["rules"]
    assert [prompt(q, kinds) for q in QUESTIONS] == want["prompts"]
    assert schema(kinds) == want["schema"]
    assert by_rules("x", []) == want["none"]
