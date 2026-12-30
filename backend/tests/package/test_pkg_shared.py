"""The package's pure parts (stringer.logic.package) and the zip reader (stringer.package.tables)."""

from __future__ import annotations

import re
import struct
import zlib

from stringer.logic.package import (
    agrees,
    cited_ids,
    derive,
    figure_rows_from_csv,
    figure_statistics,
    figure_table,
    gate,
    infer_fields,
    markdown_to_html,
    numbers_in,
    parse_delimited,
    prints_as,
    rights_of,
    scrub,
    suggest_rights,
    to_csv,
)
from stringer.package.tables import zip_entries


def test_references_in_prose_link_to_their_entries_unknown_ones_are_marked_raw_html_is_text():
    html = markdown_to_html("# T\n\nIt rose [C1] and [C2, F3]. Q1 is open. <script>x</script>\n\n| a | b |\n|---|--:|\n| 1 | 2 [C1] |", {"link": lambda i: f"e.html#{i}" if i in ("C1", "F3", "Q1") else None})
    assert re.search(r'<a class="ref" href="e\.html#C1">C1</a>', html)
    assert re.search(r'<span class="ref unknown"[^>]*>C2</span>', html)
    assert re.search(r'href="e\.html#Q1"', html)
    assert "&lt;script&gt;" in html
    assert re.search(r'<td class="right">2 <a class="ref"', html)
    assert sorted(cited_ids("See [C1] and `[C9]` and A3.", lambda i: i == "A3")) == ["A3", "C1"]


def test_numbers_are_found_identifiers_are_not():
    ns = numbers_in("In 2023, ZCTA 00417 had 9.4% and income of $141,350, a change of −0.032 [C3]. PM2.5 and type 2.\n\n| Place | ZCTA | Rate |\n|---|---|---:|\n| North Alder | 00417 | 1.07 pp |\n\nSource: [F2]")
    assert [n["text"] for n in ns] == ["9.4%", "$141,350", "−0.032", "2", "1.07 pp"]
    assert next(n for n in ns if n["text"] == "−0.032")["value"] == -0.032
    assert ns[0]["refs"] == ["C3"]
    row = ns[-1]
    assert row["ids"] == ["00417"]
    assert row["refs"] == ["F2"]
    assert "rate" in row["words"]
    assert prints_as(-0.03166, -0.032, 3) and not prints_as(-0.0326, -0.032, 3)


def test_the_gate_lists_every_reason_and_rights_default_to_a_pointer():
    claims = [{"id": "C1", "status": "verified"}, {"id": "C2", "status": "asserted"}]
    v = gate({"piece": {"text": "x", "cited": ["C1", "C2", "C9"]}, "claims": claims, "projection": {"id": "P1"}, "figures": [{"id": "f", "sources": ["F1"]}], "rights": {"sources": {}, "figures": {}}})
    assert sorted(b["code"] for b in v["blocks"]) == ["figure-rights", "missing-claim", "not-established", "unsigned"]
    assert gate({"piece": {"text": "x", "cited": ["C1"]}, "claims": claims, "projection": None, "figures": [{"id": "f", "sources": ["F1"]}], "rights": {"sources": {}, "figures": {"f": {"rows": "withhold"}}}})["ok"] is True
    assert rights_of({"sources": {}}, "F1")["publish"] is False
    assert re.search("not cleared", rights_of({"sources": {}}, "F1")["reason"])
    assert suggest_rights({"url": "https://data.cdc.gov/x"})["redistribute"] is True
    assert suggest_rights({"url": "https://dep.wa.gov/x"})["redistribute"] is None


def test_figure_statistics_round_trip_through_the_published_csv():
    fig = {"metrics": [{"id": "x", "label": "X", "unit": "", "period": "", "digits": 1}, {"id": "y", "label": "Y", "unit": "", "period": "", "digits": 1}]}
    rows = [{"id": f"r{i}", "label": f"R, {i}", "region": "g", "values": {"x": i, "y": i * 2 if i % 3 else None}} for i in range(12)]
    t = figure_table(fig, rows)
    back = figure_rows_from_csv(fig, to_csv(t["header"], t["rows"]))
    for s in figure_statistics(fig, rows):
        assert agrees(derive(s["op"], back), s["value"]), s["id"]
    assert derive({"op": "sum", "metric": "x"}, back) == 66


def test_csv_types_scrubbing_and_zip_entries():
    assert parse_delimited('a,"b ""q""",c\n1,"2,3",\n') == [["a", 'b "q"', "c"], ["1", "2,3", ""]]
    assert [f["type"] for f in infer_fields(["z", "n", "i"], [["00417", "1.5", "3"], ["08001", "", "-4"]])] == ["string", "number", "integer"]
    assert scrub("see file:///home/someone/work/data.csv and /home/someone/x/y.json") == "see local file data.csv and y.json"
    # A one-entry zip archive, deflated, built by hand as the JavaScript test builds it.
    name = b"t.csv"
    data = b"a,b\n1,2\n"
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = c.compress(data) + c.flush()
    local = bytearray(30)
    struct.pack_into("<I", local, 0, 0x04034B50)
    struct.pack_into("<H", local, 8, 8)
    struct.pack_into("<I", local, 18, len(comp))
    struct.pack_into("<I", local, 22, len(data))
    struct.pack_into("<H", local, 26, len(name))
    central = bytearray(46)
    struct.pack_into("<I", central, 0, 0x02014B50)
    struct.pack_into("<H", central, 10, 8)
    struct.pack_into("<I", central, 20, len(comp))
    struct.pack_into("<I", central, 24, len(data))
    struct.pack_into("<H", central, 28, len(name))
    struct.pack_into("<I", central, 42, 0)
    cd_start = 30 + len(name) + len(comp)
    end = bytearray(22)
    struct.pack_into("<I", end, 0, 0x06054B50)
    struct.pack_into("<H", end, 8, 1)
    struct.pack_into("<H", end, 10, 1)
    struct.pack_into("<I", end, 12, 46 + len(name))
    struct.pack_into("<I", end, 16, cd_start)
    zipped = bytes(local) + name + comp + bytes(central) + name + bytes(end)
    [entry] = zip_entries(zipped)
    assert entry.name == "t.csv"
    assert entry.read().decode() == "a,b\n1,2\n"
