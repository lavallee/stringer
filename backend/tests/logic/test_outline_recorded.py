"""``logic/outline.py`` against its recorded cases (``golden/README.md``)."""

from __future__ import annotations

from typing import Any

import pytest
from _recorded_story_cases import case_id, load_golden, run_case
from stringer.logic import outline as O

TABLE: dict[str, Any] = {
    "OUTLINE_STATES": O.OUTLINE_STATES, "CLOSED_STATES": O.CLOSED_STATES, "LAYERS": O.LAYERS,
    "MODEL_CRITIQUE_SCHEMA": O.MODEL_CRITIQUE_SCHEMA,
    "formOf": O.form_of, "digest": O.digest, "newProjection": O.new_projection, "blankBeat": O.blank_beat,
    "beatReadiness": O.beat_readiness, "needsFor": O.needs_for, "track": O.track, "settle": O.settle,
    "editBeats": O.edit_beats, "packetFor": O.packet_for, "assemble": O.assemble, "splitBeats": O.split_beats,
    "sentences": O.sentences, "refsIn": O.refs_in, "quotationsIn": O.quotations_in, "quoteMatches": O.quote_matches,
    "numbersIn": O.numbers_in, "sentencesOf": O.sentences_of, "checkDraft": O.check_draft, "critique": O.critique,
    "publishability": O.publishability, "evidence": O.evidence, "completeness": O.completeness,
    "structure": O.structure, "copy": O.copy, "modelCritiquePrompt": O.model_critique_prompt,
    "keepQuoted": O.keep_quoted, "readProposal": O.read_proposal, "beatPrompt": O.beat_prompt,
}
CASES = load_golden("outline")


def test_every_export_is_covered() -> None:
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_outline_matches_javascript(case: dict[str, Any]) -> None:
    run_case(case, TABLE)
