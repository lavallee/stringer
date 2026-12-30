"""The core reads and commands: the picture split into its reads and the ``changed`` list, a
failing feature picture, the path-safety of page and draft-version, opening a notebook, the
synopsis rewrite, jobs, and role enforcement under the sign-in proxy's identity."""
import asyncio
import hashlib
import json
import os
import stat
import sys
import time
import types
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from stringer import features
from stringer.app import create_app
from stringer.authz import READ_ONLY, need
from stringer.core_routes import _settle
from stringer.jobs import Jobs
from stringer.settings import Settings
from stringer.standing import basis
from support import FAKES, SLUG, calls, guard_headers, make_notebook

NOTEBOOK = {
    "title": "Pipes",
    "notebook": {"title": "Pipes", "kind": "pursuit", "draft_versions": [
        {"version": "v1", "path": "drafts/v1/draft.md"},
        {"version": "v2", "path": "drafts/v2/draft.md", "saved_path": "drafts/v2/saved.md"},
        {"version": "escape", "path": "drafts/../../outside.md"},
        {"version": "linked", "path": "drafts/linked.md"},
    ]},
    "sources": [{"id": "A1", "title": "Survey", "grade": "A", "read_by": [{"actor": "human:ana", "ts": "2026-11-01T00:00:00Z"}]},
                {"id": "A2", "title": "Blog", "grade": "?"}],
    "claims": [{"id": "C1", "text": "Lead remains", "status": "verified", "sources": ["A1"]},
               {"id": "C2", "text": "The city pays", "status": "asserted", "sources": ["A2"]}],
    "questions": [{"id": "Q1", "text": "How many?", "status": "open"}],
    "passed": [{"text": "Old map", "reason": "superseded", "actor": "human:ana", "ts": "2026-10-01T00:00:00Z"}],
    "leads": [{"url": "https://lead.test", "state": "open", "title": "A lead"}, {"url": "https://gone.test", "state": "dismissed"}],
    "directives": [{"id": "DR1", "text": "Primary records first.", "state": "active"}],
    "log": [],
    "events": [{"ts": "2026-11-02T00:00:00Z", "actor": "human:ana", "op": "claim.add", "id": "C1", "text": "Lead remains"}],
}


class Desk:
    """A scratch desk with one fuller notebook, driven by the core fake flip."""

    def __init__(self, tmp: Path, **env: str) -> None:
        self.tmp = tmp
        self.desk = tmp / "desk"
        self.root = make_notebook(self.desk)
        (self.root / "state.json").write_text(json.dumps(NOTEBOOK))
        for rel, text in {"drafts/v1/draft.md": "First draft.", "drafts/v2/saved.md": "Saved second.", "drafts/v2/draft.md": "Working second.",
                          "notes/a.md": "A page."}.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)
        (tmp / "outside.md").write_text("SECRET")
        (self.root / "drafts" / "linked.md").symlink_to(tmp / "outside.md")
        self.flip = tmp / "flip"
        self.flip.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(FAKES / 'fake_flip_core.py')!r}\n"
                             "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        self.flip.chmod(self.flip.stat().st_mode | stat.S_IXUSR)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**base, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(tmp / "config"), "STRINGER_FLIP": str(self.flip),
                    "HOME": str(tmp / "home"), **env}

    def app(self, *, dev: bool = True, pictures=None, ask=None):
        app = create_app(Settings.from_env(self.env), dev=dev, watch=False)
        if pictures is not None:
            app.services.hubs.pictures = pictures
        app.services.runner.ask = ask  # the runner's one-shot ask; None: no agent
        app.services.role_checks.check = _no_checks
        return app


async def _no_checks():
    return []


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def answer_with(raw):
    async def ask(prompt, schema, *, cwd, timeout):
        return json.dumps(raw)
    return ask


# --- the picture and its parts ---------------------------------------------------------------

def story_file(root):
    def picture(r, snap):
        path = Path(r) / "story" / "note.json"
        return json.loads(path.read_text()) if path.exists() else {"note": None}
    return picture


def broken(root, snap):
    raise RuntimeError("this feature is broken")


def test_the_picture_is_split_into_its_reads(desk):
    pictures = {"note": story_file(desk.root), "broken": broken, "counts": lambda r, s: {"claims": len(s["claims"]), "answers": s["answers"]}}
    with TestClient(desk.app(pictures=pictures)) as client:
        picture = client.get(f"/api/nb/{SLUG}/picture").json()
        assert set(picture) == {"snapshot", "trail", "leads", "guidance", "basis", "story"}
        assert [c["id"] for c in picture["snapshot"]["claims"]] == ["C1", "C2"]
        assert "readers" not in picture["snapshot"] and "events" not in picture["snapshot"] and "opened" not in picture["snapshot"]
        assert picture["leads"] == [{"url": "https://lead.test", "title": "A lead"}]
        assert picture["guidance"] == [{"id": "DR1", "text": "Primary records first."}]
        # One failing feature reads as its error; the others are still there.
        assert picture["story"] == {"note": {"note": None}, "broken": {"error": "this feature is broken"},
                                    "counts": {"claims": 2, "answers": {}}}
        trail = client.get(f"/api/nb/{SLUG}/trail").json()
        assert picture["trail"] == {"total": trail["total"], "recent": trail["items"][-20:]}
        assert [r["verb"] for r in trail["items"]] == ["Ruled out", "Asserted"]  # rebuilt rows, then events
        assert client.get(f"/api/nb/{SLUG}/trail?limit=1&offset=1").json() == {"items": trail["items"][1:2], "total": 2, "limit": 1, "offset": 1}
        story = client.get(f"/api/nb/{SLUG}/story/counts")
        assert story.json() == {"claims": 2, "answers": {}}
        assert client.get(f"/api/nb/{SLUG}/story/counts", headers={"If-None-Match": story.headers["etag"]}).status_code == 304
        assert client.get(f"/api/nb/{SLUG}/story/nothing").status_code == 404
        mine = client.get(f"/api/nb/{SLUG}/mine").json()  # human:dev has opened nothing
        assert mine["opened"] == {}
        assert [n["go"] for n in mine["needsYou"]] == ["claims", "ungraded", "leads", "claims"]
        assert client.get(f"/api/nb/{SLUG}/standing").json() == {"standing": None, "writing": False, "error": None}
        assert picture["basis"] == basis({**json.loads(json.dumps(picture["snapshot"])), "guidance": picture["guidance"]})


def test_mine_is_the_persons_own(desk):
    with TestClient(desk.app(dev=False), base_url="https://testserver") as client:
        ana = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer"}
        mine = client.get(f"/api/nb/{SLUG}/mine", headers=ana).json()
        assert list(mine["opened"]) == ["A1"]
        assert "banked claim rests" not in " ".join(n["text"] for n in mine["needsYou"])


async def test_a_change_names_the_reads_it_changed(desk):
    app = desk.app(pictures={"note": story_file(desk.root)})
    hub = app.services.hubs.get(SLUG)
    sub = hub.subscribe()
    try:
        await hub.refresh()
        first = sub.queue.get_nowait()
        # Features may name further reads of their own when the picture moves; the core names are
        # what this test pins down.
        core = {"picture", "trail", "story/note", "mine"}

        def named(event):
            return [n for n in event["changed"] if n in core]

        assert first["rev"] == 1 and set(named(first)) == core
        await hub.refresh()
        assert sub.queue.empty()  # nothing moved
        (desk.root / "story").mkdir()
        (desk.root / "story" / "note.json").write_text('{"note": "kept"}')
        await hub.refresh()
        second = sub.queue.get_nowait()
        assert (second["type"], second["rev"], named(second)) == ("rev", 2, ["picture", "story/note", "mine"])
        state = json.loads((desk.root / "state.json").read_text())
        state["claims"].append({"id": "C3", "text": "x", "status": "asserted", "sources": []})
        state["events"].append({"ts": "2026-11-03T00:00:00Z", "actor": "human:ana", "op": "claim.add", "id": "C3", "text": "x"})
        (desk.root / "state.json").write_text(json.dumps(state))
        await hub.refresh()
        third = sub.queue.get_nowait()
        assert (third["type"], third["rev"], named(third)) == ("rev", 3, ["picture", "trail", "mine"])
    finally:
        await hub.close()


# --- reads that open files ------------------------------------------------------------------

def test_page_refuses_paths_out_of_the_notebook(desk):
    with TestClient(desk.app()) as client:
        assert client.get(f"/api/nb/{SLUG}/page", params={"path": "notes/a.md"}).json() == {"path": "notes/a.md", "text": "A page.", "truncated": False}
        for bad in ("../outside.md", "/etc/passwd", "notes/../../outside.md"):
            got = client.get(f"/api/nb/{SLUG}/page", params={"path": bad})
            assert got.status_code == 422 and got.json() == {"error": "That path is outside the notebook."}, bad
        assert client.get(f"/api/nb/{SLUG}/page", params={"path": "nope.md"}).json() == {"error": "No such page."}


def test_draft_version_reads_only_drafts_in_the_notebook(desk):
    with TestClient(desk.app()) as client:
        def get(version):
            return client.get(f"/api/nb/{SLUG}/draft-version", params={"version": version})
        assert get("v1").json() == {"text": "First draft."}
        assert get("v2").json() == {"text": "Saved second."}  # the saved copy, when there is one
        assert get("working").json() == {"text": "Working second."}  # the newest draft
        for refused in ("escape", "linked", "v9", ""):
            got = get(refused)
            assert got.status_code == 404 and got.json() == {"error": "Draft version unavailable."}, refused


def test_passage_reads_a_pinned_reference(desk):
    with TestClient(desk.app()) as client:
        got = client.get(f"/api/nb/{SLUG}/passage", params={"ref": "T3§intro-2"})
        assert got.json() == {"transcript": "T3", "anchor": "intro-2", "text": "What was said."}
        for bad in ("T3", "A1§x", "T3§../x", "T3§Intro"):
            got = client.get(f"/api/nb/{SLUG}/passage", params={"ref": bad})
            assert got.status_code == 400 and got.json() == {"error": "Expected a pinned transcript reference."}


# --- commands ---------------------------------------------------------------------------------

def post(client, name, body, csrf, headers=None):
    return client.post(f"/api/commands/{name}", json=body, headers={**guard_headers(csrf), **(headers or {})})


def desk_calls(desk):
    path = desk.desk / "desk-calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_opening_a_notebook_chooses_the_kind_and_records_why(desk):
    asked = []

    async def ask(prompt, schema, *, cwd, timeout):
        asked.append((cwd, timeout, schema["properties"]["kind"]["enum"]))
        return json.dumps({"kind": "pursuit", "why": "One question with a checkable answer."})

    with TestClient(desk.app(ask=ask)) as client:
        csrf = client.get("/api/session").json()["csrf"]
        got = post(client, "notebook-open", {"title": "Lead Pipes!", "question": "How many lead pipes remain?"}, csrf)
        assert got.json() == {"slug": "lead-pipes", "kind": "pursuit", "why": "One question with a checkable answer.", "by": "agent"}
        assert asked == [(str(desk.desk), 45.0, ["pursuit"])]
        assert desk_calls(desk) == [{"argv": ["new", "lead-pipes", "--kind", "pursuit", "--title", "Lead Pipes!", "--dest",
                                              str(desk.desk / "lead-pipes")], "actor": "human:dev"}]
        made = calls(desk.desk / "lead-pipes")
        assert {"argv": ["question", "add", "How many lead pipes remain?"], "actor": "human:dev"} in made
        assert {"argv": ["log", "kind chosen: pursuit. One question with a checkable answer."], "actor": "agent:codex"} in made
        assert "lead-pipes" in [n["slug"] for n in client.get("/api/desk").json()["notebooks"]]
        assert client.get("/api/nb/lead-pipes/picture").status_code == 200
        # Again: it exists. A kind flip does not know, an empty title.
        assert post(client, "notebook-open", {"title": "Lead pipes"}, csrf).status_code == 409
        assert post(client, "notebook-open", {"title": "Other", "kind": "nonsense"}, csrf).json() == {"error": "Unknown kind."}
        assert post(client, "notebook-open", {"title": "  "}, csrf).status_code == 400
        assert post(client, "notebook-open", {"title": "!!!"}, csrf).json() == {"error": "That title has nothing to make a name from."}


def test_without_an_agent_the_rules_choose_and_the_reporters_choice_stands(desk):
    with TestClient(desk.app(ask=None)) as client:
        csrf = client.get("/api/session").json()["csrf"]
        ruled = post(client, "notebook-open", {"title": "Rules"}, csrf).json()
        assert ruled == {"slug": "rules", "kind": "pursuit", "why": "Chosen by default: one question to chase down to a banded answer.", "by": "rules"}
        assert {"argv": ["log", f"kind chosen: pursuit. {ruled['why']}"], "actor": "agent:stringer-rules"} in calls(desk.desk / "rules")
        # The title seeded Q1, so the same question is not added twice.
        assert not any(c["argv"][:2] == ["question", "add"] for c in calls(desk.desk / "rules"))
        chosen = post(client, "notebook-open", {"title": "Chosen", "kind": "pursuit", "slug": "My Own"}, csrf).json()
        assert chosen == {"slug": "my-own", "kind": "pursuit", "why": "You chose this kind.", "by": "reporter"}
        assert {"argv": ["log", "kind chosen: pursuit. You chose this kind."], "actor": "human:dev"} in calls(desk.desk / "my-own")


def test_a_directive_reaches_a_busy_agent_at_once(desk):
    app = desk.app()
    sent = []

    async def enqueue(slug, text, *a):
        sent.append((slug, text))

    app.services.runner.busy = lambda slug: True
    app.services.runner.enqueue = enqueue
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        assert post(client, "act", {"slug": SLUG, "action": "directive.add", "params": {"text": "Call the utility."}}, csrf).status_code == 200
        for _ in range(50):
            if sent:
                break
            time.sleep(0.02)
        assert sent == [(SLUG, "New directive from the reporter: Call the utility.")]


def test_the_synopsis_is_rewritten_on_request_and_kept_where_the_node_server_kept_it(desk):
    raw = {"headline": "One finding is banked.", "established": [{"text": "Lead remains.", "refs": ["C1"]}, {"text": "Pays.", "refs": ["C2"]}],
           "in_play": [], "unknown": [], "next": "Grade A2."}
    app = desk.app(ask=answer_with(raw))
    with TestClient(app) as client:
        csrf = client.get("/api/session").json()["csrf"]
        assert post(client, "standing-rewrite", {"slug": SLUG}, csrf).json() == {"ok": True}
        for _ in range(200):
            view = client.get(f"/api/nb/{SLUG}/standing").json()
            if view["standing"] and not view["writing"]:
                break
            time.sleep(0.02)
        standing = view["standing"]
        assert standing["headline"] == "One finding is banked." and [i["text"] for i in standing["established"]] == ["Lead remains."]
        assert standing["in_play"][0]["demoted"] is True
        name = hashlib.sha256(str(desk.root).encode()).hexdigest()[:16] + ".json"
        saved = json.loads((desk.tmp / "config" / "standing" / name).read_text())
        assert saved == standing and saved["basis"] == client.get(f"/api/nb/{SLUG}/picture").json()["basis"]
    # A new server reads the saved synopsis back.
    with TestClient(desk.app()) as client:
        assert client.get(f"/api/nb/{SLUG}/standing").json()["standing"] == standing


@pytest.mark.parametrize(("env", "asked"), [({}, 0), ({"STRINGER_AUTO_SYNOPSIS": "1"}, 1)])
async def test_opening_a_notebook_sends_nothing_to_a_model_unless_the_owner_turned_that_on(tmp_path, env, asked):
    calls = []

    async def ask(prompt, schema, *, cwd, timeout):
        calls.append(prompt)
        raise RuntimeError("asked")

    app = Desk(tmp_path, **env).app(ask=ask)
    hub = app.services.hubs.get(SLUG)
    await _settle(app.services, hub)  # what each new tab does
    if hub._restanding is not None:
        await hub._restanding
    assert len(calls) == asked
    hub.restand_soon(force=True)  # a person pressed the button
    await hub._restanding
    assert len(calls) == asked + 1
    await hub.close()


async def test_a_failed_synopsis_says_so_and_names_standing_as_changed(desk):
    async def fails(prompt, schema, *, cwd, timeout):
        raise RuntimeError("no agent here")

    app = desk.app(ask=fails)
    hub = app.services.hubs.get(SLUG)
    await hub.refresh()
    sub = hub.subscribe()
    await hub.restand(force=True)
    events = [sub.queue.get_nowait() for _ in range(sub.queue.qsize())]
    assert [e["changed"] for e in events] == [["standing"], ["standing"]]
    assert hub.standing_view() == {"standing": None, "writing": False, "error": "Couldn't write the synopsis: no agent here"}
    await hub.close()


# --- jobs ---------------------------------------------------------------------------------------

async def test_a_job_answers_at_once_reports_progress_and_keeps_its_result():
    seen = []
    jobs = Jobs(lambda slug, event: seen.append((slug, event)))
    gate = asyncio.Event()

    async def work(progress):
        progress({"step": 1})
        await gate.wait()
        return {"rows": 3}

    record = jobs.start("test", work, slug=SLUG, by="human:ana")
    assert record["state"] == "running" and jobs.get(record["id"])["state"] == "running"
    await asyncio.sleep(0)
    gate.set()
    final = await jobs.wait(record["id"])
    assert final["state"] == "done" and final["result"] == {"rows": 3} and final["by"] == "human:ana"
    assert [e["state"] for _, e in seen] == ["running", "running", "done"] and seen[1][1]["progress"] == {"step": 1}
    assert all(slug == SLUG and e["type"] == "job" and e["id"] == record["id"] for slug, e in seen)

    async def fails(progress):
        raise ValueError("bad input")

    failed = await jobs.wait(jobs.start("test", fails, slug=SLUG)["id"])
    assert failed["state"] == "failed" and failed["error"] == "bad input"


def test_a_job_is_read_back_by_id(desk):
    app = desk.app()
    with TestClient(app) as client:
        async def start():
            async def work(progress):
                return {"ok": True}
            job = app.services.jobs.start("test", work, slug=SLUG)
            await app.services.jobs.wait(job["id"])
            return job["id"]
        job_id = client.portal.call(start)
        got = client.get(f"/api/jobs/{job_id}").json()
        assert got["state"] == "done" and got["result"] == {"ok": True} and got["name"] == "test"
        assert client.get("/api/jobs/job-nothing").status_code == 404


# --- who may do what ----------------------------------------------------------------------------

READER = {"x-authentik-uid": "human:rita", "x-authentik-groups": "stringer"}
REPORTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer|stringer-reporters"}
EDITOR = {"x-authentik-uid": "human:ed", "x-authentik-groups": "stringer-editors"}
STRANGER = {"x-authentik-uid": "human:zed", "x-authentik-groups": "other"}


@pytest.fixture
def proxied(desk, monkeypatch):
    editor_only = types.ModuleType("stringer.features.zz_editor_only")

    def register(admin, services):
        @admin.command("editor-thing")
        async def editor_thing(ctx, body):
            need(services.person(ctx), "editor")
            return {"ok": True}

    editor_only.register = register
    found = features.modules()
    monkeypatch.setattr(features, "modules", lambda: [*found, editor_only])
    with TestClient(desk.app(dev=False), base_url="https://testserver") as client:
        yield client


def as_(client, who):
    csrf = client.get("/api/session", headers=who).json()["csrf"]
    return lambda name, body: client.post(f"/api/commands/{name}", json=body, headers={**guard_headers(csrf), **who})


def test_reads_are_open_to_anyone_let_in(proxied):
    assert proxied.get(f"/api/nb/{SLUG}/picture", headers=READER).status_code == 200
    assert proxied.get(f"/api/nb/{SLUG}/picture", headers=STRANGER).status_code == 403
    assert proxied.get(f"/api/nb/{SLUG}/picture").status_code == 401
    desk = proxied.get("/api/desk", headers=READER).json()
    assert desk["person"] == {"id": "rita", "name": "rita", "roles": [], "owner": False} and desk["roles"] == []
    assert desk["actions"] == ["source.read"]
    assert proxied.get("/api/desk", headers=REPORTER).json()["roles"] == ["reporter"]


def test_a_reader_may_open_a_source_and_nothing_else(proxied, desk):
    send = as_(proxied, READER)
    opened = send("act", {"slug": SLUG, "action": "source.read", "params": {"id": "A2"}})
    assert opened.status_code == 200
    for name, body in [("act", {"slug": SLUG, "action": "claim.add", "params": {"text": "x"}}),
                       ("notebook-open", {"title": "Mine"}), ("standing-rewrite", {"slug": SLUG}),
                       ("agent-send", {"slug": SLUG, "text": "go"}), ("roles-check", {}), ("editor-thing", {})]:
        got = send(name, body)
        assert got.status_code == 403 and got.json() == {"error": READ_ONLY}, name
    assert [c["argv"][:2] for c in calls(desk.root) if c["argv"][0] != "snapshot" and c["argv"][:1] != ["events"]] == [["source", "read"]]
    assert not (desk.desk / "mine").exists()


def test_a_reporter_writes_and_rules_but_an_editors_act_is_refused(proxied, desk):
    send = as_(proxied, REPORTER)
    assert send("act", {"slug": SLUG, "action": "claim.add", "params": {"text": "Pipes are lead"}}).json() == {"ok": True, "output": "C3"}
    assert send("act", {"slug": SLUG, "action": "claim.status", "params": {"id": "C2", "status": "verified"}}).status_code == 200
    refused = send("editor-thing", {})
    assert refused.status_code == 403 and refused.json() == {"error": "That needs the editor role."}
    assert {"argv": ["claim", "add", "Pipes are lead"], "actor": "human:ana"} in calls(desk.root)


def test_an_editor_without_the_reporter_role_may_not_rule_on_a_claim(proxied):
    send = as_(proxied, EDITOR)
    assert send("editor-thing", {}).json() == {"ok": True}
    refused = send("act", {"slug": SLUG, "action": "claim.status", "params": {"id": "C2", "status": "verified"}})
    assert refused.status_code == 403 and refused.json() == {"error": "That needs the reporter role."}
    assert send("act", {"slug": SLUG, "action": "claim.add", "params": {"text": "x"}}).status_code == 200


def test_development_mode_holds_both_roles(desk):
    with TestClient(desk.app()) as client:
        body = client.get("/api/desk").json()
        assert body["roles"] == ["reporter", "editor"] and "claim.add" in body["actions"]
        assert set(body) == {"person", "roles", "features", "practice", "actions", "desk", "actor", "notebooks", "kinds", "vocab", "flip"}


# --- the shapes the first version sent --------------------------------------------------------------

def test_rows_keep_flips_nulls_and_leave_out_what_flip_left_out(desk):
    state = json.loads((desk.root / "state.json").read_text())
    state["passed"] = [{"text": "Old map", "reason": "superseded", "url": None, "ts": "2026-10-01T00:00:00Z"}]
    state["leads"] = [{"url": "https://a.test", "state": "open", "snippet": None, "note": "from the note"},
                      {"url": "https://b.test", "state": "open", "title": None}]
    state["decisions"] = [{"id": "D1", "decision": "Use the survey"}, {"id": "D2"}]
    (desk.root / "state.json").write_text(json.dumps(state))
    with TestClient(desk.app()) as client:
        picture = client.get(f"/api/nb/{SLUG}/picture").json()
        assert picture["snapshot"]["passed"] == [{"at": "2026-10-01T00:00:00Z", "text": "Old map", "reason": "superseded", "url": None}]
        assert picture["leads"] == [{"url": "https://a.test", "snippet": "from the note"}, {"url": "https://b.test", "title": None}]
        assert picture["snapshot"]["decisions"] == [{"id": "D1", "decision": "Use the survey", "text": "Use the survey"}, {"id": "D2"}]


def test_notebooks_updated_the_same_day_are_listed_in_name_order(desk):
    for slug in ("zebra", "alpha", "mango"):
        make_notebook(desk.desk, slug, slug.title())
    with TestClient(desk.app()) as client:
        assert [n["slug"] for n in client.get("/api/desk").json()["notebooks"]] == ["alpha", "mango", SLUG, "zebra"]


def test_a_drafts_time_is_rounded_to_the_millisecond_as_node_rounds_it(tmp_path):
    from stringer.flip import _draft_at
    (tmp_path / "drafts").mkdir()
    path = tmp_path / "drafts" / "d.md"
    path.write_text("x")
    os.utime(path, ns=(1795520809143759318, 1795520809143759318))
    assert _draft_at(str(tmp_path), "drafts/d.md", None)["at"] == "2026-11-24T11:46:49.144Z"
    os.utime(path, ns=(1795520809143259318, 1795520809143259318))
    assert _draft_at(str(tmp_path), "drafts/d.md", None)["at"] == "2026-11-24T11:46:49.143Z"
