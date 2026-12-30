"""Helpers for the standards feature's tests (no tests here): a desk of the six invented
notebooks (``standards/make_fixtures.py``) served by a small fake flip that replays each frozen snapshot and records the writes
the standards make, and a command helper for the app."""
from __future__ import annotations

import gzip
import json
import os
import re
import stat
import sys
from pathlib import Path

from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.settings import Settings
from support import guard_headers

FIXTURES = Path(__file__).resolve().parents[1] / "standards" / "fixtures"
NOTEBOOKS = sorted(p.name for p in FIXTURES.iterdir() if (p / "snapshot.json").is_file())
CLINIC, FERRY, FARES, HOURS, SCHOOL, TOOLS = NOTEBOOKS

#: The same table backend/tests/standards asserts: notebook -> (claims by way, sources by way, queue open), ways in the order of WAYS.
WAYS = ("standard", "default", "sample", "exception", "person")
TABLE = {
    FERRY: ((0, 1, 0, 0, 5), (8, 0, 0, 3, 0), 8),
    FARES: ((0, 0, 0, 0, 0), (1, 0, 0, 0, 0), 0),
    CLINIC: ((0, 11, 0, 0, 1), (13, 0, 0, 0, 0), 1),
    HOURS: ((0, 0, 0, 0, 0), (0, 0, 0, 0, 0), 0),
    TOOLS: ((0, 7, 0, 0, 0), (9, 0, 0, 0, 0), 0),
    SCHOOL: ((0, 12, 0, 0, 2), (13, 1, 0, 0, 0), 1),
}

FROZEN_FLIP = r'''
import json, os, sys
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def main(argv):
    root = actor = None
    while argv and argv[0] in ("--notebook", "--actor"):
        flag, value, argv = argv[0], argv[1], argv[2:]
        if flag == "--notebook":
            root = value
        else:
            actor = value
    if argv[:1] == ["--version"]:
        print("flip, version 0.0-frozen"); return 0
    if argv[:2] == ["kind", "list"]:
        print(json.dumps([{"id": "pursuit", "summary": "A question pursued"}])); return 0
    path = os.path.join(root, "frozen.json")
    with open(path) as h:
        state = json.load(h)
    snap = state["snapshot"]
    if argv[:1] == ["snapshot"]:
        out = {"sessions": [], "log": [], "directives": [], "leads": [], "passed": [], "decisions": [], **snap, "generated": now()}
        print(json.dumps(out)); return 0
    if argv[:2] == ["events", "--json"]:
        print(json.dumps({"events": state["events"]})); return 0
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({"argv": argv, "actor": actor}) + "\n")
    refuse = os.path.join(root, "refuse.json")
    if os.path.exists(refuse):
        for r in json.load(open(refuse)):
            if argv[:len(r["argv"])] == r["argv"]:
                print(r["message"], file=sys.stderr); return 1
    opts = {}
    rest = argv[3:]
    i = 0
    while i < len(rest):
        if rest[i].startswith("--") and i + 1 < len(rest):
            opts.setdefault(rest[i], []).append(rest[i + 1]); i += 2
        else:
            i += 1
    claims = {c["id"]: c for c in snap["claims"]}
    if argv[:2] == ["claim", "test"]:
        c = claims[argv[2]]
        c.setdefault("tests", []).append({"probe": opts["--probe"][0], "result": opts["--result"][0], "against": opts.get("--against", []),
                                          "note": opts.get("--note", [None])[0], "by": actor, "at": now()})
        state["events"].append({"ts": now(), "actor": actor, "op": "claim.test", "id": argv[2], "result": opts["--result"][0]})
    elif argv[:2] == ["claim", "status"]:
        c = claims[argv[2]]
        state["events"].append({"ts": now(), "actor": actor, "op": "claim.status", "id": argv[2], "to": argv[3], "from": c.get("status"),
                                **({"because": opts["--because"][0]} if "--because" in opts else {})})
        c["status"] = argv[3]
    elif argv[:2] == ["claim", "verify"]:
        c = claims[argv[2]]
        c.setdefault("verified", []).append({"method": opts["--method"][0], "note": opts.get("--note", [None])[0], "by": actor, "at": now()})
    elif argv[:3] == ["claim", "source", "add"]:
        c = claims[argv[3]]
        about = argv[argv.index("--about") + 1]
        c["sources"] = [s for s in c["sources"] if s != about]
        c["about"] = [*c.get("about", []), about]
        c["citations"] = [{"ref": s, "role": "evidence"} for s in c["sources"]] + [{"ref": s, "role": "subject"} for s in c["about"]]
    else:
        print("unknown command " + " ".join(argv), file=sys.stderr); return 2
    # atomically: a `flip snapshot` running at the same moment must never read half a file
    tmp = path + ".%d.tmp" % os.getpid()
    with open(tmp, "w") as h:
        json.dump(state, h)
    os.replace(tmp, path)
    print("ok"); return 0

sys.exit(main(sys.argv[1:]))
'''


def frozen_notebook(desk: Path, slug: str) -> Path:
    """One frozen notebook laid out as flip lays it out: the held texts at each source's text
    path, claim pages with the frontmatter the snapshot omits, and the frozen snapshot."""
    d = FIXTURES / slug
    snap = json.loads((d / "snapshot.json").read_text())
    texts = json.loads(gzip.decompress((d / "texts.json.gz").read_bytes()))
    pages = json.loads((d / "claim_pages.json").read_text())
    events = json.loads((d / "events.json").read_text())
    root = desk / slug
    root.mkdir(parents=True)
    kind = (snap.get("notebook") or {}).get("kind") or "pursuit"
    (root / "index.md").write_text(f"---\nflip: '0.26'\nslug: {slug}\ntitle: {slug}\nkind: {kind}\nupdated: '2026-11-20'\n---\n\n# {slug}\n")
    by_id = {s["id"]: s for s in snap["sources"]}
    for sid, text in texts.items():
        rel = by_id[sid].get("text") or f"sources/text/{sid}.txt"
        by_id[sid]["text"] = rel
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    for cid, fm in pages.items():
        c = next(x for x in snap["claims"] if x["id"] == cid)
        lines = ["---", f"id: {cid}"]
        if "absence" in fm:
            lines.append("absence:")
            if fm["absence"].get("scope"):
                lines.append(f"  scope: {fm['absence']['scope']}")
            if fm["absence"].get("surfaces"):
                lines.append("  surfaces:")
                lines += [f"    - {s}" for s in fm["absence"]["surfaces"]]
        lines += ["---", "", c["text"], ""]
        (root / c["path"]).parent.mkdir(parents=True, exist_ok=True)
        (root / c["path"]).write_text("\n".join(lines))
    (root / "frozen.json").write_text(json.dumps({"snapshot": snap, "events": events}))
    return root


class Frozen:
    def __init__(self, tmp: Path, slugs=NOTEBOOKS, **env: str) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.desk.mkdir()
        self.roots = {slug: frozen_notebook(self.desk, slug) for slug in slugs}
        flip = tmp / "flip"
        flip.write_text(f"#!{sys.executable}\n{FROZEN_FLIP}")
        flip.chmod(flip.stat().st_mode | stat.S_IXUSR)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**base, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(tmp / "config"), "STRINGER_FLIP": str(flip),
                    "HOME": str(tmp / "home"), **env}

    def app(self, *, dev: bool = True, ask="agrees"):
        return make_app(self.env, dev=dev, ask=ask)

    def state(self, slug: str) -> dict:
        return json.loads((self.roots[slug] / "frozen.json").read_text())

    def calls(self, slug: str) -> list[dict]:
        path = self.roots[slug] / "calls.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def edit(self, slug: str, fn) -> None:
        state = self.state(slug)
        fn(state["snapshot"])
        path = self.roots[slug] / "frozen.json"
        tmp = path.with_name(f"frozen.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(state))
        os.replace(tmp, path)  # the hub may be reading it

    def story(self, slug: str, name: str, value) -> None:
        path = self.roots[slug] / "story" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value))

    def rows(self, slug: str, *, readings: bool = False) -> list[dict]:
        """The settlements journal; without the machine readings unless asked."""
        path = self.roots[slug] / "story" / "settlements.jsonl"
        rows = [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []
        return [r for r in rows if readings or r.get("act") != "machine-reading"]

    def journal(self, slug: str) -> list[dict]:
        path = self.roots[slug] / "story" / "journal.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []


async def _no_checks():
    return []


def reader_says(answers: dict | None = None, calls: list | None = None):
    """A stand-in for the agent's one-shot: answers every claim in a reading question with
    ``answers.get(id, ("all", ""))``, and keeps each prompt in ``calls``."""
    async def ask(prompt, schema, *, cwd=None, timeout=45.0):
        if calls is not None:
            calls.append(prompt)
        ids = re.findall(r"^(C\d+): claim:", prompt, re.M)
        out = []
        for i in ids:
            supports, missing = (answers or {}).get(i, ("all", ""))
            out.append({"id": i, "supports": supports, "missing": missing})
        return json.dumps({"claims": out})
    return ask


AGREES = reader_says()


def make_app(env: dict, *, dev: bool = True, ask="agrees"):
    """``ask`` is the agent's one-shot: by default a reader that finds every passage complete;
    None for no agent."""
    app = create_app(Settings.from_env(env), dev=dev, watch=False)
    app.services.runner.ask = AGREES if ask == "agrees" else ask
    app.services.role_checks.check = _no_checks
    return app


class Client:
    """The app on the test client, with a command helper (``as_`` sends proxy identities)."""

    def __init__(self, app, *, dev: bool = True) -> None:
        self.app = app
        self.http = TestClient(app, base_url="https://testserver") if not dev else TestClient(app)
        self.dev = dev

    def __enter__(self) -> Client:
        self.http.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.http.__exit__(*exc)

    def get(self, path: str, who: dict | None = None, **params):
        return self.http.get(f"/api{path}", params=params or None, headers=who or {})

    def cmd(self, name: str, body: dict, who: dict | None = None):
        csrf = self.http.get("/api/session", headers=who or {}).json()["csrf"]
        return self.http.post(f"/api/commands/{name}", json=body, headers={**guard_headers(csrf), **(who or {})})


REPORTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}
EDITOR = {"x-authentik-uid": "human:ed", "x-authentik-groups": "stringer-editors"}
READER = {"x-authentik-uid": "human:rita", "x-authentik-groups": "stringer"}


async def quiet(app) -> None:
    """End what the standards scheduled on this event loop and close the hubs, so the app can be
    driven next from the test client's own loop (an async test and the client do not share one)."""
    rt = app.services.standards
    for timer in list(rt.timers.values()):
        timer.cancel()
    rt.timers.clear()
    for task in list(rt.tasks.values()):
        task.cancel()
        try:
            await task
        except BaseException:  # noqa: BLE001
            pass
    rt.tasks.clear()
    rt.computing.clear()
    await app.services.hubs.close()
