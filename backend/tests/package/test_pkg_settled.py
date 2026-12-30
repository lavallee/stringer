"""The method page's "How each fact was settled" (``plan["settled"]``), and ``stringer package
--how-settled``, on by default when the notebook has ``story/settlements.jsonl``."""

from __future__ import annotations

import json

from _pkg_support import ACTOR, cli, fixture, needs_flip
from stringer.package.build import build_package
from stringer.package.cli import how_settled_wanted
from stringer.package.collect import collect
from stringer.package.settled import how_settled


def test_the_flag_defaults_on():
    assert how_settled_wanted({}) is True
    assert how_settled_wanted({"how-settled": True}) is True
    assert how_settled_wanted({"no-how-settled": True}) is False


@needs_flip
def test_the_method_page_says_how_each_fact_was_settled_only_when_the_plan_carries_it(tmp_path):
    d, nb, _ = fixture(tmp_path)
    plan = collect(nb)
    build_package(plan, out=str(d / "plain"), draft=True, actor=ACTOR)
    assert "How each fact was settled" not in (d / "plain" / "method.html").read_text(), "no key, no section"
    rows = [{"act": "settle", "item": "C1", "way": "standard", "standing": "established", "rule": "number.v1", "by": "tool:stringer-standard",
             "at": "2026-11-24T01:00:00Z", "standards": {"id": "desk-default", "version": 1}}]
    plan = collect(nb)
    plan["settled"] = how_settled(plan["claims"], cited=plan["piece"]["cited"], settlements=rows)
    build_package(plan, out=str(d / "settled"), draft=True, actor=ACTOR)
    page = (d / "settled" / "method.html").read_text()
    assert '<h2 id="settled">How each fact was settled</h2>' in page
    assert "Established by standard desk-default v1, rule number.v1." in page
    assert 'href="evidence.html#C1"' in page.split('id="settled"')[1]
    # C2's status was set to verified with no verification record: the page says nothing records how.
    assert 'href="evidence.html#C2">C2</a></td><td>Not assessed</td><td>Not settled: nothing records how it was settled.' in page


@needs_flip
def test_stringer_package_adds_it_when_the_notebook_records_settlements(tmp_path):
    d, nb, _ = fixture(tmp_path)
    r = cli("package", str(nb), "--out", str(d / "none"), "--draft", env={"STRINGER_ACTOR": ACTOR})
    assert r.returncode == 0, r.stderr
    assert "How each fact was settled" not in (d / "none" / "method.html").read_text(), "no settlements file: nothing to say"
    (nb / "story" / "settlements.jsonl").write_text(json.dumps({"act": "settle", "item": "C1", "way": "standard", "standing": "established", "rule": "number.v1",
                                                                "by": "tool:stringer-standard", "at": "2026-11-24T01:00:00Z", "standards": {"id": "desk-default", "version": 1}}) + "\n")
    r = cli("package", str(nb), "--out", str(d / "on"), "--draft", env={"STRINGER_ACTOR": ACTOR})
    assert r.returncode == 0, r.stderr
    assert "How each fact was settled" in (d / "on" / "method.html").read_text()
    r = cli("package", str(nb), "--out", str(d / "off"), "--draft", "--no-how-settled", env={"STRINGER_ACTOR": ACTOR})
    assert r.returncode == 0, r.stderr
    assert "How each fact was settled" not in (d / "off" / "method.html").read_text()
