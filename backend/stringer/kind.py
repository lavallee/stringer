"""Choosing the kind of work from the question. flip's kinds are contracts for what a finished
notebook looks like; a reporter should not have to learn that vocabulary to start. The agent
reads the question against each kind's own description and picks; if the agent is not
available, a few plain rules do, and say so.
"""
from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

Ask = Callable[[str, dict[str, Any]], Awaitable[str]]

_WS = "\t\n\v\f\r    -     　﻿"
_RUN = re.compile(f"[{_WS}]+")


def clean(s: Any) -> str:
    """Whitespace runs to one space, trimmed (JavaScript's ``\\s``)."""
    return _RUN.sub(" ", "" if s is None else str(s)).strip(" ")


_F = re.IGNORECASE | re.ASCII  # JavaScript's \b is ASCII, and so is its /i without /u for these words

#: The fallback: what the wording alone suggests. Order matters; the first match wins.
RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("forward-set", re.compile(r"\b(forecast|predict|odds|likely to|what to watch|will\b[^?]*\bby (20\d\d|next|the end))", _F),
     "it asks what will happen, which calls for dated forecasts that can be resolved"),
    ("lit-review", re.compile(r"\b(literature|published (record|research)|what does the (research|evidence|science) say|studies (show|say|find)|systematic review|meta-analysis)\b", _F),
     "it asks what the published record says"),
    ("decision-packet", re.compile(r"\b(should (we|i|the)|which (vendor|option|tool|provider)|buy or build|worth (buying|adopting|switching)|recommend)\b", _F),
     "it is a decision someone has to make"),
    ("data-investigation", re.compile(r"\b(dataset|data set|spreadsheet|csv|records request|the data (show|say)|analy[sz]e the)\b", _F),
     "it starts from a dataset"),
    ("scout", re.compile(r"\b(is there a story|worth (a look|pursuing|chasing)|anything (to|in) (this|it)|quick look)\b", _F),
     "it asks whether there is anything here before committing to it"),
]


def by_rules(question: str, kinds: list[dict[str, Any]]) -> dict[str, str]:
    have = {k.get("id") for k in kinds}
    for kid, pattern, why in RULES:
        if kid in have and pattern.search(question):
            return {"kind": kid, "why": f"Chosen from the wording: {why}.", "by": "rules"}
    fallback = "pursuit" if "pursuit" in have else (kinds[0].get("id") if kinds and kinds[0].get("id") is not None else "ledger")
    return {"kind": fallback, "why": "Chosen by default: one question to chase down to a banded answer.", "by": "rules"}


def prompt(question: str, kinds: list[dict[str, Any]]) -> str:
    rows = []
    for k in kinds:
        aka = k.get("aka") or []
        also = f" (also called: {', '.join(str(a) for a in aka)})" if aka else ""
        rows.append(f"- {k.get('id')}: {clean(k.get('summary'))}{also}")
    listing = "\n".join(rows)
    return f"""A reporter is opening a research notebook and has typed what they want to find out. Choose the kind of notebook that fits. Each kind is a contract for what the finished work looks like.

Kinds:
{listing}

What the reporter typed:
\"\"\"
{question}
\"\"\"

Choose by what a finished answer to this would have to be, not by keywords. A single question with a checkable answer is a pursuit. Use "engagement" only if the text says the work is confidential client work. If two fit, take the one with the lighter contract. Do not run any commands or read any files.

Reply with the kind id and one plain sentence, addressed to the reporter, saying why this kind fits their question. No jargon from the kind descriptions."""


def schema(kinds: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": [k.get("id") for k in kinds]}, "why": {"type": "string"}},
        "required": ["kind", "why"],
        "additionalProperties": False,
    }


async def choose_kind(question: str, kinds: list[dict[str, Any]], ask: Ask | None) -> dict[str, str]:
    """``ask(prompt, schema)`` is the agent's one-shot answer; ``None`` when there is no agent."""
    q = clean(question)
    if not q or not kinds:
        return by_rules(q, kinds)
    if ask is not None:
        try:
            out = json.loads(await ask(prompt(q, kinds), schema(kinds)))
            if isinstance(out, dict) and any(k.get("id") == out.get("kind") for k in kinds) and clean(out.get("why")):
                return {"kind": out["kind"], "why": clean(out["why"]), "by": "agent"}
        except Exception:  # noqa: BLE001
            pass  # no agent, a timeout, or an answer that isn't the shape asked for: fall through
    return by_rules(q, kinds)
