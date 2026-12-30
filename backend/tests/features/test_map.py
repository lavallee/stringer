"""The map feature: its routes, and the ``focus`` filter."""
import json
from pathlib import Path

import pytest
from stringer.features import map as story_map

from features.lane_support import Rig

SNAP = {
    "notebook": {"slug": "nb", "title": "NB", "kind": "pursuit", "status": "active"},
    "sources": [
        {"id": "A1", "title": "Budget", "grade": "A", "read_by": [{"actor": "human:ana"}], "cited_by": ["C1"]},
        {"id": "F2", "title": "Table", "grade": "?", "read_by": [], "cited_by": ["C2"]},
    ],
    "claims": [
        {"id": "C1", "text": "It rose 6%.", "status": "verified", "load_bearing": True, "sources": ["A1"], "about": [],
         "citations": [{"ref": "A1", "role": "evidence"}], "corroboration": 1, "value": "6", "unit": "percent", "stances": [], "rivals": [],
         "tests": [], "verified": [], "derives_from": []},
        {"id": "C2", "text": "The board voted.", "status": "asserted", "load_bearing": False, "sources": ["F2"], "about": [],
         "citations": [{"ref": "F2", "role": "evidence"}], "corroboration": 1, "stances": [], "rivals": [], "tests": [], "verified": [],
         "derives_from": []},
    ],
    "questions": [{"id": "Q1", "text": "Did it rise?", "status": "open", "evidence": [{"date": "2026-01-01", "text": "See C1.", "sources": ["A1"]}],
                   "reopen_when": []}],
    "decisions": [], "answers": {}, "opened": {},
}


def write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


@pytest.fixture
def rig(tmp_path):
    rig = Rig(tmp_path, SNAP)
    root = rig.root
    write(root / "story" / "reader-questions.json", {"questions": [{"id": "RQ1", "audience": "AU1", "text": "Did it rise?", "question": "Q1", "claims": ["C1"]},
                                                                   {"id": "RQ2", "audience": "AU1", "text": "Who decided?"}]})
    write(root / "story" / "outline.json", {"projections": [{"id": "P1", "audience": "AU1", "form": "answer", "title": "Short", "state": "outlined",
                                                              "beats": [{"id": "B1", "function": "answer", "says": "It rose.", "reader_questions": ["RQ1"],
                                                                         "claims": ["C1", "C2"], "figure": "rise"}]}]})
    figs = root / "analysis" / "figures"
    write(figs / "index.json", {"version": 1, "figures": [{"id": "rise", "title": "The rise"}, {"id": "broken", "title": "Broken"}, {"id": "../escape", "title": "Bad"}]})
    write(figs / "rise" / "figure.json", {"title": "The rise", "sources": ["A1", "F2"], "metrics": [], "parts": []})
    write(figs / "broken" / "figure.json", "{not json")
    return rig


def test_the_map_read_returns_the_whole_map_built_from_the_snapshot_the_story_records_and_the_figures(rig):
    with rig.client() as c:
        r = c.get("/api/nb/pipes/map")
        assert r.status_code == 200 and r.headers["etag"]
        m = r.json()
        ids = [n["id"] for n in m["nodes"]]
        for i in ["RQ1", "RQ2", "Q1", "C1", "C2", "A1", "F2", "P1/B1", "fig:rise", "fig:broken"]:
            assert i in ids, i
        assert "fig:../escape" not in ids
        assert any(e["from"] == "fig:rise" and e["to"] == "F2" for e in m["edges"])
        assert next(n for n in m["nodes"] if n["id"] == "P1/B1")["standing"]["ready"] is False
        types = {g["type"] for g in m["gaps"]}
        for t in ["beat-unestablished", "rq-unanswered", "single-source", "unchecked-sources", "underived-number"]:
            assert t in types, t
        assert len(m["notes"]) == 2
        joined = " ".join(m["notes"])
        assert '"broken" has no readable figure.json' in joined and "unusable id" in joined
        assert c.get("/api/nb/pipes/map", headers={"If-None-Match": r.headers["etag"]}).status_code == 304


def test_the_picture_is_small_counts_and_the_top_five_gaps(rig):
    p = story_map.picture(str(rig.root), SNAP)
    assert p["counts"]["claims"] == 2 and p["counts"]["readerQuestions"] == 2 and len(p["gaps"]) <= 5
    assert sorted(p["gaps"][0]) == ["ids", "key", "route", "text", "type"] or sorted(p["gaps"][0]) == ["ids", "key", "text", "type"]
    assert story_map.name == "map"
    with rig.client() as c:
        c.get("/api/nb/pipes/picture")
        assert "counts" in c.get("/api/nb/pipes/story/map").json()


def test_exports_come_as_graph_json_or_mermaid_text_and_an_unknown_format_is_refused(rig):
    with rig.client() as c:
        tg = c.get("/api/nb/pipes/map/export?format=tg").json()
        assert tg["tg"] == 1 and any(n["key"] == "stringer:C1" for n in tg["nodes"])
        assert c.get("/api/nb/pipes/map/export").json()["tg"] == 1  # tg is the default
        mm = c.get("/api/nb/pipes/map/export?format=mermaid")
        assert mm.status_code == 200 and "text/plain" in mm.headers["content-type"] and mm.text.startswith("flowchart LR")
        bad = c.get("/api/nb/pipes/map/export?format=svg")
        assert bad.status_code == 400 and "format=tg" in bad.json()["error"]


def test_the_route_passes_on_what_is_not_its_own(rig):
    with rig.client() as c:
        assert c.get("/api/nb/pipes/claims").status_code == 404
        assert c.http.post("/api/nb/pipes/map", json={}).status_code in (404, 405)
        assert c.get("/api/nb/pipes/map/other").status_code == 404
        assert c.get("/api/map").status_code == 404


def test_a_notebook_with_no_story_records_or_figures_still_maps_from_flip_data_alone(tmp_path):
    rig = Rig(tmp_path, SNAP)
    with rig.client() as c:
        m = c.get("/api/nb/pipes/map").json()
        assert m["notes"] == []
        assert any(e["from"] == "Q1" and e["to"] == "C1" and e["kind"] == "cites" for e in m["edges"])
        assert any(e["from"] == "C1" and e["to"] == "A1" for e in m["edges"])
        assert c.get("/api/nb/nowhere/map").status_code == 404


def test_the_picture_of_a_notebook_without_records_is_empty_not_an_error(tmp_path):
    p = story_map.picture(str(tmp_path), SNAP)
    assert p["counts"]["claims"] == 2


# --- design change: a map around one item -------------------------------------------------------


def test_focus_returns_only_what_is_within_two_steps_of_one_item(rig):
    with rig.client() as c:
        whole = c.get("/api/nb/pipes/map").json()
        f = c.get("/api/nb/pipes/map?focus=C2").json()
        ids = {n["id"] for n in f["nodes"]}
        # C2: its source F2 (1), the beat P1/B1 that cites it (1), and from them A1-less neighbours two away.
        assert {"C2", "F2", "P1/B1"} <= ids and "RQ2" not in ids and len(ids) < len(whole["nodes"])
        assert all(e["from"] in ids and e["to"] in ids for e in f["edges"])
        assert f["focus"]["id"] == "C2" and f["focus"]["steps"] == 2
        assert f["focus"]["up"] >= 1 and f["focus"]["down"] >= 1
        assert all(any(i in ids for i in g["ids"]) for g in f["gaps"])
        assert set(f) >= {"nodes", "edges", "gaps", "standing", "counts", "notes", "focus"}


def test_focus_names_a_claim_question_beat_or_reader_question_and_refuses_the_unknown(rig):
    with rig.client() as c:
        for item in ("C1", "Q1", "P1/B1", "RQ1"):
            f = c.get(f"/api/nb/pipes/map?focus={item.replace('/', '%2F')}")
            assert f.status_code == 200 and f.json()["focus"]["id"] == item and item in {n["id"] for n in f.json()["nodes"]}
        assert c.get("/api/nb/pipes/map?focus=B1").json()["focus"]["id"] == "P1/B1"  # a beat by its own id
        gone = c.get("/api/nb/pipes/map?focus=C99")
        assert gone.status_code == 404 and "C99" in gone.json()["error"]
        assert "focus" not in c.get("/api/nb/pipes/map?focus=").json()  # no focus named: the whole map


def test_within_follows_edges_both_ways_and_stops_at_the_step_limit():
    edges = [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "d"}, {"from": "x", "to": "b"}]
    assert sorted(story_map.within(edges, "b", 1)) == ["a", "b", "c", "x"]
    assert sorted(story_map.within(edges, "a", 2)) == ["a", "b", "c", "x"]
    assert sorted(story_map.within(edges, "a", 3)) == ["a", "b", "c", "d", "x"]


FIRST_VERSION_WORDS = ("in play", "until a person rules", "no person has opened", "nobody has opened", "banks one", "bank or set aside")


def test_the_map_speaks_the_standards_vocabulary_not_the_first_versions(rig):
    with rig.client() as c:
        m = c.get("/api/nb/pipes/map").json()
    claims = {n["id"]: n["standing"] for n in m["nodes"] if n["kind"] == "claim"}
    for cid, st in claims.items():
        assert st["standing"] in ("established", "probable", "contested", "not established"), cid
        assert st["label"].startswith(st["standing"]), st["label"]
        assert st["state"] in ("established", "in play", "set aside")  # the builder's own field is kept
    for g in m["gaps"]:
        for words in FIRST_VERSION_WORDS:
            assert words not in g["text"] and words not in g["label"] and words not in g["prompt"], (g["type"], g["text"])
    # the gap's identity is the builder's: type, key, ids and route
    built = story_map.map_of(str(rig.root), SNAP)
    assert [(g["type"], g["key"], g["ids"], g["route"]) for g in m["gaps"]] == [(g["type"], g["key"], g["ids"], g["route"]) for g in built["gaps"]]
    rq = next(g for g in m["gaps"] if g["type"] == "beat-unestablished")
    assert "C2, which is not established · " in rq["text"] or "C2, which is probable · " in rq["text"], rq["text"]


def test_nothing_established_says_what_the_standards_need_not_to_rule_on_each_claim():
    from stringer.logic.standards import Assessment
    m = {"nodes": [], "gaps": [{"type": "nothing-established", "key": "nothing-established:Q1", "ids": ["Q1", "C1", "C2"], "text": "old", "label": "old",
                                "route": None, "prompt": "old"}]}
    def a(item, **kw):
        return Assessment(item=item, item_type="claim", way=kw.pop("way", "default"), standing=kw.pop("standing", "not established"), rule=None,
                          reasons=[], checks=[], standards={}, **kw)
    out = story_map.restate(m, [a("C1", next="agent: record the passage of A1 that C1 rests on"),
                                a("C2", way="person", why_code="adverse", why="May be adverse.", awaiting=True, standing="probable")])
    text = out["gaps"][0]["text"]
    assert "C1 waits on a passage" in text and "C2 waits on a person because it may be adverse to someone identifiable" in text, text
    assert "rules on them" not in text and out["gaps"][0]["ids"] == ["Q1", "C1", "C2"]


def test_the_summary_counts_what_the_standards_establish():
    from stringer.logic.standards import Assessment
    m = {"nodes": [], "gaps": [], "standing": {"summary": "None of the 2 claims is established yet; nothing can be built on until a person banks one. Two sources are uncited."}}
    a = Assessment(item="C1", item_type="claim", way="standard", standing="established", rule="document.v1", reasons=[], checks=[], standards={})
    b = Assessment(item="C2", item_type="claim", way="default", standing="probable", rule=None, reasons=[], checks=[], standards={})
    assert story_map.restate(m, [a, b])["standing"]["summary"] == "By the desk's standards, 1 of 2 claims is established. Two sources are uncited."
