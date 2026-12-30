"""Everything stringer knows about a notebook comes through here: the flip CLI for reads and
writes, plus the append-only ledgers flip documents as plain JSONL. Stringer never edits a
notebook page itself, so the notebook stays exactly what flip would have made it.

flip is always run as an argument list, never through a shell.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
from datetime import UTC, datetime
from typing import Any

DEFAULT_TIMEOUT = 120.0
BARE_TIMEOUT = 60.0


class FlipError(Exception):
    """flip failed. ``str(error)`` is flip's own message: the last six lines it printed."""

    def __init__(self, message: str, *, code: int | None = None, stdout: str = "", stderr: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.stdout = stdout
        self.stderr = stderr


def _message(stderr: str, stdout: str, fallback: str) -> str:
    # The first version's rule: stderr, else stdout, else the process error; trimmed, last 6 lines.
    text = (stderr.strip() and stderr) or (stdout.strip() and stdout) or fallback
    return "\n".join(text.strip().split("\n")[-6:])


class Flip:
    """Runs one flip binary. ``env`` is the environment flip runs in (``NO_COLOR`` is added)."""

    def __init__(self, binary: str = "flip", env: dict[str, str] | None = None) -> None:
        self.binary = binary
        self.env = {**(os.environ if env is None else env), "NO_COLOR": "1"}

    async def _run(self, argv: list[str], *, cwd: str | None, timeout: float, input: str | None) -> str:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.binary, *argv, cwd=cwd, env=self.env,
                stdin=asyncio.subprocess.PIPE if input is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            raise FlipError(f"spawn {self.binary} {error.strerror or error}", code=None) from None
        try:
            out, err = await asyncio.wait_for(proc.communicate(None if input is None else input.encode()), timeout)
        except TimeoutError:
            proc.kill()
            out, err = await proc.communicate()
            stdout, stderr = out.decode(errors="replace"), err.decode(errors="replace")
            raise FlipError(_message(stderr, stdout, f"Command failed: {self.binary} {' '.join(argv)} (timed out)"),
                            code=None, stdout=stdout, stderr=stderr) from None
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.kill()
            raise
        stdout, stderr = out.decode(errors="replace"), err.decode(errors="replace")
        if proc.returncode != 0:
            raise FlipError(_message(stderr, stdout, f"Command failed: {self.binary} {' '.join(argv)}"),
                            code=proc.returncode, stdout=stdout, stderr=stderr)
        return stdout

    async def run(self, root: str, args: list[str], *, actor: str | None = None,
                  timeout: float = DEFAULT_TIMEOUT, input: str | None = None) -> str:
        """flip against one notebook. Returns stdout; raises ``FlipError`` with flip's message."""
        argv = ["--notebook", root, *(["--actor", actor] if actor else []), *args]
        try:
            return await self._run(argv, cwd=root, timeout=timeout, input=input)
        except FlipError as error:
            # `add-source --extract` holds the source first, then fails when no extractor is set up
            # for its type. The source is on the record, so that is not a failure.
            if args[:1] == ["add-source"] and "--extract" in args and re.match(r"[A-Z]\d+ · ", error.stdout):
                return f"{error.stdout.rstrip()}\n{error.stderr.strip()}\n"
            raise

    async def bare(self, args: list[str], *, cwd: str | None = None, timeout: float = BARE_TIMEOUT) -> str:
        """flip outside any notebook (new, kind list, version)."""
        return await self._run(args, cwd=cwd, timeout=timeout, input=None)

    async def json(self, root: str, args: list[str], fallback: Any = ...) -> Any:
        try:
            return json.loads(await self.run(root, args))
        except (FlipError, ValueError):
            if fallback is not ...:
                return fallback
            raise


# --- the desk ------------------------------------------------------------------------------

_FRONT = re.compile(r"^---\n([\s\S]*?)\n---")
_KV = re.compile(r"^([a-z_]+):\s*(.+)$")
_QUOTED = re.compile(r"^(['\"])(.*)\1$")


def manifest(root: str) -> dict[str, str] | None:
    """The YAML frontmatter of index.md; only its flat scalar keys are needed."""
    path = os.path.join(root, "index.md")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    match = _FRONT.match(text)
    if not match:
        return None
    out: dict[str, str] = {}
    for line in match.group(1).split("\n"):
        kv = _KV.match(line)
        if kv:
            out[kv.group(1)] = _QUOTED.sub(r"\2", kv.group(2))
    return out if out.get("flip") and out.get("slug") else None


def list_notebooks(desk: str) -> list[dict[str, Any]]:
    """Notebooks directly under the desk (and one level down, for beats' notebooks/)."""
    found: list[dict[str, Any]] = []

    def look(folder: str, depth: int) -> None:
        try:
            names = sorted(os.listdir(folder))  # Node lists a directory in name order
        except OSError:
            return
        for name in names:
            if name.startswith(".") or name == "node_modules":
                continue
            path = os.path.join(folder, name)
            if not os.path.isdir(path):
                continue
            m = manifest(path)
            if m:
                found.append({"slug": m["slug"], "title": m.get("title", m["slug"]), "kind": m.get("kind"),
                              "status": m.get("status"), "created": m.get("created"), "updated": m.get("updated"),
                              "visibility": m.get("visibility"), "path": path})
            elif depth < 1:
                look(path, depth + 1)

    look(desk, 0)
    # String(undefined) sorts as "undefined", as it did in the first version.
    return sorted(found, key=lambda n: "undefined" if n["updated"] is None else str(n["updated"]), reverse=True)


# --- one notebook's picture ----------------------------------------------------------------

def _nn(value: Any, default: Any) -> Any:
    """JavaScript's ``??``."""
    return default if value is None else value


async def snapshot(flip: Flip, root: str) -> dict[str, Any]:
    """One consistent picture of a notebook: ``flip snapshot`` (a single unfiltered read) and
    ``flip events`` (everything done to it since flip started keeping events), run together."""
    snap, ev = await asyncio.gather(flip.json(root, ["snapshot"]), flip.json(root, ["events", "--json"], {"events": []}))
    readers: dict[str, dict[str, Any]] = {}
    for source in snap["sources"]:
        for entry in source.get("read_by") or []:
            readers.setdefault(entry["actor"], {}).setdefault(source["id"], {"at": entry.get("ts")})
    return {
        "at": snap.get("generated"),
        "notebook": snap.get("notebook"),
        "sources": [{**s, "grade": _nn(s.get("grade"), "?"), "cited_by": _nn(s.get("cited_by"), []),
                     "read_by": _nn(s.get("read_by"), [])} for s in snap["sources"]],
        "claims": snap["claims"],
        "questions": [{**q, "reopen_when": _nn(q.get("reopen_when"), []), "resolves_via": _nn(q.get("resolves_via"), [])}
                      for q in snap["questions"]],
        "decisions": [{**d, **({"text": d["decision"]} if "decision" in d else {})} for d in snap["decisions"]],
        "sessions": snap["sessions"],
        "passed": [_row(p, at="ts", text="text", reason="reason", url="url", by="actor") for p in snap["passed"]],
        "log": [_row(entry, at="ts", text="text", by="actor") for entry in snap["log"]],
        "leads": [_row(lead, url="url", title="title", snippet=("snippet", "note"), query="query", by="actor", at="ts")
                  for lead in snap["leads"] if lead.get("state") == "open"],
        "guidance": [_row(d, id="id", text="text", at="ts", by="actor") for d in snap["directives"] if d.get("state") == "active"],
        "readers": readers,
        "events": _nn((ev or {}).get("events"), []),
    }


def _row(d: dict[str, Any], **fields: str | tuple[str, str]) -> dict[str, Any]:
    """A row renamed from flip's fields, as the first version built it: a field flip left out is
    left out (JSON.stringify drops ``undefined``), and one flip sent as ``null`` stays ``null``.
    A pair ``(a, b)`` is ``a ?? b``."""
    out: dict[str, Any] = {}
    for name, source in fields.items():
        first, *rest = (source,) if isinstance(source, str) else source
        if d.get(first) is None and rest:
            if rest[0] in d:
                out[name] = d[rest[0]]
        elif first in d:
            out[name] = d[first]
    return out


def _clip(value: Any, n: int = 220) -> str:
    s = "" if value is None else str(value)
    return s[:n] + "…" if len(s) > n else s


def describe(e: dict[str, Any]) -> dict[str, Any]:
    """An event row, in a reporter's words: a verb and what it was done to."""
    op = str(e.get("op"))
    entity, *rest = op.split(".")
    verb = ".".join(rest)
    said = next((e[k] for k in ("text", "title", "note", "because") if e.get(k) is not None), "")
    g = e.get
    table = {
        "source.add": lambda: {"verb": "Recorded without a copy" if g("status") == "recorded" else "Captured",
                               "text": _nn(g("title"), _nn(g("url"), "")), "url": g("url")},
        "source.grade": lambda: {"verb": "Graded", "text": f"{g('from')} to {g('grade')}" if g("from") and g("from") != "?" else f"{_nn(g('grade'), '')}"},
        "source.read": lambda: {"verb": "Read", "text": _nn(g("note"), "")},
        "source.extract": lambda: {"verb": "Extracted the text of", "text": ""},
        "claim.add": lambda: {"verb": "Asserted", "text": _nn(g("text"), "")},
        "claim.status": lambda: {"verb": "Banked" if g("to") == "verified" else "Changed the status of",
                                 "text": "" if g("to") == "verified" else f"{_nn(g('from'), '?')} to {g('to')}"},
        "claim.cite": lambda: {"verb": "Cited a source for", "text": ", ".join(x for x in [g("source"), *(_nn(g("sources"), []))] if x)},
        "question.add": lambda: {"verb": "Asked", "text": _nn(g("text"), "")},
        "question.assign": lambda: {"verb": "Planned reporting on", "text": " · ".join(_js(x) for x in [g("assignment"), g("route")])},
        "question.report": lambda: {"verb": "Recorded reporting on", "text": " · ".join(_js(x) for x in [g("assignment"), g("step")])},
        "question.revise": lambda: {"verb": "Revised the answer to", "text": " · ".join(str(x) for x in [g("version"), g("because")] if x)},
        "question.note": lambda: {"verb": "Landed evidence on", "text": said},
        "question.answer": lambda: {"verb": "Answered", "text": said},
        "question.dormant": lambda: {"verb": "Parked", "text": f"until {g('until')}" if g("until") else said},
        "pass.add": lambda: {"verb": "Ruled out", "text": _nn(g("text"), _nn(g("url"), "")), "reason": g("reason"), "url": g("url")},
        "lead.add": lambda: {"verb": "Found a lead", "text": _nn(g("title"), _nn(g("url"), "")), "url": g("url")},
        "lead.dismiss": lambda: {"verb": "Dismissed a lead", "text": _nn(g("url"), ""), "reason": g("reason")},
        "directive.add": lambda: {"verb": "Set standing guidance", "text": _nn(g("text"), "")},
        "directive.withdraw": lambda: {"verb": "Withdrew guidance", "text": said},
        "decision.add": lambda: {"verb": "Decided", "text": _nn(g("decision"), _nn(g("question"), said))},
        "session.start": lambda: {"verb": "Opened a work session", "text": _nn(g("goal"), "")},
        "session.end": lambda: {"verb": "Closed the work session", "text": ""},
        "log.add": lambda: {"verb": "Noted", "text": _nn(g("text"), "")},
        "kind.adopt": lambda: {"verb": "Changed the kind of work to", "text": _nn(g("kind"), _nn(g("to"), ""))},
    }
    if op in table:
        return table[op]()
    words = {"stance": "Took a stance on", "verify": "Verified", "test": "Tested", "rival": "Marked a rival to",
             "supersede": "Superseded", "close": "Closed", "reopen": "Reopened", "repose": "Sharpened", "retitle": "Retitled",
             "recheck": "Re-checked", "uncite": "Removed a source from"}
    fallback = re.sub(r"[._]", " ", f"{entity} {verb}")
    return {"verb": words.get(verb, fallback),
            "text": said or " ".join(str(x) for x in [g("stance"), g("to"), g("result")] if x)}


def _js(value: Any) -> str:
    """Array.prototype.join's rendering of one element: null and undefined are empty."""
    return "" if value is None else str(value)


def trail(snap: dict[str, Any]) -> list[dict[str, Any]]:
    """The inquiry's trail, oldest first. From the first recorded event onward it is exactly
    what the commands did; before that it is rebuilt from the timestamps pages and ledgers carry."""
    events = snap.get("events") or []
    first = _nn(events[0].get("ts") if events else None, "9999")
    old: list[dict[str, Any]] = []

    def push(at: Any, by: Any, ref: Any, verb: str, text: Any, **extra: Any) -> None:
        if at and at < first:
            old.append({"at": at, "by": by, "ref": ref, "verb": verb, "text": _clip(text), **extra})

    for s in snap["sources"]:
        push(s.get("at"), s.get("by"), s.get("id"), "Captured", s.get("title"), url=s.get("url"))
    for c in snap["claims"]:
        push(c.get("at"), c.get("by"), c.get("id"), "Asserted", c.get("text"))
        for v in c.get("verified") or []:
            push(v.get("at"), v.get("by"), c.get("id"), "Verified", _nn(v.get("note"), _nn(v.get("method"), "")))
        for t in c.get("tests") or []:
            push(t.get("at"), t.get("by"), c.get("id"), "Tested", _nn(t.get("note"), _nn(t.get("result"), "")))
    for q in snap["questions"]:
        push(q.get("at"), q.get("by"), q.get("id"), "Asked", q.get("text"))
    for p in snap["passed"]:
        push(p.get("at"), p.get("by"), None, "Ruled out", p.get("text"), reason=p.get("reason"), url=p.get("url"), struck=True)
    for entry in snap["log"]:
        push(entry.get("at"), entry.get("by"), None, "Noted", entry.get("text"))
    for s in snap["sessions"]:
        push(s.get("started"), s.get("actor"), None, "Opened a work session", _nn(s.get("goal"), ""))
        push(s.get("ended"), s.get("actor"), None, "Closed the work session", "")
    old.sort(key=lambda row: str(row["at"]))
    recent = []
    for e in events:
        d = describe(e)
        row = {"at": e.get("ts"), "by": e.get("actor"), "ref": _nn(e.get("id"), None), "op": e.get("op"),
               **({"assignment": e["assignment"]} if e.get("assignment") else {}),
               "verb": d["verb"], "text": _clip(d.get("text")), "url": d.get("url"), "reason": d.get("reason"),
               "struck": e.get("op") == "pass.add"}
        recent.append(row)
    return [_undefined_dropped(row) for row in old] + [_undefined_dropped(row) for row in recent]


def _undefined_dropped(row: dict[str, Any]) -> dict[str, Any]:
    # `ref` and `by` were null-able in the Node rows (kept); `url` and `reason` were undefined (dropped).
    return {k: v for k, v in row.items() if v is not None or k in ("ref", "by")}


# --- the writing ---------------------------------------------------------------------------

_ANSWER = re.compile(r"^## Answer[^\n]*\n([\s\S]*?)(?=\n## |(?![\s\S]))", re.MULTILINE)
DRAFT_CAP = 120_000


def composed(root: str, snap: dict[str, Any]) -> dict[str, Any]:
    """The composed pieces flip keeps as prose: each settled question's recorded answer, and
    the newest draft."""
    answers: dict[str, str] = {}
    for q in snap["questions"]:
        if q.get("status") != "answered":
            continue
        if "answer" in q:
            if q["answer"]:
                answers[q["id"]] = q["answer"]
            continue
        if not q.get("path"):
            continue
        try:
            with open(os.path.join(root, q["path"]), encoding="utf-8") as handle:
                m = _ANSWER.search(handle.read())
            if m and m.group(1).strip():
                answers[q["id"]] = m.group(1).strip()
        except OSError:
            pass
    return {"answers": answers, "draft": _latest_draft(root, (snap.get("notebook") or {}).get("draft_versions"))}


def _latest_draft(root: str, saved: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    folder = os.path.join(root, "drafts")
    if not os.path.exists(folder):
        return None
    if saved and os.path.exists(os.path.join(folder, "current")):
        active = os.path.realpath(os.path.join(folder, "current"))
        match = next((item for item in saved if os.path.abspath(os.path.join(folder, item["version"])) == active), None)
        if match:
            return _draft_at(root, match["path"], match["version"])

    def md(d: str) -> list[str]:
        return sorted(f for f in os.listdir(d) if f.endswith(".md") and f != "changelog.md")

    versions = sorted((n for n in os.listdir(folder) if re.match(r"^v\d+$", n) and os.path.isdir(os.path.join(folder, n))),
                      key=lambda n: int(n[1:]), reverse=True)
    for v in versions:
        files = md(os.path.join(folder, v))
        file = "draft.md" if "draft.md" in files else (files[0] if files else None)
        if file:
            return _draft_at(root, f"drafts/{v}/{file}", v)
    flat = [f for f in md(folder) if f != "question-plan.md"]
    return _draft_at(root, f"drafts/{flat[-1]}", None) if flat else None


def _draft_at(root: str, rel: str, version: str | None) -> dict[str, Any]:
    path = os.path.join(root, rel)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    # Node's stats.mtime is new Date(Math.round(mtimeMs)), mtimeMs = seconds * 1e3 + nanoseconds / 1e6.
    sec, nsec = divmod(os.stat(path).st_mtime_ns, 1_000_000_000)
    ms = math.floor(sec * 1e3 + nsec / 1e6 + 0.5)
    at = datetime.fromtimestamp(ms // 1000, UTC).replace(microsecond=(ms % 1000) * 1000).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    long = len(text) > DRAFT_CAP
    return {"path": rel, "version": version, "truncated": long, "at": at, "text": text[:DRAFT_CAP] + "\n\n…" if long else text}


def read_page(root: str, rel: str, cap: int = 200_000) -> dict[str, Any]:
    """A file inside the notebook, for the reading drawer. Never follows a path out of the root."""
    path = os.path.abspath(os.path.join(root, rel))
    if path != root and not path.startswith(root + os.sep):
        raise ValueError("That path is outside the notebook.")
    if not os.path.isfile(path):
        raise ValueError("No such page.")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    return {"path": rel, "text": text[:cap] + "\n\n…" if len(text) > cap else text, "truncated": len(text) > cap}
