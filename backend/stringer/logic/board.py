"""The assignment board.

Everything here is pure: the board is folded from its journal (story/board.jsonl), joined with
flip's own assignment records, and nothing is stored that can be derived.

JavaScript export -> Python name
    ROUTES, ROUTE_LABEL, PERSON_ROUTES, COLUMNS   same names
    fold                                          fold
    columnOf                                      column_of
    refusal                                       refusal
    board(rows, snap, live, {maxRuns})            board(rows, snap, live=None, options=None)
                                                  (options is the dict {"maxRuns": 3})
    gapsOf                                        gaps_of
    EDITOR_SCHEMA                                 EDITOR_SCHEMA
    editorPrompt(snap, gaps, cards, {limit})      editor_prompt(snap, gaps, cards, options=None)
    acceptProposals                               accept_proposals
    kickoff                                       kickoff

Cards and results keep the JS key names. See signals.py for the JavaScript-semantics helpers.
"""

from __future__ import annotations

import re
from typing import Any

from .signals import (
    NOT_WS_CLASS,  # noqa: F401
    RE_WS_RUN,
    UNDEFINED,
    WS_CHARS,
    coalesce,
    get,
    js_join,
    js_str,
    map_key,
    to_json,
    truthy,
    utf16_len,
    utf16_slice,
)

ROUTES = ["records", "interview", "response", "replicate", "rival"]
ROUTE_LABEL = {
    "records": "Trace the record",
    "interview": "Interview a witness",
    "response": "Seek a response",
    "replicate": "Reproduce a result",
    "rival": "Test a rival explanation",
}
PERSON_ROUTES = ["interview", "response"]
COLUMNS = [
    {"id": "proposed", "label": "Proposed", "empty": "Nothing is waiting for approval."},
    {
        "id": "approved",
        "label": "Approved, not started",
        "empty": "No approved assignment is waiting to be worked.",
    },
    {"id": "running", "label": "Being worked", "empty": "No agent is working an assignment."},
    {
        "id": "reported",
        "label": "Reported, awaiting your ruling",
        "empty": "No report is waiting to be read.",
    },
    {"id": "done", "label": "Done", "empty": "Nothing has been closed yet."},
]
EDITOR_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["proposals"],
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["question", "route", "holder", "ask", "test", "why", "closes"],
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The id of the open question this reporting serves, e.g. Q2.",
                    },
                    "route": {"type": "string", "enum": ["records", "interview", "response", "replicate", "rival"]},
                    "holder": {"type": "string", "description": "Who saw it or keeps the record."},
                    "ask": {
                        "type": "string",
                        "description": "The question to put, in the words a reporter would use.",
                    },
                    "test": {
                        "type": "string",
                        "description": "The record or observation that could test the answer.",
                    },
                    "why": {"type": "string", "description": "One sentence: why this, now."},
                    "closes": {
                        "type": "string",
                        "description": "The ref of the gap it closes, copied from the list (e.g. C3, Q2, RQ1).",
                    },
                },
            },
        },
    },
}

_SET_ASIDE = ["false-positive", "retracted", "superseded"]


def _clip(s: Any, n: int) -> str:
    text = js_str(coalesce(s, ""))
    return utf16_slice(text, 0, n - 1) + "\u2026" if utf16_len(text) > n else text


def _norm(s: Any) -> str:
    """``String(s ?? '').toLowerCase().replace(/\\s+/g, ' ').trim()``"""
    return RE_WS_RUN.sub(" ", js_str(coalesce(s, "")).lower()).strip(WS_CHARS)


def fold(rows: Any) -> list[dict[str, Any]]:
    """Fold the journal into cards, in the order they were first seen. Unknown rows are ignored."""
    cards: dict[str, dict[str, Any]] = {}
    for r in coalesce(rows, []):
        if not isinstance(r, dict) or not isinstance(r.get("id"), str):
            continue
        rid, event = r["id"], r.get("event", UNDEFINED)
        ts, by = r.get("ts", UNDEFINED), r.get("by", UNDEFINED)

        def g(k: str, r: dict[str, Any] = r) -> Any:
            return r.get(k, UNDEFINED)

        if event in ("proposed", "adopted") and isinstance(event, str):
            if rid in cards:
                continue
            adopted = event == "adopted"
            cards[rid] = {
                "id": rid, "question": g("question"), "route": g("route"), "holder": g("holder"), "ask": g("ask"), "test": g("test"),
                "terms": coalesce(g("terms"), None), "why": coalesce(g("why"), None), "closes": coalesce(g("closes"), None),
                "proposed_by": by, "proposed_at": ts, "requested_by": coalesce(g("requested_by"), None),
                "assignment": g("assignment") if adopted else None, "approved_by": by if adopted else None,
                "approved_at": ts if adopted else None, "adopted": adopted, "approve_note": None, "declined": None,
                "closed": None, "run": None, "runs": 0,
            }  # fmt: skip
            continue
        c = cards.get(rid)
        if c is None:
            continue
        run = c["run"]
        if event == "approved" and not truthy(c["assignment"]) and not truthy(c["declined"]):
            c.update(assignment=g("assignment"), approved_by=by, approved_at=ts, approve_note=coalesce(g("note"), None))
        elif event == "declined" and not truthy(c["assignment"]) and not truthy(c["declined"]):
            c["declined"] = {"by": by, "at": ts, "why": coalesce(g("why"), None)}
        elif event == "run.started" and truthy(c["assignment"]) and not truthy(c["closed"]):
            c["runs"] += 1
            c["run"] = {
                "state": "running", "started_by": by, "started_at": ts, "mode": coalesce(g("mode"), "thorough"),
                "ended_at": None, "report": None, "error": None,
            }  # fmt: skip
        elif event == "run.reported" and run is not None and run["state"] == "running":
            run.update(state="reported", ended_at=ts, report=coalesce(g("report"), None))
        elif event == "run.stopped" and run is not None and run["state"] == "running":
            run.update(
                state="failed" if truthy(g("failed")) else "stopped", ended_at=ts, report=coalesce(g("report"), None),
                error=coalesce(g("reason"), None), stopped_by=by,
            )  # fmt: skip
        elif event == "closed" and truthy(c["assignment"]) and not truthy(c["closed"]):
            c["closed"] = {"by": by, "at": ts, "note": coalesce(g("note"), None)}
    return to_json(list(cards.values()))


def column_of(card: Any) -> str:
    """Which column a card sits in."""
    if truthy(get(card, "declined")):
        return "declined"
    if truthy(get(card, "closed")):
        return "done"
    if not truthy(get(card, "assignment")):
        return "proposed"
    state = get(get(card, "run"), "state")
    if state == "running":
        return "running"
    if state == "reported":
        return "reported"
    return "approved"


def refusal(card: Any = UNDEFINED, action: Any = UNDEFINED) -> str | None:
    """Why an action cannot be taken on a card now, or None if it can."""
    if not truthy(card):
        return "There is no such card on this board."
    col = column_of(card)
    if action in ("approve", "decline"):
        if col == "proposed":
            return None
        return "That proposal was already declined." if col == "declined" else "That proposal was already approved."
    if action == "start":
        if col in ("approved", "reported"):
            return None
        return {
            "running": "That assignment is already being worked.",
            "proposed": "An editor has to approve that proposal before it is worked.",
            "done": "That assignment is closed.",
        }.get(col, "That proposal was declined.")
    if action in ("stop", "say"):
        return None if col == "running" or (action == "say" and col == "reported") else "No agent is working that assignment."
    if action == "close":
        if col in ("approved", "reported"):
            return None
        return {
            "running": "Stop the run, or wait for its report, before closing the assignment.",
            "done": "That assignment is already closed.",
        }.get(col, "Only an approved assignment can be closed.")
    return "Unknown action."


def board(rows: Any, snap: Any, live: Any = None, options: Any = None) -> dict[str, Any]:
    """The board as the app shows it: cards joined with the notebook's own record of each
    assignment and with what the server knows of live runs.

    live: {cardId: 'waiting' | 'running' | 'reported' | 'stopped' | 'failed'} from the running
    server, or None when unknown (then the journal is taken at its word).
    """
    max_runs = options["maxRuns"] if isinstance(options, dict) and "maxRuns" in options else 3
    cards = fold(rows)
    snap_questions = coalesce(get(snap, "questions"), [])
    questions = {map_key(get(q, "id")): q for q in snap_questions}
    linked: set[str] = set()
    out: list[dict[str, Any]] = []
    for c in cards:
        q = questions.get(map_key(c.get("question", UNDEFINED)))
        a = None
        if truthy(c.get("assignment", UNDEFINED)):
            for x in coalesce(get(q, "reporting"), []):
                if get(x, "id") == c["assignment"]:
                    a = x
                    break
        if a is not None:
            linked.add(f"{js_str(c.get('question', UNDEFINED))}/{js_str(c['assignment'])}")
        card = {
            **c,
            "column": column_of(c),
            "question_text": coalesce(get(q, "text"), None),
            "question_status": coalesce(get(q, "status"), None),
            "steps": coalesce(get(a, "steps"), []),
            "notes": [],
        }
        question = js_str(c.get("question", UNDEFINED))
        if q is None:
            card["notes"].append(f"Question {question} is no longer in the notebook.")
        elif truthy(c.get("assignment", UNDEFINED)) and a is None:
            card["notes"].append(f"The notebook has no assignment {js_str(c['assignment'])} on {question}.")
        if card["column"] == "running":
            now = get(live, c["id"]) if truthy(live) else "running"
            if now == "waiting":
                card["waiting"] = True
            elif now != "running":
                # The journal says an agent is on it, and no agent is: the server was restarted mid-run.
                card["column"] = "approved"
                card["run"] = {**c["run"], "state": "lost"}
                card["notes"].append("The run was cut off when the server restarted. Start it again to pick up where it stopped.")
        run = c.get("run")
        if card["column"] == "approved" and get(run, "state") == "stopped":
            card["notes"].append("The last run was stopped before it reported.")
        if card["column"] == "approved" and get(run, "state") == "failed":
            error = run.get("error", UNDEFINED)
            card["notes"].append(f"The last run failed{': ' + js_str(error) if truthy(error) else '.'}")
        out.append(card)
    # An assignment made in the notebook directly is on the board too, as approved work nobody proposed here.
    for q in snap_questions:
        for a in coalesce(get(q, "reporting"), []):
            if f"{js_str(get(q, 'id'))}/{js_str(get(a, 'id'))}" in linked:
                continue
            out.append(
                {
                    "id": None, "origin": "notebook", "column": "approved", "question": get(q, "id"), "question_text": get(q, "text"),
                    "question_status": get(q, "status"), "assignment": get(a, "id"), "route": get(a, "route"), "holder": get(a, "holder"),
                    "ask": get(a, "prompt"), "test": get(a, "test"), "terms": coalesce(get(a, "terms"), None), "why": None, "closes": None,
                    "proposed_by": get(a, "by"), "proposed_at": get(a, "at"), "approved_by": get(a, "by"), "approved_at": get(a, "at"),
                    "steps": coalesce(get(a, "steps"), []), "run": None, "runs": 0, "notes": [], "declined": None, "closed": None,
                }
            )  # fmt: skip
    columns = {col["id"]: [x for x in out if x["column"] == col["id"]] for col in COLUMNS}
    return to_json(
        {
            "columns": columns,
            "declined": [x for x in out if x["column"] == "declined"],
            "working": sum(1 for c in columns["running"] if not truthy(c.get("waiting", UNDEFINED))),
            "waiting": sum(1 for c in columns["running"] if truthy(c.get("waiting", UNDEFINED))),
            "max_runs": max_runs,
        }
    )


def gaps_of(snap: Any, story: Any = UNDEFINED) -> list[dict[str, Any]]:
    """What is missing, as far as the notebook itself shows. The essentials only: this is the
    input to the editor's proposals. Each gap: {kind, ref, question, text}."""
    if story is UNDEFINED:
        story = {}
    gaps: list[dict[str, Any]] = []
    opened = coalesce(get(snap, "opened"), {})
    snap_questions = coalesce(get(snap, "questions"), [])
    snap_claims = coalesce(get(snap, "claims"), [])
    claims_by_question: dict[Any, Any] = {}

    def text(q: Any) -> str:
        evidence = js_join((get(n, "text") for n in coalesce(get(q, "evidence"), [])), " ")
        return f"{js_str(get(q, 'text'))} {evidence} {js_str(coalesce(get(q, 'answer'), ''))}"

    for q in snap_questions:
        for c in snap_claims:
            if re.search(rf"\b{js_str(get(c, 'id'))}\b", text(q), re.ASCII):
                claims_by_question[map_key(get(c, "id"))] = get(q, "id")
    for q in snap_questions:
        if get(q, "status") != "open":
            continue
        worked = len(coalesce(get(q, "evidence"), [])) or len(coalesce(get(q, "reporting"), []))
        if not worked:
            gaps.append({"kind": "question-unworked", "ref": get(q, "id"), "question": get(q, "id"),
                         "text": f"Open question with no evidence noted and no reporting planned: {_clip(get(q, 'text'), 200)}"})  # fmt: skip
    for c in snap_claims:
        if get(c, "status") in _SET_ASIDE:
            continue
        question = coalesce(claims_by_question.get(map_key(get(c, "id"))), None)
        status = js_str(get(c, "status"))
        if truthy(get(c, "load_bearing")) and get(c, "status") != "verified":
            gaps.append({"kind": "claim-unverified", "ref": get(c, "id"), "question": question,
                         "text": f"Load-bearing claim not yet verified ({status}): {_clip(get(c, 'text'), 200)}"})  # fmt: skip
        sources = coalesce(get(c, "sources"), [])
        if len(sources) == 0:
            gaps.append({"kind": "claim-unsourced", "ref": get(c, "id"), "question": question, "text": f"Claim cites no source: {_clip(get(c, 'text'), 200)}"})
        elif len(sources) == 1 and get(c, "status") != "verified":
            gaps.append({"kind": "claim-single-source", "ref": get(c, "id"), "question": question,
                         "text": f"Claim rests on one source ({js_str(sources[0])}): {_clip(get(c, 'text'), 200)}"})  # fmt: skip
        unread = [sid for sid in sources if not truthy(get(opened, js_str(sid)))]
        if len(sources) and len(unread) == len(sources):
            gaps.append({"kind": "claim-unopened", "ref": get(c, "id"), "question": question,
                         "text": f"Nobody at the desk has opened the sources this claim rests on ({js_join(unread, ', ')}): {_clip(get(c, 'text'), 160)}"})  # fmt: skip
    verified = {map_key(get(c, "id")) for c in snap_claims if get(c, "status") == "verified"}
    for rq in coalesce(get(story, "readerQuestions"), []):
        claims = coalesce(get(rq, "claims"), [])
        if not any(map_key(i) in verified for i in claims):
            lead = "No verified claim answers" if len(claims) else "Nothing answers"
            gaps.append({"kind": "reader-question-unanswered", "ref": get(rq, "id"), "question": coalesce(get(rq, "question"), None),
                         "text": f"{lead} the reader question: {_clip(get(rq, 'text'), 200)}"})  # fmt: skip
    return to_json(gaps)


# ---- the editor: an agent proposes, from the gaps, what to assign next -------------------


def editor_prompt(snap: Any, gaps: Any, cards: Any, options: Any = None) -> str:
    limit = options["limit"] if isinstance(options, dict) and "limit" in options else 4
    open_qs = [q for q in coalesce(get(snap, "questions"), []) if get(q, "status") == "open"]
    afoot = [c for c in cards if column_of(c) in ("proposed", "approved", "running", "reported")]
    from_notebook = [
        f"  {js_str(get(q, 'id'))}/{js_str(get(a, 'id'))} {js_str(get(a, 'route'))}: {_clip(get(a, 'prompt'), 140)}"
        for q in coalesce(get(snap, "questions"), [])
        for a in coalesce(get(q, "reporting"), [])
    ]
    title = js_str(get(get(snap, "notebook"), "title"))
    lines = [
        f'You are the assigning editor on an inquiry: "{title}". Propose the next pieces of reporting, at most {js_str(limit)}, that would close the most important gaps below. A person will approve or decline each; nothing you propose is acted on until then.',
        "",
        "Open questions:",
        *([f"  [{js_str(get(q, 'id'))}] {_clip(get(q, 'text'), 240)}" for q in open_qs] if open_qs else ["  (none)"]),
        "",
        "Gaps the notebook shows:",
        *[
            f"  [{js_str(get(g, 'ref'))}] {js_str(get(g, 'kind'))}{' (on ' + js_str(get(g, 'question')) + ')' if truthy(get(g, 'question')) else ''}: {js_str(get(g, 'text'))}"
            for g in gaps
        ],
        "",
        "Already proposed or under way (do not propose these again):",
        *(
            [f"  {js_str(get(c, 'question'))} {js_str(get(c, 'route'))}: {_clip(get(c, 'ask'), 140)}" for c in afoot] + from_notebook
            if afoot or from_notebook
            else ["  (nothing)"]
        ),
        "",
        "Rules:",
        "- Every proposal serves one open question from the list, by its id, and names the gap it closes by the ref in brackets.",
        "- Choose the route the gap calls for: records (trace a dated record, or acquire a dataset), interview (a firsthand witness; the agent only prepares the questions), response (put a specific finding to its subject; the agent only prepares the approach), replicate (recompute a figure from its inputs), rival (test a competing explanation).",
        "- Name a concrete holder (an office, a role, a dataset's publisher), a question in plain words, and a test that could show the answer is wrong.",
        "- Prefer one assignment that settles something to three that circle it. If nothing useful can be assigned, return an empty list.",
        "- Use only what is above. Do not invent names, records or figures.",
    ]
    return "\n".join(lines)


def accept_proposals(raw: Any, snap: Any, cards: Any) -> dict[str, list[dict[str, Any]]]:
    """Keep the proposals that are well-formed and new; say why the rest were dropped."""
    open_ids = {map_key(get(q, "id")) for q in coalesce(get(snap, "questions"), []) if get(q, "status") == "open"}
    taken = {
        f"{js_str(get(c, 'question'))}|{js_str(get(c, 'route'))}|{_norm(get(c, 'ask'))}"
        for c in cards
        if column_of(c) not in ("declined", "done")
    }
    accepted: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    proposals = get(raw, "proposals")
    for p in proposals if isinstance(proposals, list) else []:
        need = next((k for k in ("holder", "ask", "test", "why") if not _norm(get(p, k))), None)
        key = f"{js_str(get(p, 'question'))}|{js_str(get(p, 'route'))}|{_norm(get(p, 'ask'))}"
        if map_key(get(p, "question")) not in open_ids:
            dropped.append({"proposal": p, "reason": f"{js_str(coalesce(get(p, 'question'), 'It'))} is not an open question in this notebook."})
        elif not (isinstance(get(p, "route"), str) and p["route"] in ROUTES):
            dropped.append({"proposal": p, "reason": f'"{js_str(get(p, "route"))}" is not a kind of reporting.'})
        elif need:
            dropped.append({"proposal": p, "reason": f"It did not say the {need}."})
        elif key in taken:
            dropped.append({"proposal": p, "reason": "The same assignment is already on the board."})
        else:
            taken.add(key)
            accepted.append(
                {
                    "question": p["question"], "route": p["route"], "holder": _trim(p["holder"]), "ask": _trim(p["ask"]),
                    "test": _trim(p["test"]), "why": _trim(p["why"]), "closes": _trim(p.get("closes")) if _norm(p.get("closes", UNDEFINED)) else None,
                }
            )  # fmt: skip
    return to_json({"accepted": accepted, "dropped": dropped})


def _trim(v: Any) -> str:
    return js_str(v).strip(WS_CHARS)


def kickoff(card: Any) -> str:
    """A run's first message."""
    prepare = isinstance(get(card, "route"), str) and card["route"] in PERSON_ROUTES
    why = get(card, "why")
    return (
        f"Work assignment {js_str(get(card, 'assignment'))} on {js_str(get(card, 'question'))}: {js_str(get(card, 'ask'))}\n"
        f"Who holds the evidence: {js_str(get(card, 'holder'))}. The test: {js_str(get(card, 'test'))}."
        + (f"\nWhy it was assigned: {js_str(why)}" if truthy(why) else "")
        + ("\nPrepare this for the reporter; do not contact anyone." if prepare else "")
    )
