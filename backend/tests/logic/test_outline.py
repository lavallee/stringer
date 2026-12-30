"""stringer.logic.outline."""

from __future__ import annotations

import re
from typing import Any

import pytest
from stringer.logic.outline import (
    assemble,
    beat_prompt,
    beat_readiness,
    check_draft,
    completeness,
    copy,
    critique,
    edit_beats,
    evidence,
    keep_quoted,
    model_critique_prompt,
    needs_for,
    new_projection,
    numbers_in,
    packet_for,
    publishability,
    quote_matches,
    read_proposal,
    sentences,
    sentences_of,
    settle,
    structure,
    track,
)
from stringer.logic.story import FORMS

# ---- the fixture ------------------------------------------------


def snap() -> dict[str, Any]:
    return {
        "notebook": {"slug": "nb", "title": "Chargers", "draft_versions": []},
        "sources": [
            {"id": "A1", "title": "Owner survey 2025", "grade": "B", "support": {"n": "7,428 owners", "vintage": "2025-06"}, "read_by": [{"actor": "human:ana", "ts": "2026-01-01T00:00:00Z"}]},
            {"id": "A2", "title": "Field study", "grade": "A", "support": {"n": "657 connectors"}, "read_by": []},
            {"id": "A3", "title": "Network press release", "grade": "C", "read_by": [{"actor": "agent:x", "ts": "2026-01-01T00:00:00Z"}]},
            {"id": "A4", "title": "Operator statement", "grade": "?", "read_by": []},
        ],
        "claims": [
            {"id": "C1", "text": "The failed-visit rate fell from 20% in 2023 to 14% in 2025.", "status": "verified", "sources": ["A1", "A2"], "about": [], "value": "20→14", "unit": "percent", "citations": [{"ref": "A1", "role": "evidence"}, {"ref": "T1§fix", "role": "evidence"}]},
            {"id": "C2", "text": "72.5% of 657 connectors delivered a charge.", "status": "verified", "sources": ["A2"], "about": []},
            {"id": "C3", "text": "The operator overstated its uptime.", "status": "verified", "sources": ["A3"], "about": ["A4"]},
            {"id": "C4", "text": "Most failures were payment errors.", "status": "asserted", "sources": ["A3"], "about": []},
            {"id": "C5", "text": "A retracted figure of 31%.", "status": "retracted", "sources": ["A1"], "about": []},
            {"id": "C6", "text": "Verified but contradicted by a test.", "status": "verified", "exposure": "refuted", "sources": ["A1"], "about": []},
        ],
        "questions": [
            {
                "id": "Q1", "text": "Did charging get more reliable?", "status": "open",
                "reporting": [
                    {"id": "R1", "route": "interview", "holder": "A site technician", "prompt": "What changed?", "test": "x", "steps": [{"kind": "reply", "text": "We fixed the chargers we could reach last year.", "attribution": "a technician who services sites in the region", "by": "human:ana", "at": "2026-01-02T00:00:00Z"}]},
                    {"id": "R2", "route": "response", "holder": "The operator", "prompt": "Your account of C3?", "test": "y", "steps": [{"kind": "asked", "text": "Sent by email", "by": "human:ana", "at": "2026-01-03T00:00:00Z"}]},
                ],
            },
        ],
        "decisions": [],
        "opened": {},
    }


def story() -> dict[str, Any]:
    return {
        "commission": {"question": "Is it better?", "harm": "Naming a small operator could hurt its staff."},
        "audiences": [{"id": "AU1", "name": "Drivers", "who": "people who drive an EV", "wants": "to know if they can rely on chargers", "loses_them": "jargon", "register": "plain", "knows": [], "lacks": ["what uptime means"], "believes_wrongly": ["Chargers are broken half the time"], "outcome": "plan trips", "form": "explainer"}],
        "readerQuestions": [
            {"id": "RQ1", "audience": "AU1", "text": "Will the charger work when I get there?"},
            {"id": "RQ2", "audience": "AU1", "text": "Who fixes broken chargers?"},
            {"id": "RQ3", "audience": "AU2", "text": "Someone else’s question"},
        ],
        "projections": [],
    }


def projection(**overrides: Any) -> dict[str, Any]:
    """An explainer for AU1 with its first two beats filled in."""
    return {
        "id": "P1", "audience": "AU1", "form": "explainer", "title": "Can you count on a public charger?", "state": "planned",
        "definitions": [{"term": "failed visit", "meaning": "a trip to a charger that ends without charging"}],
        "unknowns": ["Whether the 2026 figure holds"],
        "findings": [],
        "beats": [
            {"id": "B1", "function": "question", "says": "Drivers want to know if chargers work.", "reader_questions": ["RQ1"], "claims": [], "connective": True, "corrects": [], "draft": ""},
            {"id": "B2", "function": "short answer", "says": "They work more often than they did.", "reader_questions": ["RQ1"], "claims": ["C1"], "connective": False, "corrects": ["Chargers are broken half the time"], "draft": ""},
            {"id": "B3", "function": "how it works", "says": "Field tests measure it.", "reader_questions": [], "claims": ["C2", "C4"], "connective": False, "corrects": [], "draft": ""},
        ],
        **overrides,
    }


def kinds(r: dict[str, Any]) -> list[str]:
    return [f["kind"] for f in r["findings"]]


# ---- the outline ----------------------------------------------------------------------------


def test_a_new_projection_starts_with_one_beat_per_function_of_its_form_in_order() -> None:
    p = new_projection({"id": "P1", "audience": "AU1", "form": "explainer", "title": " Chargers "})
    assert [b["function"] for b in p["beats"]] == next(f for f in FORMS if f["id"] == "explainer")["order"]
    assert [b["id"] for b in p["beats"]] == ["B1", "B2", "B3", "B4", "B5"]
    assert p["state"] == "planned"
    assert p["title"] == "Chargers"
    assert new_projection({"id": "P2", "form": "alert"})["audience"] is None
    with pytest.raises(ValueError, match="Unknown form"):
        new_projection({"id": "P3", "form": "poem"})


def test_beats_are_added_removed_reordered_and_reworded_without_disturbing_the_others() -> None:
    p = projection()
    p = edit_beats(p, {"op": "add", "function": "what to watch", "after": "B1"})
    assert [b["id"] for b in p["beats"]] == ["B1", "B4", "B2", "B3"]
    p = edit_beats(p, {"op": "move", "beat": "B4", "by": 1})
    assert [b["id"] for b in p["beats"]] == ["B1", "B2", "B4", "B3"]
    p = edit_beats(p, {"op": "move", "beat": "B1", "by": -1})
    assert [b["id"] for b in p["beats"]] == ["B1", "B2", "B4", "B3"], "moving past the top does nothing"
    p = edit_beats(p, {"op": "move", "beat": "B3", "to": 0})
    assert p["beats"][0]["id"] == "B3"
    p = edit_beats(p, {"op": "update", "beat": "B4", "fields": {"says": "  Watch the 2026 data. ", "claims": ["C1", "C1", " C2 "], "figure": "map"}})
    b4 = next(b for b in p["beats"] if b["id"] == "B4")
    assert b4["says"] == "Watch the 2026 data."
    assert b4["claims"] == ["C1", "C2"]
    assert b4["figure"] == "map"
    p = edit_beats(p, {"op": "update", "beat": "B4", "fields": {"figure": ""}})
    assert "figure" not in next(b for b in p["beats"] if b["id"] == "B4")
    p = edit_beats(p, {"op": "remove", "beat": "B4"})
    assert not any(b["id"] == "B4" for b in p["beats"])
    p = edit_beats(p, {"op": "add", "function": "x"})
    assert p["beats"][-1]["id"] == "B4", "the next free id after a removal"
    with pytest.raises(ValueError, match="No beat B9"):
        edit_beats(p, {"op": "remove", "beat": "B9"})
    with pytest.raises(ValueError, match="Unknown beat edit"):
        edit_beats(p, {"op": "shuffle"})


# ---- readiness ------------------------------------------------------------------------------


def test_a_beat_is_ready_only_when_every_claim_it_rests_on_is_established() -> None:
    s = snap()
    assert beat_readiness({"claims": ["C1", "C2"]}, s)["state"] == "ready"
    held = beat_readiness({"claims": ["C1", "C4", "C5", "C6", "C9"]}, s)
    assert held["ready"] is False
    assert [h["id"] for h in held["held"]] == ["C4", "C5", "C6", "C9"]
    assert re.search(r"asserted, not verified", held["held"][0]["why"])
    assert re.search(r"set aside \(retracted\)", held["held"][1]["why"])
    assert re.search(r"refutes", held["held"][2]["why"])
    assert re.search(r"not in the notebook", held["held"][3]["why"])
    assert re.search(r"C4 \(asserted", held["note"])


def test_a_beat_with_no_claims_is_not_ready_unless_marked_connective_and_a_connective_beat_holds_no_claims() -> None:
    s = snap()
    assert beat_readiness({"claims": []}, s)["state"] == "empty"
    assert beat_readiness({"claims": [], "connective": True}, s)["state"] == "connective"
    assert beat_readiness({"claims": [], "connective": True}, s)["ready"] is True
    both = beat_readiness({"claims": ["C1"], "connective": True}, s)
    assert both["ready"] is False
    assert re.search(r"carries no facts", both["note"])


# ---- the packet -----------------------------------------------------------------------------


def test_the_packet_holds_the_established_claims_their_sources_values_quotations_brief_and_reader_questions() -> None:
    pk = packet_for(projection(), snap(), story(), {"passages": {"T1§fix": {"text": "Most of the broken ones just needed a reset."}}})
    assert [c["id"] for c in pk["claims"]] == ["C1", "C2"]
    c1 = pk["claims"][0]
    assert c1["value"] == "20→14"
    assert c1["unit"] == "percent"
    assert [[s["id"], s["grade"]] for s in c1["sources"]] == [["A1", "B"], ["A2", "A"]]
    assert c1["sources"][0]["values"]["n"] == "7,428 owners"
    assert c1["beats"] == ["B2"]
    assert pk["withheld"] == [{"id": "C4", "why": "asserted, not verified", "beats": ["B3"]}]
    assert not any(c["id"] == "C3" for c in pk["claims"]), "a verified claim no beat rests on stays out"
    assert [[q["ref"], q["kind"]] for q in pk["quotations"]] == [["R1", "reply"], ["T1§fix", "passage"]]
    assert pk["quotations"][0]["attribution"] == "a technician who services sites in the region"
    assert [q["id"] for q in pk["reader_questions"]] == ["RQ1", "RQ2"], "this audience’s questions only"
    assert pk["audience"]["name"] == "Drivers"
    assert [d["term"] for d in pk["definitions"]] == ["failed visit"]
    assert pk["unknowns"] == ["Whether the 2026 figure holds"]
    assert pk["unread_passages"] == []
    assert sorted(pk) == ["audience", "beats", "claims", "definitions", "projection", "quotations", "reader_questions", "unknowns", "unread_passages", "withheld"]


def test_a_pinned_passage_not_yet_read_is_listed_as_unread_not_quoted() -> None:
    pk = packet_for(projection(), snap(), story())
    assert pk["unread_passages"] == ["T1§fix"]
    assert not any(q["ref"] == "T1§fix" for q in pk["quotations"])


def test_with_no_audiences_a_projection_takes_the_reader_questions_its_beats_name() -> None:
    st = {**story(), "audiences": []}
    pk = packet_for(projection(audience=None), snap(), st)
    assert pk["audience"] is None
    assert [q["id"] for q in pk["reader_questions"]] == ["RQ1"]


# ---- reading prose --------------------------------------------------------------------------


def test_sentences_split_at_full_stops_but_not_at_initials_or_abbreviations() -> None:
    assert sentences("Quayside Research found it fell to 14%. [C1] Dr. Lee agreed [C2]. Is it better? Yes.") == ["Quayside Research found it fell to 14%. [C1]", "Dr. Lee agreed [C2].", "Is it better?", "Yes."]
    assert sentences("It held at 72.5% [C2].") == ["It held at 72.5% [C2]."]


def test_numbers_are_read_in_figures_with_thousands_separators_scales_and_small_number_words() -> None:
    values = [v for n in numbers_in("20% of 7,428 drivers, 1.2 million visits, six sites") for v in n["values"]]
    for v in ["20", "7428", "1.2", "1200000", "6"]:
        assert v in values, v
    assert [n["as"] for n in numbers_in("see C12 and v3")] == [], "ids and versions are not numbers"
    assert [n["values"] for n in numbers_in("fielded 2025-06")] == [["2025", "2025-06"]], "a date is one value; its month is not a loose 6"


def test_a_quotation_matches_word_for_word_and_an_ellipsis_may_join_pieces_in_order() -> None:
    said = "We fixed the chargers we could reach last year."
    assert quote_matches("we fixed the chargers", said)
    assert quote_matches("We fixed the chargers … last year", said)
    assert quote_matches("We fixed all the chargers", said) is False
    assert quote_matches("last year … we fixed", said) is False, "pieces out of order"


def test_an_assembled_manuscript_keeps_each_beat_recoverable_for_the_gate() -> None:
    p = projection()
    p["beats"][1]["draft"] = "Chargers fail less often [C1]."
    text = assemble(p)
    assert re.match(r"# Can you count on a public charger\?", text)
    assert [[s["beat"], s["text"]] for s in sentences_of(text) if s["kind"] == "prose"] == [["B2", "Chargers fail less often [C1]."]]


# ---- the gate -------------------------------------------------------------------------------


def gate(text: str, **opts: Any) -> dict[str, Any]:
    s = opts.get("snap") or snap()
    pk = packet_for(opts.get("projection") or projection(), s, story(), {"passages": opts.get("passages") or {}})
    return check_draft(text, pk, opts.get("later") or s, {"beat": opts.get("beat") or "B2"})


def test_a_draft_that_keeps_to_the_packet_passes() -> None:
    r = gate("The failed-visit rate fell from 20% in 2023 to 14% in 2025 [C1]. Among 657 connectors, 72.5% delivered a charge [C2]. One technician said they “fixed the chargers we could reach last year” [R1]. Will yours work?")
    assert r["findings"] == []
    assert r["pass"] is True
    assert r["checked"]["sentences"] == 4


def test_the_gate_catches_an_invented_number() -> None:
    r = gate("The failed-visit rate fell by six points, to 14% in 2025 [C1].")
    assert kinds(r) == ["invented-number"]
    assert re.search(r"six does not appear in C1", r["findings"][0]["message"])
    assert r["findings"][0]["quote"] == "The failed-visit rate fell by six points, to 14% in 2025 [C1]."
    assert r["pass"] is False


def test_a_number_must_come_from_the_claim_the_sentence_cites() -> None:
    assert kinds(gate("Only 72.5% of visits failed [C1].")) == ["invented-number"]
    assert kinds(gate("The survey asked 7,428 owners [C1].")) == [], "a source’s recorded value counts"


def test_the_gate_catches_an_altered_quotation_inline_or_as_a_block() -> None:
    assert kinds(gate("A technician said they “fixed every charger we could reach last year” [R1].")) == ["altered-quotation"]
    assert kinds(gate("> We fixed all the chargers in the region.")) == ["altered-quotation"]
    assert kinds(gate("> We fixed the chargers we could reach last year.")) == []
    assert kinds(gate("They called it “reliable” [C1].")) == [], "a quoted word or two is a term, not a quotation"


def test_a_pinned_passage_is_quotable_once_read_and_only_then() -> None:
    text = "A technician put it simply: “most of the broken ones just needed a reset” [T1§fix]."
    assert kinds(gate(text, passages={"T1§fix": {"text": "Most of the broken ones just needed a reset."}})) == []
    assert kinds(gate(text)) == ["outside-packet", "altered-quotation"]


def test_the_gate_catches_a_citation_to_a_claim_retracted_since_the_packet_was_made() -> None:
    later = snap()
    later["claims"][0] = {**later["claims"][0], "status": "retracted"}
    r = gate("The failed-visit rate fell from 20% in 2023 to 14% in 2025 [C1].", later=later)
    assert "not-established" in kinds(r)
    assert re.search(r"retracted", r["findings"][0]["message"])


def test_the_gate_catches_citations_outside_the_packet_set_aside_unknown_or_not_claims() -> None:
    assert kinds(gate("The operator overstated its uptime [C3].")) == ["outside-packet"]
    assert kinds(gate("Most failures were payment errors [C4].")) == ["not-established"]
    assert kinds(gate("A figure was retracted [C5].")) == ["not-established"]
    assert kinds(gate("Something [C99].")) == ["unknown-reference"]
    assert kinds(gate("The survey says so [A1].")) == ["not-a-claim"]


def test_the_gate_catches_an_uncited_sentence_in_a_beat_that_is_not_connective() -> None:
    r = gate("Chargers fail less often [C1]. Operators are investing heavily in repairs.")
    assert kinds(r) == ["uncited"]
    assert r["findings"][0]["quote"] == "Operators are investing heavily in repairs."
    assert kinds(gate("What does that mean for a driver?")) == [], "a question asserts nothing"


def test_a_connective_beat_may_carry_no_facts_figures_citations_or_quotations() -> None:
    assert kinds(gate("So what does a driver find at the plug?", beat="B1")) == []
    assert kinds(gate("Here is how that came about.", beat="B1")) == []
    assert kinds(gate("About 14% of visits fail.", beat="B1")) == ["connective-asserts"]
    assert kinds(gate("Visits fail less [C1].", beat="B1")) == ["connective-asserts"]


def test_a_number_in_a_heading_must_be_one_the_packet_states() -> None:
    p = projection(title="Failures fell to 9%")
    p["beats"][1]["draft"] = "Chargers fail less often [C1]."
    r = check_draft(assemble(p), packet_for(p, snap(), story()), snap())
    assert kinds(r) == ["invented-number"]


# ---- states ---------------------------------------------------------------------------------


def test_a_projection_moves_forward_only_when_its_condition_holds() -> None:
    p = projection()
    assert needs_for(p, "planned") == []
    p["beats"][2]["says"] = ""
    assert re.search(r"B3 needs one sentence", " ".join(needs_for(p, "outlined")))
    p["beats"][2]["says"] = "Field tests measure it."
    assert needs_for(p, "outlined") == []
    assert needs_for(p, "drafting") == []
    assert len(needs_for(p, "drafted")) == 3
    for b in p["beats"]:
        b["draft"] = "Text."
    assert needs_for(p, "drafted") == []
    assert re.search(r"not been checked", " ".join(needs_for(p, "verification")))
    assert re.search(r"found 2 problems", " ".join(needs_for(p, "verification", {"gate": {"pass": False, "findings": [{}, {}]}, "manuscriptCurrent": True})))
    assert re.search(r"Assemble", " ".join(needs_for(p, "verification", {"gate": {"pass": True, "findings": []}})))
    assert needs_for(p, "verification", {"gate": {"pass": True, "findings": []}, "manuscriptCurrent": True}) == []
    assert re.search(r"editor signs", " ".join(needs_for(p, "accepted", {"gate": {"pass": True, "findings": []}, "manuscriptCurrent": True})))
    assert re.search(r"not set from the outline", " ".join(needs_for(p, "released")))
    assert [t["state"] for t in track(p, {})] == ["planned", "outlined", "drafting", "drafted", "verification", "accepted"]


def test_an_edit_after_sign_off_voids_it_and_returns_the_projection_to_the_highest_state_it_still_meets() -> None:
    p = projection(state="accepted", signoff={"by": "human:ed", "at": "x", "version": "v1"})
    for b in p["beats"]:
        b["draft"] = "Text."
    s = settle(p)
    assert s["state"] == "drafted"
    assert "signoff" not in s
    p["beats"][0]["draft"] = ""
    assert settle(p)["state"] == "drafting", "a beat without text is still being drafted"
    p["beats"][0]["says"] = ""
    assert settle(p)["state"] == "planned"
    drafting = projection(state="drafting")
    assert settle(drafting) is drafting, "still meets its state, unchanged"


# ---- the critique ---------------------------------------------------------------------------


def ready() -> dict[str, Any]:
    p = projection()
    p["beats"][1]["draft"] = "The failed-visit rate fell from 20% in 2023 to 14% in 2025 [C1]."
    p["beats"][2] = {**p["beats"][2], "claims": ["C2"], "draft": "Among 657 connectors, 72.5% delivered a charge [C2]."}
    p["beats"][0]["draft"] = "Can you count on a charger?"
    return p


def test_the_critique_holds_every_higher_layer_while_truth_fails() -> None:
    p = ready()
    p["beats"][1]["draft"] += " Repairs doubled."
    r = critique(p, snap(), story())
    assert r["layers"][0]["id"] == "truth"
    assert r["layers"][0]["findings"]
    for layer in r["layers"][1:]:
        assert re.search(r"truth", layer["held"])
        assert layer["findings"] == []
    assert "score" not in r


def test_publishability_flags_an_unanswered_response_a_party_nobody_asked_and_a_recorded_harm() -> None:
    p = ready()
    p["beats"][2]["claims"] = ["C2", "C3"]
    s = snap()
    pk = packet_for(p, s, story())
    f = publishability(p, pk, s, story(), ["A second note."])
    assert [x["kind"] for x in f] == ["response-outstanding", "harm-note", "harm-note"]
    assert re.search(r"The operator \(R2 on Q1\)", f[0]["message"])
    unasked = snap()
    unasked["questions"][0]["reporting"] = [t for t in unasked["questions"][0]["reporting"] if t["route"] != "response"]
    assert [x["kind"] for x in publishability(p, packet_for(p, unasked, story()), unasked, {})] == ["no-response-sought"]
    answered = snap()
    answered["questions"][0]["reporting"][1]["steps"].append({"kind": "declined", "text": "No comment", "by": "human:ana", "at": "x"})
    assert [x["kind"] for x in publishability(p, packet_for(p, answered, story()), answered, {})] == [], "a refusal recorded is a response sought"


def test_evidence_flags_a_beat_on_a_single_source_sources_nobody_opened_and_weak_or_ungraded_ones() -> None:
    p = ready()
    s = snap()
    f = evidence(p, packet_for(p, s, story()), s)
    assert [[x["kind"], x.get("beat") or x["ids"][0]] for x in f] == [["single-source", "B3"], ["unopened", "A2"]]
    assert re.search(r"single source, A2", f[0]["message"])


def test_completeness_flags_this_audiences_unanswered_questions_and_uncorrected_misbeliefs() -> None:
    p = ready()
    pk = packet_for(p, snap(), story())
    assert [[f["kind"], (f.get("ids") or [None])[0]] for f in completeness(p, pk)] == [["unanswered-question", "RQ2"]]
    p["beats"][1]["corrects"] = []
    assert [f["kind"] for f in completeness(p, packet_for(p, snap(), story()))] == ["unanswered-question", "misbelief-unaddressed"]


def test_structure_flags_beats_out_of_order_a_wrong_first_beat_missing_functions_and_nothing_said() -> None:
    p = ready()
    assert [f["kind"] for f in structure(p)] == ["missing-function", "missing-function"]
    swapped = edit_beats(p, {"op": "move", "beat": "B1", "to": 2})
    swapped["beats"][1]["says"] = ""
    kinds_of = [[f["kind"], f.get("beat")] for f in structure(swapped)]
    assert [k for k in kinds_of if k[0] != "missing-function"] == [["first-beat", "B2"], ["out-of-order", "B1"], ["no-says", "B3"]]


def test_copy_flags_a_long_sentence_a_term_used_before_it_is_explained_and_a_repeated_phrase() -> None:
    long = " ".join(f"word{i}" for i in range(40))
    text = f"A failed visit is now rarer [C1]. A failed visit, a trip to a charger that ends without charging, was common [C1]. The charger network keeps growing fast [C2]. {long} [C1]. Short one [C1]. Another short one [C1]. The charger network keeps growing fast, again [C2]."
    f = copy(text, projection())
    got = [x["kind"] for x in f]
    assert "long-sentence" in got
    assert "term-before-introduced" in got
    assert "repeated-phrase" in got
    assert next(x for x in f if x["kind"] == "repeated-phrase")["quote"] == "The charger network keeps growing fast"
    for x in f:
        assert x["quote"] in text, f"{x['kind']} quotes the text"
    assert [x["kind"] for x in copy("Failed visits are rarer [C1].", projection())] == ["term-unexplained"]


def test_a_ruled_finding_stops_holding_the_layers_above_truth_findings_always_hold() -> None:
    p = ready()
    first = critique(p, snap(), story())
    pub = next(layer for layer in first["layers"] if layer["id"] == "publishability")
    assert pub["findings"]
    assert re.search(r"publishability", next(layer for layer in first["layers"] if layer["id"] == "evidence")["held"])
    p["findings"] = [{"key": f["key"], "ruling": "dismissed" if i else "accepted", "by": "human:ed", "at": "now"} for i, f in enumerate(pub["findings"])]
    second = critique(p, snap(), story())
    assert next(layer for layer in second["layers"] if layer["id"] == "publishability")["findings"][0]["ruling"]["ruling"] == "accepted"
    ev = next(layer for layer in second["layers"] if layer["id"] == "evidence")
    assert "held" not in ev
    assert ev["findings"]
    # A truth finding holds whatever ruling is recorded against it.
    p["beats"][1]["draft"] += " Repairs doubled."
    broken = critique(p, snap(), story())
    p["findings"].extend({"key": f["key"], "ruling": "accepted", "by": "human:ed", "at": "now"} for f in broken["layers"][0]["findings"])
    assert re.search(r"truth", critique(p, snap(), story())["layers"][1]["held"])


def test_finding_keys_stay_the_same_between_runs_so_a_ruling_sticks() -> None:
    a = [f["key"] for f in critique(ready(), snap(), story())["layers"][1]["findings"]]
    b = [f["key"] for f in critique(ready(), snap(), story())["layers"][1]["findings"]]
    assert a == b
    assert len(set(a)) == len(a)


# ---- the model pass and drafting ------------------------------------------------------------


def test_model_findings_whose_quote_is_not_in_the_text_are_discarded() -> None:
    text = "The rate fell [C1]. Drivers noticed."
    kept = keep_quoted([
        {"layer": "copy", "quote": "Drivers noticed.", "problem": "Vague.", "suggestion": "Say who."},
        {"layer": "copy", "quote": "Drivers were thrilled.", "problem": "Invented.", "suggestion": "x"},
        {"layer": "truth", "quote": "The rate fell", "problem": "Out of lane.", "suggestion": "x"},
        {"layer": "structure", "quote": "", "problem": "Empty.", "suggestion": "x"},
    ], text)
    assert [k["quote"] for k in kept] == ["Drivers noticed."]
    assert kept[0]["message"] == "Vague. Say who."
    prompt = model_critique_prompt(projection(), packet_for(projection(), snap(), story()), text)
    assert re.search(r"copied exactly", prompt)
    assert re.search(r"Do not give an overall verdict or score", prompt)


def test_the_draft_request_is_built_from_the_packet_and_sets_the_rules_of_the_closed_packet() -> None:
    p = projection()
    pk = packet_for(p, snap(), story())
    prompt = beat_prompt(p, "B3", pk, "story/proposals/P1-B3.md")
    assert re.search(r"Write only beat B3", prompt)
    assert re.search(r"\[C2\] 72.5% of 657 connectors", prompt)
    assert not re.search(r"\[C3\]", prompt), "claims of other beats or none are not offered"
    assert re.search(r"Not usable, so not to be stated: C4", prompt)
    assert re.search(r"Write in this register: plain", prompt)
    assert re.search(r"Do not add a connection the packet does not state", prompt)
    assert re.search(r"Packet lacks:", prompt)
    assert re.search(r"story/proposals/P1-B3\.md", prompt)
    assert re.search(r"connective", beat_prompt(p, "B1", pk, "f"))
    with pytest.raises(ValueError, match="No beat B9"):
        beat_prompt(p, "B9", pk, "f")


def test_a_proposal_file_separates_the_text_from_what_the_packet_lacked() -> None:
    assert read_proposal("Para one [C1].\n\nPara two [C2].\n\nPacket lacks: the 2026 figure.\n") == {"text": "Para one [C1].\n\nPara two [C2].", "lacks": "the 2026 figure."}
    assert read_proposal("Only text [C1].") == {"text": "Only text [C1].", "lacks": ""}
