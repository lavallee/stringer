"""How to show a table: the pure half. The route tests are with the figures feature."""

import json

import pytest
from stringer.logic.figures import caveats_from, chart_id, normalize_spec, show_args, split_command, view_reference, vizier_command, where_args
from stringer.logic.js_compat import JSError


def test_a_configured_command_splits_into_argv_without_a_shell():
    assert split_command('uv run --project "/a b/c" vizier') == ["uv", "run", "--project", "/a b/c", "vizier"]
    assert split_command("x ''") == ["x", ""]
    assert vizier_command({}) == ["vizier"]
    assert vizier_command({"STRINGER_VIZIER": "  "}) == ["vizier"]


def test_both_shapes_of_a_show_spec_read_the_same_with_local_paths_dropped():
    full = normalize_spec({"schema": "vizier/show-spec/v1", "chosen": 2, "source": {"path": "/home/x/t.csv", "name": "t", "rows": 2}, "options": [{"rank": 2, "form": "bar-chart", "files": {"svg": "02-bar.svg"}}, {"rank": 1, "form": "sentence", "text": "A is 41.", "files": {"text": "../01.txt"}}]})
    assert full["chosen"] == 2
    assert [o["rank"] for o in full["options"]] == [1, 2]
    assert full["options"][0]["rendered"] is False  # a path in a file name is refused
    assert full["options"][0]["is_chart"] is False
    assert "/home/x" not in json.dumps(full)
    light = normalize_spec({"schema": "vizier/show-spec/v1", "chosen": {"rank": 1, "form": "sentence", "text": "A."}, "alternatives": [{"rank": 2, "form": "bar-chart", "drawable": True}]})
    assert [o["form"] for o in light["options"]] == ["sentence", "bar-chart"]
    with pytest.raises(JSError, match="not a show spec"):
        normalize_spec({"schema": "other/v1", "options": []})


def test_show_arguments_are_checked_against_the_table_and_never_read_as_flags():
    assert show_args({"for": "-rm everything", "x": "a", "y": "b,c", "top": 2}, ["a", "b", "c"]) == ["--for=-rm everything", "--x=a", "--y=b,c", "--top=2"]
    with pytest.raises(JSError, match='no column "nope"'):
        show_args({"x": "nope"}, ["a"])
    with pytest.raises(JSError, match="between 1 and"):
        show_args({"top": 99}, ["a"])
    with pytest.raises(JSError, match='no column "z"'):
        where_args([{"column": "z", "value": "1"}], ["a"])
    assert where_args(["a=x=y"], ["a"]) == [{"column": "a", "value": "x=y"}]
    assert caveats_from({"issues": [{"title": "T", "misuse": "M"}, {"nothing": 1}]}) == [{"effect": "T", "misuse": "M", "instead": ""}]
    assert chart_id("Rates, by area!", "bar", ["rates-by-area"]) == "rates-by-area-2"
    assert chart_id("", "bar-chart", []) == "bar-chart"
    assert chart_id("2025 rates", "bar", []) == "chart-2025-rates"
    assert view_reference({"table": "t", "view": None}) == "[seen in Visuals, Look at the data: table t]"
