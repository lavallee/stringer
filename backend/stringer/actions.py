"""What a reporter can do to a notebook from the workbench. Each action is one flip command,
attributed to the person, so the notebook records who ruled on what. Nothing here is free
text handed to a shell: every argument is placed by name.

The table is the single guard point for what ``act`` may run.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .flip import Flip


class ActionError(ValueError):
    """The request names an unknown action or its parameters do not hold up."""


def _need(v: Any, what: str) -> str:
    s = v.strip() if isinstance(v, str) else ""
    if not s:
        raise ActionError(f"{what} is required.")
    return s


def _id(v: Any, prefix: str) -> str:
    s = _need(v, "An id")
    if not re.fullmatch(f"{prefix}\\d+", s):
        raise ActionError(f'"{s}" is not a valid id here.')
    return s


def _one_of(v: Any, allowed: list[str], what: str) -> str:
    if v not in allowed:
        raise ActionError(f"{what} must be one of: {', '.join(allowed)}.")
    return v


def _url(v: Any) -> str:
    s = _need(v, "A URL")
    if not re.match(r"^https?://", s):
        raise ActionError("That is not an http(s) URL.")
    return s


def _opt(flag: str, v: Any) -> list[str]:
    return [flag, v.strip()] if isinstance(v, str) and v.strip() else []


def _step(v: Any) -> str:
    # Number.isSafeInteger: an integer (not a bool) within 2**53.
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or abs(v) > 2**53 - 1 or v < 0:
        raise ActionError("The reviewed step count is required.")
    return str(int(v))


def _list(v: Any, what: str = "Supply the cited sources as a list.") -> list[Any]:
    if v is None:
        return []
    if not isinstance(v, list):
        raise ActionError(what)
    return v


SOURCE = "[A-Z]{1,2}"
INDEPENDENCE = ["independent", "corroborated", "self-reported", "derivative"]
BASIS = ["official-record", "platform-data", "measured", "survey", "panel", "single-operator", "synthesis", "spoken-management-remarks"]
CLAIM_STATUS = ["asserted", "verified", "needs-2nd", "unconfirmed", "false-positive", "retracted"]
STANCE = ["pursuing", "holding", "abstaining", "rejecting"]
CLOSE = ["split", "yielded", "counter-example", "dead-end", "superseded"]


def _question_evidence(p: dict[str, Any]) -> list[str]:
    if p.get("answers") and p.get("zero_yield"):
        raise ActionError("An empty probe cannot also have an answer scope.")
    argv = ["question", "note", _id(p.get("id"), "Q")]
    if p.get("answers"):
        argv += ["--answers", _one_of(p["answers"], ["as-worded", "narrower", "adjacent"], "Scope")]
    if p.get("zero_yield"):
        argv += ["--zero-yield", _one_of(p["zero_yield"], ["saturated", "bad-reformulation", "corpus-gap", "entity-collision"], "Empty probe cause")]
    for source in dict.fromkeys(_list(p.get("sources"))):  # a Set, in first-seen order
        argv += ["--source", _id(source, SOURCE)]
    return [*argv, "--", _need(p.get("text"), "The note")]


def _question_park(p: dict[str, Any]) -> list[str]:
    until = _need(p.get("until"), "A review date")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
        raise ActionError("The review date must be YYYY-MM-DD.")
    return ["question", "dormant", _id(p.get("id"), "Q"), "--until", until, *_opt("--note", p.get("note"))]


def _source_add(p: dict[str, Any]) -> list[str]:
    target = _need(p.get("url"), "A URL or DOI")
    if target.startswith("-"):
        raise ActionError("That is not a URL.")
    return ["add-source", target, *_opt("--note", p.get("note"))]


def _kind_adopt(p: dict[str, Any]) -> list[str]:
    kind = _need(p.get("kind"), "A kind")
    if not re.fullmatch(r"[a-z0-9-]+", kind):
        raise ActionError("Unknown kind.")
    return ["kind", "adopt", kind]


def _draft_save(p: dict[str, Any]) -> list[str]:
    _need(p.get("note"), "The manuscript")
    return ["draft", "save", "--file", "-", "--because=" + _need(p.get("because"), "What changed"),
            "--from-version", "none" if p.get("base") == "none" else _id(p.get("base"), "v"), *_opt("--from-sha", p.get("sha"))]


def _question_revise(p: dict[str, Any]) -> list[str]:
    _need(p.get("note"), "The revised answer")
    return ["question", "revise", _id(p.get("id"), "Q"), "--file", "-", "--from-version", _id(p.get("base"), "v"),
            *_opt("--from-sha", p.get("sha")), *_opt("--because", p.get("because"))]


def _source_authority(p: dict[str, Any]) -> list[str]:
    tail = ["--clear-authority"] if p.get("clear") is True else [
        "--authority-role", _one_of(p.get("role"), ["issuer", "custodian"], "Role"),
        "--authority-for=" + _need(p.get("scope"), "Scope"), "--authority-limit=" + _need(p.get("limit"), "Limit")]
    return ["grade", _id(p.get("id"), SOURCE), *_opt("--from-assessment", p.get("base")), *tail]


#: action name -> (params) -> flip argv
ACTIONS: dict[str, Callable[[dict[str, Any]], list[str]]] = {
    "question.add": lambda p: ["question", "add", _need(p.get("text"), "The question")],
    "question.note": lambda p: ["question", "note", _id(p.get("id"), "Q"), _need(p.get("text"), "The note")],
    "question.assign": lambda p: ["question", "assign", _id(p.get("id"), "Q"), "--route",
                                  _one_of(p.get("route"), ["records", "interview", "response", "replicate", "rival"], "Approach"),
                                  "--holder=" + _need(p.get("holder"), "Evidence holder"), "--ask=" + _need(p.get("prompt"), "Question"),
                                  "--test=" + _need(p.get("test"), "Test"), *_opt("--terms", p.get("terms"))],
    "question.exchange": lambda p: ["question", "report", _id(p.get("id"), "Q"), _id(p.get("rid"), "R"), "reply",
                                    "--from-step", _step(p.get("expected")),
                                    "--asked=" + _need(p.get("prompt"), "Question asked"),
                                    "--attribution=" + _need(p.get("attribution"), "Agreed attribution"),
                                    "--", _need(p.get("reply"), "Reply")],
    "question.report": lambda p: ["question", "report", _id(p.get("id"), "Q"), _id(p.get("rid"), "R"),
                                  _one_of(p.get("kind"), ["asked", "reply", "declined", "no-reply", "finding"], "Step"),
                                  "--from-step", _step(p.get("expected")),
                                  *(["--source", _id(p["source"], SOURCE)] if p.get("source") else []),
                                  "--", _need(p.get("text"), "What happened")],
    "source.authority": _source_authority,
    "question.evidence": _question_evidence,
    "draft.save": _draft_save,
    "question.revise": _question_revise,
    "question.answer": lambda p: ["question", "answer", _id(p.get("id"), "Q"), *_opt("--note", p.get("note"))],
    "question.park": _question_park,
    "question.close": lambda p: ["question", "close", _id(p.get("id"), "Q"), "--reason", _one_of(p.get("reason"), CLOSE, "The reason"),
                                 *_opt("--note", p.get("note"))],
    "question.reopen": lambda p: ["question", "reopen", _id(p.get("id"), "Q"), "--because", _need(p.get("because"), "Why it is reopening")],
    "source.add": _source_add,
    "source.grade": lambda p: ["grade", _id(p.get("id"), SOURCE), *_opt("--from-assessment", p.get("base")),
                               "--independence", _one_of(p.get("independence"), INDEPENDENCE, "Independence"),
                               "--basis", _one_of(p.get("basis"), BASIS, "Basis"),
                               *_opt("--method", p.get("method")), *_opt("--notes", p.get("notes"))],
    "pass": lambda p: ["pass", _need(p.get("text"), "What was ruled out"), "--reason", _need(p.get("reason"), "The reason"), *_opt("--url", p.get("url"))],
    "claim.add": lambda p: ["claim", "add", _need(p.get("text"), "The claim"),
                            *[x for s in _list(p.get("sources")) for x in ("--source", _id(s, SOURCE))],
                            *(["--load-bearing"] if p.get("load_bearing") else []), *_opt("--notes", p.get("notes"))],
    "claim.status": lambda p: ["claim", "status", _id(p.get("id"), "C"), _one_of(p.get("status"), CLAIM_STATUS, "Status"), *_opt("--because", p.get("because"))],
    "claim.stance": lambda p: ["claim", "stance", _id(p.get("id"), "C"), _one_of(p.get("stance"), STANCE, "Stance"),
                               "--because", _need(p.get("because"), "Why"), *_opt("--falsifier", p.get("falsifier"))],
    "claim.cite": lambda p: ["claim", "source", "add", _id(p.get("id"), "C"), _id(p.get("source"), SOURCE)],
    "decide": lambda p: ["decide", "--question", _need(p.get("question"), "The fork"), "--decision", _need(p.get("decision"), "The decision"),
                         "--why", _need(p.get("why"), "Why")],
    "find": lambda p: ["find", _need(p.get("query"), "A search"), "--json"],
    "lead.add": lambda p: ["lead", "add", _url(p.get("url")), *_opt("--title", p.get("title")), *_opt("--note", p.get("note"))],
    "lead.dismiss": lambda p: ["lead", "dismiss", _url(p.get("url")), *_opt("--reason", p.get("reason"))],
    "directive.add": lambda p: ["directive", "add", _need(p.get("text"), "The guidance")],
    "directive.withdraw": lambda p: ["directive", "withdraw", _id(p.get("id"), "DR"), *_opt("--because", p.get("because"))],
    "source.read": lambda p: ["source", "read", _id(p.get("id"), SOURCE)],
    "kind.adopt": _kind_adopt,
    "log": lambda p: ["log", _need(p.get("text"), "The note")],
}

ACTION_NAMES = list(ACTIONS)
VOCAB = {"INDEPENDENCE": INDEPENDENCE, "BASIS": BASIS, "CLAIM_STATUS": CLAIM_STATUS, "STANCE": STANCE, "CLOSE": CLOSE}
_STDIN = {"draft.save", "question.revise"}


def argv_for(action: Any, params: Any) -> list[str]:
    """The flip argv for an action, or ``ActionError`` with the reason it cannot run."""
    build = ACTIONS.get(action) if isinstance(action, str) else None
    if build is None:
        raise ActionError(f'Unknown action "{action}".')
    return build(params if isinstance(params, dict) else {})


async def act(flip: Flip, root: str, actor: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Run one action as ``actor``. The caller holds the notebook's write lock: flip is
    single-writer, and two commands allocating an id at once can collide."""
    argv = argv_for(action, params)
    out = await flip.run(root, argv, actor=actor, input=params.get("note") if action in _STDIN else None,
                         timeout=180.0 if action == "find" else 120.0)
    return {"ok": True, "output": out.strip()}
