"""The signal desk and the commission.

A signal is a lead before it is a notebook: a tip, a document, an odd number, a reader's
question. The desk keeps every signal in one append-only journal (``<desk>/.desk/signals.jsonl``)
and folds it into the present (``logic/signals.py``). Most signals end at watch or close; those
are outcomes, not failures. Advancing one writes a commission (``<notebook>/story/commission.json``)
and opens a pursuit, a flip notebook.

  GET  /api/signals                       {signals, today}: the folded signals, each with the
                                          agent's pending ``draft`` when there is one
  POST /api/commands/signal-add           {text, source?: {url?, note?}}
  POST /api/commands/signal-edit          {id, text?, source?}
  POST /api/commands/signal-triage        {id, dimension, mark, note?}  a person's mark; or
                                          {id, accept_draft: true}  the whole draft becomes theirs;
                                          or {id, dismiss_draft: true}
  POST /api/commands/signal-watch         {id, note, until?}   "look again when..."
  POST /api/commands/signal-route         {id, to, note?}
  POST /api/commands/signal-close         {id, reason}
  POST /api/commands/signal-reopen        {id, note?}
  POST /api/commands/signal-draft         {id, what: "triage" | "commission"}: the agent's proposal,
                                          not saved; with ``save: true`` and what "triage", a job that
                                          stores the draft on the signal (below)
  POST /api/commands/signal-commission    {id, ...commission fields}; editor; opens the pursuit
  POST /api/commands/commission-save      {slug, ...commission fields, revise?}  editor; a notebook
                                          opened without a commission (or revised on purpose)
  POST /api/commands/commission-draft     {slug}: the agent's commission draft, not saved
  desk(ctx, services)                     the same as the GET, under ``features.signals``
  picture(root, snap)                     the notebook's commission, or None

The commission carries, beside the old fields, three optional ones: ``standards`` (partial
tightenings of the desk's standards, refused if they would loosen them), ``budget`` (plain
numbers the agent is told: ``sources`` to capture, ``runs``) and ``scope`` (what is in and out).

The agent's triage draft (the design's "hand triage on eight dimensions" becomes "a draft a person
edits"): when a signal is added the agent drafts all eight dimensions and a one-paragraph
recommendation, in the background, as the journal row ``signal.triage.draft`` attributed to the
agent. A draft is never a mark. The person accepts it whole (``accept_draft``: the marks are
written as theirs, for the dimensions they have not already marked), edits any dimension, or
ignores it. The eight dimensions are never summed.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

from ..authz import need
from ..flip import FlipError
from ..logic.signals import (
    COMMISSION_FIELDS,
    SignalRefusal,
    can_move,
    can_triage,
    clean,
    fold,
    today,
    utf16_len,
    utf16_slice,
    validate_add,
    validate_commission,
    validate_edit,
    validate_move,
    validate_triage,
)
from ..logic.standards import DEFAULT_STANDARDS, _flatten, _tighten_kind, effective
from ..logic.story import STORY_FILES, TRIAGE, TRIAGE_MARKS
from ..store import desk_dir, journal, next_id, now_iso, read_json, story_dir, write_json
from ..story import story_journal

name = "signals"

#: Policy: when a signal is added, the agent drafts its triage in the background. Adding never
#: waits on it, and with no agent there is simply no draft.
AUTO_DRAFT_TRIAGE = True

RECOMMENDATIONS = ("watch", "route", "close", "commission")
BUDGET_KEYS = ("sources", "runs")
BUDGET_MAX = 10_000
SCOPE_MAX = 4_000
ASK_TIMEOUT = 90.0

def _lock(services: Any) -> asyncio.Lock:
    """The one lock for the desk's signals journal (ids are read, then written). Kept on the
    services, so it belongs to the running app's event loop."""
    lock = getattr(services, "signals_lock", None)
    if lock is None:
        lock = services.signals_lock = asyncio.Lock()
    return lock


def _clip(s: Any, n: int) -> str:
    text = "" if s is None else str(s)
    return utf16_slice(text, 0, n) + "…" if utf16_len(text) > n else text


def _said(s: Any) -> str:
    """One clipped sentence, ending in its own punctuation."""
    t = _clip(clean(s), 200)
    return t if re.search(r"[.?!…]$", t) else f"{t}."


def signals_journal(desk: str):
    return journal(os.path.join(desk_dir(desk), "signals.jsonl"))


def commission_file(root: str) -> str:
    return os.path.join(story_dir(root), STORY_FILES["commission"])


# ---- reading --------------------------------------------------------------------------------


def _pending_drafts(rows: list[Any]) -> dict[str, dict[str, Any]]:
    """The agent's latest triage draft per signal that no person has accepted or dismissed since."""
    drafts: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        event = row.get("event")
        if event == "signal.triage.draft" and isinstance(row.get("triage"), dict):
            drafts[row["id"]] = {"by": row.get("by"), "at": row.get("ts"), "triage": row["triage"],
                                 "recommendation": row.get("recommendation")}
        elif event in ("signal.triage.accept", "signal.triage.dismiss"):
            drafts.pop(row["id"], None)
    return drafts


def read_signals(desk: str) -> list[dict[str, Any]]:
    rows = signals_journal(desk).read()
    signals = fold(rows)
    drafts = _pending_drafts(rows)
    for s in signals:
        if s["id"] in drafts and can_triage(s):
            s["draft"] = drafts[s["id"]]
    return signals


def _signal_of(admin: Any, desk: str, id: Any) -> dict[str, Any]:
    s = next((x for x in read_signals(desk) if x["id"] == id), None)
    if s is None:
        raise admin.NotFound(f"No signal {id} on this desk.")
    return s


def picture(root: str, snap: Any = None) -> Any:
    """The notebook's commission, or None."""
    try:
        return read_json(commission_file(root), None)
    except (ValueError, OSError):
        return None


def desk(ctx: Any, services: Any) -> dict[str, Any]:
    return {"signals": read_signals(services.settings.desk), "today": today()}


# ---- the agent's drafts: proposals a person edits and confirms ------------------------------


def describe_signal(s: dict[str, Any]) -> str:
    source = s.get("source") or {}
    lines = [f"Signal {s['id']}: {s['text']}",
             source.get("url") and f"Where it came from: {source['url']}",
             source.get("note") and f"About its source: {source['note']}"]
    for d in TRIAGE:
        t = (s.get("triage") or {}).get(d["id"])
        if t:
            lines.append(f"Triage, {d['label']}: {t['mark']}" + (f". {t['note']}" if t.get("note") else ""))
    if s.get("watch"):
        lines.append(f"Being watched: look again when {s['watch']['note']}"
                     + (f" (by {s['watch']['until']})" if s["watch"].get("until") else ""))
    if s.get("routed"):
        lines.append(f"Routed to {s['routed']['to']}" + (f": {s['routed']['note']}" if s["routed"].get("note") else ""))
    return "\n".join(x for x in lines if x)


def triage_schema(recommend: bool = False) -> dict[str, Any]:
    marks = {d["id"]: {"type": "object", "properties": {"mark": {"type": "string", "enum": TRIAGE_MARKS}, "note": {"type": "string"}},
                       "required": ["mark", "note"], "additionalProperties": False} for d in TRIAGE}
    required = [d["id"] for d in TRIAGE]
    if recommend:
        marks["recommendation"] = {"type": "object", "properties": {"action": {"type": "string", "enum": list(RECOMMENDATIONS)},
                                                                    "reason": {"type": "string"}},
                                   "required": ["action", "reason"], "additionalProperties": False}
        required.append("recommendation")
    return {"type": "object", "properties": marks, "required": required, "additionalProperties": False}


def triage_prompt(s: dict[str, Any], recommend: bool = False) -> str:
    dims = "\n".join(f"- {d['id']} ({d['label']}): {d['ask']}" for d in TRIAGE)
    who = ("A person will read the draft and accept it, change any dimension or ignore it."
           if recommend else "A person will read each proposal and keep, change or discard it.")
    advice = ("\n\nThen recommend one next move for the lead as a whole: watch, route, close or commission, "
              "with the reason in a short paragraph of plain sentences. The recommendation is advice; the person decides. "
              "It is not a score and must not be derived by adding the dimensions up." if recommend else "")
    return f"""A reporter's desk holds a lead that is not yet a story. Propose a triage of it, one dimension at a time. {who}

The dimensions are separate judgments. Do not combine them, rank them or give an overall verdict.
{dims}

Marks: strong, some, weak, or unknown. Use "unknown" whenever the lead itself does not tell you; say in the note what would settle it. Notes are one or two plain sentences. Use only what is written below: do not add facts about people, places or events, and do not run commands or read files.{advice}

The lead:
\"\"\"
{describe_signal(s)}
\"\"\""""


def commission_schema() -> dict[str, Any]:
    props: dict[str, Any] = {f["id"]: ({"type": "array", "items": {"type": "string"}} if f.get("list") else {"type": "string"})
                             for f in COMMISSION_FIELDS}
    props["scope"] = {"type": "string"}
    props["budget"] = {"type": "object", "properties": {k: {"type": "integer"} for k in BUDGET_KEYS},
                       "required": list(BUDGET_KEYS), "additionalProperties": False}
    props["standards"] = {"type": "array", "items": {"type": "object", "properties": {"param": {"type": "string"}, "value_json": {"type": "string"}},
                                                      "required": ["param", "value_json"], "additionalProperties": False}}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def tightenable() -> list[str]:
    """The desk-standard parameters a commission may tighten, with the desk's value."""
    return [f"{path} (desk: {json.dumps(v)})" for path, v in _flatten(DEFAULT_STANDARDS).items()
            if _tighten_kind(path) is not None and not path.endswith(".says")]


def commission_prompt(material: str) -> str:
    fields = "\n".join(f"- {f['id']}: {f['label']}. {f['hint']}" for f in COMMISSION_FIELDS)
    tight = "\n".join(f"- {t}" for t in tightenable())
    return f"""A reporter is deciding whether to open a pursuit: a bounded inquiry with one question, an audience and an answer standard. Draft its commission. A person will edit every field before anything is saved.

Fields:
{fields}
- scope: what is in and out of the inquiry, in plain words.
- budget: plain numbers the agent will be told, sources (how many sources to capture) and runs (how many agent runs at most).
- standards: only where the question truly needs a stricter bar than the desk's, a list of {{param, value_json}} naming a parameter from the list below and a stricter value as JSON. A commission may only tighten; leave the list empty when the desk standard will do.

Parameters that may be tightened:
{tight}

Write the question as one checkable sentence ending in a question mark. Rivals are other explanations for the same signal that the reporting must rule in or out. Stop and reopen conditions are observable events, not moods. Keep each field short. Use only the material below: do not add facts, names or numbers it does not contain, and do not run commands or read files. Where the material cannot tell you something, say what is not yet known rather than guessing.

Material:
\"\"\"
{material}
\"\"\""""


def tidy_triage(raw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for d in TRIAGE:
        p = raw.get(d["id"]) if isinstance(raw, dict) else None
        if isinstance(p, dict) and p.get("mark") in TRIAGE_MARKS:
            out[d["id"]] = {"mark": p["mark"], "note": clean(p.get("note"))}
    return out


def tidy_recommendation(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, dict) or raw.get("action") not in RECOMMENDATIONS:
        return None
    reason = re.sub(r"[ \t]+", " ", str(raw.get("reason") or "")).strip()
    return {"action": raw["action"], "reason": reason} if reason else None


def tidy_commission(raw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in COMMISSION_FIELDS:
        v = raw.get(f["id"]) if isinstance(raw, dict) else None
        out[f["id"]] = [c for c in (clean(x) for x in v) if c][:8] if f.get("list") and isinstance(v, list) else [] if f.get("list") else clean(v)
    return out


def tidy_extras(raw: Any) -> dict[str, Any]:
    """The model's scope, budget and standards, kept only if they hold up; never an error."""
    out: dict[str, Any] = {"scope": "", "budget": {}, "standards": {}}
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get("scope"), str):
        out["scope"] = raw["scope"].strip()[:SCOPE_MAX]
    try:
        out["budget"] = check_budget(raw.get("budget")) if raw.get("budget") else {}
    except SignalRefusal:
        pass
    wanted: dict[str, Any] = {}
    for item in raw.get("standards") if isinstance(raw.get("standards"), list) else []:
        try:
            param, value = str(item["param"]).strip(), json.loads(item["value_json"])
        except (KeyError, TypeError, ValueError):
            continue
        node = wanted
        parts = param.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
    if wanted:
        # Keep only what the desk standard lets a commission tighten; the rest is dropped.
        refused = {r["param"] for r in effective(DEFAULT_STANDARDS, {"standards": wanted})["refused"]}
        kept = {}
        for param, value in _flatten(wanted).items():
            if param in refused:
                continue
            node = kept
            parts = param.split(".")
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = value
        out["standards"] = kept
    return out


def plain_commission(s: dict[str, Any] | None) -> dict[str, Any]:
    """The draft a person starts from when the agent cannot be reached: only what the signal says."""
    blank = {**tidy_commission({}), "scope": "", "budget": {}, "standards": {}}
    if not s:
        return blank
    watch = (s.get("watch") or {}).get("note")
    return {**blank, "question": s["text"] if re.search(r"\?\s*$", s["text"]) else "", "reopen_when": [watch] if watch else []}


async def _ask(services: Any, prompt: str, schema: dict[str, Any], cwd: str) -> Any:
    return json.loads(await services.ask(prompt, schema, cwd=cwd, timeout=ASK_TIMEOUT, workload="signal_draft"))


async def draft_for(services: Any, admin: Any, signal: dict[str, Any], what: Any) -> dict[str, Any]:
    cwd = services.settings.desk
    if what == "triage":
        try:
            proposals = tidy_triage(await _ask(services, triage_prompt(signal), triage_schema(), cwd))
            if proposals:
                return {"by": "agent", "what": what, "proposals": proposals}
        except Exception as e:  # noqa: BLE001 - whatever stops the agent, the person marks it themselves
            return {"by": "none", "what": what, "proposals": {},
                    "why": f"The agent could not draft a triage ({_clip(str(e), 160)}). Mark each dimension yourself."}
        return {"by": "none", "what": what, "proposals": {}, "why": "The agent returned nothing usable. Mark each dimension yourself."}
    if what == "commission":
        try:
            raw = await _ask(services, commission_prompt(describe_signal(signal)), commission_schema(), cwd)
            draft = {**tidy_commission(raw), **tidy_extras(raw)}
            if draft["question"]:
                return {"by": "agent", "what": what, "draft": draft}
        except Exception as e:  # noqa: BLE001
            return {"by": "none", "what": what, "draft": plain_commission(signal),
                    "why": f"The agent could not draft a commission ({_clip(str(e), 160)}). The form starts from the signal itself."}
        return {"by": "none", "what": what, "draft": plain_commission(signal),
                "why": "The agent returned no usable draft. The form starts from the signal itself."}
    raise admin.AdminError('Ask for a draft of "triage" or "commission".', 400)


def agent_actor(services: Any) -> str:
    return services.settings.environ.get("STRINGER_AGENT_ACTOR", "agent:codex")


def _agent_available(services: Any) -> bool:
    return getattr(services.runner, "ask", None) is not None


def start_triage_draft(services: Any, signal_id: str, by: str) -> dict[str, Any]:
    """Draft a signal's triage and recommendation in the background and store it as the agent's
    draft. Returns the job's first record at once; the draft appears on ``GET /api/signals``."""
    desk_path = services.settings.desk

    async def work(progress: Any) -> dict[str, Any]:
        signal = next((x for x in read_signals(desk_path) if x["id"] == signal_id), None)
        if signal is None or not can_triage(signal):
            return {"drafted": False, "why": "The signal is gone or is a notebook now."}
        raw = await _ask(services, triage_prompt(signal, recommend=True), triage_schema(recommend=True), desk_path)
        marks = tidy_triage(raw)
        if not marks:
            raise RuntimeError("The agent returned nothing usable.")
        recommendation = tidy_recommendation(raw.get("recommendation"))
        async with _lock(services):
            signals_journal(desk_path).append(agent_actor(services), "signal.triage.draft",
                                              {"id": signal_id, "triage": marks, **({"recommendation": recommendation} if recommendation else {})})
        return {"drafted": True, "dimensions": list(marks), "recommendation": recommendation}

    return services.jobs.start("signal-triage-draft", work, by=by)


# ---- the commission -------------------------------------------------------------------------


def slug_of(text: str) -> str:
    s = re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", str(text).lower()))[:48]
    return re.sub(r"-+$", "", s)


def free_slug(admin: Any, desk_path: str, base: str) -> str:
    if not base:
        raise admin.AdminError("That question has nothing to make a notebook name from.", 400)
    slug, n = base, 2
    while os.path.exists(os.path.join(desk_path, slug)):
        slug = f"{base[:44]}-{n}"
        n += 1
    return slug


def check_standards(admin: Any, standards: Any) -> dict[str, Any]:
    """A commission's tightenings, or the refusal naming every loosening in them."""
    if not isinstance(standards, dict):
        raise admin.AdminError("standards must be an object of the parameters to tighten.", 400)
    refused = effective(DEFAULT_STANDARDS, {"standards": standards})["refused"]
    if refused:
        listed = "; ".join(f"{r['param']} = {json.dumps(r['value'])} ({r['why']})" for r in refused)
        raise admin.AdminError(f"A commission may only tighten the desk's standards. Refused: {listed}.", 400)
    return standards


def check_budget(budget: Any) -> dict[str, int]:
    """Plain numbers the agent will be told: ``sources`` to capture and ``runs``."""
    if not isinstance(budget, dict):
        raise SignalRefusal("budget must be an object of numbers, such as {sources: 8, runs: 3}.")
    out: dict[str, int] = {}
    for key, value in budget.items():
        if key not in BUDGET_KEYS:
            raise SignalRefusal(f'A budget names {", ".join(BUDGET_KEYS)}, not "{key}".')
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not 0 <= value <= BUDGET_MAX:
            raise SignalRefusal(f"The budget for {key} is a whole number from 0 to {BUDGET_MAX}.")
        out[key] = int(value)
    return out


def check_scope(scope: Any) -> str:
    if not isinstance(scope, str):
        raise SignalRefusal("scope is text: what is in and out of the pursuit.")
    text = scope.strip()
    if len(text) > SCOPE_MAX:
        raise SignalRefusal(f"Keep the scope under {SCOPE_MAX:,} characters.")
    return text


def extras_of(admin: Any, p: dict[str, Any]) -> dict[str, Any]:
    """The commission's optional standards, budget and scope as the request gave them (a key that
    is absent is absent; one that is empty means clear it)."""
    out: dict[str, Any] = {}
    if "standards" in p:
        out["standards"] = check_standards(admin, p["standards"])
    try:
        if "budget" in p:
            out["budget"] = check_budget(p["budget"])
        if "scope" in p:
            out["scope"] = check_scope(p["scope"])
    except SignalRefusal as error:
        raise admin.AdminError(str(error), 400) from None
    return out


def _refusing(admin: Any, fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except SignalRefusal as error:
        raise admin.AdminError(str(error), 400) from None


async def record_in_flip(services: Any, root: str, commission: dict[str, Any], actor: str, *, fresh: bool) -> dict[str, Any]:
    """Record the commission in flip's own terms where flip has one: the log says the pursuit was
    commissioned and on what terms, the question is flip's, and rival explanations become one
    standing directive, since testing them is how the work must be done. Stop and reopen
    conditions stay in commission.json: flip arms reopen conditions only on an answered question."""
    flip = services.flip
    out: dict[str, Any] = {}

    async def questions() -> list[Any]:
        try:
            found = json.loads(await flip.run(root, ["question", "list", "--json"]))
        except (FlipError, ValueError):
            return []
        return found if isinstance(found, list) else []

    def lead(qs: list[Any]) -> Any:
        return next((x for x in qs if isinstance(x, dict) and clean(x.get("text")) == commission["question"]), None)

    q = lead(await questions())
    if q is None:
        try:
            await flip.run(root, ["question", "add", commission["question"]], actor=actor)
        except FlipError:
            pass
        q = lead(await questions())
    if q is not None:
        out["question"] = q.get("id")
    origin = f" from signal {commission['signal']}" if commission.get("signal") else ""
    verb = "commissioned" if fresh else "commission revised"
    try:
        await flip.run(root, ["log", f"{verb}{origin}: {_said(commission['question'])} Reader change: {_said(commission['reader_change'])} "
                                     f"Smallest useful answer: {_said(commission['smallest_answer'])} Answer standard: {_said(commission['answer_standard'])} "
                                     f"Full terms in story/{STORY_FILES['commission']}."], actor=actor)
    except FlipError:
        pass
    if fresh and commission["rivals"]:
        rivals = "; ".join(f"({i + 1}) {r}" for i, r in enumerate(commission["rivals"]))
        text = f"The commission names rival explanations. Test each before settling {q.get('id') if q else 'the question'}: {rivals}"
        try:
            said = await flip.run(root, ["directive", "add", text], actor=actor)
        except FlipError:
            said = ""
        found = re.search(r"\bDR\d+\b", said, re.ASCII)
        if found:
            out["directive"] = found.group(0)
    return out


def write_commission(root: str, actor: str, fields: dict[str, Any], extras: dict[str, Any], *, signal: str | None, previous: Any) -> dict[str, Any]:
    kept = {k: v for k, v in {**{k: previous[k] for k in ("standards", "budget", "scope") if isinstance(previous, dict) and k in previous}, **extras}.items()
            if v not in ({}, "")}
    record = {**({"signal": signal} if signal else {}), **fields, **kept, "commissioned_by": actor, "commissioned_at": now_iso()}
    write_json(commission_file(root), record)
    story_journal(root).append(actor, "commission.revise" if previous else "commission.write",
                               {**({"signal": signal} if signal else {}), "question": record["question"], **({"previous": previous} if previous else {})})
    return record


async def commission_notebook_draft(services: Any, admin: Any, hub: Any) -> dict[str, Any]:
    await hub.ensure()
    snap = hub.snap
    if not snap:
        raise admin.AdminError("The notebook could not be read just now.", 503)
    nb = snap.get("notebook") or {}
    questions, claims = snap.get("questions") or [], snap.get("claims") or []
    material = "\n".join([
        f"Notebook: {nb.get('title')} ({nb.get('kind')})",
        *(f"Question {q.get('id')} ({q.get('status')}): {q.get('text')}" for q in questions[:12]),
        *(f"Claim {c.get('id')} ({c.get('status')}): {_clip(c.get('text'), 240)}" for c in claims[:12]),
        *(f"Directive {g.get('id')}: {g.get('text')}" for g in (snap.get("guidance") or [])),
    ])
    first = next((q for q in questions if q.get("status") == "open"), questions[0] if questions else None)
    plain = {**plain_commission(None), "question": (first or {}).get("text") or nb.get("title")}
    try:
        raw = await _ask(services, commission_prompt(material), commission_schema(), hub.root)
        draft = {**tidy_commission(raw), **tidy_extras(raw)}
        if draft["question"]:
            return {"by": "agent", "what": "commission", "draft": draft}
        return {"by": "none", "what": "commission", "draft": plain, "why": "The agent returned no usable draft. The form starts from the notebook’s question."}
    except Exception as e:  # noqa: BLE001
        return {"by": "none", "what": "commission", "draft": plain,
                "why": f"The agent could not draft a commission ({_clip(str(e), 160)}). The form starts from the notebook’s question."}


# ---- routes ---------------------------------------------------------------------------------


def register(admin: Any, services: Any) -> None:
    desk_path = services.settings.desk

    def person(ctx: Any) -> Any:
        return services.person(ctx)

    def listed() -> dict[str, Any]:
        return {"signals": read_signals(desk_path), "today": today()}

    @admin.read("/signals")
    def signals_read(ctx: Any) -> dict[str, Any]:
        return listed()

    def reply(id: str, **extra: Any) -> dict[str, Any]:
        return {"id": id, **extra, "signals": read_signals(desk_path)}

    @admin.command("signal-add")
    async def signal_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        fields = _refusing(admin, validate_add, p)
        j = signals_journal(desk_path)
        async with _lock(services):
            id = next_id("S", [r.get("id") for r in j.read() if isinstance(r, dict) and r.get("event") == "signal.add"])
            j.append(ctx.actor, "signal.add", {"id": id, **fields})
        draft = None
        if AUTO_DRAFT_TRIAGE and _agent_available(services):
            draft = start_triage_draft(services, id, agent_actor(services))  # never waited on
        return reply(id, draft_job=draft)

    @admin.command("signal-edit")
    async def signal_edit(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        id = p.get("id")
        async with _lock(services):
            s = _signal_of(admin, desk_path, id)
            if s["state"] == "commissioned":
                raise admin.Conflict(f"{id} is a notebook now; edit its commission there.")
            signals_journal(desk_path).append(ctx.actor, "signal.edit", {"id": id, **_refusing(admin, validate_edit, p)})
        return reply(id)

    @admin.command("signal-triage")
    async def signal_triage(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        id = p.get("id")
        async with _lock(services):
            s = _signal_of(admin, desk_path, id)
            if not can_triage(s):
                raise admin.Conflict(f"{id} is a notebook now; its triage is closed.")
            j = signals_journal(desk_path)
            if p.get("accept_draft"):
                draft = s.get("draft")
                if not draft:
                    raise admin.Conflict(f"{id} has no draft to accept.")
                taken, skipped = [], []
                for d in TRIAGE:
                    mark = draft["triage"].get(d["id"])
                    if not mark:
                        continue
                    if d["id"] in s["triage"]:
                        skipped.append(d["id"])  # a person already marked it; their mark stands
                        continue
                    j.append(ctx.actor, "signal.triage", {"id": id, "dimension": d["id"], "mark": mark["mark"], "note": mark.get("note", "")})
                    taken.append(d["id"])
                j.append(ctx.actor, "signal.triage.accept", {"id": id, "dimensions": taken, "skipped": skipped, "draft_by": draft.get("by")})
                return reply(id, accepted=taken, skipped=skipped)
            if p.get("dismiss_draft"):
                if not s.get("draft"):
                    raise admin.Conflict(f"{id} has no draft to dismiss.")
                j.append(ctx.actor, "signal.triage.dismiss", {"id": id})
                return reply(id)
            j.append(ctx.actor, "signal.triage", {"id": id, **_refusing(admin, validate_triage, p)})
        return reply(id)

    def mover(verb: str) -> None:
        @admin.command(f"signal-{verb}")
        async def move(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
            id = p.get("id")
            async with _lock(services):
                s = _signal_of(admin, desk_path, id)
                fields = _refusing(admin, validate_move, verb, p)
                if not can_move(s, verb):
                    raise admin.Conflict(f"{id} is {s['state']}; it cannot be "
                                         f"{'reopened' if verb == 'reopen' else 'watched' if verb == 'watch' else verb + 'd'} from there.")
                signals_journal(desk_path).append(ctx.actor, f"signal.{verb}", {"id": id, **fields})
            return reply(id)

    for verb in ("watch", "route", "close", "reopen"):
        mover(verb)

    @admin.command("signal-draft")
    async def signal_draft(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        s = _signal_of(admin, desk_path, p.get("id"))
        what = "" if p.get("what") is None else str(p.get("what"))
        if p.get("save") and what == "triage":
            if not can_triage(s):
                raise admin.Conflict(f"{s['id']} is a notebook now; its triage is closed.")
            if not _agent_available(services):
                raise admin.AdminError("There is no agent to draft with. Mark each dimension yourself.", 503)
            return {"job": start_triage_draft(services, s["id"], agent_actor(services))}
        return await draft_for(services, admin, s, what)

    @admin.command("signal-commission")
    async def signal_commission(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(person(ctx), "editor")
        id = p.get("id")
        async with _lock(services):
            s = _signal_of(admin, desk_path, id)
            if not can_move(s, "commission"):
                raise admin.Conflict(f"{id} was already commissioned as {s.get('notebook')}." if s["state"] == "commissioned"
                                     else f"Reopen {id} before commissioning it.")
            fields = _refusing(admin, validate_commission, p)
            extras = extras_of(admin, p)
            slug = free_slug(admin, desk_path, slug_of(fields["question"]))
            dest = os.path.join(desk_path, slug)
            try:
                await services.flip.bare(["--actor", ctx.actor, "new", slug, "--kind", "pursuit", "--title", fields["question"], "--dest", dest],
                                         cwd=desk_path)
            except FlipError as error:
                raise admin.Invalid(error.message) from None
            commission = write_commission(dest, ctx.actor, fields, extras, signal=id, previous=None)
            flipped = await record_in_flip(services, dest, commission, ctx.actor, fresh=True)
            signals_journal(desk_path).append(ctx.actor, "signal.commission", {"id": id, "notebook": slug})
        return {"slug": slug, "commission": commission, "flip": flipped, "signals": read_signals(desk_path)}

    @admin.command("commission-save")
    async def commission_save(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(person(ctx), "editor")
        hub = services.open_hub(admin, p.get("slug"))
        fields = _refusing(admin, validate_commission, p)
        extras = extras_of(admin, p)
        async with hub.lock:
            previous = picture(hub.root)
            if previous and not p.get("revise"):
                raise admin.Conflict("This notebook already has a commission. Send revise: true to replace it; the old terms stay in the story journal.")
            commission = write_commission(hub.root, ctx.actor, fields, extras, signal=(previous or {}).get("signal"), previous=previous)
            try:
                flipped = await record_in_flip(services, hub.root, commission, ctx.actor, fresh=not previous)
            except FlipError as error:
                raise admin.Invalid(error.message) from None
        hub.poke()
        return {"commission": commission, "flip": flipped}

    @admin.command("commission-draft")
    async def commission_draft(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, p.get("slug"))
        return await commission_notebook_draft(services, admin, hub)
