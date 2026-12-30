"""Each conversation's events, kept as JSONL under the config directory
(``<config>/agent/transcripts/<key>.jsonl``), one event per line with its ``seq``.

New in the Python port. A notebook has several conversations: the desk conversation (key: the
slug) and one per assignment run (key: ``<slug>#<run id>``, file ``<slug>%23<run id>.jsonl``).
They all reach the browser on the notebook's one event stream, so the sequence number is the
**notebook's**: one counter per notebook, assigned when an event is kept and published, and
stored on the event in whichever conversation's log it belongs to. A stream that saw
``seq`` N resumes with the events of every conversation whose ``seq`` is above N, merged in
order (``NotebookTranscript.after``), so one ``Last-Event-ID`` resumes everything and nothing
is lost or sent twice. The counter starts, after a restart, from the highest ``seq`` in any of
the notebook's logs.

Streaming deltas are not kept: the completed item that follows them carries the whole text.

A log holds only its last ``hold`` events in memory; anything older is read from the file
when a stream asks for it. Starting a conversation over appends a ``{"type": "history",
"events": []}`` marker rather than deleting anything: the old conversation stays on disk, a
stream replaying across the marker is told to clear what it shows, and ``tail`` starts after
the last marker.
"""
from __future__ import annotations

import heapq
import json
import os
from collections import deque
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import quote, unquote

HOLD = 1000  # events held in memory per conversation
SUFFIX = ".jsonl"


def file_name(key: str) -> str:
    return quote(key, safe="-_.") + SUFFIX


def is_reset(event: dict[str, Any]) -> bool:
    return event.get("type") == "history"


def compact(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What a late viewer needs: a plan is replaced by the next plan of the same turn, as the
    first version's in-memory history did."""
    last_plan: dict[Any, int] = {}
    for i, e in enumerate(events):
        if e.get("type") == "plan":
            last_plan[e.get("turnId")] = i
    return [e for i, e in enumerate(events) if e.get("type") != "plan" or last_plan.get(e.get("turnId")) == i]


class ConversationLog:
    def __init__(self, directory: str, key: str, hold: int = HOLD) -> None:
        self.key = key
        self.path = os.path.join(directory, file_name(key))
        self.hold = hold
        self._held: deque[dict[str, Any]] | None = None
        self._count = 0  # events in the file
        self._last = 0
        self._reset = 0  # seq of the last start-over marker
        self._open_line = False

    def _read(self) -> Iterator[dict[str, Any]]:
        try:
            with open(self.path, encoding="utf-8") as handle:
                for line in handle:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue  # a line cut short by a crash
                    if isinstance(event, dict) and isinstance(event.get("seq"), int):
                        yield event
        except FileNotFoundError:
            return

    def _load(self) -> deque[dict[str, Any]]:
        if self._held is None:
            held: deque[dict[str, Any]] = deque(maxlen=self.hold)
            for event in self._read():
                held.append(event)
                self._count += 1
                self._last = max(self._last, event["seq"])
                if is_reset(event):
                    self._reset = event["seq"]
            try:
                with open(self.path, "rb") as raw:
                    raw.seek(0, os.SEEK_END)
                    if raw.tell():
                        raw.seek(-1, os.SEEK_END)
                        self._open_line = raw.read(1) != b"\n"
            except FileNotFoundError:
                pass
            self._held = held
        return self._held

    @property
    def last_seq(self) -> int:
        self._load()
        return self._last

    @property
    def dropped(self) -> bool:
        """Whether older events than the held ones are on disk only."""
        return self._count > len(self._load())

    def append(self, event: dict[str, Any], seq: int) -> int:
        """Write ``event`` with ``seq`` (the notebook's next number) and return it."""
        held = self._load()
        event["seq"] = seq
        line = json.dumps(event, separators=(",", ":"), ensure_ascii=False, default=str)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "ab") as handle:
            # A crash can leave the last line unfinished; start on a fresh one.
            handle.write((b"\n" if self._open_line else b"") + line.encode() + b"\n")
        self._open_line = False
        held.append(event)
        self._count += 1
        self._last = seq
        if is_reset(event):
            self._reset = seq
        return seq

    def _select(self, keep: Callable[[dict[str, Any]], bool], since: int) -> list[dict[str, Any]]:
        held = self._load()
        if not self.dropped or (held and since >= held[0]["seq"]):
            return [e for e in held if keep(e)]
        return [e for e in self._read() if keep(e)]

    def after(self, seq: int) -> list[dict[str, Any]]:
        """Every kept event with a ``seq`` greater than ``seq``, oldest first."""
        return self._select(lambda e: e["seq"] > seq, seq)

    def tail(self, n: int = 600) -> list[dict[str, Any]]:
        """The last ``n`` events since the conversation last started over."""
        self._load()
        reset = self._reset
        held = self._held or deque()
        if len(held) >= n or not self.dropped or (held and held[0]["seq"] <= reset):
            events = [e for e in held if e["seq"] > reset]
        else:
            events = [e for e in self._read() if e["seq"] > reset]
        return compact(events)[-n:] if n else []


class Transcripts:
    """Every conversation's log, and each notebook's sequence counter."""

    def __init__(self, directory: str, hold: int = HOLD) -> None:
        self.directory = directory
        self.hold = hold
        self._logs: dict[str, ConversationLog] = {}
        self._counters: dict[str, int] = {}

    def log(self, key: str) -> ConversationLog:
        if key not in self._logs:
            self._logs[key] = ConversationLog(self.directory, key, self.hold)
        return self._logs[key]

    def keys(self, slug: str) -> list[str]:
        """The notebook's conversations: the desk conversation first, then the runs by name."""
        found = {k for k in self._logs if k == slug or k.startswith(slug + "#")}
        try:
            names = os.listdir(self.directory)
        except FileNotFoundError:
            names = []
        for name in names:
            if name.endswith(SUFFIX):
                key = unquote(name[: -len(SUFFIX)])
                if key == slug or key.startswith(slug + "#"):
                    found.add(key)
        return sorted(found, key=lambda k: (k != slug, k))

    def last_seq(self, slug: str) -> int:
        if slug not in self._counters:
            self._counters[slug] = max((self.log(k).last_seq for k in self.keys(slug)), default=0)
        return self._counters[slug]

    def append(self, key: str, event: dict[str, Any]) -> int:
        slug = key.split("#")[0]
        seq = self.last_seq(slug) + 1
        self._counters[slug] = seq
        return self.log(key).append(event, seq)

    def after(self, slug: str, seq: int) -> list[dict[str, Any]]:
        """The kept events of all the notebook's conversations after ``seq``, in order."""
        return list(heapq.merge(*(self.log(k).after(seq) for k in self.keys(slug)), key=lambda e: e["seq"]))

    def view(self, slug: str) -> NotebookTranscript:
        return NotebookTranscript(self, slug)


class NotebookTranscript:
    """The notebook-wide view a stream reads: ``last_seq`` across every conversation,
    ``after`` merged across them, and ``tail`` of the desk conversation."""

    def __init__(self, transcripts: Transcripts, slug: str) -> None:
        self.transcripts = transcripts
        self.slug = slug

    @property
    def last_seq(self) -> int:
        return self.transcripts.last_seq(self.slug)

    def after(self, seq: int) -> list[dict[str, Any]]:
        return self.transcripts.after(self.slug, seq)

    def tail(self, n: int = 600) -> list[dict[str, Any]]:
        return self.transcripts.log(self.slug).tail(n)
