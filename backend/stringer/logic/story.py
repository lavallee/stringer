"""The vocabulary of a story.

A lead arrives as a signal; a commissioned signal becomes a pursuit (a flip notebook); a pursuit
is told to one audience at a time as a projection. These names and shapes are the contract
between features: change one here and in ``ui/src/logic`` together.

JavaScript export -> Python name
    TRIAGE              TRIAGE
    TRIAGE_MARKS        TRIAGE_MARKS
    SIGNAL_STATES       SIGNAL_STATES
    FORMS               FORMS
    PROJECTION_STATES   PROJECTION_STATES
    ESTABLISHED         ESTABLISHED
    SET_ASIDE           SET_ASIDE
    STORY_FILES         STORY_FILES
"""

from __future__ import annotations

from typing import Any

#: A signal is triaged on separate dimensions. They are never added up into one score.
TRIAGE: list[dict[str, str]] = [
    {"id": "audience", "label": "Audience and moment", "ask": "Who needs this, and why now?"},
    {"id": "consequence", "label": "Consequence", "ask": "What changes for people if it is true?"},
    {"id": "novelty", "label": "Novelty", "ask": "What is not already known or published?"},
    {"id": "timing", "label": "Timing", "ask": "Is there a clock, and whose is it?"},
    {"id": "distinctive", "label": "Distinctive value", "ask": "What can this desk add that others cannot?"},
    {"id": "evidence", "label": "Evidence path", "ask": "What records or people could settle it?"},
    {"id": "burden", "label": "Maintenance burden", "ask": "What does keeping it current cost?"},
    {"id": "harm", "label": "Harm", "ask": "Who could be hurt by pursuing or publishing this?"},
]
TRIAGE_MARKS: list[str] = ["strong", "some", "weak", "unknown"]

#: Where a signal can end up. Most should end at watch or close.
SIGNAL_STATES: list[str] = ["observed", "watching", "routed", "closed", "commissioned"]

#: The forms a projection can take, each with the order its beats usually follow.
FORMS: list[dict[str, Any]] = [
    {"id": "answer", "label": "Answer", "order": ["answer", "basis", "limits", "next"]},
    {"id": "alert", "label": "Alert", "order": ["what happened", "who is affected", "what to do", "what is not known"]},
    {"id": "update", "label": "Update", "order": ["what changed", "what it means", "what stands", "what is next"]},
    {"id": "explainer", "label": "Explainer", "order": ["question", "short answer", "how it works", "what people get wrong", "what to watch"]},
    {"id": "comparison", "label": "Comparison", "order": ["what is compared", "basis", "findings", "caveats"]},
    {"id": "review", "label": "Review", "order": ["what was reviewed", "standard", "findings", "verdict"]},
    {"id": "dispatch", "label": "Dispatch", "order": ["scene", "what was seen", "context", "what it leaves open"]},
    {"id": "investigation", "label": "Investigation", "order": ["finding", "proof", "how it happened", "response", "stakes", "method"]},
    {"id": "correction", "label": "Correction", "order": ["what was wrong", "what is right", "how it happened"]},
    {"id": "data", "label": "Data release", "order": ["what the data is", "how to read it", "known issues", "how it was made"]},
]

PROJECTION_STATES: list[str] = [
    "planned", "outlined", "drafting", "drafted", "verification", "accepted", "released", "correcting", "superseded",
]

#: A beat may be drafted once every claim it rests on is one flip counts as established.
ESTABLISHED: list[str] = ["verified"]
SET_ASIDE: list[str] = ["false-positive", "retracted", "superseded"]

#: File names under <notebook>/story/. One owner feature writes each; anyone may read.
STORY_FILES: dict[str, str] = {
    "commission": "commission.json",
    "audiences": "audiences.json",
    "readerQuestions": "reader-questions.json",
    "outline": "outline.json",
    "board": "board.jsonl",
    "journal": "journal.jsonl",
}
