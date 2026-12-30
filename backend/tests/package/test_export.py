"""Tests for multi-format publication exports (Markdown, Interactive Reader HTML, CMS HTML, DOCX)."""
from __future__ import annotations

import io
import zipfile

import pytest
from stringer.package.export import render_export


def _sample_plan(*, ok: bool = True) -> dict:
    return {
        "notebook": {"title": "Lead Pipe Replacement"},
        "piece": {
            "title": "Lead Pipes: Where the Money Went",
            "kind": "draft",
            "body": "The city replaced 420 pipes in Q3 [C1].\n\n## Next steps\n\n> Residents waited two years.\n\nOfficials promised a full audit [C2].",
        },
        "verdict": {"ok": ok, "blocks": [] if ok else [{"text": "Unverified claim"}]},
        "claims": [
            {"id": "C1", "text": "420 lead pipes were replaced in Q3.", "status": "verified", "sources": ["A1"]},
            {"id": "C2", "text": "Officials promised a full audit.", "status": "asserted", "sources": ["A2"]},
        ],
        "sources": [
            {"id": "A1", "title": "Q3 Public Works Ledger", "grade": "A", "url": "https://city.example/q3.pdf"},
            {"id": "A2", "title": "Council Hearing Minutes", "grade": "B", "url": "https://city.example/minutes"},
        ],
        "settled": [
            {"id": "C1", "standing": "established", "way": "standard", "by": "tool:stringer-standard"},
            {"id": "C2", "standing": "probable", "way": "exception", "by": ""},
        ],
    }


def test_export_markdown_formats_footnotes_and_sources() -> None:
    data, media, ext = render_export(_sample_plan(ok=True), "markdown")
    assert ext == "md"
    assert "text/markdown" in media
    text = data.decode()
    assert "# Lead Pipes: Where the Money Went" in text
    assert "420 pipes in Q3 [^1]." in text
    assert "[^1]: **C1** (established) settled by standard: 420 lead pipes were replaced in Q3. — Sources: A1 [A]" in text
    assert "## Sources" in text
    assert "Q3 Public Works Ledger" in text


def test_export_reader_html_has_interactive_citations_and_draft_banner() -> None:
    data, media, ext = render_export(_sample_plan(ok=False), "html")
    assert ext == "html"
    assert "text/html" in media
    text = data.decode()
    assert "<!doctype html>" in text
    assert "Draft preview" in text
    assert 'data-fn="1"' in text
    assert "Q3 Public Works Ledger" in text
    assert "@media print" in text


def test_export_cms_html_is_clean_article_without_scripts() -> None:
    data, _, _ = render_export(_sample_plan(ok=True), "cms")
    text = data.decode()
    assert text.startswith("<article>")
    assert "<script" not in text
    assert 'href="#fn-1"' in text
    assert 'id="fn-1"' in text


def test_export_docx_is_valid_ooxml_zip() -> None:
    data, media, ext = render_export(_sample_plan(ok=True), "docx")
    assert ext == "docx"
    assert "wordprocessingml" in media
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml"}.issubset(names)
        doc_xml = zf.read("word/document.xml").decode()
        assert "Lead Pipes: Where the Money Went" in doc_xml
        assert "420 pipes in Q3 [1]." in doc_xml
        assert "Q3 Public Works Ledger" in doc_xml


def test_export_rejects_unknown_format() -> None:
    with pytest.raises(ValueError, match="Format must be one of"):
        render_export(_sample_plan(), "epub")


def test_export_embeds_tables_figures_and_supports_bibtex_and_ris() -> None:
    plan = _sample_plan(ok=True)
    plan["extraction_tables"] = [{
        "id": "TB1",
        "title": "District totals",
        "columns": [{"id": "district", "label": "District"}],
        "rows": [{"id": "TR1", "source": "A1", "cells": {"district": {"value": "Northside"}}}],
    }]
    plan["figures"] = [{
        "id": "fig-1",
        "title": "Quarterly pipe replacements",
        "svg": '<svg viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
        "dataset_caveats": ["Excludes private service lines"],
    }]

    md_text = render_export(plan, "markdown")[0].decode()
    assert "## Data tables" in md_text
    assert "| Source | District |" in md_text
    assert "Excludes private service lines" in md_text

    html_text = render_export(plan, "html")[0].decode()
    assert "<svg viewBox=" in html_text
    assert "District totals" in html_text

    bib_data, _, bib_ext = render_export(plan, "bibtex")
    assert bib_ext == "bib"
    assert "@misc{A1," in bib_data.decode()

    ris_data, _, ris_ext = render_export(plan, "ris")
    assert ris_ext == "ris"
    assert "TY  - ELEC" in ris_data.decode()
    assert "ID  - A1" in ris_data.decode()

    docx_data, _, _ = render_export(plan, "docx")
    with zipfile.ZipFile(io.BytesIO(docx_data), "r") as zf:
        doc_xml = zf.read("word/document.xml").decode()
        assert "<w:tbl>" in doc_xml
        assert "Northside" in doc_xml

    receipt_data, _, receipt_ext = render_export(plan, "receipt")
    assert receipt_ext == "md"
    receipt_text = receipt_data.decode()
    assert "Verification receipt" in receipt_text
    assert "stringer reproduce" in receipt_text
