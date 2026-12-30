"""The signal desk's rules."""

import copy
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from stringer.logic import signals as S
from stringer.logic.signals import (
    against,
    can_move,
    can_triage,
    due,
    fold,
    group,
    iso_date,
    marked,
    overdue,
    today,
    validate_add,
    validate_commission,
    validate_edit,
    validate_move,
    validate_triage,
)
from stringer.logic.story import TRIAGE

_clock = 0


def row(event, detail=None, by="human:ana"):
    global _clock
    ts = datetime(2026, 11, 1, 0, 0, _clock, tzinfo=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    _clock += 1
    return {"ts": ts, "by": by, "event": event, **(detail or {})}


def test_a_signal_is_folded_from_its_rows_with_who_and_when_kept_on_each_change():
    [s] = fold(
        [
            row("signal.add", {"id": "S1", "text": "  The   tip  ", "source": {"url": "https://example.org/a"}}),
            row("signal.triage", {"id": "S1", "dimension": "novelty", "mark": "strong", "note": "Nobody has it"}, "human:ben"),
            row("signal.triage", {"id": "S1", "dimension": "novelty", "mark": "some", "note": "One trade paper has it"}),
        ]
    )
    assert s["id"] == "S1"
    assert s["text"] == "The tip"
    assert s["state"] == "observed"
    assert s["source"] == {"url": "https://example.org/a"}
    assert s["triage"]["novelty"]["mark"] == "some", "a later mark revises an earlier one"
    assert s["triage"]["novelty"]["by"] == "human:ana"
    assert len(s["history"]) == 3
    assert s["history"][1]["by"] == "human:ben", "the revised mark stays in the history"


def test_watch_route_close_and_reopen_move_a_signal_and_keep_only_the_current_outcome():
    rows = [row("signal.add", {"id": "S1", "text": "a"}), row("signal.watch", {"id": "S1", "note": "the audit is out", "until": "2026-12-01"})]
    [s] = fold(rows)
    assert s["state"] == "watching"
    assert [s["watch"]["note"], s["watch"]["until"]] == ["the audit is out", "2026-12-01"]
    rows.append(row("signal.route", {"id": "S1", "to": "the data desk", "note": "their beat"}))
    [s] = fold(rows)
    assert s["state"] == "routed"
    assert "watch" not in s
    assert s["routed"]["to"] == "the data desk"
    rows.append(row("signal.close", {"id": "S1", "reason": "already reported"}))
    [s] = fold(rows)
    assert s["state"] == "closed"
    assert s["closed"]["reason"] == "already reported"
    rows.append(row("signal.reopen", {"id": "S1", "note": "new filing"}))
    [s] = fold(rows)
    assert s["state"] == "observed"
    assert "closed" not in s
    assert [h["event"] for h in s["history"]] == ["add", "watch", "route", "close", "reopen"]


def test_rows_that_could_not_have_happened_are_kept_in_the_journal_but_do_not_change_the_present():
    signals = fold(
        [
            row("signal.triage", {"id": "S9", "dimension": "harm", "mark": "weak"}),  # no such signal
            row("signal.add", {"id": "S1", "text": "a"}),
            row("signal.add", {"id": "S1", "text": "a duplicate"}),
            row("signal.add", {"id": "S2", "text": "   "}),
            row("signal.reopen", {"id": "S1"}),  # observed cannot be reopened
            row("signal.triage", {"id": "S1", "dimension": "score", "mark": "strong"}),
            row("signal.triage", {"id": "S1", "dimension": "harm", "mark": "excellent"}),
            row("signal.commission", {"id": "S1", "notebook": "nb"}),
            row("signal.reopen", {"id": "S1"}),  # a commissioned signal stays one
            row("signal.triage", {"id": "S1", "dimension": "harm", "mark": "weak"}),
            row("signal.edit", {"id": "S1", "text": "rewritten"}),
            "not a row",
            None,
        ]
    )
    assert len(signals) == 1
    [s] = signals
    assert s["text"] == "a"
    assert s["state"] == "commissioned"
    assert s["notebook"] == "nb"
    assert s["triage"] == {}


def test_edits_change_the_text_and_source_and_a_null_source_removes_it():
    [s] = fold([row("signal.add", {"id": "S1", "text": "a", "source": {"note": "a caller"}}), row("signal.edit", {"id": "S1", "text": "b"})])
    assert s["text"] == "b"
    assert s["source"]["note"] == "a caller"
    [s] = fold([row("signal.add", {"id": "S1", "text": "a", "source": {"note": "a caller"}}), row("signal.edit", {"id": "S1", "source": None})])
    assert "source" not in s


def test_the_moves_allowed_from_each_state():
    def at(state):
        return {"state": state}

    assert can_move(at("observed"), "watch")
    assert can_move(at("watching"), "watch"), "a watch can be revised"
    assert can_move(at("routed"), "close")
    assert not can_move(at("closed"), "watch"), "a closed signal is reopened first"
    assert can_move(at("closed"), "reopen")
    assert not can_move(at("observed"), "reopen")
    assert not can_move(at("commissioned"), "reopen")
    assert not can_move(at("closed"), "commission")
    assert not can_move(None, "watch")
    assert not can_move(at("observed"), "promote")
    assert can_triage(at("closed"))
    assert not can_triage(at("commissioned"))


def refuses(fn, pattern=None, status=400):
    with pytest.raises(S.SignalRefusal) as err:
        fn()
    assert err.value.status == status
    if pattern:
        assert re.search(pattern, str(err.value)), str(err.value)


def test_validation_cleans_what_it_accepts_and_refuses_with_a_reason():
    assert validate_add({"text": " x ", "source": {"url": "https://e.org/x", "note": ""}}) == {"text": "x", "source": {"url": "https://e.org/x"}}
    assert validate_add({"text": "x", "url": "http://e.org", "source_note": "from a reader"}) == {"text": "x", "source": {"url": "http://e.org", "note": "from a reader"}}
    assert validate_add({"text": "x", "source": "a reader email"}) == {"text": "x", "source": {"note": "a reader email"}}
    assert validate_add({"text": "x", "source": "https://e.org"}) == {"text": "x", "source": {"url": "https://e.org"}}
    assert validate_add({"text": "x"}) == {"text": "x"}
    refuses(lambda: validate_add({"text": "  "}), "Say what")
    refuses(lambda: validate_add({"text": "x", "source": {"url": "javascript:alert(1)"}}), "web address")
    refuses(lambda: validate_add({"text": "x" * 4001}), "4,000")
    assert validate_edit({"source": {}}) == {"source": None}
    refuses(lambda: validate_edit({}), "Nothing")
    refuses(lambda: validate_edit({"text": ""}), "blank")

    assert validate_triage({"dimension": "harm", "mark": "weak"}) == {"dimension": "harm", "mark": "weak", "note": ""}
    refuses(lambda: validate_triage({"dimension": "total", "mark": "weak"}), "Unknown triage dimension")
    refuses(lambda: validate_triage({"dimension": "harm", "mark": 5}), "A mark is one of")

    assert validate_move("watch", {"note": "when the audit lands", "until": "2026-12-01"}) == {"note": "when the audit lands", "until": "2026-12-01"}
    assert validate_move("watch", {"note": "when it happens"}) == {"note": "when it happens"}
    refuses(lambda: validate_move("watch", {"until": "2026-12-01"}), "look again")
    refuses(lambda: validate_move("watch", {"note": "x", "until": "2026-02-30"}), "YYYY-MM-DD")
    refuses(lambda: validate_move("route", {}), "who or where")
    refuses(lambda: validate_move("close", {"reason": " "}), "reason")
    assert validate_move("reopen", {}) == {"note": ""}
    refuses(lambda: validate_move("promote", {}), "Unknown move")


def test_a_commission_needs_its_four_statements_the_three_lists_are_optional_and_take_lines_or_arrays():
    full = {"question": "Did it?", "reader_change": "r", "smallest_answer": "s", "answer_standard": "a", "rivals": "one\n\n two ", "stop_when": ["x", ""]}
    assert validate_commission(full) == {
        "question": "Did it?",
        "reader_change": "r",
        "smallest_answer": "s",
        "answer_standard": "a",
        "rivals": ["one", "two"],
        "stop_when": ["x"],
        "reopen_when": [],
    }
    for field in ["question", "reader_change", "smallest_answer", "answer_standard"]:
        refuses(lambda field=field: validate_commission({**full, field: ""}), "needs")
    refuses(lambda: validate_commission({**full, "question": "q" * 401}), "one sentence")


def test_dates_and_the_look_again_calendar():
    assert iso_date("2026-11-22") == "2026-11-22"
    assert iso_date("2026-13-01") is None
    assert iso_date("22/11/2026") is None
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", today())
    # 23:59 on 5 January, local time (the JS test builds it with the local-time Date constructor)
    local = time.mktime((2026, 1, 5, 23, 59, 0, 0, 0, -1)) * 1000
    assert today(local) == "2026-01-05"

    def watched(until=None):
        return {"state": "watching", "watch": {"note": "n", **({"until": until} if until else {})}}

    assert overdue(watched("2026-11-21"), "2026-11-22")
    assert not overdue(watched("2026-11-22"), "2026-11-22"), "due today is not yet overdue"
    assert due(watched("2026-11-22"), "2026-11-22")
    assert not overdue(watched(), "2026-11-22"), "an undated watch is never overdue"
    assert not overdue({"state": "closed", "watch": {"until": "2020-01-01"}}, "2026-11-22")


def test_the_desk_list_is_grouped_by_state_watched_signals_soonest_first_and_undated_last():
    rows = [
        row("signal.add", {"id": "S1", "text": "a"}),
        row("signal.add", {"id": "S2", "text": "b"}),
        row("signal.add", {"id": "S3", "text": "c"}),
        row("signal.add", {"id": "S4", "text": "d"}),
        row("signal.add", {"id": "S5", "text": "e"}),
        row("signal.add", {"id": "S6", "text": "f"}),
        row("signal.watch", {"id": "S2", "note": "later", "until": "2026-12-30"}),
        row("signal.watch", {"id": "S3", "note": "undated"}),
        row("signal.watch", {"id": "S4", "note": "past", "until": "2026-11-01"}),
        row("signal.close", {"id": "S5", "reason": "no"}),
        row("signal.route", {"id": "S6", "to": "metro"}),
    ]
    g = group(fold(rows), "2026-11-22")
    ids = lambda key: [s["id"] for s in g[key]]  # noqa: E731
    assert ids("observed") == ["S1"]
    assert ids("watching") == ["S4", "S2", "S3"]
    assert ids("overdue") == ["S4"]
    assert ids("routed") == ["S6"]
    assert ids("closed") == ["S5"]
    assert g["commissioned"] == []


def test_triage_is_a_count_of_dimensions_marked_never_a_score():
    s = {"triage": {"harm": {"mark": "weak"}, "novelty": {"mark": "unknown"}, "timing": {"mark": "strong"}}}
    assert marked(s) == 2
    assert marked({}) == 0
    # The module offers no way to total or rank marks; keep it so.
    source = Path(S.__file__).read_text(encoding="utf-8")
    assert not re.search(r"\b(score|average|mean|weight)\s*[(=:]", source, re.IGNORECASE)
    assert len(TRIAGE) == 8


def test_where_a_pursuit_stands_against_its_commission_is_read_from_the_snapshot_not_guessed():
    commission = {"question": "Did the city replace the pipes?"}
    snap = {
        "questions": [
            {"id": "Q1", "text": "Did the city replace the pipes?", "status": "open"},
            {"id": "Q2", "text": "Who paid?", "status": "answered"},
            {"id": "Q3", "text": "When?", "status": "open"},
        ],
        "claims": [{"status": "verified"}, {"status": "supported"}, {"status": "verified"}],
        "sources": [{}, {}],
    }
    assert against(commission, snap) == {
        "question": {"id": "Q1", "status": "open"},
        "open": ["Q1", "Q3"],
        "answered": ["Q2"],
        "questions": 3,
        "verified": 2,
        "claims": 3,
        "sources": 2,
    }
    assert against(None, snap) is None
    assert against(commission, None) is None
    assert against({"question": "Something else"}, {"questions": [], "claims": []})["question"] is None


# ---- properties the rules rely on ---------------------------------------


def test_the_functions_do_not_change_what_they_are_given():
    rows = [
        row("signal.add", {"id": "S1", "text": " a ", "source": {"url": "https://e.org"}}),
        row("signal.watch", {"id": "S1", "note": "n", "until": "2026-12-01"}),
        row("signal.triage", {"id": "S1", "dimension": "harm", "mark": "weak"}),
        row("signal.edit", {"id": "S1", "source": None}),
    ]
    before = copy.deepcopy(rows)
    signals = fold(rows)
    assert rows == before
    snapshot = copy.deepcopy(signals)
    group(signals, "2026-11-22")
    assert signals == snapshot


def test_the_local_calendar_day_follows_the_time_zone():
    old = __import__("os").environ.get("TZ")
    try:
        for tz, expected in [("UTC", "2026-01-05"), ("America/New_York", "2026-01-04"), ("Pacific/Auckland", "2026-01-05")]:
            __import__("os").environ["TZ"] = tz
            time.tzset()
            assert today("2026-01-05T04:59:59.999Z") == expected
    finally:
        if old is None:
            __import__("os").environ.pop("TZ", None)
        else:
            __import__("os").environ["TZ"] = old
        time.tzset()
