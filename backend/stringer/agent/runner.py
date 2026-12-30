"""The stringer: one ``codex app-server`` child, one desk conversation per notebook, and capped
parallel assignment runs.

Codex runs on the machine's own sign-in (``codex login``); no API key is involved. It works a
notebook the way any terminal agent does, by running flip inside it, so what it does is
recorded in the notebook and reaches the workbench by the same path as a person's work.

Conversations are named by a key: the desk conversation's key is the notebook's slug; an
assignment run's is ``<slug>#<run id>``, with its own Codex thread, turn and transcript,
streamed on the notebook's one event stream with ``run: <run id>`` on every event.

The desk conversation (called by ``agent/routes.py``)
  await enqueue(slug, text, mode=None, label=None)
      A message. Mid-turn it steers the turn (``turn/steer``); sent while a turn is still being
      started, it waits for that turn and steers it; otherwise it starts a turn. The ``user``
      event's ``steer`` says whether a turn was in progress when it was sent.
  await hold(slug, text, mode=None, label=None)
      Queue rather than steer: held until the current turn completes, then sent. With no turn
      in progress it is sent at once. Held messages wait out a stopped or failed turn.
  unhold(slug, index)        drop a held message
  await reset(slug)          start over: a fresh thread next time; the old transcript stays on disk
  await interrupt(key)       stop the turn in progress
  await answer(akey, decision)   rule on an approval ("accept" or anything else, decline)
  busy(slug)                 whether the desk conversation has a turn in progress
  queued(slug)               the held messages' labels

A one-shot question (other modules)
  await ask(prompt, schema, cwd=None, timeout=45.0) -> str
      One question, one answer in the given JSON schema, in a throwaway read-only thread that
      runs nothing and never touches a notebook's conversation. Returns the answer's text (the
      JSON); raises ``AskTimeout`` or ``RpcError``.

Assignment runs (the board feature)
  start_run(slug, id, spec) -> state       spec: {instructions, kickoff, label?, mode?}
      Starts at once if fewer than ``max_runs`` of the notebook's runs are working, otherwise
      waits in line; returns "running" or "waiting". Raises ``RunRefused`` (409) if the run is
      already waiting or working, ``LookupError`` for an unknown notebook and ``ValueError``
      for a bad id. Started again with different instructions, it gets a new conversation.
  await say_run(slug, id, text, mode=None)
      Steers a working run; sets a finished one working again in its own conversation (within
      the cap). Raises ``RunRefused`` for an unknown run, a waiting one, or a full notebook.
  await stop_run(slug, id) -> state | None
      A waiting run leaves the line; a working one is interrupted, at once or as soon as its turn
      exists. None if there is no such run.
  run_state(slug, id), runs_of(slug), on_run(fn) -> unsubscribe, max_runs, recovered
      ``fn({slug, id, state, report, error})`` on every state change (may be async).
      ``recovered``: the runs a restart cut off, each ``{slug, id, state: "stopped", error}``.
  Run states: waiting, running, reported, stopped, failed.

The event stream (``app.py``)
  connect(slug, after) -> (events, last)
      What a stream sends when it opens, as ``(event, id)`` pairs, and the last ``seq`` they
      cover (live events at or below it are duplicates). With no position (or one ahead of the
      log): the desk conversation's ``history`` (id = last), the ``queue``, and each run's
      ``history`` and ``run`` state, as the first version sent them on connect. With a position:
      every kept event of every conversation after it, in order, then the ``queue``.
  replay(slug, after)        the kept events of all the notebook's conversations after ``after``
  log(key)                   a slug: the notebook-wide transcript (``last_seq``, ``after``, and
                             ``tail`` of the desk conversation); a run key: that run's log

Kept events (all but the streaming ``delta``, ``reasoning`` and ``output``, and ``queue``) get
the notebook's next ``seq`` when they are published, and go into their conversation's log
(``log.py``), so one ``Last-Event-ID`` resumes a stream across the desk conversation and every
run, and a run's transcript survives a restart.

What carries over unchanged, so the old server's state and the old client code keep working:
``threads.json`` in the config directory (``{<notebook path>: <thread id>, <notebook path>#<run
id>: <thread id>}``, two-space indentation), the thread and turn parameters, and the events'
shapes (``codex-messages.ts`` reads them unchanged). New event: ``{type: "run", run, state,
error?}`` is now kept (the first version only sent it live).

Sandbox and approvals. Notebook threads start with ``sandbox: "workspace-write"`` and
``approvalPolicy: "on-request"``; each turn sets a ``workspaceWrite`` policy whose writable
roots are the notebook, the flip home overlay and flip's capture cache, with network access.
Work inside that sandbox never prompts; a command that needs to step outside it asks, and the
request reaches the workbench as an ``approval`` event. One-shot questions run read-only with
``approvalPolicy: "never"``. Any other request from the app-server is declined.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
import tomllib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .codex import AppServer, RpcError, Spawn, spawn_codex
from .env import agent_env, writable_roots
from .log import HOLD, ConversationLog, NotebookTranscript, Transcripts
from .prompts import ASK_INSTRUCTIONS, instructions
from .runs import CUT_OFF, LIVE, RUN_ID, SHUT_DOWN, Run, RunRefused, RunStore

log = logging.getLogger("stringer.agent")

MISSING: Any = object()  # JavaScript's undefined: a key that is dropped when the event is sent
HISTORY = 600  # events a late viewer is sent per conversation, as the first version kept
STOPPED_UNEXPECTEDLY = "The agent stopped unexpectedly."
APPROVALS = ("item/commandExecution/requestApproval", "item/fileChange/requestApproval")

__all__ = ["AskTimeout", "RpcError", "RunRefused", "Runner", "run_of", "slim", "slug_of"]


def _version() -> str:
    try:
        with open(Path(__file__).resolve().parents[3] / "pyproject.toml", "rb") as handle:
            return str(tomllib.load(handle)["project"]["version"])
    except (OSError, KeyError, ValueError):
        return "0"


VERSION = _version()


class AskTimeout(RpcError):
    pass


def _g(obj: Any, key: str) -> Any:
    """``obj?.[key]``: MISSING unless ``obj`` is an object holding ``key``."""
    if isinstance(obj, dict) and key in obj:
        return obj[key]
    return MISSING


def _nn(*values: Any) -> Any:
    """``a ?? b ?? …``: the first value that is neither null nor undefined."""
    for value in values:
        if value is not MISSING and value is not None:
            return value
    return values[-1] if values else MISSING


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not MISSING}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def slug_of(key: str) -> str:
    return key.split("#")[0]


def run_of(key: str) -> str | None:
    parts = key.split("#")
    return parts[1] if len(parts) > 1 else None


def key_of(slug: str, run: str) -> str:
    return f"{slug}#{run}"


def _max_runs(raw: Any) -> int:
    """``Number(x)``, kept if it is a positive integer, else 3."""
    try:
        n = float(raw)
    except (TypeError, ValueError):
        return 3
    return int(n) if n.is_integer() and n > 0 else 3


def slim(item: Any) -> dict[str, Any] | None:
    """Keep item payloads small for the browser; command output can be large."""
    if not item:
        return item
    g = lambda k: _g(item, k)  # noqa: E731
    kind = g("type")
    if kind == "userMessage":
        return None
    out: dict[str, Any] = {"id": g("id"), "type": kind}
    if kind == "agentMessage":
        out["text"] = g("text")
    if kind == "commandExecution":
        agg = g("aggregatedOutput")
        out.update(command=g("command"), status=g("status"), exitCode=g("exitCode"), durationMs=g("durationMs"),
                   output=agg[-3000:] if isinstance(agg, str) else MISSING)
    if kind == "fileChange":
        out["status"] = g("status")
        changes = g("changes")
        out["changes"] = ([_clean({"path": _g(c, "path"), "kind": _g(_g(c, "kind"), "type")}) for c in changes]
                          if isinstance(changes, list) else MISSING)
    if kind == "reasoning":
        out["summary"] = g("summary")
    if kind == "plan":
        out["text"] = g("text")
    if kind == "mcpToolCall":
        out.update(server=g("server"), tool=g("tool"), status=g("status"))
    if kind == "dynamicToolCall":
        out.update(tool=g("tool"), status=g("status"))
    if kind == "webSearch":
        out.update(query=g("query"), action=g("action"))
    return _clean(out)


Publish = Callable[[str, dict[str, Any]], None]


@dataclass
class _Shot:
    """A one-shot question being answered outside any notebook."""
    future: asyncio.Future[str]
    text: str = ""
    turn_id: str | None = None


@dataclass
class _Held:
    text: str
    mode: str | None = None
    label: str | None = None


@dataclass
class _Approval:
    rpc_id: Any
    key: str
    at: float = field(default_factory=time.monotonic)


class Runner:
    """``notebook_of(slug)`` gives ``{slug, title, path}`` or None. ``publish(slug, event)``
    sends an event to the notebook's open streams. ``brief(slug)`` is the desk brief sent ahead
    of each message. ``on_turn_end(slug, status)`` runs when a desk turn finishes with nothing
    held behind it (not for runs, and not while shutting down)."""

    def __init__(self, *, state_dir: str, notebook_of: Callable[[str], dict[str, Any] | None], publish: Publish,
                 brief: Callable[[str], Awaitable[str | None]] | None = None,
                 on_turn_end: Callable[[str, Any], Any] | None = None, spawn: Spawn | None = None,
                 environ: dict[str, str] | None = None, max_runs: int | None = None, hold: int = HOLD,
                 shutdown_grace: float = 3.0) -> None:
        self.state_dir = state_dir
        self.environ = dict(os.environ if environ is None else environ)
        self.notebook_of = notebook_of
        self.publish = publish
        self.brief = brief
        self.on_turn_end = on_turn_end
        self.shutdown_grace = shutdown_grace
        env = self.environ
        self.max_runs = _max_runs(max_runs if max_runs is not None else env.get("STRINGER_MAX_RUNS", 3))
        # Quick suits a follow-up or a single check; Thorough is for an open line of inquiry.
        self.modes = {
            "quick": {"model": env.get("STRINGER_QUICK_MODEL"), "effort": env.get("STRINGER_QUICK_EFFORT", "low")},
            "thorough": {"model": env.get("STRINGER_THOROUGH_MODEL"), "effort": env.get("STRINGER_THOROUGH_EFFORT", "medium")},
        }
        self.server = AppServer(spawn or spawn_codex, lambda: agent_env(self.state_dir, self.environ),
                                on_message=self._on_message, on_exit=self._on_exit,
                                client_info={"name": "stringer", "title": "stringer", "version": VERSION})
        self.threads: dict[str, str] = {}  # conversation key -> thread id
        self.turns: dict[str, Any] = {}  # conversation key -> the turn in progress
        self.approvals: dict[str, _Approval] = {}  # approval key -> the request it answers
        self.pending: dict[str, list[_Held]] = {}  # slug -> messages held for when the turn ends
        self.oneshots: dict[str, _Shot] = {}  # thread id -> a one-shot question
        self._sending: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        self._closing = False
        self.state = os.path.join(state_dir, "threads.json")
        try:
            with open(self.state, encoding="utf-8") as handle:
                self.saved: dict[str, str] = json.load(handle)
        except (FileNotFoundError, ValueError):
            self.saved = {}
        self.transcripts = Transcripts(os.path.join(state_dir, "agent", "transcripts"), hold)
        self._store = RunStore(os.path.join(state_dir, "agent", "runs.json"))
        self.runs: dict[str, Run] = self._store.load()
        self.run_listeners: list[Callable[[dict[str, Any]], Any]] = []
        self.run_seq = max((r.order for r in self.runs.values()), default=0)
        self.recovered: list[dict[str, Any]] = []
        self._recover()

    # --- state ---------------------------------------------------------------------------

    def busy(self, slug: str) -> bool:
        return slug in self.turns

    def queued(self, slug: str) -> list[str]:
        return [m.label if m.label is not None else m.text for m in self.pending.get(slug, [])]

    def log(self, key: str) -> NotebookTranscript | ConversationLog:
        """A slug: the notebook-wide transcript. A run key: that run's own log."""
        return self.transcripts.log(key) if "#" in key else self.transcripts.view(key)

    def replay(self, slug: str, after: int) -> list[dict[str, Any]]:
        return self.transcripts.after(slug, after)

    def connect(self, slug: str, after: int | None) -> tuple[list[tuple[dict[str, Any], int | None]], int]:
        view = self.transcripts.view(slug)
        last = view.last_seq
        queue = {"type": "queue", "items": self.queued(slug)}
        if after is not None and after <= last:
            return [*((e, e["seq"]) for e in view.after(after)), (queue, None)], last
        out: list[tuple[dict[str, Any], int | None]] = [({"type": "history", "events": view.tail(HISTORY)}, last), (queue, None)]
        # A viewer that opens mid-run gets each run's transcript so far and where it stands.
        for r in sorted((r for r in self.runs.values() if r.slug == slug), key=lambda r: r.order):
            events = [e for e in self.transcripts.log(r.key).tail(HISTORY) if e.get("type") != "run"]
            out.append(({"type": "history", "run": r.id, "events": events}, None))
            out.append(({"type": "run", "run": r.id, "state": r.state, **({"error": r.error} if r.error else {})}, None))
        return out, last

    def emit(self, key: str, event: dict[str, Any], keep: bool = True) -> dict[str, Any]:
        """Send an event to the notebook's streams; unless it is live-only, log it first."""
        event = _clean(event)
        if event.get("at") is None:
            event["at"] = _now()
        run = run_of(key)
        if run:
            event["run"] = run
        if keep:
            self.transcripts.append(key, event)
        try:
            self.publish(slug_of(key), event)
        except Exception:
            log.exception("publishing an agent event failed")
        return event

    def _error(self, key: str, error: BaseException) -> None:
        self.emit(key, {"type": "error", "message": str(error) or error.__class__.__name__})

    def _spawn_task(self, coro: Awaitable[Any]) -> asyncio.Task[Any]:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._done)
        return task

    def _done(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.warning("agent task failed: %s", task.exception())

    # --- the app-server's messages -------------------------------------------------------

    def _on_message(self, msg: dict[str, Any]) -> None:
        p = msg.get("params") or {}
        thread_id = _nn(_g(p, "threadId"), _g(_g(p, "turn"), "threadId"))
        method = msg.get("method")
        shot = self.oneshots.get(thread_id) if isinstance(thread_id, str) else None
        if shot is not None:
            self._on_shot(shot, msg, p)
            return
        key = self.slug_for(thread_id)
        if "id" in msg:
            self._on_server_request(msg, key)
            return
        if not key:
            return
        run = self.runs.get(key)
        if method == "item/agentMessage/delta":
            self.emit(key, {"type": "delta", "itemId": _g(p, "itemId"), "text": _g(p, "delta")}, False)
        elif method == "item/reasoning/summaryTextDelta":
            self.emit(key, {"type": "reasoning", "itemId": _g(p, "itemId"), "index": _g(p, "summaryIndex"), "text": _g(p, "delta")}, False)
        elif method == "item/commandExecution/outputDelta":
            self.emit(key, {"type": "output", "itemId": _g(p, "itemId"), "text": _g(p, "delta")}, False)
        elif method == "turn/plan/updated":
            self.emit(key, {"type": "plan", "turnId": _g(p, "turnId"), "explanation": _g(p, "explanation"), "steps": _g(p, "plan")})
        elif method in ("item/started", "item/completed"):
            raw = p.get("item")
            # A run's report is the last thing it said.
            if run and method == "item/completed" and isinstance(raw, dict) and raw.get("type") == "agentMessage" \
                    and isinstance(raw.get("text"), str) and raw["text"].strip():
                run.report = raw["text"]
            item = slim(raw)
            if item:
                self.emit(key, {"type": "item", "phase": method.split("/")[1], "item": item})
        elif method == "turn/started":
            turn_id = _g(_g(p, "turn"), "id")
            self.turns[key] = None if turn_id is MISSING else turn_id
            self.emit(key, {"type": "turn", "status": "inProgress", "turnId": turn_id})
            # Stopped while it was still starting: now there is a turn to interrupt.
            if run and run.stopping:
                self._interrupt_run(run)
        elif method == "turn/completed":
            self._turn_completed(key, run, _g(p, "turn"))
        elif method == "error":
            if p.get("willRetry"):
                return
            message = _g(_g(p, "error"), "message")
            self.emit(key, {"type": "error", "message": _nn(message, json.dumps(p, separators=(",", ":")))})

    def _turn_completed(self, key: str, run: Run | None, turn: Any) -> None:
        self.turns.pop(key, None)
        status = _g(turn, "status")
        error = _g(_g(turn, "error"), "message")
        self.emit(key, {"type": "turn", "status": status, "error": error})
        self._drop_approvals(key)
        status = None if status is MISSING else status
        error = None if error is MISSING else error
        if run:
            state = "reported" if status == "completed" and not run.stopping else "failed" if status == "failed" else "stopped"
            self._finish_run(key, state, error)
            return
        # A held message goes out once the work it was waiting behind has finished, unless that work was stopped.
        held = self.pending.get(key) or []
        nxt = held.pop(0) if status == "completed" and held and not self._closing else None
        if nxt:
            self._emit_queue(key)
            self._announce(key, nxt.text, nxt.label)
            self._spawn_task(self._send_or_report(key, nxt.text, nxt.mode))
        elif self.on_turn_end is not None and not self._closing:
            try:
                result = self.on_turn_end(key, status)
            except Exception:
                log.exception("on_turn_end failed")
                return
            if inspect.isawaitable(result):
                self._spawn_task(result)

    def _on_shot(self, shot: _Shot, msg: dict[str, Any], p: dict[str, Any]) -> None:
        if "id" in msg:  # a one-shot question runs nothing
            self._spawn_task(self.server.reply(msg["id"], {"decision": "decline"}))
            return
        method = msg.get("method")
        item = p.get("item")
        if method == "item/completed" and isinstance(item, dict) and item.get("type") == "agentMessage":
            shot.text = item.get("text") or ""
        elif method == "turn/started" and isinstance(_g(_g(p, "turn"), "id"), str):
            shot.turn_id = p["turn"]["id"]
        elif method == "turn/completed" and not shot.future.done():
            turn = p.get("turn") or {}
            if turn.get("status") == "completed" and shot.text:
                shot.future.set_result(shot.text)
            else:
                shot.future.set_exception(RpcError((turn.get("error") or {}).get("message") or "The agent gave no answer."))

    def _on_server_request(self, msg: dict[str, Any], key: str | None) -> None:
        if not key or msg.get("method") not in APPROVALS:
            self._spawn_task(self.server.reply(msg["id"], {"decision": "decline"}))
            return
        akey = f"a{msg['id']}"
        self.approvals[akey] = _Approval(msg["id"], key)
        p = msg.get("params") or {}
        self.emit(key, {"type": "approval", "key": akey, "kind": msg["method"].split("/")[1], "itemId": _g(p, "itemId"),
                        "command": _g(p, "command"), "cwd": _g(p, "cwd"), "reason": _g(p, "reason")})

    def _drop_approvals(self, key: str) -> None:
        for akey in [a for a, v in self.approvals.items() if v.key == key]:
            self.approvals.pop(akey, None)

    def _on_exit(self, code: int | None) -> None:
        # The next message starts the child again and resumes each conversation from threads.json.
        self.threads.clear()
        self.approvals.clear()
        why = SHUT_DOWN if self._closing else STOPPED_UNEXPECTEDLY
        for key in list(self.turns):
            self.turns.pop(key, None)
            self.emit(key, {"type": "turn", "status": "failed", "error": why})
        for key, r in list(self.runs.items()):
            if r.state == "running":
                self._finish_run(key, "stopped" if self._closing else "failed", why)
        for shot in self.oneshots.values():
            if not shot.future.done():
                shot.future.set_exception(RpcError(STOPPED_UNEXPECTEDLY))

    def slug_for(self, thread_id: Any) -> str | None:
        return next((key for key, t in self.threads.items() if t == thread_id), None)

    # --- conversations -------------------------------------------------------------------

    async def thread(self, key: str) -> str:
        await self.server.start()
        if key in self.threads:
            return self.threads[key]
        nb = self.notebook_of(slug_of(key))
        if not nb:
            raise LookupError(f'No notebook "{slug_of(key)}" on this desk.')
        run = self.runs.get(key)
        # Each run resumes its own conversation after a restart, as the desk conversation does.
        saved_as = f"{nb['path']}#{run.id}" if run else nb["path"]
        # Codex does not pass every variable through to the commands it runs, so the two flip needs are set by name.
        env = agent_env(self.state_dir, self.environ)
        config = {"shell_environment_policy": {"set": {"FLIP_HOME": env["FLIP_HOME"], "FLIP_ACTOR": env["FLIP_ACTOR"]}}}
        opts = {"cwd": nb["path"], "approvalPolicy": "on-request",
                "developerInstructions": run.spec.get("instructions") if run else instructions(nb),
                "serviceName": "stringer", "config": config}
        res = None
        if self.saved.get(saved_as):
            try:
                res = await self.server.call("thread/resume", {"threadId": self.saved[saved_as], **opts})
            except RpcError:
                res = None
        if res is None:
            res = await self.server.call("thread/start", {**opts, "sandbox": "workspace-write"})
        thread_id = res["thread"]["id"]
        self.threads[key] = thread_id
        self.saved[saved_as] = thread_id
        self._save()
        return thread_id

    def _save(self) -> None:
        os.makedirs(self.state_dir, exist_ok=True)
        temp = self.state + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(self.saved, indent=2, ensure_ascii=False))  # JSON.stringify(saved, null, 2)
        os.replace(temp, self.state)

    def _announce(self, key: str, text: str, label: str | None) -> None:
        # A message sent mid-turn steers the work in progress; the panel marks it so.
        self.emit(key, {"type": "user", "text": label if label is not None else text, "steer": key in self.turns})

    async def _send_locked(self, key: str, text: str, mode: str | None) -> None:
        # One message at a time per conversation, in the order sent: a message that arrives while
        # the previous one is still starting its turn waits for it, and then steers that turn.
        lock = self._sending.setdefault(key, asyncio.Lock())
        async with lock:
            await self.send(key, text, mode)

    async def _send_or_report(self, key: str, text: str, mode: str | None) -> None:
        try:
            await self._send_locked(key, text, mode)
        except Exception as error:  # noqa: BLE001 - any failure is the conversation's error, shown to the person
            self._error(key, error)

    async def enqueue(self, key: str, text: str, mode: str | None = None, label: str | None = None) -> None:
        """A message from the reporter. ``label`` is what the panel shows when the message is a
        long instruction a button composed."""
        self._announce(key, text, label)
        await self._send_locked(key, text, mode)

    async def hold(self, slug: str, text: str, mode: str | None = None, label: str | None = None) -> None:
        """Queue rather than steer: the message waits for the current turn to finish."""
        if slug not in self.turns:
            await self.enqueue(slug, text, mode, label)
            return
        self.pending.setdefault(slug, []).append(_Held(text, mode, label))
        self._emit_queue(slug)

    def unhold(self, slug: str, index: int) -> None:
        held = self.pending.get(slug)
        if held and -len(held) <= index < len(held):
            held.pop(index)
        self._emit_queue(slug)

    def _emit_queue(self, slug: str) -> None:
        self.emit(slug, {"type": "queue", "items": self.queued(slug)}, False)

    async def send(self, key: str, text: str, mode: str | None) -> None:
        thread_id = await self.thread(key)
        nb = self.notebook_of(slug_of(key))
        if not nb:
            raise LookupError(f'No notebook "{slug_of(key)}" on this desk.')
        message = {"type": "text", "text": text, "text_elements": []}
        running = self.turns.get(key)
        if running:
            try:
                await self.server.call("turn/steer", {"threadId": thread_id, "expectedTurnId": running, "input": [message]})
                return
            except RpcError:
                pass  # that turn just ended: this message starts the next one
        brief = None
        if self.brief is not None:
            try:
                brief = await self.brief(slug_of(key))
            except Exception:  # noqa: BLE001 - a message goes without its brief rather than not at all
                brief = None
        chosen = self.modes.get(mode or "", self.modes["thorough"])
        model = chosen["model"] or self.server.default_model
        params: dict[str, Any] = {
            "threadId": thread_id,
            "input": [*([{"type": "text", "text": brief, "text_elements": []}] if brief else []), message],
            **({"model": model} if model else {}),
            **({"effort": chosen["effort"]} if chosen["effort"] else {}),
            "cwd": nb["path"],
            "summary": "auto",
            # flip keeps its registry and capture cache outside the notebook; research needs the network.
            # Its flip home is the overlay made in agent_env: writable state, read-only configuration.
            "sandboxPolicy": {"type": "workspaceWrite", "writableRoots": writable_roots(nb["path"], self.state_dir, self.environ),
                              "networkAccess": True, "excludeTmpdirEnvVar": False, "excludeSlashTmp": False},
        }
        started = await self.server.call("turn/start", params)
        turn = (started or {}).get("turn") or {}
        if turn.get("id") and turn.get("status") == "inProgress" and self.threads.get(key) == thread_id:
            self.turns[key] = turn["id"]
            run = self.runs.get(key)
            if run and run.stopping:
                self._interrupt_run(run)

    async def interrupt(self, key: str) -> None:
        thread_id, turn_id = self.threads.get(key), self.turns.get(key)
        if thread_id and turn_id:
            try:
                await self.server.call("turn/interrupt", {"threadId": thread_id, "turnId": turn_id})
            except RpcError:
                pass

    async def reset(self, slug: str) -> None:
        """Start the desk conversation over. The next message starts a new thread; the old
        thread and its transcript are kept, and viewers are told to clear what they show."""
        await self.interrupt(slug)
        nb = self.notebook_of(slug)
        self.threads.pop(slug, None)
        # The interrupted turn's end arrives on a thread no longer followed, so it is closed here.
        self.turns.pop(slug, None)
        self._drop_approvals(slug)
        if self.pending.pop(slug, None):
            self._emit_queue(slug)
        if nb and self.saved.pop(nb["path"], None) is not None:
            self._save()
        self.emit(slug, {"type": "history", "events": []})

    async def answer(self, akey: str, decision: str, slug: str | None = None) -> bool:
        """Rule on an approval. With ``slug``, only one asked in that notebook is answered."""
        found = self.approvals.get(akey)
        if not found or (slug is not None and slug_of(found.key) != slug):
            return False
        self.approvals.pop(akey, None)
        await self.server.reply(found.rpc_id, {"decision": "accept" if decision == "accept" else "decline"})
        self.emit(found.key, {"type": "approved", "key": akey, "decision": decision})
        return True

    # --- a one-shot question -------------------------------------------------------------

    async def ask(self, prompt: str, schema: Any, *, cwd: str | None = None, timeout: float = 45.0) -> str:
        """One question, one answer in the JSON shape ``schema`` describes, in a throwaway
        conversation that can read nothing and run nothing. For small judgments the workbench
        needs made, like which kind of notebook a question calls for."""
        await self.server.start()
        res = await self.server.call("thread/start", {**({"cwd": cwd} if cwd is not None else {}), "ephemeral": True,
                                                       "approvalPolicy": "never", "sandbox": "read-only",
                                                       "serviceName": "stringer", "developerInstructions": ASK_INSTRUCTIONS})
        thread_id = res["thread"]["id"]
        shot = _Shot(asyncio.get_running_loop().create_future())
        self.oneshots[thread_id] = shot
        model = self.environ.get("STRINGER_QUICK_MODEL") or self.server.default_model

        async def start() -> None:
            try:
                started = await self.server.call("turn/start", {
                    "threadId": thread_id, "input": [{"type": "text", "text": prompt, "text_elements": []}],
                    **({"model": model} if model else {}), "effort": "low", "outputSchema": schema})
                shot.turn_id = shot.turn_id or ((started or {}).get("turn") or {}).get("id")
            except Exception as error:  # noqa: BLE001 - handed to the one-shot's caller
                if not shot.future.done():
                    shot.future.set_exception(error)

        starting = self._spawn_task(start())
        try:
            return await asyncio.wait_for(asyncio.shield(shot.future), timeout)
        except TimeoutError:
            if shot.turn_id:
                self._spawn_task(self._quiet(self.server.call("turn/interrupt", {"threadId": thread_id, "turnId": shot.turn_id})))
            raise AskTimeout("The agent took too long.") from None
        finally:
            self.oneshots.pop(thread_id, None)
            if not starting.done():
                starting.cancel()
            if not shot.future.done():
                shot.future.cancel()
            elif not shot.future.cancelled():
                shot.future.exception()  # retrieved, so it is not reported as never retrieved

    @staticmethod
    async def _quiet(call: Awaitable[Any]) -> None:
        try:
            await call
        except RpcError:
            pass

    # --- assignment runs -----------------------------------------------------------------
    # Several pieces of reporting at once, each its own conversation. At most ``max_runs`` work
    # a notebook at a time; the rest wait their turn in the order they were started.

    def _recover(self) -> None:
        changed = False
        for key, r in self.runs.items():
            if r.state in LIVE:
                r.state, r.error = "stopped", CUT_OFF
                self.emit(key, {"type": "run", "state": r.state, "error": r.error})
                self.recovered.append({"slug": r.slug, "id": r.id, "state": r.state, "error": r.error})
                changed = True
        if changed:
            self._store.save(self.runs)

    def on_run(self, fn: Callable[[dict[str, Any]], Any]) -> Callable[[], None]:
        """``fn({slug, id, state, report, error})`` whenever a run changes state."""
        self.run_listeners.append(fn)

        def unsubscribe() -> None:
            if fn in self.run_listeners:
                self.run_listeners.remove(fn)
        return unsubscribe

    def runs_of(self, slug: str) -> list[dict[str, Any]]:
        """Where every run of a notebook stands, oldest first."""
        return [r.public() for r in sorted((r for r in self.runs.values() if r.slug == slug), key=lambda r: r.order)]

    def run_state(self, slug: str, run_id: str) -> str | None:
        r = self.runs.get(key_of(slug, run_id))
        return r.state if r else None

    def _set_run(self, key: str, state: str, error: str | None = None) -> None:
        r = self.runs[key]
        r.state, r.error = state, error
        self.emit(key, {"type": "run", "state": state, "error": error if error is not None else MISSING})
        self._store.save(self.runs)
        for fn in list(self.run_listeners):
            try:
                result = fn({"slug": r.slug, "id": r.id, "state": state, "report": r.report, "error": error})
                if inspect.isawaitable(result):
                    self._spawn_task(result)
            except Exception as e:  # noqa: BLE001 - one listener must not stop the others
                log.error("[runs] listener failed: %s", e)

    def start_run(self, slug: str, run_id: str, spec: dict[str, Any]) -> str:
        """Start a run: at once if there is room, otherwise in line. Returns its state."""
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError("A run id is letters, digits and dashes.")
        nb = self.notebook_of(slug)
        if not nb:
            raise LookupError(f'No notebook "{slug}" on this desk.')
        key = key_of(slug, run_id)
        had = self.runs.get(key)
        if had and had.state in LIVE:
            raise RunRefused("That assignment is already being worked.")
        # A run started again keeps its conversation; new standing orders need a new one.
        if had and had.spec.get("instructions") != spec.get("instructions"):
            self.threads.pop(key, None)
            if self.saved.pop(f"{nb['path']}#{run_id}", None) is not None:
                self._save()
        self.run_seq += 1
        self.runs[key] = Run(slug=slug, id=run_id, spec=dict(spec), order=self.run_seq)
        self._set_run(key, "waiting")
        self._pump(slug)
        return self.runs[key].state

    def _working(self, slug: str) -> int:
        return sum(1 for r in self.runs.values() if r.slug == slug and r.state == "running")

    def _pump(self, slug: str) -> None:
        """Give waiting runs the free places, oldest first."""
        if self._closing:
            return
        working = self._working(slug)
        for r in sorted((r for r in self.runs.values() if r.slug == slug), key=lambda r: r.order):
            if working >= self.max_runs:
                break
            if r.state != "waiting":
                continue
            working += 1
            self._begin(r.key, r.spec.get("kickoff") or "", r.spec.get("mode"), r.spec.get("label"))

    def _begin(self, key: str, text: str, mode: str | None, label: str | None = None) -> None:
        r = self.runs[key]
        r.report = None
        r.stopping = False
        r.interrupted = False
        self._set_run(key, "running")
        self._announce(key, text, label)
        self._spawn_task(self._run_send(key, text, mode))

    async def _run_send(self, key: str, text: str, mode: str | None) -> None:
        try:
            await self._send_locked(key, text, mode)
        except Exception as error:  # noqa: BLE001 - any failure is the conversation's error, shown to the person
            self._error(key, error)
            r = self.runs.get(key)
            if r and r.state == "running" and key not in self.turns:
                self._finish_run(key, "failed", str(error) or error.__class__.__name__)

    def _finish_run(self, key: str, state: str, error: str | None = None) -> None:
        r = self.runs.get(key)
        if not r or r.state not in LIVE:
            return
        r.stopping = False
        if self._closing and state != "reported" and not error:
            error = SHUT_DOWN
        self._set_run(key, state, error)
        self._pump(r.slug)

    def _interrupt_run(self, r: Run) -> None:
        if not r.interrupted:
            r.interrupted = True
            self._spawn_task(self.interrupt(r.key))

    async def say_run(self, slug: str, run_id: str, text: str, mode: str | None = None) -> None:
        """A message to a run: steers it if it is working, and otherwise sets it working again."""
        key = key_of(slug, run_id)
        r = self.runs.get(key)
        if not r:
            raise RunRefused("That assignment has no run on this server. Start it first.")
        if r.state == "running":
            await self.enqueue(key, text, mode)
            return
        if r.state == "waiting":
            raise RunRefused("That assignment is waiting for a free place and has not started, so there is nothing to steer yet.")
        if self._working(slug) >= self.max_runs:
            raise RunRefused(f"{self.max_runs} assignments are already being worked in this notebook. Wait for one to report, or stop one.")
        self._begin(key, text, mode)

    async def stop_run(self, slug: str, run_id: str) -> str | None:
        """Stop a run cleanly. One still waiting simply leaves the line."""
        key = key_of(slug, run_id)
        r = self.runs.get(key)
        if not r:
            return None
        if r.state == "waiting":
            self._finish_run(key, "stopped")
        elif r.state == "running":
            r.stopping = True
            # With no turn yet, the interrupt is sent the moment one starts (see turn/started).
            if self.turns.get(key):
                r.interrupted = True
                await self.interrupt(key)
        return r.state

    # --- shutting down -------------------------------------------------------------------

    async def stop(self) -> None:
        """Interrupt every turn in flight, give them ``shutdown_grace`` seconds to end, then
        stop the child. Runs cut short are recorded as stopped; nothing waiting is started."""
        self._closing = True
        live = [k for k, t in self.turns.items() if t]
        if live and self.server.running:
            try:
                await asyncio.wait_for(asyncio.gather(*(self.interrupt(k) for k in live), return_exceptions=True),
                                       self.shutdown_grace)
            except TimeoutError:
                pass
            deadline = time.monotonic() + self.shutdown_grace
            while any(k in self.turns for k in live) and time.monotonic() < deadline and self.server.running:  # noqa: ASYNC110 - several turns and the server at once
                await asyncio.sleep(0.02)
        await self.server.stop()
        for shot in self.oneshots.values():
            if not shot.future.done():
                shot.future.set_exception(RpcError(STOPPED_UNEXPECTEDLY))
        for task in list(self._tasks):
            task.cancel()
        self._store.save(self.runs)
