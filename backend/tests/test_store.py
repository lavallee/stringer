"""The plain-file records, and the file formats as a contract:
what the first version wrote reads the same here, and what this writes reads the same there."""
import json

import pytest
from recorded import recorded
from stringer.authz import Person, need
from stringer.store import dumps_js, journal, next_id, read_json, write_json
from stringer.story import read_story, story_journal


def test_a_journal_appends_attributed_rows_and_survives_a_torn_last_line(tmp_path):
    file = tmp_path / "deep" / "j.jsonl"
    j = journal(str(file))
    assert j.read() == []
    row = j.append("human:ana", "signal.add", {"id": "S1"})
    assert row["by"] == "human:ana"
    assert row["event"] == "signal.add"
    with open(file, "a") as handle:
        handle.write('{"ts":"torn')
    assert [r["id"] for r in j.read()] == ["S1"]


def test_json_files_are_replaced_whole_and_a_missing_one_reads_as_the_fallback(tmp_path):
    file = tmp_path / "a" / "b.json"
    assert read_json(str(file), "none") == "none"
    write_json(str(file), {"n": 1})
    write_json(str(file), {"n": 2})
    assert json.loads(file.read_text()) == {"n": 2}
    assert [p.name for p in file.parent.iterdir()] == ["b.json"]  # no temporary file left behind


def test_ids_are_not_reused_after_a_gap():
    assert next_id("S", []) == "S1"
    assert next_id("S", ["S1", "S3"]) == "S4"


def test_need_refuses_a_role_the_person_does_not_hold():
    with pytest.raises(Exception, match="editor role"):
        need(Person("human:ana", ["reporter"]), "editor")


def test_unreadable_json_says_which_file(tmp_path):
    file = tmp_path / "bad.json"
    for text in ("{nope", "NaN", ""):
        file.write_text(text)
        with pytest.raises(ValueError, match=r"bad\.json is not readable JSON"):
            read_json(str(file))


def test_read_story_reads_missing_and_broken_files_as_empty(tmp_path):
    assert read_story(str(tmp_path)) == {"commission": None, "audiences": [], "readerQuestions": [], "projections": [], "derived": []}
    story = tmp_path / "story"
    write_json(str(story / "commission.json"), {"question": "Q?"})
    (story / "audiences.json").write_text("{broken")
    write_json(str(story / "outline.json"), [1, 2])
    write_json(str(story / "derivations.json"), {"derivations": {"C2": {}, "10": {}, "C1": []}})
    got = read_story(str(tmp_path))
    assert got["commission"] == {"question": "Q?"} and got["audiences"] == [] and got["projections"] == []
    assert got["derived"] == ["10", "C2", "C1"]  # Object.keys: integer-like keys first
    row = story_journal(str(tmp_path)).append("human:ana", "audience.add", {"id": "AU1"})
    assert json.loads((story / "journal.jsonl").read_text()) == row


# --- JSON.stringify, byte for byte ---------------------------------------------------------------

TRICKY = {
    "b": 1, "2": "two", "1": "one", "a": [0.1, 1.5, 100, 1e21, 1e-7, 123456789012, -2.5e-10, 0.000001, True, None, False],
    "text": "naïve — “quoted”   line\nbreak\ttab \u001f\u007f \\ / é 😀 \ud800 lone",
    "nested": {"empty": {}, "list": [], "deep": [{"x": [1, [2, {}]]}]},
    "": "empty key", "-1": "not an index", "01": "not an index either", "4294967294": "last index", "4294967295": "too big",
}


def test_dumps_js_gives_what_json_stringify_gives():
    want = recorded("store")
    assert dumps_js(TRICKY) == want["compact"]
    assert dumps_js(TRICKY, 2) == want["indented"]
    numbers = (0.1 + 0.2, 5e-324, 1.7976931348623157e308, 2**53 + 1, -0.0, 1e20, 123e-20)
    assert [dumps_js([x]) for x in numbers] == want["numbers"]


def test_files_written_here_read_back_the_same(tmp_path):
    write_json(str(tmp_path / "state.json"), TRICKY)
    write_json(str(tmp_path / "again.json"), read_json(str(tmp_path / "state.json")))
    assert (tmp_path / "again.json").read_bytes() == (tmp_path / "state.json").read_bytes()
    j = journal(str(tmp_path / "j.jsonl"))
    first = j.append("human:ana", "one", {"id": "S1", "value": TRICKY})
    second = j.append("agent:codex", "two", {"by": "overridden?", "n": 2.5, "ts": "kept position"})
    assert list(second) == ["ts", "by", "event", "n"] and second["by"] == "overridden?"
    with open(tmp_path / "j.jsonl", "a") as h:
        h.write('{"torn":')  # a line being written is not read
    assert j.read() == json.loads(json.dumps([first, second]))
