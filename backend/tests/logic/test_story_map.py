"""stringer.logic.story_map."""

from __future__ import annotations

import re
from typing import Any

from stringer.logic.story_map import ROUTES, build_map, gap_prompt, to_mermaid, to_tg, walk

PERSON = [{"actor": "human:ana", "ts": "2026-01-02T00:00:00Z"}]
AGENT = [{"actor": "agent:stringer", "ts": "2026-01-02T00:00:00Z"}]


def source(id: str, grade: str = "B", read_by: list[dict[str, str]] | None = None, **extra: Any) -> dict[str, Any]:
    return {"id": id, "title": f"Source {id}", "grade": grade, "read_by": PERSON if read_by is None else read_by, "cited_by": [], **extra}


def claim(id: str, status: str, sources: list[str], **extra: Any) -> dict[str, Any]:
    return {"id": id, "text": f"Claim {id}", "status": status, "load_bearing": False, "sources": sources, "about": [], "citations": [{"ref": r, "role": "evidence"} for r in sources], "corroboration": len(sources), "value": None, "unit": None, "stances": [], "rivals": [], "tests": [], "verified": [], "derives_from": [], **extra}


def question(id: str, status: str, evidence: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    return {"id": id, "text": f"Question {id}?", "status": status, "evidence": evidence or [], "reopen_when": [], **extra}


def note(sources: list[str], text: str = "A note.") -> dict[str, Any]:
    return {"date": "2026-01-02", "text": text, "answers": None, "zero_yield": None, "sources": sources}


def snap(**over: Any) -> dict[str, Any]:
    return {
        "notebook": {"slug": "nb", "title": "NB", "kind": "pursuit", "status": "active"},
        "sources": [source("A1"), source("A2"), source("A3", "?", []), source("A4", "C", AGENT), source("A9")],
        "claims": [claim("C1", "verified", ["A1", "A2"]), claim("C2", "asserted", ["A3"]), claim("C3", "retracted", ["A1"]), claim("C4", "verified", ["A4"])],
        "questions": [question("Q1", "open", [note(["A1", "A3"])]), question("Q2", "open")],
        "decisions": [],
        "answers": {},
        "opened": {},
        **over,
    }


def by_type(m: dict[str, Any], type: str) -> list[dict[str, Any]]:
    return [g for g in m["gaps"] if g["type"] == type]


def node(m: dict[str, Any], id: str) -> dict[str, Any]:
    return next(n for n in m["nodes"] if n["id"] == id)


STORY = {
    "readerQuestions": [
        {"id": "RQ1", "audience": "AU1", "text": "Is it true?", "claims": ["C1"]},
        {"id": "RQ2", "audience": "AU1", "text": "Who pays?", "question": "Q1", "claims": ["C2"]},
        {"id": "RQ3", "audience": "AU1", "text": "When does it start?", "question": "Q2"},
        {"id": "RQ4", "audience": "AU1", "text": "Why now?"},
    ],
    "projections": [
        {"id": "P1", "audience": "AU1", "form": "answer", "title": "Short answer", "state": "outlined", "beats": [
            {"id": "B1", "function": "answer", "says": "It is true.", "reader_questions": ["RQ1"], "claims": ["C1"], "figure": "chart"},
            {"id": "B2", "function": "basis", "says": "Who pays.", "reader_questions": ["RQ2"], "claims": ["C2", "C3"]},
            {"id": "B3", "function": "limits", "says": "What is not known.", "reader_questions": [], "claims": []},
        ]},
    ],
}
FIGURES = [{"id": "chart", "title": "A chart", "sources": ["A1", "A2"]}]


def test_from_flip_data_alone_the_map_links_questions_to_claims_to_sources() -> None:
    m = build_map({"snap": snap()})
    kinds = {n["id"]: n["kind"] for n in m["nodes"]}
    assert kinds["Q1"] == "question"
    assert kinds["C1"] == "claim"
    assert kinds["A1"] == "source"
    assert any(e["from"] == "C1" and e["to"] == "A1" and e["kind"] == "rests-on" for e in m["edges"])
    inferred = next(e for e in m["edges"] if e["from"] == "Q1" and e["to"] == "C2")
    assert inferred["kind"] == "shares"
    assert inferred["inferred"] is True
    # A1 and A3 are reached through claims, so the question is not also linked to them directly.
    assert not any(e["from"] == "Q1" and e["kind"] == "noted" for e in m["edges"])
    assert m["counts"]["readerQuestions"] == 0
    assert re.search(r"no reader questions or outline yet", m["standing"]["summary"])
    assert m["standing"]["unused"] == []


def test_a_question_that_names_a_claim_in_its_answer_is_linked_as_citing_it() -> None:
    s = snap(questions=[question("Q1", "answered", [note(["A9"])], answer="Yes, see [C4].")])
    m = build_map({"snap": s})
    assert any(e["from"] == "Q1" and e["to"] == "C4" and e["kind"] == "cites" for e in m["edges"])
    assert any(e["from"] == "Q1" and e["to"] == "A9" and e["kind"] == "noted" for e in m["edges"])
    assert node(m, "Q1")["standing"]["tone"] == "bank"


def test_claims_carry_their_standing_and_a_verified_claim_with_an_adverse_test_is_not_established() -> None:
    s = snap()
    s["claims"].append(claim("C5", "verified", ["A1"], exposure="refuted"))
    m = build_map({"snap": s})

    def st(id: str) -> dict[str, Any]:
        return node(m, id)["standing"]

    assert st("C1")["state"] == "established"
    assert st("C1")["tone"] == "bank"
    assert st("C2")["state"] == "in play"
    assert st("C3")["state"] == "set aside"
    assert st("C5")["state"] == "in play"
    assert re.search(r"refutes", st("C5")["label"])
    assert st("A3")["grade"] == "?"
    assert st("A3")["opened"] == "nobody"
    assert st("A4")["opened"] == "agent"
    assert st("A1")["opened"] == "person"
    assert m["counts"]["established"] == 2
    assert m["counts"]["setAside"] == 1


def test_the_reporter_having_opened_a_source_counts_as_a_person_opening_it() -> None:
    m = build_map({"snap": snap(opened={"A4": {"at": "x"}})})
    assert node(m, "A4")["standing"]["opened"] == "person"


def test_reader_questions_get_coverage_and_beats_are_ready_only_when_every_claim_is_established() -> None:
    m = build_map({"snap": snap(), "story": STORY, "figures": FIGURES})

    def st(id: str) -> dict[str, Any]:
        return node(m, id)["standing"]

    assert st("RQ1")["coverage"] == "answered"
    assert st("RQ2")["coverage"] == "unverified"
    assert st("RQ3")["coverage"] == "unanswered"
    assert st("P1/B1")["ready"] is True
    assert st("P1/B2")["ready"] is False
    assert st("P1/B3")["tone"] == "query"
    assert m["counts"]["ready"] == 1
    assert m["counts"]["answered"] == 1
    assert any(e["from"] == "P1/B1" and e["to"] == "fig:chart" and e["kind"] == "shown-by" for e in m["edges"])
    assert any(e["from"] == "fig:chart" and e["to"] == "A2" and e["kind"] == "draws-on" for e in m["edges"])
    assert any(e["from"] == "RQ2" and e["to"] == "Q1" and e["kind"] == "pursued-by" for e in m["edges"])


def test_gaps_are_typed_carry_their_ids_a_plain_statement_and_a_route() -> None:
    m = build_map({"snap": snap(), "story": STORY, "figures": FIGURES})
    beat = by_type(m, "beat-unestablished")
    assert [g["ids"] for g in beat] == [["P1/B2", "C3"], ["P1/B2", "C2"]]
    assert re.search(r"set aside \(retracted\)", beat[0]["text"])
    unanswered = by_type(m, "rq-unanswered")
    assert sorted(g["ids"][0] for g in unanswered) == ["RQ3", "RQ4"]
    assert re.search(r"pursued by Q2", next(g for g in unanswered if g["ids"][0] == "RQ3")["text"])
    assert re.search(r"Nothing in the notebook pursues", next(g for g in unanswered if g["ids"][0] == "RQ4")["text"])
    assert [g["ids"] for g in by_type(m, "rq-unverified")] == [["RQ2", "C2"]]
    # Q2 is open with no notes, and RQ3 depends on it.
    assert [g["ids"] for g in by_type(m, "question-no-evidence")] == [["Q2", "RQ3"]]
    for g in m["gaps"]:
        assert g["key"] and g["type"] and g["label"] and g["text"] and g["prompt"]
        assert g["route"] is None or g["route"] in ROUTES, g["key"]
        assert isinstance(g["rank"], int)
    assert [g["rank"] for g in m["gaps"]] == list(range(1, len(m["gaps"]) + 1))
    # The beat that cannot be drafted outranks everything else.
    assert m["gaps"][0]["type"] == "beat-unestablished"


def test_a_load_bearing_claim_on_one_source_or_on_sources_flip_does_not_count_as_independent_is_a_gap() -> None:
    s = snap(claims=[claim("C1", "verified", ["A1"], load_bearing=True), claim("C2", "asserted", ["A1", "A2"], load_bearing=True, corroboration=1), claim("C3", "asserted", [], load_bearing=True), claim("C4", "asserted", ["A9"])])
    g = by_type(build_map({"snap": s}), "single-source")
    assert [x["ids"][0] for x in g] == ["C1", "C2", "C3"]
    assert re.search(r"single source, A1", g[0]["text"])
    assert re.search(r"only one as independent", g[1]["text"])
    assert re.search(r"rests on no source", g[2]["text"])
    assert g[0]["route"] == "records"
    assert g[0]["also"] == ["interview"]


def test_a_claim_on_sources_nobody_opened_or_graded_is_a_gap_and_agent_only_reads_count_once_built_on() -> None:
    g = by_type(build_map({"snap": snap()}), "unchecked-sources")
    c2 = next(x for x in g if x["ids"][0] == "C2")
    assert re.search(r"nobody has opened A3", c2["text"])
    assert re.search(r"A3 is ungraded", c2["text"])
    c4 = next(x for x in g if x["ids"][0] == "C4")
    assert re.search(r"C4 is established, but only the agent has read A4", c4["text"])
    assert not any(x["ids"][0] == "C1" for x in g)
    assert not any(x["ids"][0] == "C3" for x in g), "set-aside claims are not worked"
    # An in-play claim nothing leans on is not flagged for agent-only reads.
    quiet = build_map({"snap": snap(claims=[claim("C7", "asserted", ["A4"])])})
    assert len(by_type(quiet, "unchecked-sources")) == 0


def test_a_number_with_no_recorded_derivation_or_test_is_a_gap_to_replicate() -> None:
    s = snap(claims=[claim("C1", "asserted", ["A1"], value="6.0", unit="percent"), claim("C2", "asserted", ["A1"], value="4", derives_from=["C1"]), claim("C3", "asserted", ["A1"], value="7", tests=[{"probe": "substance"}])])
    m = build_map({"snap": s})
    g = by_type(m, "underived-number")
    assert [x["ids"] for x in g] == [["C1"]]
    assert re.search(r"6\.0 percent", g[0]["text"])
    assert g[0]["route"] == "replicate"
    assert any(e["from"] == "C2" and e["to"] == "C1" and e["kind"] == "derives-from" for e in m["edges"])


def test_ids_the_records_name_but_the_notebook_does_not_hold_are_reported_not_drawn() -> None:
    s = snap(claims=[claim("C1", "asserted", ["A1", "A77"])])
    m = build_map({"snap": s, "story": {"readerQuestions": [{"id": "RQ1", "text": "x", "claims": ["C99"]}], "projections": [{"id": "P1", "beats": [{"id": "B1", "claims": [], "figure": "gone"}]}]}})
    g = by_type(m, "missing-record")
    assert sorted(x["ids"] for x in g) == [["C1", "A77"], ["P1/B1", "fig:gone"], ["RQ1", "C99"]]
    assert all(x["route"] is None for x in g)
    assert not any(e["to"] in ("A77", "C99") for e in m["edges"])
    assert re.search(r'figure "gone"', next(x for x in g if x["ids"][0] == "P1/B1")["text"])


def test_standing_lists_what_can_be_built_upon_the_established_claims_nothing_uses_and_uncited_sources() -> None:
    s = snap(claims=[claim("C1", "verified", ["A1"]), claim("C2", "verified", ["A2"]), claim("C5", "asserted", ["A2"], derives_from=["C2"])])
    m = build_map({"snap": s, "story": {"readerQuestions": [{"id": "RQ1", "text": "x", "claims": ["C1"]}], "projections": []}})
    est = {e["id"]: e for e in m["standing"]["established"]}
    assert est["C1"]["story"] == ["RQ1"]
    assert est["C2"]["usedBy"] == ["C5"]
    assert [u["id"] for u in m["standing"]["unused"]] == ["C2"]
    assert re.search(r"often the real story", m["standing"]["summary"])
    assert [u["id"] for u in m["standing"]["uncited"]] == ["A3", "A4", "A9"]


def test_an_empty_notebook_says_so() -> None:
    m = build_map({"snap": snap(sources=[], claims=[], questions=[])})
    assert len(m["nodes"]) == 0
    assert len(m["gaps"]) == 0
    assert re.search(r"no claims yet", m["standing"]["summary"])


def test_walk_follows_what_a_node_rests_on_and_what_depends_on_it() -> None:
    m = build_map({"snap": snap(), "story": STORY, "figures": FIGURES})
    up = walk(m["edges"], "P1/B1", "up")
    for id in ["RQ1", "C1", "A1", "A2", "fig:chart"]:
        assert id in up, id
    assert "C2" not in up
    down = walk(m["edges"], "A1", "down")
    for id in ["C1", "C3", "fig:chart", "P1/B1", "RQ1", "Q1"]:
        assert id in down, id
    assert "A1" not in down


def test_the_gap_prompt_asks_for_reporting_names_the_route_and_leaves_the_ruling_to_a_person() -> None:
    m = build_map({"snap": snap(), "story": STORY, "figures": FIGURES})
    g = next(x for x in m["gaps"] if x["type"] == "rq-unverified")
    p = gap_prompt(g)
    assert g["prompt"] == p
    assert re.search(r"\[RQ2\] \[C2\]", p)
    assert re.search(r"--route records", p)
    assert re.search(r"Do not verify, bank or set aside any claim", p)


def test_the_suggested_route_follows_the_claim_a_rival_is_tested_a_result_from_data_is_reproduced() -> None:
    s = snap(sources=[source("A1"), source("F1", "A", PERSON, kind="dataset")], claims=[claim("C1", "asserted", ["F1"]), claim("C2", "asserted", ["A1"], rivals=[{"id": "C3"}]), claim("C3", "asserted", ["A1"])])
    m = build_map({"snap": s, "story": {"readerQuestions": [{"id": "RQ1", "text": "a", "claims": ["C1"]}, {"id": "RQ2", "text": "b", "claims": ["C2"]}, {"id": "RQ3", "text": "c", "claims": ["C3"]}], "projections": []}})

    def route(rq: str) -> str:
        return next(g for g in m["gaps"] if g["type"] == "rq-unverified" and g["ids"][0] == rq)["route"]

    assert route("RQ1") == "replicate"
    assert route("RQ2") == "rival"
    assert route("RQ3") == "records"


def test_the_prompt_says_what_the_agent_can_do_toward_a_gap_only_a_person_can_close() -> None:
    m = build_map({"snap": snap()})
    g = next(x for x in m["gaps"] if x["type"] == "unchecked-sources")
    assert re.search(r"needs a person to open the sources", g["prompt"])
    assert re.search(r"quote the passage", g["prompt"])


def test_the_graph_export_has_stable_keys_groups_by_kind_and_survives_a_rebuild_unchanged() -> None:
    a = to_tg(build_map({"snap": snap(), "story": STORY, "figures": FIGURES}))
    b = to_tg(build_map({"snap": snap(), "story": STORY, "figures": FIGURES}))
    assert a == b
    assert a["tg"] == 1
    assert [g["key"] for g in a["groups"]] == ["stringer:kind:beat", "stringer:kind:figure", "stringer:kind:reader", "stringer:kind:question", "stringer:kind:claim", "stringer:kind:source"]
    c1 = next(n for n in a["nodes"] if n["key"] == "stringer:C1")
    assert c1["group"] == "stringer:kind:claim"
    assert c1["meta"]["refs"] == ["C1"]
    assert re.match(r"established\. Claim C1", c1["meta"]["detail"])
    assert next(n for n in a["nodes"] if n["key"] == "stringer:P1/B1")["meta"]["refs"] == ["P1", "B1"]
    keys = {n["key"] for n in a["nodes"]}
    for e in a["edges"]:
        assert e["from"] in keys and e["to"] in keys and e["key"] and e["label"]
    assert len({e["key"] for e in a["edges"]}) == len(a["edges"])


def test_the_mermaid_export_is_a_left_to_right_flowchart_with_one_subgraph_per_kind() -> None:
    text = to_mermaid(build_map({"snap": snap(), "story": STORY, "figures": FIGURES}))
    assert re.match(r"flowchart LR\n", text)
    assert re.search(r'subgraph k_reader\["Reader questions"\]', text)
    assert re.search(r"n_P1_B1 -->\|rests on\| n_C1", text)
    assert re.search(r'n_fig_chart\["chart: A chart"\]', text)
    assert re.search(r"class .*n_C1.* bank", text)
