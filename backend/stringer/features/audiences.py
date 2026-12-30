"""Audiences: who the reporting is for and what each audience needs answered.

A person records an audience brief and, before reporting goes far, the reader questions for it;
locking them fixes the wording so the reporting cannot bend them. Each question is then linked to
the flip question pursuing it and the claims that answer it, and its coverage is read from the
claims. Locking stays a person's act.

Owns ``story/audiences.json`` and ``story/reader-questions.json``. Every change is also appended
to the story journal.

  GET  /api/nb/{slug}/audiences               the picture (also ``story.audiences`` in the notebook picture)
  POST /api/commands/audience-add             {slug, ...brief}
  POST /api/commands/audience-draft           {slug, kind: "brief" | "questions", audience?}: not saved
  POST /api/commands/audience-edit            {slug, audience, ...fields}
  POST /api/commands/audience-remove          {slug, audience, questions?}  (true removes its questions too)
  POST /api/commands/audience-lock            {slug, audience}
  POST /api/commands/reader-question-add      {slug, audience, text, question?, claims?}
  POST /api/commands/reader-question-edit     {slug, audience, id, text?, question?, claims?}  (this is how
                                              a question is linked; links may change on a locked one)
  POST /api/commands/reader-question-remove   {slug, audience, id, reason?}  deletes; a locked one is
                                              withdrawn instead, and the reason is required and kept
  POST /api/commands/reader-question-pursue   {slug, audience, id, text?}  opens a flip question
                                              from it and links the two

Each answer is ``{ok, ...extra, audiences, orphans}``. In the picture each question's ``coverage``
keeps the old fields (``state``, ``verified``, ``open``, ``aside``, ``missing``) and adds
``standing``: the weakest standing among its live linked claims, in the desk's vocabulary
(established, probable, contested, not established), derived by ``logic.standards.assess`` from the
snapshot and the story records without reading any held text; ``standings`` has each claim's.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from ..actions import ActionError, act
from ..flip import FlipError
from ..logic.audiences import AudienceError, clean_audience, clean_links, summarize
from ..logic.signals import clean
from ..logic.standards import assess
from ..logic.story import FORMS, STORY_FILES
from ..store import next_id, now_iso, read_json, story_dir, write_json
from ..story import read_story, story_journal

name = "audiences"

AU = re.compile(r"^AU\d+$")
RQ = re.compile(r"^RQ\d+$")
ASK_TIMEOUT = 90.0
_ORDER = ("not established", "contested", "probable", "established")  # weakest first


def _file(root: str, key: str) -> str:
    return os.path.join(story_dir(root), STORY_FILES[key])


def _save_audiences(root: str, audiences: list[Any]) -> None:
    write_json(_file(root, "audiences"), {"audiences": audiences})


def _save_questions(root: str, questions: list[Any]) -> None:
    write_json(_file(root, "readerQuestions"), {"questions": questions})


# ---- the picture ----------------------------------------------------------------------------


def claim_standings(root: str, snap: Any) -> dict[str, dict[str, Any]]:
    """Each claim's standing by the desk standard, from what the snapshot and the story records
    show. No held text is read, so a claim that needs a passage check reads as not established."""
    story = read_story(root)

    def record(file: str) -> Any:
        try:
            return read_json(os.path.join(story_dir(root), file), None)
        except (ValueError, OSError):
            return None

    records = {"commission": story["commission"], "reader_questions": {"questions": story["readerQuestions"]},
               "outline": {"projections": story["projections"]}, "derivations": record("derivations.json"),
               "passages": record("passages.json")}
    out: dict[str, dict[str, Any]] = {}
    for a in assess(snap, records):
        if a.item_type == "claim" and a.standing:
            out[a.item] = {"standing": a.standing, "set_aside": a.set_aside}
    return out


def _standing_of(coverage: dict[str, Any], standings: dict[str, dict[str, Any]]) -> tuple[str | None, dict[str, str]]:
    """The weakest standing among a question's live linked claims (a linked claim the notebook
    does not hold counts as not established); None when nothing live is linked."""
    live = [i for i in [*coverage["verified"], *coverage["open"]] if i in standings and not standings[i]["set_aside"]]
    seen = {i: standings[i]["standing"] for i in live}
    values = [*seen.values(), *(["not established"] * len(coverage["missing"]))]
    weakest = min(values, key=_ORDER.index) if values else None
    return weakest, seen


def picture(root: str, snap: Any) -> dict[str, Any]:
    story = read_story(root)
    out = summarize(story["audiences"], story["readerQuestions"], snap)
    if not snap:
        return out
    try:
        standings = claim_standings(root, snap)
    except Exception:  # noqa: BLE001 - the old coverage is still true when the standards cannot run
        return out
    for q in [*(q for a in out["audiences"] for q in a["questions"]), *out["orphans"]]:
        standing, seen = _standing_of(q["coverage"], standings)
        q["coverage"]["standing"] = standing
        q["coverage"]["standings"] = seen
    return out


# ---- drafting with the agent ----------------------------------------------------------------

BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"}, "who": {"type": "string"}, "wants": {"type": "string"}, "loses_them": {"type": "string"},
        "register": {"type": "string"}, "knows": {"type": "array", "items": {"type": "string"}},
        "lacks": {"type": "array", "items": {"type": "string"}}, "believes_wrongly": {"type": "array", "items": {"type": "string"}},
        "outcome": {"type": "string"}, "form": {"type": "string", "enum": [f["id"] for f in FORMS]},
    },
    "required": ["name", "who", "wants", "loses_them", "register", "knows", "lacks", "believes_wrongly", "outcome", "form"],
    "additionalProperties": False,
}
QUESTIONS_SCHEMA = {
    "type": "object", "properties": {"questions": {"type": "array", "items": {"type": "string"}}},
    "required": ["questions"], "additionalProperties": False,
}


def _context(story: dict[str, Any], snap: Any) -> str:
    c = story["commission"]
    nb = (snap or {}).get("notebook") or {}
    open_qs = [f"- {q.get('id')}: {clean(q.get('text'))}" for q in ((snap or {}).get("questions") or []) if q.get("status") == "open"][:12]
    if c:
        commission = f"Commission: {clean(c.get('question'))}" + (f"\nWhat should change for the reader: {clean(c['reader_change'])}" if c.get("reader_change") else "")
    else:
        commission = "Commission: none recorded."
    return "\n".join([
        f"Notebook: {clean(nb.get('title') or nb.get('slug') or 'untitled')}", commission,
        "Open questions in the notebook:\n" + "\n".join(open_qs) if open_qs else "The notebook has no open questions yet.",
    ])


def brief_prompt(story: dict[str, Any], snap: Any) -> str:
    known = "\n".join(f"- {a.get('name')}" for a in story["audiences"])
    return f"""A reporter is planning an inquiry from the reader's end. Propose ONE audience for it, written as a brief the reporter will edit.

{_context(story, snap)}
{f"{chr(10)}Audiences already recorded (propose a different one):{chr(10)}{known}{chr(10)}" if known else ""}
Be concrete and plain; say who these people are, what they want, what would lose them, the register to write in, what they probably know, what they lack, and what they probably believe that is wrong. State what they can do or decide afterwards, and choose the form from: {", ".join(f["id"] for f in FORMS)}. Do not run commands or read files. Do not invent facts about the story; describe the reader."""


def questions_prompt(audience: dict[str, Any], story: dict[str, Any], snap: Any) -> str:
    have = [f"- {q.get('text')}" for q in story["readerQuestions"] if q.get("audience") == audience.get("id") and not q.get("withdrawn")]
    return f"""A reporter is planning an inquiry from the reader's end. Propose the questions this audience needs the reporting to answer, before any reporting is done.

{_context(story, snap)}

Audience: {audience.get('name')}
Who: {audience.get('who') or 'not described'}
Wants: {audience.get('wants') or 'not described'}
Lacks: {"; ".join(audience.get('lacks') or []) or 'not described'}
Believes wrongly: {"; ".join(audience.get('believes_wrongly') or []) or 'not described'}
What they can do or decide afterwards: {audience.get('outcome') or 'not described'}
{f"{chr(10)}Questions already recorded (do not repeat):{chr(10)}{chr(10).join(have)}{chr(10)}" if have else ""}
Write 3 to 7 questions in the reader's own words, each answerable by evidence and each ending in a question mark. Do not run commands or read files."""


# ---- commands -------------------------------------------------------------------------------


def register(admin: Any, services: Any) -> None:
    def refuse(message: str, status: int = 400) -> Exception:
        return admin.AdminError(message, status)

    def valid(fn: Any, *args: Any) -> Any:
        try:
            return fn(*args)
        except AudienceError as error:
            raise refuse(str(error)) from None

    async def snap_of(hub: Any) -> Any:
        if hub.snap is None:
            await hub.refresh()
        return hub.snap

    def done(hub: Any, **extra: Any) -> dict[str, Any]:
        hub.poke()
        return {"ok": True, **extra, **picture(hub.root, hub.snap)}

    @admin.read("/nb/{slug}/audiences")
    async def audiences_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        return picture(hub.root, await snap_of(hub))

    def hub_of(p: dict[str, Any]) -> Any:
        return services.open_hub(admin, p.get("slug"))

    def audience_of(story: dict[str, Any], id: Any) -> dict[str, Any]:
        if not isinstance(id, str) or not AU.match(id):
            raise refuse("Name the audience (AU1, AU2, ...).", 400)
        found = next((a for a in story["audiences"] if a.get("id") == id), None)
        if found is None:
            raise refuse(f"This notebook has no audience {id}.", 404)
        return found

    @admin.command("audience-add")
    async def audience_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        fields = valid(clean_audience, p)
        async with hub.lock:
            audiences = read_story(hub.root)["audiences"]
            audience = {"id": next_id("AU", [a.get("id") for a in audiences]), **fields}
            _save_audiences(hub.root, [*audiences, audience])
            story_journal(hub.root).append(ctx.actor, "audience.add", {"id": audience["id"], "name": audience["name"]})
            await snap_of(hub)
        return done(hub, id=audience["id"])

    @admin.command("audience-draft")
    async def audience_draft(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        snap = await snap_of(hub)
        story = read_story(hub.root)
        kind = p.get("kind")
        if kind == "questions":
            audience = next((a for a in story["audiences"] if a.get("id") == p.get("audience")), None)
            if audience is None:
                raise refuse("Choose an audience to draft questions for.", 404)
            prompt, schema = questions_prompt(audience, story, snap), QUESTIONS_SCHEMA
        elif kind == "brief":
            prompt, schema = brief_prompt(story, snap), BRIEF_SCHEMA
        else:
            raise refuse('Draft "brief" or "questions".')
        try:
            out = json.loads(await services.ask(prompt, schema, cwd=hub.root, timeout=ASK_TIMEOUT, workload="audience_draft"))
            if kind == "questions":
                questions = [t for t in (clean(x) for x in (out.get("questions") if isinstance(out.get("questions"), list) else [])) if t][:10]
                if not questions:
                    raise ValueError("empty")
                return {"by": "agent", "kind": "questions", "draft": {"questions": questions}}
            fields = clean_audience({**out, "name": out.get("name") or "Audience"})
            if not fields["who"] and not fields["wants"]:
                raise ValueError("empty")
            return {"by": "agent", "kind": "brief", "draft": fields}
        except Exception:  # noqa: BLE001
            # Nothing is invented in the agent's place: the person writes it themselves.
            return {"by": "none", "kind": kind, "draft": None,
                    "message": "The stringer could not be reached or gave no usable answer, so there is no draft. Write it yourself; nothing was saved."}

    @admin.command("audience-edit")
    async def audience_edit(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            fields = valid(clean_audience, {k: v for k, v in p.items() if k not in ("slug", "audience")}, {"partial": True})
            _save_audiences(hub.root, [{**a, **fields} if a.get("id") == audience["id"] else a for a in story["audiences"]])
            story_journal(hub.root).append(ctx.actor, "audience.edit", {"id": audience["id"], "fields": list(fields)})
            await snap_of(hub)
        return done(hub)

    @admin.command("audience-remove")
    async def audience_remove(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            mine = [q for q in story["readerQuestions"] if q.get("audience") == audience["id"]]
            live = [q for q in mine if not q.get("withdrawn")]
            if mine and not p.get("questions"):
                raise refuse(f"{audience['name']} has {len(mine)} reader {'question' if len(mine) == 1 else 'questions'}. "
                             "Remove the audience only by removing those too.", 409)
            _save_audiences(hub.root, [a for a in story["audiences"] if a.get("id") != audience["id"]])
            if mine:
                _save_questions(hub.root, [q for q in story["readerQuestions"] if q.get("audience") != audience["id"]])
            story_journal(hub.root).append(ctx.actor, "audience.remove", {
                "id": audience["id"], "name": audience["name"], "questions": [q["id"] for q in mine],
                "locked": [q["id"] for q in live if q.get("locked_at")]})
            await snap_of(hub)
        return done(hub)

    @admin.command("audience-lock")
    async def audience_lock(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            mine = [q for q in story["readerQuestions"] if q.get("audience") == audience["id"]]
            open_ = [q for q in mine if not q.get("withdrawn") and not q.get("locked_at")]
            if not open_:
                raise refuse("Every question here is already locked." if any(not q.get("withdrawn") for q in mine)
                             else "There are no questions to lock yet.", 409)
            at = now_iso()
            ids = [q["id"] for q in open_]
            _save_questions(hub.root, [{**q, "locked_at": at, "locked_by": ctx.actor} if q["id"] in ids else q for q in story["readerQuestions"]])
            story_journal(hub.root).append(ctx.actor, "questions.lock", {"audience": audience["id"], "ids": ids})
        return done(hub)

    @admin.command("reader-question-add")
    async def reader_question_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            mine = [q for q in story["readerQuestions"] if q.get("audience") == audience["id"]]
            text = clean(p.get("text"))
            if not text:
                raise refuse("Write the question.")
            links = valid(clean_links, p, await snap_of(hub))
            q = {"id": next_id("RQ", [x.get("id") for x in story["readerQuestions"]]), "audience": audience["id"], "text": text, "claims": [],
                 **({"question": links["question"]} if links.get("question") else {}),
                 **({"claims": links["claims"]} if "claims" in links else {}), "added_by": ctx.actor}
            _save_questions(hub.root, [*story["readerQuestions"], q])
            story_journal(hub.root).append(ctx.actor, "question.add", {
                "id": q["id"], "audience": audience["id"], "text": text, **({"late": True} if any(x.get("locked_at") for x in mine) else {})})
        return done(hub, id=q["id"])

    def question_of(story: dict[str, Any], audience: dict[str, Any], id: Any) -> dict[str, Any]:
        if not isinstance(id, str) or not RQ.match(id):
            raise refuse("Name the reader question (RQ1, RQ2, ...).", 400)
        found = next((q for q in story["readerQuestions"] if q.get("audience") == audience["id"] and q.get("id") == id), None)
        if found is None:
            raise refuse(f"{audience['name']} has no reader question {id}.", 404)
        return found

    def replace(root: str, story: dict[str, Any], rq: dict[str, Any], next_: dict[str, Any]) -> None:
        _save_questions(root, [next_ if q["id"] == rq["id"] else q for q in story["readerQuestions"]])

    @admin.command("reader-question-edit")
    async def reader_question_edit(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            rq = question_of(story, audience, p.get("id"))
            if rq.get("withdrawn"):
                raise refuse("That question was withdrawn and is kept as it was.", 409)
            nxt, changed = dict(rq), []
            if "text" in p:
                text = clean(p["text"])
                if not text:
                    raise refuse("Write the question.")
                if text != rq["text"]:
                    if rq.get("locked_at"):
                        raise refuse("This question is locked. Its wording cannot change; withdraw it with a reason and add a new one.", 409)
                    nxt["text"] = text
                    changed.append("text")
            links = valid(clean_links, p, await snap_of(hub))
            if "question" in links:
                if links["question"]:
                    nxt["question"] = links["question"]
                else:
                    nxt.pop("question", None)
                changed.append("question")
            if "claims" in links:
                nxt["claims"] = links["claims"]
                changed.append("claims")
            replace(hub.root, story, rq, nxt)
            story_journal(hub.root).append(ctx.actor, "question.edit", {
                "id": rq["id"], "audience": audience["id"], "fields": changed,
                **({"question": links["question"]} if "question" in links else {}), **({"claims": links["claims"]} if "claims" in links else {})})
        return done(hub)

    @admin.command("reader-question-remove")
    async def reader_question_remove(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            rq = question_of(story, audience, p.get("id"))
            if rq.get("locked_at"):
                reason = clean(p.get("reason"))
                if not reason:
                    raise refuse("Say why this locked question is withdrawn. The reason is kept.")
                if rq.get("withdrawn"):
                    raise refuse("Already withdrawn.", 409)
                replace(hub.root, story, rq, {**rq, "withdrawn": {"at": now_iso(), "by": ctx.actor, "reason": reason}})
                story_journal(hub.root).append(ctx.actor, "question.withdraw", {"id": rq["id"], "audience": audience["id"], "reason": reason})
            else:
                _save_questions(hub.root, [q for q in story["readerQuestions"] if q["id"] != rq["id"]])
                story_journal(hub.root).append(ctx.actor, "question.remove", {"id": rq["id"], "audience": audience["id"], "text": rq["text"]})
        return done(hub)

    @admin.command("reader-question-pursue")
    async def reader_question_pursue(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p)
        async with hub.lock:
            story = read_story(hub.root)
            audience = audience_of(story, p.get("audience"))
            rq = question_of(story, audience, p.get("id"))
            if rq.get("withdrawn"):
                raise refuse("That question was withdrawn.", 409)
            if rq.get("question"):
                raise refuse(f"Already pursued as {rq['question']}.", 409)
            before = {q.get("id") for q in ((await snap_of(hub)) or {}).get("questions") or []}
            text = clean(p.get("text")) or rq["text"]
            try:
                out = await act(services.flip, hub.root, ctx.actor, "question.add", {"text": text})
            except (FlipError, ActionError) as error:
                raise admin.Invalid(getattr(error, "message", str(error))) from None
            found = re.search(r"\bQ\d+\b", (out or {}).get("output") or "")
            id = found.group(0) if found else None
            if not id or id in before:
                await hub.refresh()
                id = next((q.get("id") for q in (hub.snap or {}).get("questions") or [] if q.get("id") not in before), None)
            if not id:
                raise refuse("The question was added to the notebook, but its number could not be read back. Link it by hand.", 502)
            await hub.refresh()
            replace(hub.root, story, rq, {**rq, "question": id})
            story_journal(hub.root).append(ctx.actor, "question.pursue", {"id": rq["id"], "audience": audience["id"], "question": id})
        return done(hub, question=id)
