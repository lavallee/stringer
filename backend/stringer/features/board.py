"""board: the assignment board. By default, read-only research inside the commission goes ahead without a person approving it,
and a run that reports with a finding on record is closed by policy and shown in a digest.

The journal (``story/board.jsonl``) keeps every step and who took it. A step the policy took is
written by the tool ``tool:stringer-policy`` (``POLICY_ACTOR``, also flip's actor for the
assignment it makes) with the policy as its ``basis`` (``policy:research-in-scope@1``,
``policy:reported@1``); the board as read names the policy as the hand. The assignments
themselves are the notebook's (flip's R# on a question), made on approval.

Reads
  GET /api/nb/{slug}/board                the board (columns, declined, working, waiting, max_runs,
                                          policy)
  GET /api/nb/{slug}/board/digest?since=  what was assigned, run and closed since then (ISO time;
                                          absent: everything), each report's first paragraph and
                                          its questions with their defaults, counts, and the open
                                          exceptions
  GET /api/nb/{slug}/board/{id}           one card
  picture(root, snap)                     the board, under story.board

Commands (POST /api/commands/<name>; every body names the notebook as ``slug``)
  board-propose  {question, route, holder, ask, test, terms?, why?, closes?, out_of_scope?}
  board-suggest  {}                       the editor agent proposes from what is missing (a job)
  board-adopt    {question, assignment}   put a notebook assignment on the board
  board-approve  {id, note?}              editors only; makes the assignment in the notebook
  board-decline  {id, why}                editors only
  board-start    {id, mode?}              hand it to an agent run
  board-stop     {id}
  board-say      {id, text, mode?}        steer the run, or follow up on its report
  board-close    {id, note?}              a person rules on it
  board-reopen   {id, why?}               editors only; a closed card or a declined proposal

The policy (each a module setting, so it is visible and testable):

  AUTO_APPROVE_ROUTES   routes approved by policy when the proposal is inside the commission's
                        scope and budget. ``interview`` and ``response`` prepare contact with a
                        person and always wait for an editor. Empty: every proposal waits.
  AUTO_START            a proposal approved by policy is handed to an agent run at once (within
                        the run cap: past it, the run waits in line).
  AUTO_CLOSE_REPORTED   a run that reports, whose assignment has a finding step in the notebook,
                        and whose report asks nothing without a default and does not say its
                        budget ran out, is closed by policy. Anything else stays open.
  AUTO_SUGGEST          the editor agent proposes on its own after a run reports and when the
                        notebook changes materially, while fewer than the run cap of cards are
                        open and the budget of runs is not spent. Off by default.

With ``AUTO_APPROVE_ROUTES = ()``, ``AUTO_START = False`` and ``AUTO_CLOSE_REPORTED = False``
the board behaves exactly as the first version's did.

The budget: ``story/commission.json`` may carry ``budget`` (a number of runs, or ``{"runs": n}``)
and ``scope`` (a list of question ids, or ``{"questions": [...]}``). A notebook with no budget
gets ``DESK_RUN_BUDGET``. A scope written as prose cannot be checked and is not; a proposal
marked ``out_of_scope`` by whoever made it waits for an editor.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import UTC, datetime
from typing import Any

from wheelhouse.errors import AdminError

from ..actions import ActionError, act
from ..agent.prompts import assignment_instructions
from ..agent.runs import RunRefused
from ..authz import need
from ..flip import FlipError
from ..logic._jscompat import trim, utf16_len
from ..logic.board import (
    EDITOR_SCHEMA,
    PERSON_ROUTES,
    ROUTE_LABEL,
    ROUTES,
    accept_proposals,
    column_of,
    editor_prompt,
    fold,
    gaps_of,
    kickoff,
    refusal,
)
from ..logic.board import (
    board as board_of,
)
from ..logic.story import STORY_FILES
from ..logic.story_map import build_map
from ..store import journal, next_id, read_json, story_dir
from ..story import read_story, story_journal

log = logging.getLogger("stringer.board")

# --- the policy ----------------------------------------------------------------------------------

AUTO_APPROVE_ROUTES: tuple[str, ...] = ("records", "replicate", "rival")
AUTO_START = True
AUTO_CLOSE_REPORTED = True
AUTO_SUGGEST = False

APPROVE_POLICY = "policy:research-in-scope@1"
CLOSE_POLICY = "policy:reported@1"
SUGGEST_POLICY = "policy:auto-suggest@1"
#: Who writes a policy's steps, in flip and in the journal; the policy itself is the row's ``basis``.
POLICY_ACTOR = "tool:stringer-policy"

#: Runs a notebook may start on the board when its commission records no budget.
DESK_RUN_BUDGET = 12
#: The least time between two proposals the editor agent makes on its own, per notebook.
SUGGEST_EVERY = 120.0
SUGGEST_TIMEOUT = 90.0

FIGURE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
ASSIGNMENT = re.compile(r"\b(R\d+)\b", re.ASCII)

# What the running server knows that the journal does not. Set by register().
_services: Any = None
_loop: asyncio.AbstractEventLoop | None = None
# Who asked for a run to stop, so the record names the person and not the agent that obeyed.
_stoppers: dict[str, str] = {}
# The editor's own proposing: in flight, last run, and what the notebook looked like.
_suggesting: set[str] = set()
_suggested_at: dict[str, float] = {}
_seen: dict[str, Any] = {}


def refuse(message: str, status: int = 400) -> AdminError:
    return AdminError(message, status)


def agent_actor(services: Any = None) -> str:
    services = services or _services
    env = services.settings.environ if services is not None else os.environ
    return env.get("STRINGER_AGENT_ACTOR", "agent:codex")


def _text(v: Any, what: str, most: int = 2000) -> str:
    s = trim(v) if isinstance(v, str) else ""
    if not s:
        raise refuse(f"{what} is required.")
    if utf16_len(s) > most:
        raise refuse(f"{what} is too long.")
    return s


def _filled(v: Any) -> bool:
    return isinstance(v, str) and bool(trim(v))


# --- the journal ---------------------------------------------------------------------------------

def _log(root: str):
    return journal(os.path.join(story_dir(root), STORY_FILES["board"]))


def _is_policy(by: Any) -> bool:
    return isinstance(by, str) and by.startswith("policy:")


def record(root: str, by: str, event: str, detail: dict[str, Any]) -> dict[str, Any]:
    """Every change to the board is also a line in the pursuit's own journal. A policy's step is
    written by ``POLICY_ACTOR`` with the policy as its ``basis``."""
    basis = {"basis": by} if _is_policy(by) else {}
    writer = POLICY_ACTOR if basis else by
    row = _log(root).append(writer, event, {**detail, **basis})
    story_journal(root).append(writer, f"board.{event}", {"id": detail["id"], **({"assignment": detail["assignment"]} if detail.get("assignment") else {}),
                                                          **({"question": detail["question"]} if detail.get("question") else {}), **basis})
    return row


def _rows(root: str) -> list[Any]:
    """The journal as the board reads it: a policy's step names the policy (its ``basis``) as
    the hand, so the board says which rule acted. Rows written before the policy had its own
    actor already name it."""
    return [{**r, "by": r["basis"]} if isinstance(r, dict) and r.get("by") == POLICY_ACTOR and _is_policy(r.get("basis")) else r
            for r in _log(root).read()]


def effective(rows: list[Any]) -> list[Any]:
    """The journal as the fold should read it: a ``reopened`` row cancels the latest ``closed``
    or ``declined`` row of its card. The rows themselves are never changed."""
    dropped: set[int] = set()
    last: dict[str, int] = {}
    for i, r in enumerate(rows):
        if not isinstance(r, dict) or not isinstance(r.get("id"), str):
            continue
        if r.get("event") in ("closed", "declined"):
            last[r["id"]] = i
        elif r.get("event") == "reopened" and r["id"] in last:
            dropped.add(last.pop(r["id"]))
    return [r for i, r in enumerate(rows) if i not in dropped]


def cards_of(root: str) -> list[dict[str, Any]]:
    rows = _rows(root)
    cards = fold(effective(rows))
    reopened = _reopenings(rows)
    for c in cards:
        if c["id"] in reopened:
            c["reopened"] = reopened[c["id"]]
    return cards


def _reopenings(rows: list[Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if isinstance(r, dict) and r.get("event") == "reopened" and isinstance(r.get("id"), str):
            out.setdefault(r["id"], []).append({"by": r.get("by"), "at": r.get("ts"), "why": r.get("why")})
    return out


def card_of(root: str, card_id: Any) -> dict[str, Any] | None:
    return next((c for c in cards_of(root) if c["id"] == card_id), None)


def allow(card: dict[str, Any] | None, action: str) -> None:
    why = refusal(card, action)
    if why:
        raise refuse(why, 409 if card else 404)


# --- the budget, the scope and what the policy decides ------------------------------------------

def budget_of(story: dict[str, Any]) -> int:
    com = story.get("commission") if isinstance(story.get("commission"), dict) else {}
    b = com.get("budget")
    if isinstance(b, dict):
        b = b.get("runs")
    if isinstance(b, (int, float)) and not isinstance(b, bool) and b >= 0:
        return int(b)
    return DESK_RUN_BUDGET


def scope_of(story: dict[str, Any]) -> list[str] | None:
    """The question ids the commission scopes the work to, or None when it records none we can check."""
    com = story.get("commission") if isinstance(story.get("commission"), dict) else {}
    s = com.get("scope")
    if isinstance(s, dict):
        s = s.get("questions")
    if isinstance(s, list):
        ids = [x for x in s if isinstance(x, str) and re.fullmatch(r"Q\d+", x)]
        return ids or None
    return None


def runs_used(cards: list[dict[str, Any]]) -> int:
    return sum(int(c.get("runs") or 0) for c in cards)


def flagged_out_of_scope(rows: list[Any]) -> set[str]:
    """Cards whose proposal was marked as outside the commission's scope (the fold drops the mark)."""
    return {r["id"] for r in rows if isinstance(r, dict) and r.get("event") == "proposed" and r.get("out_of_scope") is True
            and isinstance(r.get("id"), str)}


def waits_for_editor(card: dict[str, Any], story: dict[str, Any], cards: list[dict[str, Any]], flagged: set[str] | frozenset[str] = frozenset()) -> str | None:
    """Why a proposal waits for an editor, or None when the research policy approves it."""
    route = card.get("route")
    if route not in AUTO_APPROVE_ROUTES:
        if route in PERSON_ROUTES:
            return f"{ROUTE_LABEL.get(route, route)} prepares contact with a person, so an editor approves it."
        return "This kind of reporting waits for an editor." if AUTO_APPROVE_ROUTES else "Every proposal waits for an editor on this desk."
    if card.get("id") in flagged:
        return "It was marked as outside the commission's scope."
    scope = scope_of(story)
    if scope is not None and card.get("question") not in scope:
        return f"{card.get('question')} is outside the commission's scope ({', '.join(scope)})."
    budget, used = budget_of(story), runs_used(cards)
    if used >= budget:
        return f"The budget of {budget} run{'' if budget == 1 else 's'} is spent ({used} started)."
    return None


# --- reading a report ----------------------------------------------------------------------------

_HEADING = re.compile(r"^\s{0,3}#{1,6}\s")
_Q_HEADER = re.compile(r"^\s{0,3}(?:#{1,6}\s*)?(?:\*\*|__)?\s*(?:my\s+|your\s+|open\s+|remaining\s+)?questions?\b(?P<rest>[^\n]*)$", re.IGNORECASE)
_ITEM = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_NONE = re.compile(r"^\W*(?:none|no questions?|nothing(?: to ask)?|n/?a)\b", re.IGNORECASE)
_DEFAULT_LABEL = re.compile(r"[(\[]?\s*\b(?:my\s+|the\s+)?(?:default(?:\s+taken|\s+used)?|defaulted\s+to)\b\s*[:\-–—]?\s*", re.IGNORECASE)
_DEFAULT_CLAUSE = re.compile(r"[(\[]?\s*\b((?:i(?:'ve| have)?\s+)?(?:went\s+ahead|assumed|am\s+assuming|proceeded|kept\s+to|took)\b)", re.IGNORECASE)
_BUDGET = re.compile(r"\b(?:budget\s+(?:was\s+|is\s+|has\s+been\s+)?(?:spent|exhausted|exceeded|used\s+up|ran\s+out)|ran\s+out\s+of\s+budget|out\s+of\s+budget|(?:exceeded|spent|exhausted|used\s+up)\s+(?:the|its|my|our)\s+budget)\b", re.IGNORECASE)


def first_paragraph(report: Any) -> str:
    """The report's lead: its first paragraph that is not a heading."""
    if not isinstance(report, str):
        return ""
    for block in re.split(r"\n\s*\n", report.replace("\r\n", "\n")):
        lines = [ln for ln in block.strip().split("\n") if ln.strip() and not _HEADING.match(ln)]
        if lines:
            return " ".join(ln.strip() for ln in lines)
    return ""


def report_questions(report: Any) -> list[dict[str, Any]]:
    """The questions in the report's final "questions" section, each with the default the agent
    went ahead on, or ``default: None`` when it gives none. Read leniently; no section, none."""
    if not isinstance(report, str):
        return []
    lines = report.replace("\r\n", "\n").split("\n")
    start = None
    for i, line in enumerate(lines):
        m = _Q_HEADER.match(line)
        if m and len(line.strip()) <= 120 and (_HEADING.match(line) or m.group("rest").strip()[:1] in ("", ":", "*", "_", "(")
                                               or re.match(r"^\s*(?:for|to)\b", m.group("rest"), re.IGNORECASE)):
            start = i
    if start is None:
        return []
    rest = re.sub(r"^[^:]*:\s*", "", _Q_HEADER.match(lines[start]).group("rest"), count=1) if ":" in lines[start] else ""
    rest = rest.strip().strip("*_").strip()
    body: list[str] = [rest] if rest else []
    for line in lines[start + 1:]:
        if _HEADING.match(line):
            break
        body.append(line)
    items: list[str] = []
    listed = any(_ITEM.match(ln) for ln in body)
    for line in body:
        if listed:
            if _ITEM.match(line):
                items.append(_ITEM.sub("", line, count=1).strip())
            elif line.strip() and items:
                items[-1] += " " + line.strip()
            elif line.strip():
                items.append(line.strip())
        elif not line.strip():
            items.append("")
        elif items and items[-1]:
            items[-1] += " " + line.strip()
        else:
            items.append(line.strip())
    out = []
    for item in (x.strip() for x in items):
        if not item or _NONE.match(item):
            continue
        label, clause = _DEFAULT_LABEL.search(item), _DEFAULT_CLAUSE.search(item)
        if label and label.start() > 0:
            question, default = item[: label.start()], item[label.end():]
        elif clause and clause.start() > 0:
            question, default = item[: clause.start()], item[clause.start(1):]
        else:
            out.append({"text": item, "default": None})
            continue
        question = question.rstrip(" -–—;,(").strip()
        default = default.strip().rstrip(")]").strip()
        out.append({"text": question or item, "default": default or None})
    return out


def budget_spent(report: Any) -> bool:
    return bool(isinstance(report, str) and _BUDGET.search(first_paragraph(report) or report))


def close_blockers(card: dict[str, Any], snap: dict[str, Any] | None) -> list[str]:
    """Why a reported card is not closed by policy: an empty list means it may be."""
    run = card.get("run") or {}
    report = run.get("report")
    out: list[str] = []
    if not _filled(report):
        out.append("The run reported nothing.")
    q = next((x for x in (snap or {}).get("questions") or [] if x.get("id") == card.get("question")), None)
    task = next((t for t in (q or {}).get("reporting") or [] if t.get("id") == card.get("assignment")), None)
    if not any(s.get("kind") == "finding" for s in (task or {}).get("steps") or []):
        out.append(f"{card.get('assignment')} has no finding recorded on it in the notebook.")
    asks = [x["text"] for x in report_questions(report) if not x["default"]]
    if asks:
        out.append("The report asks you: " + " ".join(asks))
    if budget_spent(report):
        out.append("The run says its budget ran out before the work was done.")
    return out


# --- the board as read ---------------------------------------------------------------------------

def _live(services: Any, slug: str | None) -> dict[str, Any] | None:
    if services is None or slug is None:
        return None
    return {r["id"]: r["state"] for r in services.runner.runs_of(slug)}


def _max_runs(services: Any) -> int:
    return services.runner.max_runs if services is not None else 3


def policy_view(story: dict[str, Any], cards: list[dict[str, Any]]) -> dict[str, Any]:
    return {"auto_approve_routes": list(AUTO_APPROVE_ROUTES), "auto_start": AUTO_START, "auto_close_reported": AUTO_CLOSE_REPORTED,
            "auto_suggest": AUTO_SUGGEST, "approve_by": APPROVE_POLICY, "close_by": CLOSE_POLICY,
            "budget": {"runs": budget_of(story), "used": runs_used(cards)}, "scope": scope_of(story)}


def view(root: str, snap: dict[str, Any] | None, slug: str | None, services: Any = None) -> dict[str, Any]:
    """The board as the app shows it, with what the policy makes of each open card."""
    services = services or _services
    rows = _rows(root)
    out = board_of(effective(rows), snap, _live(services, slug), {"maxRuns": _max_runs(services)})
    story = read_story(root)
    cards = fold(effective(rows))
    reopened = _reopenings(rows)
    for card in [c for col in out["columns"].values() for c in col] + out["declined"]:
        if card.get("id") in reopened:
            card["reopened"] = reopened[card["id"]]
        if card["column"] == "proposed":
            card["waits"] = waits_for_editor(card, story, cards, flagged_out_of_scope(rows))
        if card["column"] == "reported":
            card["held"] = close_blockers(card, snap) if AUTO_CLOSE_REPORTED else ["Reports are closed by a person on this desk."]
    out["policy"] = policy_view(story, cards)
    return out


def _slug_of(root: str) -> str | None:
    if _services is None:
        return None
    return next((h.slug for h in list(_services.hubs.hubs.values()) if h.root == root), None)


def picture(root: str, snap: dict[str, Any]) -> dict[str, Any]:
    slug = _slug_of(root)
    if AUTO_SUGGEST and slug is not None:
        _notice_change(slug, snap)
    return view(root, snap, slug)


# --- what is missing, for the editor -------------------------------------------------------------

def read_figures(root: str) -> dict[str, list[Any]]:
    """The notebook's figures as ``{id, title, sources}`` (as the map reads them)."""
    folder = os.path.join(root, "analysis", "figures")
    figures: list[dict[str, Any]] = []
    notes: list[str] = []
    if not os.path.exists(os.path.join(folder, "index.json")):
        return {"figures": figures, "notes": notes}
    try:
        index = read_json(os.path.join(folder, "index.json"), None)
    except ValueError:
        return {"figures": figures, "notes": ["The figure index could not be read, so figures are left off the map."]}
    for item in (index.get("figures") if isinstance(index, dict) and isinstance(index.get("figures"), list) else []):
        fid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(fid, str) or not FIGURE_ID.match(fid):
            notes.append("A figure in the index has an unusable id and is left off the map.")
            continue
        title = item.get("title")
        try:
            f = read_json(os.path.join(folder, fid, "chart.json" if item.get("kind") == "chart" else "figure.json"), None)
            if not isinstance(f, dict):
                raise ValueError("missing")
            sources = [s for s in f.get("sources") or [] if isinstance(s, str)] if isinstance(f.get("sources"), list) else []
            figures.append({"id": fid, "title": str(title if title is not None else f.get("title") if f.get("title") is not None else fid), "sources": sources})
        except (ValueError, OSError):
            notes.append(f'Figure "{fid}" has no readable figure.json, so what it draws on is unknown.')
            figures.append({"id": fid, "title": str(title if title is not None else fid), "sources": []})
    return {"figures": figures, "notes": notes}


def gaps_for(root: str, snap: dict[str, Any]) -> list[dict[str, Any]]:
    """What the notebook is missing, for the editor to assign against. The story map's account
    is the fuller one; the board's own is the fallback when the map cannot be built."""
    story = read_story(root)
    try:
        figures = read_figures(root)["figures"]
        gaps = []
        for g in build_map({"snap": snap, "story": story, "figures": figures})["gaps"]:
            gaps.append({"kind": g.get("type"), "ref": (g.get("ids") or [None])[0],
                         "question": next((i for i in g.get("ids") or [] if re.fullmatch(r"Q\d+", str(i))), None),
                         "text": f"{g['text']} Suggested approach: {g['route']}." if g.get("route") else g.get("text")})
        if gaps:
            return gaps
    except Exception:  # noqa: BLE001 - the map is the better account, not the only one
        pass
    return gaps_of(snap, story)


# --- commands' shared steps ----------------------------------------------------------------------

def proposal(p: dict[str, Any], snap: dict[str, Any]) -> dict[str, Any]:
    question = _text(p.get("question"), "The question")
    q = next((x for x in snap["questions"] if x.get("id") == question), None)
    if q is None:
        raise refuse(f"There is no question {question} in this notebook.")
    if q.get("status") != "open":
        raise refuse(f"{question} is {q.get('status')}. Reopen it before assigning reporting on it.", 409)
    if p.get("route") not in ROUTES:
        raise refuse(f"The kind of reporting must be one of: {', '.join(ROUTES)}.")
    out = {"question": question, "route": p["route"], "holder": _text(p.get("holder"), "Who holds the evidence", 400),
           "ask": _text(p.get("ask"), "The question to put"), "test": _text(p.get("test"), "The test")}
    if _filled(p.get("terms")):
        out["terms"] = _text(p["terms"], "Terms", 600)
    if _filled(p.get("why")):
        out["why"] = _text(p["why"], "Why", 600)
    if _filled(p.get("closes")):
        out["closes"] = _text(p["closes"], "What it closes", 200)
    if p.get("out_of_scope") is True:
        out["out_of_scope"] = True
    return out


async def _snap(hub: Any, *, fresh: bool) -> dict[str, Any]:
    # Rulings are made against the notebook as it is now, not as it was when a tab last looked.
    if hub.snap is None or fresh:
        await hub.refresh()
    if hub.snap is None:
        raise refuse("The notebook could not be read just now.", 503)
    return hub.snap


def _opened(snap: dict[str, Any], actor: str) -> dict[str, Any]:
    """The snapshot with the reading marks of the person asking, as the old server's was."""
    return {**snap, "opened": (snap.get("readers") or {}).get(actor) or {}}


async def _assign(services: Any, hub: Any, card: dict[str, Any], by: str, extra: dict[str, Any]) -> str:
    """Approval is what makes it an assignment: the notebook gets the R#, attributed to the approver."""
    try:
        out = await act(services.flip, hub.root, POLICY_ACTOR if _is_policy(by) else by, "question.assign", {"id": card["question"], "route": card["route"], "holder": card["holder"],
                                                                          "prompt": card["ask"], "test": card["test"], "terms": card.get("terms")})
    except (FlipError, ActionError) as error:
        raise refuse(getattr(error, "message", str(error)), 422) from None
    m = ASSIGNMENT.search(out.get("output") or "")
    if not m:
        raise refuse(f"The notebook did not say which assignment it made: {out.get('output')}", 502)
    record(hub.root, by, "approved", {"id": card["id"], "assignment": m.group(1), "question": card["question"], **extra})
    return m.group(1)


def _start(services: Any, hub: Any, card: dict[str, Any], by: str, mode: str, snap: dict[str, Any]) -> str:
    q = next((x for x in snap["questions"] if x.get("id") == card["question"]), None)
    if q is None:
        raise refuse(f"Question {card['question']} is no longer in the notebook.", 409)
    nb = services.hubs.notebook_of(hub.slug) or {"slug": hub.slug, "title": hub.slug, "path": hub.root}
    spec = {
        "instructions": assignment_instructions(nb, {"question": card["question"], "questionText": q.get("text"), "assignment": card["assignment"],
                                                     "route": card["route"], "holder": card["holder"], "ask": card["ask"], "test": card["test"],
                                                     "terms": card.get("terms")}),
        "kickoff": kickoff(card),
        "label": f"Work {card['assignment']} on {card['question']}",
        "mode": mode,
    }
    try:
        state = services.runner.start_run(hub.slug, card["id"], spec)
    except RunRefused as error:
        raise refuse(error.message, getattr(error, "status", 409)) from None
    except (LookupError, ValueError) as error:
        raise refuse(str(error), 409) from None
    record(hub.root, by, "run.started", {"id": card["id"], "assignment": card["assignment"], "question": card["question"], "mode": mode})
    return state


async def apply_policy(services: Any, hub: Any, card_id: str, snap: dict[str, Any]) -> dict[str, Any]:
    """After a proposal is recorded: approve it by policy if the policy covers it, and start it.
    The caller holds the notebook's write lock. Returns what was done, for the answer."""
    cards = cards_of(hub.root)
    card = next((c for c in cards if c["id"] == card_id), None)
    if card is None or column_of(card) != "proposed":
        return {}
    why = waits_for_editor(card, read_story(hub.root), cards, flagged_out_of_scope(_rows(hub.root)))
    if why is not None:
        return {"waits": why} if AUTO_APPROVE_ROUTES else {}
    extra = {"policy": APPROVE_POLICY, "proposed_by": card.get("proposed_by")}
    if card.get("requested_by"):
        extra["requested_by"] = card["requested_by"]
    try:
        assignment = await _assign(services, hub, card, APPROVE_POLICY, extra)
    except AdminError as error:
        log.warning("%s: the policy could not approve %s: %s", hub.slug, card_id, error)
        return {"waits": f"The policy could not make the assignment: {error}"}
    done: dict[str, Any] = {"approved_by": APPROVE_POLICY, "assignment": assignment}
    if AUTO_START:
        card = card_of(hub.root, card_id)
        try:
            await hub.refresh()
            done["run"] = _start(services, hub, card, APPROVE_POLICY, "thorough", hub.snap or snap)
        except AdminError as error:
            done["not_started"] = str(error)
    return done


async def suggest(services: Any, hub: Any, snap: dict[str, Any], requested_by: str, *, limit: int | None = None) -> dict[str, Any]:
    """Ask the editor agent for proposals from the gaps, and record the good ones (then apply the policy)."""
    root = hub.root
    cards = cards_of(root)
    gaps = gaps_for(root, snap)
    try:
        raw = json.loads(await services.ask(editor_prompt(snap, gaps, cards, None if limit is None else {"limit": limit}), EDITOR_SCHEMA,
                                            cwd=root, timeout=SUGGEST_TIMEOUT, workload="board_suggest"))
    except Exception as error:  # noqa: BLE001 - said in the refusal
        raise refuse(f"The editor could not propose anything: {error}", 502) from None
    proposed: list[str] = []
    applied: dict[str, Any] = {}
    async with hub.lock:
        accepted = accept_proposals(raw, snap, cards_of(root))
        kept = accepted["accepted"] if limit is None else accepted["accepted"][:max(limit, 0)]
        for x in kept:
            cid = next_id("AS", [c["id"] for c in cards_of(root)])
            record(root, agent_actor(services), "proposed", {"id": cid, **x, "requested_by": requested_by})
            proposed.append(cid)
        for cid in proposed:
            done = await apply_policy(services, hub, cid, snap)
            if done:
                applied[cid] = done
    hub.poke()
    out: dict[str, Any] = {"proposed": proposed, "dropped": [d["reason"] for d in accepted["dropped"]], "gaps": len(gaps)}
    if applied:
        out["policy"] = applied
    return out


# --- the runner's side -----------------------------------------------------------------------------

def on_run(event: dict[str, Any]) -> None:
    """A run that ends writes its own bookkeeping, whoever is or is not looking at the board."""
    services = _services
    slug, card_id, state = event.get("slug"), event.get("id"), event.get("state")
    if services is None or state not in ("reported", "stopped", "failed"):
        return
    nb = services.hubs.notebook_of(slug)
    if nb is None:
        return
    root = nb["path"]
    card = card_of(root, card_id)
    if card is None or (card.get("run") or {}).get("state") != "running":
        return
    if state == "reported":
        record(root, agent_actor(services), "run.reported", {"id": card_id, "report": event.get("report")})
    else:
        by = _stoppers.pop(f"{slug}#{card_id}", None)
        # What a run had said when it was cut short is not a report, and is not kept as one.
        record(root, by if state == "stopped" and by else agent_actor(services), "run.stopped",
               {"id": card_id, **({"failed": True} if state == "failed" else {}), **({"reason": event["error"]} if event.get("error") else {})})
    _spawn(_after_run(services, slug, card_id, state))


def _spawn(coro: Any) -> None:
    try:
        task = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        return
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


_tasks: set[asyncio.Task[Any]] = set()


async def _after_run(services: Any, slug: str, card_id: str, state: str) -> None:
    try:
        hub = services.hubs.get(slug)
        # The notebook has moved; the synopsis is rewritten from what it now holds, if that is turned on.
        await hub.refresh()
        if not services.runner.busy(slug):
            hub.restand_soon()
        if state == "reported" and AUTO_CLOSE_REPORTED:
            async with hub.lock:
                card = card_of(hub.root, card_id)
                if card is not None and column_of(card) == "reported" and not close_blockers(card, hub.snap):
                    record(hub.root, CLOSE_POLICY, "closed", {"id": card_id, "assignment": card["assignment"], "question": card["question"],
                                                              "policy": CLOSE_POLICY, "note": f"Closed by policy: the run reported and {card['assignment']} has a finding on record."})
            hub.poke()
        if state == "reported":
            await auto_suggest(services, slug, "a run reported")
    except Exception:
        log.exception("%s: after run %s", slug, card_id)


def close_recovered(services: Any) -> list[str]:
    """Close the board's record of runs a restart cut off, as the runner lists them."""
    closed = []
    for r in list(getattr(services.runner, "recovered", None) or []):
        nb = services.hubs.notebook_of(r.get("slug"))
        if nb is None:
            continue
        card = card_of(nb["path"], r.get("id"))
        if card is None or (card.get("run") or {}).get("state") != "running":
            continue
        record(nb["path"], agent_actor(services), "run.stopped", {"id": r["id"], "reason": r.get("error") or "The run was cut off when the server restarted."})
        closed.append(f"{r['slug']}#{r['id']}")
    return closed


# --- the editor's own proposing ------------------------------------------------------------------

def _material(snap: dict[str, Any]) -> Any:
    return (tuple(sorted(str(q.get("id")) for q in snap.get("questions") or [] if q.get("status") == "open")),
            tuple(sorted((str(c.get("id")), str(c.get("status"))) for c in snap.get("claims") or [])),
            len(snap.get("sources") or []))


def _notice_change(slug: str, snap: dict[str, Any]) -> None:
    """Called with each new picture (off the event loop): a material change asks the editor."""
    seen = _material(snap)
    before = _seen.get(slug)
    _seen[slug] = seen
    if before is None or before == seen or _loop is None or _services is None:
        return
    services = _services
    try:
        _loop.call_soon_threadsafe(lambda: _spawn(auto_suggest(services, slug, "the notebook changed")))
    except RuntimeError:
        pass


async def auto_suggest(services: Any, slug: str, reason: str) -> dict[str, Any] | None:
    """The editor proposes on its own, bounded by the run cap and the budget. Off unless AUTO_SUGGEST."""
    if not AUTO_SUGGEST or slug in _suggesting:
        return None
    if time.monotonic() - _suggested_at.get(slug, -1e9) < SUGGEST_EVERY:
        return None
    _suggesting.add(slug)
    try:
        hub = services.hubs.get(slug)
        snap = await _snap(hub, fresh=False)
        if not any(q.get("status") == "open" for q in snap["questions"]):
            return None
        cards = cards_of(hub.root)
        cap = services.runner.max_runs
        open_cards = sum(1 for c in cards if column_of(c) in ("proposed", "approved", "running", "reported"))
        if open_cards >= cap or runs_used(cards) >= budget_of(read_story(hub.root)):
            return None
        if not gaps_for(hub.root, snap):
            return None
        _suggested_at[slug] = time.monotonic()
        out = await suggest(services, hub, snap, SUGGEST_POLICY, limit=cap - open_cards)
        log.info("%s: the editor proposed %s on its own (%s)", slug, out.get("proposed"), reason)
        return out
    except Exception as error:  # noqa: BLE001
        log.warning("%s: the editor could not propose on its own: %s", slug, error)
        return None
    finally:
        _suggesting.discard(slug)


# --- the digest ----------------------------------------------------------------------------------

def _when(v: Any) -> datetime | None:
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        t = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def digest(root: str, snap: dict[str, Any] | None, since: str | None, board_view: dict[str, Any]) -> dict[str, Any]:
    """What the board did since ``since``: assigned, run, reported and closed, by whom, and what
    is left for a person."""
    after = _when(since) if since else None
    rows = [r for r in _rows(root) if isinstance(r, dict) and isinstance(r.get("id"), str)]
    cards = {c["id"]: c for c in fold(effective(rows))}

    def fresh(r: dict[str, Any]) -> bool:
        t = _when(r.get("ts"))
        return after is None or (t is not None and t > after)

    def policy(r: dict[str, Any]) -> bool:
        return str(r.get("by") or "").startswith("policy:")

    def base(r: dict[str, Any]) -> dict[str, Any]:
        c = cards.get(r["id"]) or {}
        return {"id": r["id"], "question": r.get("question", c.get("question")), "assignment": r.get("assignment", c.get("assignment")),
                "route": c.get("route"), "ask": c.get("ask"), "by": r.get("by"), "at": r.get("ts"), "by_policy": policy(r)}

    assigned, started, reported, closed, reopened, declined = [], [], [], [], [], []
    for r in filter(fresh, rows):
        ev = r.get("event")
        if ev in ("approved", "adopted"):
            assigned.append({**base(r), "adopted": ev == "adopted", **({"note": r["note"]} if r.get("note") else {})})
        elif ev == "run.started":
            started.append({**base(r), "mode": r.get("mode"), **({"follow_up": True} if r.get("follow_up") else {})})
        elif ev == "run.reported":
            report = r.get("report")
            reported.append({**base(r), "first_paragraph": first_paragraph(report), "questions": report_questions(report),
                             "budget_spent": budget_spent(report)})
        elif ev == "run.stopped":
            started.append({**base(r), "stopped": True, "failed": bool(r.get("failed")), "reason": r.get("reason")})
        elif ev == "closed":
            closed.append({**base(r), "note": r.get("note")})
        elif ev == "reopened":
            reopened.append({**base(r), "why": r.get("why")})
        elif ev == "declined":
            declined.append({**base(r), "why": r.get("why")})
    exceptions = []
    for col in ("proposed", "reported", "approved"):
        for c in board_view["columns"][col]:
            if col == "proposed":
                if c.get("waits"):
                    exceptions.append({"id": c["id"], "column": col, "question": c["question"], "route": c["route"], "ask": c["ask"], "why": [c["waits"]]})
            elif col == "reported":
                exceptions.append({"id": c["id"], "column": col, "question": c["question"], "assignment": c["assignment"],
                                   "first_paragraph": first_paragraph((c.get("run") or {}).get("report")),
                                   "questions": report_questions((c.get("run") or {}).get("report")), "why": c.get("held") or []})
            else:
                state = (c.get("run") or {}).get("state")
                if state in ("stopped", "failed", "lost"):
                    exceptions.append({"id": c["id"], "column": col, "question": c["question"], "assignment": c["assignment"],
                                       "why": c.get("notes") or [f"The last run {state}."]})
    finished = [s for s in started if s.get("stopped")]
    started = [s for s in started if not s.get("stopped")]
    counts = {"assigned": len(assigned), "assigned_by_policy": sum(1 for x in assigned if x["by_policy"]),
              "started": len(started), "started_by_policy": sum(1 for x in started if x["by_policy"]),
              "reported": len(reported), "stopped": len(finished), "closed": len(closed),
              "closed_by_policy": sum(1 for x in closed if x["by_policy"]), "reopened": len(reopened), "declined": len(declined),
              "questions": sum(len(x["questions"]) for x in reported), "exceptions": len(exceptions),
              "working": board_view["working"], "waiting": board_view["waiting"]}
    return {"since": since or None, "assigned": assigned, "started": started, "reported": reported, "stopped": finished, "closed": closed,
            "reopened": reopened, "declined": declined, "counts": counts, "exceptions": exceptions, "policy": board_view["policy"]}


# --- the routes --------------------------------------------------------------------------------------

def register(admin: Any, services: Any) -> None:
    global _services
    _services = services

    @admin.on_startup
    async def board_started() -> None:
        global _loop
        _loop = asyncio.get_running_loop()
        services.runner.on_run(on_run)
        try:
            close_recovered(services)
        except Exception:
            log.exception("closing the board's record of runs a restart cut off failed")

    def hub_of(slug: Any) -> Any:
        return services.open_hub(admin, slug)

    @admin.read("/nb/{slug}/board")
    async def read_board(ctx: Any) -> dict[str, Any]:
        hub = hub_of(ctx.path_params["slug"])
        snap = await _snap(hub, fresh=False)
        return await asyncio.to_thread(view, hub.root, snap, hub.slug, services)

    @admin.read("/nb/{slug}/board/digest")
    async def read_digest(ctx: Any) -> dict[str, Any]:
        hub = hub_of(ctx.path_params["slug"])
        since = ctx.query.get("since") or None
        if since and _when(since) is None:
            raise refuse("since must be an ISO date and time, such as 2026-11-24T09:00:00Z.")
        snap = await _snap(hub, fresh=False)
        shown = await asyncio.to_thread(view, hub.root, snap, hub.slug, services)
        return await asyncio.to_thread(digest, hub.root, snap, since, shown)

    @admin.read("/nb/{slug}/board/{card}")
    async def read_card(ctx: Any) -> dict[str, Any]:
        hub = hub_of(ctx.path_params["slug"])
        card_id = ctx.path_params["card"]
        snap = await _snap(hub, fresh=False)
        shown = await asyncio.to_thread(view, hub.root, snap, hub.slug, services)
        found = next((c for c in [*(c for col in shown["columns"].values() for c in col), *shown["declined"]] if c.get("id") == card_id), None)
        if found is None:
            raise admin.NotFound("There is no such card on this board.")
        return found

    @admin.command("board-propose")
    async def board_propose(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        snap = await _snap(hub, fresh=True)
        detail = proposal(p, snap)
        async with hub.lock:
            row = record(hub.root, ctx.actor, "proposed", {"id": next_id("AS", [c["id"] for c in cards_of(hub.root)]), **detail})
            done = await apply_policy(services, hub, row["id"], snap)
        hub.poke()
        return {"id": row["id"], **done}

    @admin.command("board-suggest")
    async def board_suggest(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        snap = _opened(await _snap(hub, fresh=True), ctx.actor)
        if not any(q.get("status") == "open" for q in snap["questions"]):
            raise refuse("There is no open question to assign reporting on. Ask one first.", 409)
        if not await asyncio.to_thread(gaps_for, hub.root, snap):
            return {"proposed": [], "dropped": [], "gaps": 0, "note": "The notebook shows nothing missing that an assignment would close: "
                    "every open question has work on it and every claim in play has more than one opened source."}
        actor = ctx.actor

        async def work(progress: Any) -> dict[str, Any]:
            return await suggest(services, hub, snap, actor)

        return services.jobs.start("board-suggest", work, slug=hub.slug, by=actor)

    @admin.command("board-adopt")
    async def board_adopt(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        snap = await _snap(hub, fresh=True)
        q = next((x for x in snap["questions"] if x.get("id") == p.get("question")), None)
        task = next((x for x in (q or {}).get("reporting") or [] if x.get("id") == p.get("assignment")), None)
        if task is None:
            raise refuse("The notebook has no such assignment.", 404)
        async with hub.lock:
            cards = cards_of(hub.root)
            had = next((c for c in cards if c["question"] == q["id"] and c["assignment"] == task["id"]), None)
            if had is not None:
                return {"id": had["id"]}
            detail = {"id": next_id("AS", [c["id"] for c in cards]), "question": q["id"], "assignment": task["id"], "route": task.get("route"),
                      "holder": task.get("holder"), "ask": task.get("prompt"), "test": task.get("test")}
            if task.get("terms"):
                detail["terms"] = task["terms"]
            row = record(hub.root, ctx.actor, "adopted", detail)
        hub.poke()
        return {"id": row["id"]}

    @admin.command("board-approve")
    async def board_approve(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "editor")
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            card = card_of(hub.root, p.get("id"))
            allow(card, "approve")
            extra = {"note": _text(p["note"], "The note", 600)} if _filled(p.get("note")) else {}
            assignment = await _assign(services, hub, card, ctx.actor, extra)
        hub.poke()
        return {"id": card["id"], "assignment": assignment}

    @admin.command("board-decline")
    async def board_decline(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "editor")
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            card = card_of(hub.root, p.get("id"))
            allow(card, "decline")
            record(hub.root, ctx.actor, "declined", {"id": card["id"], "why": _text(p.get("why"), "Why it is declined", 600)})
        hub.poke()
        return {"id": card["id"]}

    @admin.command("board-start")
    async def board_start(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            card = card_of(hub.root, p.get("id"))
            # The journal says an agent is on it and none is (the server restarted mid-run): close
            # that run's record, so the assignment can be picked up again.
            if card is not None and column_of(card) == "running" and services.runner.run_state(hub.slug, card["id"]) not in ("waiting", "running"):
                record(hub.root, ctx.actor, "run.stopped", {"id": card["id"], "reason": "The run was cut off when the server restarted."})
                card = card_of(hub.root, p.get("id"))
            allow(card, "start")
            snap = await _snap(hub, fresh=True)
            state = _start(services, hub, card, ctx.actor, "quick" if p.get("mode") == "quick" else "thorough", snap)
        hub.poke()
        return {"id": card["id"], "state": state}

    @admin.command("board-stop")
    async def board_stop(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        card = card_of(hub.root, p.get("id"))
        allow(card, "stop")
        _stoppers[f"{hub.slug}#{card['id']}"] = ctx.actor
        was = await services.runner.stop_run(hub.slug, card["id"])
        # No live run behind the journal's "running" (the server restarted): close the record here.
        if was is None:
            async with hub.lock:
                record(hub.root, ctx.actor, "run.stopped", {"id": card["id"], "reason": "There was no live run to stop."})
        hub.poke()
        return {"id": card["id"]}

    @admin.command("board-say")
    async def board_say(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        card = card_of(hub.root, p.get("id"))
        allow(card, "say")
        message = _text(p.get("text"), "The message", 8000)
        following = column_of(card) == "reported"
        mode = "quick" if p.get("mode") == "quick" else "thorough"
        try:
            await services.runner.say_run(hub.slug, card["id"], message, mode)
        except RunRefused as error:
            raise refuse(error.message, getattr(error, "status", 409)) from None
        # A follow-up to a finished report sets the agent working again; the card goes back with it.
        if following:
            async with hub.lock:
                record(hub.root, ctx.actor, "run.started", {"id": card["id"], "assignment": card["assignment"], "question": card["question"],
                                                            "mode": mode, "follow_up": True})
        hub.poke()
        return {"id": card["id"]}

    @admin.command("board-close")
    async def board_close(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            card = card_of(hub.root, p.get("id"))
            allow(card, "close")
            record(hub.root, ctx.actor, "closed", {"id": card["id"], "assignment": card["assignment"], "question": card["question"],
                                                   **({"note": _text(p["note"], "The note", 1000)} if _filled(p.get("note")) else {})})
        hub.poke()
        return {"id": card["id"]}

    @admin.command("board-reopen")
    async def board_reopen(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "editor")
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            card = card_of(hub.root, p.get("id"))
            if card is None:
                raise refuse("There is no such card on this board.", 404)
            if column_of(card) not in ("done", "declined"):
                raise refuse("Only a closed card or a declined proposal can be reopened.", 409)
            record(hub.root, ctx.actor, "reopened", {"id": card["id"], **({"assignment": card["assignment"]} if card.get("assignment") else {}),
                                                     "question": card["question"], **({"why": _text(p["why"], "Why it is reopened", 600)} if _filled(p.get("why")) else {})})
            column = column_of(card_of(hub.root, card["id"]))
        hub.poke()
        return {"id": card["id"], "column": column}
