"""What the standards read from disk: held texts (extracted, raw, capped, cached, never outside the
notebook), claim frontmatter, the story inputs, validation, and the nearest miss."""
import json
import os

from stringer import standards_io as io
from stringer.logic import standards as S


def source(sid, **kw):
    return {"id": sid, "custody": {"sha256": f"sha-{sid}", "mime": kw.pop("mime", None)}, **kw}


def test_the_reader_takes_extracted_text_then_raw_text_and_says_why_when_it_cannot(tmp_path):
    root = tmp_path / "nb"
    (root / "sources" / "text").mkdir(parents=True)
    (root / "sources" / "raw" / "A3").mkdir(parents=True)
    (root / "sources" / "text" / "A1.txt").write_text("The budget is $5 million.")
    (root / "sources" / "raw" / "F2.txt").write_text("A plain held file.")
    (root / "sources" / "raw" / "A3" / "capture.json").write_text(json.dumps({"url": "https://x.test", "text": "District Budget\nEach year"}))
    (root / "sources" / "raw" / "A4.pdf").write_bytes(b"%PDF-1.4\x00\x01binary")
    (tmp_path / "outside.txt").write_text("secret")
    snap = {"sources": [source("A1", text="sources/text/A1.txt", local="sources/raw/A1.pdf"),
                        source("F2", local="sources/raw/F2.txt"),
                        source("A3", local="sources/raw/A3/capture.json", mime="application/json"),
                        source("A4", local="sources/raw/A4.pdf"),
                        source("A5", local="sources/raw/A5.pdf", mime="application/pdf"),
                        source("A6", text="../outside.txt")], "claims": []}
    r = io.HeldTexts(str(root), snap)
    assert r.text("A1") == "The budget is $5 million."
    assert r.text("F2") == "A plain held file."
    assert r.text("A3") == "District Budget\nEach year"  # a capture document's own text, not its JSON
    assert S.quote_matches("District Budget Each year", r.text("A3"))
    assert r.text("A4") is None and "not text" in r.why["A4"]
    assert r.text("A5") is None and r.text("A6") is None and r.text("A9") is None
    assert r.where("A1")[1] == "text" and r.where("F2")[1] == "raw"
    small = io.HeldTexts(str(root), snap, cap=5)
    assert small.text("A1") is None and "larger than" in small.why["A1"]


def test_held_texts_are_cached_by_the_held_copys_hash_and_reread_when_the_file_changes(tmp_path):
    root = tmp_path / "nb"
    (root / "sources" / "text").mkdir(parents=True)
    path = root / "sources" / "text" / "A1.txt"
    path.write_text("first words")
    snap = {"sources": [source("A1", text="sources/text/A1.txt")], "claims": []}
    assert io.HeldTexts(str(root), snap).text("A1") == "first words"
    before = len(io.TEXTS.items)
    assert io.HeldTexts(str(root), snap).text("A1") == "first words" and len(io.TEXTS.items) == before
    path.write_text("second, longer words")
    assert io.HeldTexts(str(root), snap).text("A1") == "second, longer words"


def test_claim_pages_give_the_absence_frontmatter(tmp_path):
    root = tmp_path / "nb"
    (root / "claims").mkdir(parents=True)
    (root / "claims" / "c1.md").write_text("---\nid: C1\nabsence:\n  scope: named_surfaces\n  surfaces:\n    - the state portal\n---\n\nNo dataset exists.\n")
    (root / "claims" / "c2.md").write_text("---\nid: C2\n---\n\nPlain.\n")
    r = io.HeldTexts(str(root), {"sources": [], "claims": [{"id": "C1", "path": "claims/c1.md"}, {"id": "C2", "path": "claims/c2.md"},
                                                         {"id": "C3", "path": "../../etc/passwd"}]})
    assert r.claim_page("C1") == {"absence": {"scope": "named_surfaces", "surfaces": ["the state portal"]}}
    assert r.claim_page("C2") is None and r.claim_page("C3") is None


def test_story_inputs_are_keyed_as_assess_reads_them_and_a_broken_commission_is_a_problem(tmp_path):
    root = tmp_path / "nb"
    (root / "story").mkdir(parents=True)
    (root / "story" / "reader-questions.json").write_text(json.dumps({"questions": [{"id": "RQ1", "claims": ["C1"]}]}))
    (root / "story" / "passages.json").write_text(json.dumps({"passages": [{"claim": "C1", "source": "A1", "text": "x"}, "junk"]}))
    story, problems = io.story_inputs(str(root), {"events": [{"op": "claim.status"}]})
    assert problems == [] and story["commission"] is None
    assert story["reader_questions"]["questions"][0]["id"] == "RQ1"
    assert story["passages"] == {"passages": [{"claim": "C1", "source": "A1", "text": "x"}]}
    assert story["flip_events"] == [{"op": "claim.status"}] and story["settlements"] == []
    (root / "story" / "commission.json").write_text("{broken")
    _, problems = io.story_inputs(str(root), {})
    assert problems and "commission.json cannot be read" in problems[0]


def test_validation_of_the_standard_set_and_the_commission():
    assert io.validate_standards(S.DEFAULT_STANDARDS) == []
    assert io.validate_standards(S.effective(S.DEFAULT_STANDARDS, {"standards": {"sample": {"rate": 0.2}}})) == []
    bad = json.loads(json.dumps(S.DEFAULT_STANDARDS))
    bad["queue"]["cap"] = 0
    bad["sample"]["rate"] = 2
    del bad["rules"]["number"]
    assert io.validate_standards(bad) == ["rule number is missing", "queue.cap is not a positive whole number",
                                          "sample.rate is not a rate between 0 and 1"]
    assert io.validate_standards([]) == ["the standard set is not an object"]
    assert io.validate_commission(None) == [] and io.validate_commission({"standards": {"queue": {"cap": 99}}}) == []
    assert io.validate_commission({"standards": "tight", "parties": ["A", 3]}) == [
        "the commission's standards are not an object", "the commission's parties is not a list of names"]


def test_the_desk_set_is_the_default_unless_the_desk_keeps_one(tmp_path):
    std, problems, origin = io.load_desk_standards(str(tmp_path))
    assert std["id"] == "desk-default" and problems == [] and origin == "built in"
    (tmp_path / ".desk").mkdir()
    (tmp_path / ".desk" / "standards.json").write_text(json.dumps({**S.DEFAULT_STANDARDS, "id": "metro", "version": 2}))
    std, problems, origin = io.load_desk_standards(str(tmp_path))
    assert (std["id"], problems, origin) == ("metro", [], ".desk/standards.json")


def test_the_nearest_miss_names_the_longest_run_found():
    held = "The district set aside $1,874,560 to be designated for tax relief in the 2026-27 budget cycle."
    miss = io.nearest_miss("set aside $1,874,560 to be designated for litigation reserves", held)
    assert miss["matched_words"] == 9 and miss["of"] == 11 and miss["first_missing"] == "litigation"
    assert miss["held"].startswith("set aside $1 874 560 to be designated for tax")
    assert io.nearest_miss("anything", None)["matched_words"] == 0


def test_proposal_lines_are_read_once_and_only_when_complete(tmp_path):
    root = tmp_path / "nb"
    path = root / "story" / "proposals" / "passages.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"a": 1}\n\nnot json\n{"b": 2')
    lines, offset = io.read_proposals(str(root), 0)
    assert [p for _, p in lines] == [{"a": 1}, None] and offset == len('{"a": 1}\n\nnot json\n')
    assert io.read_proposals(str(root), offset) == ([], offset)
    with open(path, "a") as h:
        h.write("}\n")
    lines, end = io.read_proposals(str(root), offset)
    assert [p for _, p in lines] == [{"b": 2}] and end == os.path.getsize(path)
    path.write_text('{"c": 3}\n')  # rewritten shorter: read again from the start
    assert [p for _, p in io.read_proposals(str(root), end)[0]] == [{"c": 3}]


TABLE = ("<!DOCTYPE html><html><head><title>Member towns</title><style>td { color: red }</style>"
         "<script>var zip = 'do not read me';</script></head><body><h1>Member towns</h1>"
         "<table><tr><th>Town</th><th>County</th><th>ZIP</th></tr>"
         "<tr><td>Fenwick</td><td>Dunmore</td><td>00410</td></tr>"
         "<tr><td>North&nbsp;Alder</td><td>Dunmore</td><td>00417</td></tr></table>"
         "<p>Both towns  share\n\n one district.</p></body></html>")
EXTRACTED = "Member towns\nTown County\nFenwick Dunmore\nNorth Alder Dunmore\nBoth towns share one district."  # the ZIP column dropped


def test_a_passage_quoted_from_the_raw_capture_matches_when_the_extraction_dropped_its_words(tmp_path):
    root = tmp_path / "nb"
    (root / "sources" / "text").mkdir(parents=True)
    (root / "sources" / "raw" / "A1").mkdir(parents=True)
    (root / "sources" / "raw" / "A2").mkdir(parents=True)
    (root / "sources" / "text" / "A1.txt").write_text(EXTRACTED)
    (root / "sources" / "raw" / "A1" / "capture.json").write_text(json.dumps({"url": "https://x.test", "text": EXTRACTED, "html": TABLE}))
    (root / "sources" / "raw" / "A2" / "page.html").write_text(TABLE)
    snap = {"sources": [source("A1", text="sources/text/A1.txt", local="sources/raw/A1/capture.json", mime="application/json"),
                        source("A2", local="sources/raw/A2/page.html", mime="text/html")],
            "claims": [{"id": "C1", "text": "Fenwick's ZIP code is 00410."}]}
    r = io.HeldTexts(str(root), snap)
    names = [n for n, _ in r.texts("A1")]
    assert names == ["extraction", "capture-page"], "the capture's own text equals the extraction, so it is offered once"
    page = dict(r.texts("A1"))["capture-page"]
    assert "Fenwick Dunmore 00410" in page and "do not read me" not in page and "color" not in page
    assert "North Alder Dunmore 00417" in page and "Both towns share\none district." not in page and "share one district" in page
    # the extraction lost the ZIP column, the passage is the capture's
    assert not S.quote_matches("Fenwick Dunmore 00410", EXTRACTED)
    assert io.match_passage(snap, r, "C1", "A1", "Fenwick Dunmore 00410") == ("Fenwick Dunmore 00410", "capture-page")
    assert io.match_passage(snap, r, "C1", "A1", "Fenwick Dunmore") == ("Fenwick Dunmore", "extraction"), "the extraction is tried first"
    assert S.quote_matches("Fenwick Dunmore 00410", r.text("A1")), "the standards' own checks see both held texts"
    # never across two held texts: the end of the extraction and the start of the page
    assert not S.quote_matches("share one district Member towns", r.text("A1"))
    try:
        io.match_passage(snap, r, "C1", "A1", "share one district Member towns Town County ZIP")
        raise AssertionError("a passage across two held texts was accepted")
    except io.PassageRefused as why:
        assert "any of the 2 held texts" in str(why)
    # a raw HTML capture with no extraction reads as its visible text, not its markup
    assert [n for n, _ in r.texts("A2")] == ["capture-page"] and S.quote_matches("Fenwick Dunmore 00410", r.text("A2"))
    assert not S.quote_matches("td Fenwick td", r.text("A2"))
    # the passage record says which held text it rests on
    row, new = io.add_passage(str(root), claim="C1", source="A1", text="Fenwick Dunmore 00410", by="agent:codex", held="capture-page")
    assert new and row["held"] == "capture-page"
    assert json.loads((root / "story" / "journal.jsonl").read_text().splitlines()[-1])["held"] == "capture-page"
