"""Settling by standard against a real flip notebook (flip 0.26 on PATH; skipped without it): a
claim cited as about its document, with a recorded passage that matches the held copy, is
established; flip shows the attribution test and the status set by the standards' actor; a
second pass applies nothing; a person's undo restores flip's status."""
import json
import os
import shutil
import subprocess

import pytest
from stringer.logic import standards as S

from features.test_standards_support import Client, make_app, quiet

pytestmark = pytest.mark.skipif(shutil.which("flip") is None, reason="flip is not on PATH")

DOC = ("Board of Education budget statement.\n"
       "The Board adopted a general fund budget of $52,604,185 for FY2026-27 on May 11 2026.\n"
       "It also set an operating tax levy of $44,118,230 for the year.\n")


def flip(root, *args, actor="agent:test", env=None):
    return subprocess.run(["flip", "--notebook", str(root), "--actor", actor, *args], check=True, capture_output=True, text=True,
                          env=env, cwd=root).stdout


@pytest.fixture
def notebook(tmp_path):
    desk = tmp_path / "desk"
    desk.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
    env.update(FLIP_HOME=str(tmp_path / "flip-home"), HOME=str(tmp_path / "home"))
    subprocess.run(["flip", "new", "budget", "--kind", "pursuit", "--title", "Budget", "--dest", str(desk / "budget")],
                   check=True, capture_output=True, env=env, cwd=desk)
    root = desk / "budget"
    (tmp_path / "budget.txt").write_text(DOC)
    flip(root, "add-source", str(tmp_path / "budget.txt"), "--kind", "file", env=env)
    flip(root, "grade", "F1", "--independence", "self-reported", "--basis", "official-record", "--method", "read the statement", env=env)
    flip(root, "claim", "add", "The district's budget statement lists FY2026-27 general fund spending of $52,604,185.",
         "--source", "F1", env=env)
    app_env = {**env, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(desk), "STRINGER_CONFIG": str(tmp_path / "config")}
    return root, env, app_env


def snap(root, env):
    return json.loads(subprocess.run(["flip", "snapshot"], cwd=root, env=env, check=True, capture_output=True, text=True).stdout)


async def test_a_ready_claim_is_established_in_flip_once_and_a_person_can_undo_it(notebook):
    root, env, app_env = notebook
    app = make_app(app_env)
    rt = app.services.standards
    with Client(app) as c:
        # cited as evidence, the claim waits on the agent's move: cite F1 as what it is about
        a = next(x for x in c.get("/nb/budget/assessments", type="claim").json()["items"])
        assert a["way"] == "default" and "--about" in a["next"]
        # a passage that is not in the held copy is refused; the real one is kept
        bad = c.cmd("passage-record", {"slug": "budget", "claim": "C1", "source": "F1",
                                       "text": "The Board adopted a general fund budget of $200,000,000"})
        assert bad.status_code == 422
        ok = c.cmd("passage-record", {"slug": "budget", "claim": "C1", "source": "F1",
                                      "text": "The Board adopted a general fund budget of $52,604,185 for FY2026-27"})
        assert ok.status_code == 200
        flip(root, "claim", "source", "add", "C1", "--about", "F1", env=env)
        preview = c.cmd("standards-preview", {"slug": "budget"}).json()
        c1 = next(x for x in preview["actions"] if x["item"] == "C1")
        assert c1["rule"] == "document.v2" and [cmd[3:5] for cmd in c1["commands"]] == [["claim", "test"], ["claim", "status"]]
        assert snap(root, env)["claims"][0]["status"] == "asserted"  # the preview wrote nothing
        assert c.cmd("standards-apply", {"slug": "budget", "apply": True}).json()["apply"] is True
    # the step, as it runs after a revision (the client's shutdown closed its hubs)
    hub = app.services.hubs.get("budget")
    await hub.refresh()
    out = await rt.step("budget")
    rows = [r for r in out["applied"]["rows"] if r["item"] == "C1"]
    assert [r["act"] for r in rows] == ["settle"]
    claim = snap(root, env)["claims"][0]
    assert claim["status"] == "verified" and claim["exposure"] == "severely-tested"
    test = claim["tests"][0]
    assert (test["probe"], test["result"], test["by"], test["against"]) == ("attribution", "survived", S.ACTOR, ["F1"])
    assert "rule document.v2" in test["note"]
    events = json.loads(subprocess.run(["flip", "events", "--json"], cwd=root, env=env, check=True, capture_output=True, text=True).stdout)["events"]  # noqa: ASYNC221 - a test reading the record after the fact
    status = [e for e in events if e["op"] == "claim.status"][-1]
    assert (status["actor"], status["to"]) == (S.ACTOR, "verified") and "Settled by standard desk-default v2" in status["because"]
    journal = [json.loads(x) for x in (root / "story" / "settlements.jsonl").read_text().splitlines()]
    row = next(r for r in journal if r["item"] == "C1" and r["act"] == "settle")
    reading = next(r for r in journal if r["item"] == "C1" and r["act"] == "machine-reading")
    assert reading["supports"] == "all" and row["machine"][0]["reading"] == reading["id"]
    assert row["rule"] == "document.v2" and row["standing"] == "established" and row["way"] == "standard"
    assert row["undo"] == [["flip", "--actor", S.ACTOR, "claim", "status", "C1", "asserted", "--because",
                            "Reopened: undoing the settlement by standard desk-default v2 rule document.v2 (digest "
                            f"{row['standards']['digest'][:12]})."]]
    # a second pass applies nothing
    await hub.refresh()
    again = await rt.step("budget")
    assert again["applied"]["rows"] == []
    assert len(snap(root, env)["claims"][0]["tests"]) == 1
    await quiet(app)
    with Client(app) as c:
        a = next(x for x in c.get("/nb/budget/assessments", type="claim").json()["items"])
        assert (a["way"], a["standing"], a["rule"]) == ("standard", "established", "document.v2")
        undo = c.cmd("settlement-undo", {"slug": "budget", "id": row["id"], "reason": "I want to read the minutes first."})
        assert undo.status_code == 200
    claim = snap(root, env)["claims"][0]
    assert claim["status"] == "asserted"
    events = json.loads(subprocess.run(["flip", "events", "--json"], cwd=root, env=env, check=True, capture_output=True, text=True).stdout)["events"]  # noqa: ASYNC221 - a test reading the record after the fact
    last = [e for e in events if e["op"] == "claim.status"][-1]
    assert (last["actor"], last["to"]) == ("human:dev", "asserted") and "read the minutes" in last["because"]
    hub = app.services.hubs.get("budget")
    await hub.refresh()
    after = await rt.step("budget")
    assert after["applied"]["rows"] == [] and snap(root, env)["claims"][0]["status"] == "asserted"
    await quiet(app)
