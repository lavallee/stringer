"""The evidence a saved synopsis rested on, compared with the notebook as it stands now. The
receipt is the evidence computed from the snapshot the synopsis was written from.
"""

from __future__ import annotations

import json
from typing import Any

from stringer.logic.standing_evidence import standing_evidence

SNAP: dict[str, Any] = {
    "notebook": {"title": "T", "kind": "pursuit"},
    "questions": [{"id": "Q1", "status": "open", "text": "q?"}],
    "claims": [
        {"id": "C1", "status": "verified", "sources": ["A1"], "text": "banked"},
        {"id": "C2", "status": "asserted", "sources": ["A2"], "text": "not yet"},
    ],
    "sources": [{"id": "A1", "grade": "A", "title": "a"}, {"id": "A2", "grade": "?", "title": "b"}],
    "passed": [], "guidance": [], "leads": [{"url": "https://x.test"}], "opened": {}, "events": [],
}


def current(s: dict[str, Any]) -> Any:
    return json.loads(json.dumps(standing_evidence(s)(["C1"])))


def test_a_synopsis_finding_retains_the_assessments_it_used_and_ignores_unrelated_edits() -> None:
    receipt = current(SNAP)
    assert receipt == current({**SNAP, "sources": [SNAP["sources"][0], {**SNAP["sources"][1], "grade": "D"}]})
    assert receipt != current({**SNAP, "sources": [{**SNAP["sources"][0], "grade": "D"}, SNAP["sources"][1]]})
    assert receipt != current({**SNAP, "claims": [{**SNAP["claims"][0], "text": "Different proposition"}, SNAP["claims"][1]]})


def test_each_kind_of_reference_resolves_and_an_unknown_one_is_null() -> None:
    out = standing_evidence({**SNAP, "decisions": [{"id": "D1", "decision": "Drop it", "why": "No record"}]})(["A1", "Q1", "D1", "C404"])
    assert out[0] == ["A1", "a", "A", [None, None, None, None], None]
    assert out[1] == ["Q1", "q?", "open", None, None]
    assert out[2] == ["D1", "Drop it", "No record", None]
    assert out[3] is None
