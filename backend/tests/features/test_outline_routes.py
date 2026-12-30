"""The outline feature: the first version's review and sign-off,
then the default: warnings that never block, a
publishability ruling only where the standards read a claim as adverse, the lede and rights
at sign-off, keeping every proposed beat in one act, and the packet's standing vocabulary.

The notebook is a scratch directory driven by a small fake flip (below); the agent's one-shot
ask is a stand-in."""
import json
import os
import re
import stat
import sys
import time
import uuid
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.features import outline
from stringer.settings import Settings

SLUG = "nb"
REPORTER = {"x-authentik-uid": "human:ana", "x-authentik-groups": "stringer-reporters"}
EDITOR = {"x-authentik-uid": "human:ed", "x-authentik-groups": "stringer-reporters|stringer-editors"}
KIM = {"x-authentik-uid": "human:kim", "x-authentik-groups": "stringer-reporters|stringer-editors"}

FAKE_FLIP = r'''
import json, os, sys
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def main(argv):
    root = actor = None
    while argv and argv[0] in ("--notebook", "--actor"):
        if argv[0] == "--notebook":
            root = argv[1]
        else:
            actor = argv[1]
        argv = argv[2:]
    if argv[:1] == ["--version"]:
        print("flip, version 0.0-fake"); return 0
    if argv[:2] == ["kind", "list"]:
        print(json.dumps([{"id": "pursuit", "summary": "A question pursued"}])); return 0
    path = os.path.join(root, "state.json")
    state = json.load(open(path))
    note = sys.stdin.read() if argv[:2] == ["draft", "save"] else None
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({"argv": argv, "actor": actor, **({"stdin": note} if note is not None else {})}) + "\n")
    if argv[:1] == ["snapshot"]:
        print(json.dumps({"schema": "flip-snapshot/1", "generated": now(), "root": root, "notebook": state["notebook"],
                          "sources": state["sources"], "claims": state["claims"], "questions": state["questions"],
                          "decisions": [], "sessions": [], "forecasts": [], "commissions": [], "passed": [], "leads": [],
                          "directives": [], "log": []}))
        return 0
    if argv[:2] == ["events", "--json"]:
        print(json.dumps({"events": state.get("events", [])})); return 0
    if argv[:2] == ["transcript", "read"]:
        print(json.dumps({"transcript": argv[2], "anchor": argv[3], "text": "Most of the broken ones just needed a reset."})); return 0
    if argv[:2] == ["draft", "save"]:
        versions = state["notebook"].setdefault("draft_versions", [])
        v = "v%d" % (len(versions) + 1)
        versions.append({"version": v, "by": actor, "sha256": "flip-" + v, "path": "drafts/%s/draft.md" % v})
        os.makedirs(os.path.join(root, "drafts", v), exist_ok=True)
        open(os.path.join(root, "drafts", v, "draft.md"), "w").write(note)
        json.dump(state, open(path, "w"))
        print("Saved draft %s" % v); return 0
    print("Error: No such command '%s'." % (argv[0] if argv else ""), file=sys.stderr)
    return 2

sys.exit(main(sys.argv[1:]))
'''


def fixture_snap() -> dict:
    """A snapshot with every source opened by a person (as the route tests set it)."""
    read = [{"actor": "human:ana", "ts": "x"}]
    return {
        "notebook": {"slug": "nb", "title": "Chargers", "kind": "pursuit", "draft_versions": []},
        "sources": [
            {"id": "A1", "title": "Owner survey 2025", "grade": "B", "support": {"n": "7,428 owners", "vintage": "2025-06"}, "read_by": read},
            {"id": "A2", "title": "Field study", "grade": "A", "support": {"n": "657 connectors"}, "read_by": read},
            {"id": "A3", "title": "Network press release", "grade": "C", "read_by": read},
            {"id": "A4", "title": "Operator statement", "grade": "?", "read_by": read},
        ],
        "claims": [
            {"id": "C1", "text": "The failed-visit rate fell from 20% in 2023 to 14% in 2025.", "status": "verified", "sources": ["A1", "A2"], "about": [],
             "value": "20→14", "unit": "percent", "citations": [{"ref": "A1", "role": "evidence"}, {"ref": "T1§fix", "role": "evidence"}]},
            {"id": "C2", "text": "72.5% of 657 connectors delivered a charge.", "status": "verified", "sources": ["A2"], "about": []},
            {"id": "C3", "text": "The operator overstated its uptime.", "status": "verified", "sources": ["A3"], "about": ["A4"]},
            {"id": "C4", "text": "Most failures were payment errors.", "status": "asserted", "sources": ["A3"], "about": []},
            {"id": "C5", "text": "A retracted figure of 31%.", "status": "retracted", "sources": ["A1"], "about": []},
            {"id": "C6", "text": "Verified but contradicted by a test.", "status": "verified", "exposure": "refuted", "sources": ["A1"], "about": []},
        ],
        "questions": [{
            "id": "Q1", "text": "Did charging get more reliable?", "status": "open",
            "reporting": [
                {"id": "R1", "route": "interview", "holder": "A site technician", "prompt": "What changed?", "test": "x",
                 "steps": [{"kind": "reply", "text": "We fixed the chargers we could reach last year.", "attribution": "a technician who services sites in the region",
                            "by": "human:ana", "at": "2026-01-02T00:00:00Z"}]},
                {"id": "R2", "route": "response", "holder": "The operator", "prompt": "Your account of C3?", "test": "y",
                 "steps": [{"kind": "asked", "text": "Sent by email", "by": "human:ana", "at": "2026-01-03T00:00:00Z"}]},
            ],
        }],
        "events": [],
    }


AUDIENCES = [{"id": "AU1", "name": "Drivers", "who": "people who drive an EV", "wants": "to know if they can rely on chargers", "loses_them": "jargon",
              "register": "plain", "knows": [], "lacks": ["what uptime means"], "believes_wrongly": ["Chargers are broken half the time"],
              "outcome": "plan trips", "form": "explainer"}]
READER_QUESTIONS = [{"id": "RQ1", "audience": "AU1", "text": "Will the charger work when I get there?"},
                    {"id": "RQ2", "audience": "AU1", "text": "Who fixes broken chargers?"},
                    {"id": "RQ3", "audience": "AU2", "text": "Someone else’s question"}]


class Desk:
    def __init__(self, tmp: Path, **env: str) -> None:
        self.desk = tmp / "desk"
        self.root = self.desk / SLUG
        (self.root / "story").mkdir(parents=True)
        (self.root / "index.md").write_text(f"---\nflip: '0.9'\nslug: {SLUG}\ntitle: Chargers\nkind: pursuit\nupdated: '2026-11-20'\n---\n\n# Chargers\n")
        self.save(fixture_snap())
        (self.root / "story" / "audiences.json").write_text(json.dumps({"audiences": AUDIENCES}))
        (self.root / "story" / "reader-questions.json").write_text(json.dumps({"questions": READER_QUESTIONS}))
        (self.root / "analysis" / "figures").mkdir(parents=True)
        (self.root / "analysis" / "figures" / "index.json").write_text(json.dumps({"version": 1, "figures": [{"id": "failures", "title": "Failed visits by year"}]}))
        script = tmp / "fake_flip_outline.py"
        script.write_text(FAKE_FLIP)
        flip = tmp / "flip"
        flip.write_text(f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {str(script)!r}\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        flip.chmod(flip.stat().st_mode | stat.S_IXUSR)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("STRINGER_", "FLIP_"))}
        self.env = {**base, "STRINGER_AUTH": "proxy", "STRINGER_DESK": str(self.desk), "STRINGER_CONFIG": str(tmp / "config"), "STRINGER_FLIP": str(flip),
                    "HOME": str(tmp / "home"), **env}
        self.app = create_app(Settings.from_env(self.env), dev=False, watch=False)
        self.app.services.role_checks.check = _no_checks
        self.asked: list = []
        self.ask_reply = json.dumps({"findings": []})
        self.app.services.runner.ask = self.ask
        self.client: TestClient | None = None
        self.csrf: dict[str, str] = {}

    async def ask(self, prompt, schema, *, cwd=None, timeout=45.0):
        self.asked.append({"prompt": prompt, "schema": schema})
        return self.ask_reply

    def state(self) -> dict:
        return json.loads((self.root / "state.json").read_text())

    def save(self, state: dict) -> None:
        (self.root / "state.json").write_text(json.dumps(state))

    def saved(self) -> list[dict]:
        rows = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        out = []
        for r in rows:
            if r["argv"][:2] == ["draft", "save"]:
                because = next(a.split("=", 1)[1] for a in r["argv"] if a.startswith("--because="))
                base = r["argv"][r["argv"].index("--from-version") + 1]
                out.append({"actor": r["actor"], "note": r["stdin"], "because": because, "base": base})
        return out

    def post(self, who: dict, name: str, body: dict | None = None):
        uid = who["x-authentik-uid"]
        if uid not in self.csrf:
            self.csrf[uid] = self.client.get("/api/session", headers=who).json()["csrf"]
        headers = {"X-Requested-With": "stringer-admin", "X-CSRF-Token": self.csrf[uid], "Idempotency-Key": uuid.uuid4().hex, **who}
        return self.client.post(f"/api/commands/{name}", json={"slug": SLUG, **(body or {})}, headers=headers)

    def get(self, who: dict, pid: str, what: str):
        return self.client.get(f"/api/nb/{SLUG}/outline/{pid}/{what}", headers=who)

    def record(self) -> dict:
        return json.loads((self.root / "story" / "outline.json").read_text())

    def journal(self) -> list[dict]:
        return [json.loads(x) for x in (self.root / "story" / "journal.jsonl").read_text().splitlines()]

    def picture(self) -> dict:
        hub = self.app.services.hubs.get(SLUG)
        self.client.portal.call(hub.refresh)
        return outline.picture(str(self.root), hub.snap)

    def job(self, record: dict) -> dict:
        deadline = time.time() + 10
        while time.time() < deadline:
            got = self.client.get(f"/api/jobs/{record['id']}", headers=REPORTER).json()
            if got["state"] != "running":
                return got
            time.sleep(0.02)
        raise AssertionError("the job did not finish")


async def _no_checks():
    return []


def ok(r) -> dict:
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def make(tmp_path):
    made = []

    def build(**env) -> Desk:
        d = Desk(tmp_path / f"d{len(made)}", **env)
        client = TestClient(d.app, base_url="https://testserver")
        client.__enter__()
        d.client = client
        made.append(client)
        return d

    yield build
    for client in made:
        client.__exit__(None, None, None)


@pytest.fixture
def d(make):
    return make()


@pytest.fixture
def old(monkeypatch):
    """The first version's review and sign-off."""
    monkeypatch.setattr(outline, "RULING_LAYERS", outline.ALL_LAYERS)
    monkeypatch.setattr(outline, "SIGNOFF_LEDE_AND_RIGHTS", False)


def drafted_explainer(d: Desk) -> str:
    """Fill a projection to the point of verification, through the routes."""
    pid = ok(d.post(REPORTER, "outline-new", {"form": "explainer", "title": "Can you count on a charger?", "audience": "AU1"}))["projection"]["id"]
    beats = {
        "B1": {"says": "Drivers want to know if chargers work.", "connective": True, "reader_questions": ["RQ1"], "draft": "Can you count on a public charger?"},
        "B2": {"says": "They fail less often.", "claims": ["C1"], "reader_questions": ["RQ1", "RQ2"], "corrects": ["Chargers are broken half the time"],
               "draft": "The failed-visit rate fell from 20% in 2023 to 14% in 2025 [C1]."},
        "B3": {"says": "Field tests measure it.", "claims": ["C2"], "draft": "Among 657 connectors, 72.5% delivered a charge [C2].", "figure": "failures"},
        "B4": {"says": "Owner surveys miss repairs.", "claims": ["C1"], "draft": "The survey asked 7,428 owners [C1]."},
        "B5": {"says": "Watch the next survey.", "connective": True, "draft": "What will the next survey show?"},
    }
    for beat, fields in beats.items():
        ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": beat, "fields": fields}))
    return pid


def to_verification(d: Desk, pid: str, who: dict = REPORTER) -> None:
    ok(d.post(who, "outline-assemble", {"projection": pid, "because": "first full draft"}))
    ok(d.post(who, "outline-state", {"projection": pid, "to": "verification"}))


# --- the old behaviour, case for case ------------------------------------------------------------

def test_a_projection_is_created_from_its_form_for_an_audience_the_pursuit_has(d, old):
    r = ok(d.post(REPORTER, "outline-new", {"form": "explainer", "title": "Chargers", "audience": "AU1"}))
    assert [b["function"] for b in r["projection"]["beats"]] == ["question", "short answer", "how it works", "what people get wrong", "what to watch"]
    assert len(d.record()["projections"]) == 1
    assert d.journal()[0]["by"] == "human:ana"
    assert d.journal()[0]["event"] == "outline.projection.add"
    assert d.post(REPORTER, "outline-new", {"form": "explainer", "title": "x"}).status_code == 400, "audiences exist, so one must be chosen"
    assert d.post(REPORTER, "outline-new", {"form": "explainer", "audience": "AU9"}).status_code == 400
    assert d.post(REPORTER, "outline-new", {"form": "sonnet", "audience": "AU1"}).status_code == 400


def test_beat_edits_are_checked_against_the_notebook_the_brief_and_the_figure_index(d, old):
    pid = ok(d.post(REPORTER, "outline-new", {"form": "alert", "audience": "AU1"}))["projection"]["id"]

    def edit(fields):
        return d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B1", "fields": fields})

    assert edit({"claims": ["C99"]}).status_code == 400
    assert edit({"reader_questions": ["RQ9"]}).status_code == 400
    assert edit({"figure": "nope"}).status_code == 400
    assert edit({"corrects": ["Something nobody believes"]}).status_code == 400
    ok(edit({"claims": ["C1"], "figure": "failures", "corrects": ["chargers are broken half the time"]}))
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "move", "beat": "B1", "by": 1}))
    assert [b["id"] for b in d.record()["projections"][0]["beats"]] == ["B2", "B1", "B3", "B4"]
    assert d.journal()[-1]["event"] == "outline.beat.move"


def test_the_picture_carries_readiness_per_beat_gate_and_the_track_and_stays_small(d, old):
    pid = drafted_explainer(d)
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B4", "fields": {"claims": ["C4"], "draft": "Most failures were payment errors [C4]."}}))
    pic = d.picture()
    p = pic["projections"][0]
    assert p["beats"][1]["readiness"]["state"] == "ready"
    assert p["beats"][3]["readiness"]["state"] == "waiting"
    assert re.search(r"C4 \(asserted", p["beats"][3]["readiness"]["note"])
    assert p["beats"][3]["gate"]["pass"] is False, "B4 now cites a claim it may not use"
    assert len(p["track"]) == 6
    assert "packet" not in p
    assert pic["figures"] == [{"id": "failures", "title": "Failed visits by year"}]
    assert [a["id"] for a in pic["audiences"]] == ["AU1"]


def test_states_move_forward_only_when_their_condition_holds(make, old):
    d = make()
    pid = ok(d.post(REPORTER, "outline-new", {"form": "explainer", "audience": "AU1"}))["projection"]["id"]
    refused = d.post(REPORTER, "outline-state", {"projection": pid, "to": "outlined"})
    assert refused.status_code == 409
    assert "B1 needs one sentence" in refused.json()["error"]
    d2 = make()
    pid2 = drafted_explainer(d2)

    def to2(state):
        return d2.post(REPORTER, "outline-state", {"projection": pid2, "to": state})

    ok(to2("outlined"))
    ok(to2("drafting"))
    ok(to2("drafted"))
    assert "Assemble" in to2("verification").json()["error"]
    ok(d2.post(REPORTER, "outline-assemble", {"projection": pid2, "because": "first full draft"}))
    assert d2.saved()[0]["base"] == "none"
    assert d2.saved()[0]["because"].startswith("P1 · first full draft")
    assert "<!-- beat B2 · short answer -->" in d2.saved()[0]["note"]
    # Plant an invented fact: the gate refuses verification.
    ok(d2.post(REPORTER, "outline-beat", {"projection": pid2, "op": "update", "beat": "B3", "fields": {"draft": "Among 657 connectors, 91% delivered a charge [C2]."}}))
    ok(d2.post(REPORTER, "outline-assemble", {"projection": pid2, "because": "revised"}))
    assert d2.saved()[1]["base"] == "v1"
    blocked = to2("verification")
    assert blocked.status_code == 409
    assert "truth check found 1 problem" in blocked.json()["error"]
    ok(d2.post(REPORTER, "outline-beat", {"projection": pid2, "op": "update", "beat": "B3", "fields": {"draft": "Among 657 connectors, 72.5% delivered a charge [C2]."}}))
    assert "Assemble" in to2("verification").json()["error"], "the saved manuscript must match the beats"
    ok(d2.post(REPORTER, "outline-assemble", {"projection": pid2, "because": "fixed the figure"}))
    assert ok(to2("verification"))["projection"]["state"] == "verification"
    assert to2("accepted").status_code == 400, "acceptance is a sign-off, not a state change"
    assert to2("released").status_code == 400, "release belongs to the package"


def test_an_editor_signs_off_and_the_signoff_records_who_when_and_the_version(d, old):
    pid = drafted_explainer(d)
    to_verification(d, pid)
    assert d.post(REPORTER, "outline-signoff", {"projection": pid}).status_code == 403, "a reporter cannot sign off"
    pending = d.post(EDITOR, "outline-signoff", {"projection": pid})
    assert pending.status_code == 409
    assert "publishability finding" in pending.json()["error"]
    review = ok(d.get(EDITOR, pid, "critique"))
    pub = next(layer for layer in review["layers"] if layer["id"] == "publishability")
    assert pub["findings"]
    assert d.post(EDITOR, "outline-finding", {"projection": pid, "key": "truth:uncited:B2:x", "ruling": "dismissed"}).status_code == 409
    for f in pub["findings"]:
        ok(d.post(EDITOR, "outline-finding", {"projection": pid, "key": f["key"], "ruling": "accepted", "note": "Running with the outstanding response noted."}))
    signed = ok(d.post(EDITOR, "outline-signoff", {"projection": pid}))["projection"]
    assert signed["state"] == "accepted"
    assert signed["signoff"]["by"] == "human:ed"
    assert signed["signoff"]["version"] == "v1"
    assert signed["signoff"]["sha256"] == "flip-v1"
    assert signed["signoff"]["at"]
    # An edit after sign-off voids it.
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B5", "fields": {"draft": "What comes next?"}}))
    after = d.record()["projections"][0]
    assert after["state"] == "drafted"
    assert "signoff" not in after
    assert any(r["event"] == "outline.signoff.void" for r in d.journal())


def test_a_desk_can_require_a_second_person_to_sign_off(make, old):
    d = make(STRINGER_SIGNOFF_SECOND_PERSON="1")
    pid = drafted_explainer(d)
    to_verification(d, pid, EDITOR)
    for f in next(layer for layer in ok(d.get(EDITOR, pid, "critique"))["layers"] if layer["id"] == "publishability")["findings"]:
        ok(d.post(EDITOR, "outline-finding", {"projection": pid, "key": f["key"], "ruling": "dismissed"}))
    r = d.post(EDITOR, "outline-signoff", {"projection": pid})
    assert r.status_code == 403
    assert "second person" in r.json()["error"]
    assert ok(d.post(KIM, "outline-signoff", {"projection": pid}))["projection"]["signoff"]["by"] == "human:kim"


def test_the_packet_reads_pinned_passages_through_flip_and_the_draft_request_is_built_from_it(d, old):
    pid = drafted_explainer(d)
    packet = ok(d.get(REPORTER, pid, "packet"))["packet"]
    assert [q["ref"] for q in packet["quotations"]] == ["R1", "T1§fix"]
    assert packet["unread_passages"] == []
    req = ok(d.post(REPORTER, "outline-draft-request", {"projection": pid, "beat": "B2"}))
    assert "Write only beat B2" in req["prompt"]
    assert req["file"] == "story/proposals/P1-B2.md"
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B4", "fields": {"claims": ["C4"]}}))
    assert d.post(REPORTER, "outline-draft-request", {"projection": pid, "beat": "B4"}).status_code == 409, "a beat that is not ready is not drafted"
    # The agent writes its proposal; the picture shows it; taking it removes the file.
    (d.root / req["file"]).write_text("Failed visits fell to 14% in 2025 [C1].\n\nPacket lacks: a 2026 figure.\n")
    proposal = d.picture()["projections"][0]["beats"][1]["proposal"]
    assert proposal["lacks"] == "a 2026 figure."
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B2", "fields": {"draft": proposal["text"]}, "proposal": True}))
    assert not (d.root / req["file"]).exists()
    assert d.record()["projections"][0]["beats"][1]["drafted_from"] == "proposal"


def test_the_model_pass_keeps_only_findings_that_quote_the_text_and_waits_for_the_lower_layers(d, old):
    pid = drafted_explainer(d)
    assert d.post(REPORTER, "outline-model-critique", {"projection": pid}).status_code == 409
    for _ in range(5):
        review = ok(d.get(REPORTER, pid, "critique"))
        unruled = [f for layer in review["layers"] if layer["id"] in ("publishability", "evidence", "completeness") for f in layer["findings"] if not f.get("ruling")]
        if not unruled:
            break
        for f in unruled:
            ok(d.post(REPORTER, "outline-finding", {"projection": pid, "key": f["key"], "ruling": "dismissed"}))
    d.ask_reply = json.dumps({"findings": [
        {"layer": "copy", "quote": "Among 657 connectors", "problem": "Opens on a number.", "suggestion": "Lead with the finding."},
        {"layer": "copy", "quote": "Chargers are wonderful", "problem": "Not in the text.", "suggestion": "x"},
    ]})
    job = d.job(ok(d.post(REPORTER, "outline-model-critique", {"projection": pid})))
    assert job["state"] == "done", job
    assert job["result"]["kept"] == 1
    assert job["result"]["discarded"] == 1
    assert d.asked[0]["schema"]["required"][0] == "findings"
    copy_layer = next(layer for layer in ok(d.get(REPORTER, pid, "critique"))["layers"] if layer["id"] == "copy")
    assert any(f["quote"] == "Among 657 connectors" and f.get("by") for f in copy_layer["findings"])


def test_routes_outside_the_outline_are_passed_on(d, old):
    assert d.client.get(f"/api/nb/{SLUG}/outline/P1/nothing", headers=REPORTER).status_code == 404
    assert d.get(REPORTER, "P1", "packet").status_code == 404


# --- the defaults ---------------------------------------------------------------------------------

def test_findings_that_restate_facts_are_warnings_that_never_hold_or_block(d):
    pid = drafted_explainer(d)
    review = ok(d.get(REPORTER, pid, "critique"))
    layers = {layer["id"]: layer for layer in review["layers"]}
    assert review["ruling_layers"] == ["truth", "publishability"]
    assert [layer["ruling"] for layer in review["layers"]] == [True, True, False, False, False, False]
    assert not any(layer.get("held") for layer in review["layers"]), "unruled publishability findings no longer hold the warnings"
    warned = [f for lid in ("evidence", "completeness", "structure", "copy") for f in layers[lid]["findings"]]
    assert warned and all(f["warning"] for f in warned)
    assert review["counts"] == {"rulings_open": len(layers["publishability"]["findings"]), "warnings": len(warned), "dismissed": 0}
    # A person may dismiss a warning to hide it; it is still listed, as dismissed.
    ok(d.post(REPORTER, "outline-finding", {"projection": pid, "key": warned[0]["key"], "ruling": "dismissed"}))
    again = ok(d.get(REPORTER, pid, "critique"))
    assert again["counts"]["dismissed"] == 1 and again["counts"]["warnings"] == len(warned) - 1
    # Warnings never stop a state move.
    to_verification(d, pid)


def test_a_response_is_asked_for_only_where_the_standards_read_a_claim_as_adverse(make, old, monkeypatch):
    def with_claim(d, text):
        s = d.state()
        s["claims"].append({"id": "C7", "text": text, "status": "verified", "sources": ["A2"], "about": ["A4"],
                            "citations": [{"ref": "A2", "role": "evidence"}, {"ref": "A4", "role": "subject"}]})
        d.save(s)
        pid = drafted_explainer(d)
        ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B4", "fields": {"claims": ["C7"], "draft": f"{text[:-1]} [C7]."}}))
        return pid

    def kinds(d, pid):
        layer = next(x for x in ok(d.get(REPORTER, pid, "critique"))["layers"] if x["id"] == "publishability")
        return sorted({(f["kind"], f["ids"][0]) for f in layer["findings"]})

    plain = make()
    pid = with_claim(plain, "The operator counted 657 connectors.")
    assert ("no-response-sought", "C7") in kinds(plain, pid), "the old review asks for every claim with a subject"
    monkeypatch.setattr(outline, "RULING_LAYERS", ("truth", "publishability"))
    assert ("no-response-sought", "C7") not in kinds(plain, pid), "not adverse: no ruling needed"
    adverse = make()
    pid = with_claim(adverse, "Volta Inc. concealed the failures and misled drivers.")
    assert ("no-response-sought", "C7") in kinds(adverse, pid)
    unsure = make()
    pid = with_claim(unsure, "Volta Inc. failed to fix the chargers.")
    assert ("no-response-sought", "C7") in kinds(unsure, pid), "cannot tell needs a ruling"


def _rule_publishability(d, pid, who=EDITOR):
    for f in next(x for x in ok(d.get(who, pid, "critique"))["layers"] if x["id"] == "publishability")["findings"]:
        ok(d.post(who, "outline-finding", {"projection": pid, "key": f["key"], "ruling": "accepted"}))


def test_signoff_needs_the_lede_read_by_a_person_and_lists_what_is_missing(d):
    pid = drafted_explainer(d)
    ok(d.post(REPORTER, "outline-beat", {"projection": pid, "op": "update", "beat": "B1",
                                         "fields": {"connective": False, "claims": ["C1", "C2"], "draft": "Most connectors work: 72.5% delivered a charge [C2]."}}))
    s = d.state()
    s["claims"][0]["verified"] = [{"by": "human:ana", "at": "2026-01-01T00:00:00Z", "method": "read", "note": "Read the survey table."}]
    d.save(s)
    to_verification(d, pid)
    refused = d.post(EDITOR, "outline-signoff", {"projection": pid})
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error.startswith("Not yet: ") and "publishability finding(s) have no ruling" in error
    assert "The lede (B1) rests on C2, which no person has ruled established" in error, "C1 has a person's verification; C2 does not"
    _rule_publishability(d, pid)
    assert "rests on C2" in d.post(EDITOR, "outline-signoff", {"projection": pid}).json()["error"]
    assert d.post(EDITOR, "outline-signoff", {"projection": pid, "acknowledged_lede": "C2"}).status_code == 400
    # Rights recorded by an agent are not a person's decision.
    (d.root / "story" / "rights.json").write_text(json.dumps({"sources": {"A2": {"redistribute": True, "by": "agent:codex", "at": "x"}}, "figures": {}}))
    assert "rights for A2 were recorded by agent:codex" in d.post(EDITOR, "outline-signoff", {"projection": pid, "acknowledged_lede": ["C2"]}).json()["error"]
    (d.root / "story" / "rights.json").write_text(json.dumps({"sources": {"A2": {"redistribute": True, "by": "human:ed", "at": "x"}}, "figures": {}}))
    signed = ok(d.post(EDITOR, "outline-signoff", {"projection": pid, "acknowledged_lede": ["C2"]}))["projection"]
    assert signed["state"] == "accepted"
    assert signed["signoff"]["acknowledged_lede"] == ["C2"]
    # The warnings were never ruled on, and did not stand in the way.
    review = ok(d.get(EDITOR, pid, "critique"))
    assert review["counts"]["warnings"] > 0


def test_every_waiting_proposal_is_kept_in_one_act(d):
    pid = drafted_explainer(d)
    assert d.post(REPORTER, "outline-proposal", {"projection": pid, "keep_all": True}).status_code == 409
    for beat, text in (("B2", "Failed visits fell to 14% in 2025 [C1]."), ("B3", "Of 657 connectors, 72.5% delivered a charge [C2].\n\nPacket lacks: 2026.")):
        req = ok(d.post(REPORTER, "outline-draft-request", {"projection": pid, "beat": beat}))
        (d.root / req["file"]).write_text(text)
    (d.root / "story" / "proposals" / "P1-B9.md").write_text("A beat that is gone.")
    out = ok(d.post(REPORTER, "outline-proposal", {"projection": pid, "keep_all": True}))
    assert out["kept"] == ["B2", "B3"] and out["no_beat"] == ["B9"]
    beats = {b["id"]: b for b in d.record()["projections"][0]["beats"]}
    assert beats["B2"]["draft"] == "Failed visits fell to 14% in 2025 [C1]." and beats["B2"]["drafted_from"] == "proposal"
    assert beats["B3"]["draft"] == "Of 657 connectors, 72.5% delivered a charge [C2]." and beats["B3"]["drafted_from"] == "proposal"
    assert not (d.root / "story" / "proposals" / "P1-B2.md").exists() and not (d.root / "story" / "proposals" / "P1-B3.md").exists()
    kept = [(r["event"], r.get("beat"), r["by"]) for r in d.journal() if r["event"].startswith("outline.proposal")]
    assert kept == [("outline.proposal.keep_all", None, "human:ana"), ("outline.proposal.keep", "B2", "human:ana"), ("outline.proposal.keep", "B3", "human:ana")]
    # Discarding one at a time still works.
    assert ok(d.post(REPORTER, "outline-proposal", {"projection": pid, "beat": "B9", "op": "discard"})) == {"ok": True}


def test_the_packet_says_each_claims_standing_and_how_it_was_settled(d):
    s = d.state()
    s["claims"][0]["verified"] = [{"by": "human:ana", "at": "2026-01-01T00:00:00Z", "method": "read"}]
    d.save(s)
    pid = drafted_explainer(d)
    packet = ok(d.get(REPORTER, pid, "packet"))["packet"]
    claims = {c["id"]: c for c in packet["claims"]}
    assert set(claims) == {"C1", "C2"}
    assert claims["C1"]["standing"] == "established" and claims["C1"]["settled"]["way"] == "person"
    assert claims["C1"]["settled"]["reason"].startswith("human:ana ruled it established")
    assert claims["C2"]["settled"]["way"] in ("exception", "person", "default", "standard")
    assert claims["C2"]["settled"]["standards"]["id"] == "desk-default"
    # Nothing the old packet had is gone.
    assert {"projection", "audience", "reader_questions", "beats", "claims", "quotations", "definitions", "unknowns", "withheld", "unread_passages"} <= set(packet)
    assert {"id", "text", "sources", "beats"} <= set(claims["C1"])


def test_the_model_pass_waits_only_for_the_ruling_layers(d):
    pid = drafted_explainer(d)
    refused = d.post(REPORTER, "outline-model-critique", {"projection": pid})
    assert refused.status_code == 409 and "publishability" in refused.json()["error"]
    _rule_publishability(d, pid, REPORTER)
    d.ask_reply = json.dumps({"findings": [{"layer": "structure", "quote": "Among 657 connectors", "problem": "Buried.", "suggestion": "Move up."}]})
    job = d.job(ok(d.post(REPORTER, "outline-model-critique", {"projection": pid})))
    assert job["state"] == "done" and job["result"]["kept"] == 1
    layer = next(x for x in ok(d.get(REPORTER, pid, "critique"))["layers"] if x["id"] == "structure")
    assert any(f["quote"] == "Among 657 connectors" and f["warning"] for f in layer["findings"])
