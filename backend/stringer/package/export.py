"""Multi-format publication exports from a collected package plan.

Produces ready-to-share outputs alongside the reproducible static package:

- ``markdown``  Clean Markdown with numbered footnotes, claim standings, and a source list.
- ``html``      Single-file, self-contained interactive reader article (clickable citations
                open inline evidence cards showing claim text, standing, settlement and sources;
                print-ready for PDF).
- ``cms``       Clean semantic ``<article>`` HTML snippet ready to paste into Substack, Ghost,
                WordPress or Notion (no scripts, no wrapper chrome).
- ``docx``      Valid OOXML Word document built with Python stdlib ``zipfile`` (zero extra
                dependencies), opening cleanly in Word, Google Docs and LibreOffice.
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

FORMATS: dict[str, tuple[str, str]] = {
    "markdown": ("md", "text/markdown; charset=utf-8"),
    "html": ("html", "text/html; charset=utf-8"),
    "cms": ("html", "text/html; charset=utf-8"),
    "docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "bibtex": ("bib", "application/x-bibtex; charset=utf-8"),
    "ris": ("ris", "application/x-research-info-systems; charset=utf-8"),
    "receipt": ("md", "text/markdown; charset=utf-8"),
}

CITE_RE = re.compile(r"\[([A-Z]{1,2}\d+(?:\s*,\s*[A-Z]{1,2}\d+)*)\]")


def _piece_meta(plan: dict[str, Any]) -> dict[str, Any]:
    piece = plan.get("piece") or {}
    title = str(piece.get("title") or (plan.get("notebook") or {}).get("title") or "Untitled").strip()
    body = str(piece.get("body") or piece.get("text") or "").strip()
    draft = not bool((plan.get("verdict") or {}).get("ok", True))
    return {"title": title, "body": body, "draft": draft, "kind": str(piece.get("kind") or "piece")}


def _index_evidence(plan: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    claims = {str(c.get("id")): c for c in (plan.get("claims") or []) if isinstance(c, dict) and c.get("id")}
    sources = {str(s.get("id")): s for s in (plan.get("sources") or []) if isinstance(s, dict) and s.get("id")}
    settled = {str(r.get("id") or r.get("claim")): r for r in (plan.get("settled") or []) if isinstance(r, dict) and (r.get("id") or r.get("claim"))}
    return claims, sources, settled


def _collect_footnotes(body: str, claims: dict[str, dict[str, Any]], sources: dict[str, dict[str, Any]], settled: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Assign stable 1-based footnote numbers in order of first appearance in the text."""
    order: list[str] = []
    num_of: dict[str, int] = {}
    for m in CITE_RE.finditer(body):
        for raw_id in m.group(1).split(","):
            cid = raw_id.strip()
            if cid and cid not in num_of:
                num_of[cid] = len(order) + 1
                order.append(cid)
    notes: list[dict[str, Any]] = []
    for cid in order:
        if cid in claims:
            c = claims[cid]
            st = settled.get(cid) or {}
            src_ids = [str(s) for s in (c.get("sources") or [])]
            notes.append({
                "num": num_of[cid],
                "id": cid,
                "kind": "claim",
                "text": str(c.get("text") or ""),
                "standing": str(st.get("standing") or c.get("status") or ""),
                "way": str(st.get("way") or ""),
                "by": str(st.get("by") or ""),
                "sources": [
                    {
                        "id": sid,
                        "title": str((sources.get(sid) or {}).get("title") or sid),
                        "grade": str((sources.get(sid) or {}).get("grade") or "?"),
                        "url": str((sources.get(sid) or {}).get("url") or ""),
                    }
                    for sid in src_ids
                ],
            })
        elif cid in sources:
            s = sources[cid]
            notes.append({
                "num": num_of[cid],
                "id": cid,
                "kind": "source",
                "text": str(s.get("title") or s.get("url") or cid),
                "standing": f"Grade {s.get('grade') or '?'}",
                "way": "",
                "by": "",
                "sources": [{"id": cid, "title": str(s.get("title") or cid), "grade": str(s.get("grade") or "?"), "url": str(s.get("url") or "")}],
            })
        else:
            notes.append({"num": num_of[cid], "id": cid, "kind": "ref", "text": cid, "standing": "", "way": "", "by": "", "sources": []})
    return notes, num_of


def _blocks(body: str) -> list[tuple[str, str]]:
    """Split Markdown-ish prose into simple (kind, text) blocks: h1, h2, h3, quote, p."""
    out: list[tuple[str, str]] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append(("p", " ".join(para).strip()))
            para.clear()

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if line.startswith("### "):
            flush()
            out.append(("h3", line[4:].strip()))
        elif line.startswith("## "):
            flush()
            out.append(("h2", line[3:].strip()))
        elif line.startswith("# "):
            flush()
            out.append(("h1", line[2:].strip()))
        elif line.startswith("> "):
            flush()
            out.append(("quote", line[2:].strip()))
        else:
            para.append(line)
    flush()
    return out


def _extraction_tables(plan: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan.get("extraction_tables")
    if isinstance(raw, list):
        return [t for t in raw if isinstance(t, dict) and (t.get("rows") or [])]
    root = plan.get("root")
    if isinstance(root, str) and root:
        path = os.path.join(root, "story", "tables.json")
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and isinstance(data.get("tables"), list):
                    return [t for t in data["tables"] if isinstance(t, dict) and (t.get("rows") or [])]
            except (OSError, ValueError):
                pass
    return []


def _kept_figures(plan: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    root = plan.get("root") if isinstance(plan.get("root"), str) else ""
    for fig in plan.get("figures") or []:
        if not isinstance(fig, dict):
            continue
        title = str(fig.get("title") or fig.get("id") or "Figure").strip()
        svg = str(fig.get("svg") or "")
        if not svg and root and fig.get("id"):
            svg_path = os.path.join(root, "analysis", "figures", str(fig["id"]), "chart.svg")
            if os.path.isfile(svg_path):
                try:
                    with open(svg_path, encoding="utf-8", errors="replace") as fh:
                        svg = fh.read()
                except OSError:
                    svg = ""
        caveats = [str(c) for c in (fig.get("dataset_caveats") or fig.get("caveats") or []) if c]
        out.append({"id": str(fig.get("id") or ""), "title": title, "svg": svg, "caveats": caveats})
    return out


def export_markdown(plan: dict[str, Any]) -> str:
    meta = _piece_meta(plan)
    claims, sources, settled = _index_evidence(plan)
    notes, num_of = _collect_footnotes(meta["body"], claims, sources, settled)
    tables = _extraction_tables(plan)
    figures = _kept_figures(plan)

    def sub_cite(m: re.Match[str]) -> str:
        ids = [s.strip() for s in m.group(1).split(",") if s.strip()]
        return "".join(f"[^{num_of[i]}]" for i in ids if i in num_of)

    rendered = CITE_RE.sub(sub_cite, meta["body"])
    lines: list[str] = [f"# {meta['title']}", ""]
    if meta["draft"]:
        lines += ["> **Draft preview:** one or more release checks have not cleared yet.", ""]
    if rendered:
        lines += [rendered, ""]
    if figures:
        lines += ["## Figures", ""]
        for f in figures:
            lines.append(f"### {f['title']}")
            if f["caveats"]:
                lines.append(f"*Caveats: {'; '.join(f['caveats'])}*")
            lines.append("")
    if tables:
        lines += ["## Data tables", ""]
        for t in tables:
            cols = t.get("columns") or []
            if not cols:
                continue
            lines.append(f"### {t.get('title') or t.get('id')}")
            lines.append("")
            headers = ["Source", *[str(c.get("label") or c.get("id")) for c in cols]]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
            for row in t.get("rows") or []:
                cells = row.get("cells") or {}
                vals = [str(row.get("source") or "—")]
                for c in cols:
                    v = str((cells.get(c["id"]) or {}).get("value") or "—").replace("|", "\\|")
                    vals.append(v)
                lines.append("| " + " | ".join(vals) + " |")
            lines.append("")
    if notes:
        lines += ["## Notes and evidence", ""]
        for n in notes:
            bits = [f"**{n['id']}**"]
            if n["standing"]:
                bits.append(f"({n['standing']})")
            if n["way"]:
                bits.append(f"settled by {n['way']}")
            header = " ".join(bits)
            src_str = ", ".join(f"{s['id']} [{s['grade']}]" for s in n["sources"])
            tail = f" — Sources: {src_str}" if src_str else ""
            lines.append(f"[^{n['num']}]: {header}: {n['text']}{tail}")
        lines.append("")
    if sources:
        lines += ["## Sources", ""]
        for sid, s in sorted(sources.items()):
            title = str(s.get("title") or sid)
            grade = str(s.get("grade") or "?")
            url = str(s.get("url") or "")
            entry = f"- **{sid}** (Grade {grade}) — {title}"
            if url:
                entry += f" ({url})"
            lines.append(entry)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_html_blocks(body: str, num_of: dict[str, int], *, interactive: bool) -> str:
    def replace_cites(text: str) -> str:
        parts: list[str] = []
        last = 0
        for m in CITE_RE.finditer(text):
            parts.append(html.escape(text[last : m.start()]))
            ids = [s.strip() for s in m.group(1).split(",") if s.strip()]
            for cid in ids:
                n = num_of.get(cid)
                if n is None:
                    continue
                if interactive:
                    parts.append(f'<button type="button" class="cite" data-fn="{n}" aria-label="Evidence note {n} ({html.escape(cid)})">[{n}]</button>')
                else:
                    parts.append(f'<sup><a href="#fn-{n}">[{n}]</a></sup>')
            last = m.end()
        parts.append(html.escape(text[last:]))
        return "".join(parts)

    chunks: list[str] = []
    for kind, text in _blocks(body):
        inner = replace_cites(text)
        if kind in ("h1", "h2", "h3"):
            tag = "h2" if kind == "h1" else kind
            chunks.append(f"<{tag}>{inner}</{tag}>")
        elif kind == "quote":
            chunks.append(f"<blockquote><p>{inner}</p></blockquote>")
        else:
            chunks.append(f"<p>{inner}</p>")
    return "\n".join(chunks)


def _render_html_tables(tables: list[dict[str, Any]]) -> str:
    if not tables:
        return ""
    parts: list[str] = ['<section class="appendix"><h2>Data tables</h2>']
    for t in tables:
        cols = t.get("columns") or []
        if not cols:
            continue
        parts.append(f"<h3>{html.escape(str(t.get('title') or t.get('id') or 'Table'))}</h3>")
        parts.append('<table style="width:100%;border-collapse:collapse;font-size:13px;margin:0.75rem 0 1.5rem;">')
        ths = "".join(
            f'<th style="text-align:left;border-bottom:1px solid #d4d4d8;padding:6px 8px;">{html.escape(label)}</th>'
            for label in ["Source", *[str(c.get("label") or c.get("id")) for c in cols]]
        )
        parts.append(f"<thead><tr>{ths}</tr></thead><tbody>")
        for row in t.get("rows") or []:
            cells = row.get("cells") or {}
            tds = [f'<td style="border-bottom:1px solid #e4e4e7;padding:6px 8px;font-family:monospace;">{html.escape(str(row.get("source") or "—"))}</td>']
            for c in cols:
                v = str((cells.get(c["id"]) or {}).get("value") or "—")
                tds.append(f'<td style="border-bottom:1px solid #e4e4e7;padding:6px 8px;">{html.escape(v)}</td>')
            parts.append(f"<tr>{''.join(tds)}</tr>")
        parts.append("</tbody></table>")
    parts.append("</section>")
    return "\n".join(parts)


def _render_html_figures(figures: list[dict[str, Any]], *, embed_svg: bool) -> str:
    if not figures:
        return ""
    parts: list[str] = ['<section class="appendix"><h2>Figures</h2>']
    for f in figures:
        parts.append("<figure style=\"margin:1.25rem 0;\">")
        parts.append(f"<figcaption style=\"font-weight:600;margin-bottom:0.4rem;\">{html.escape(f['title'])}</figcaption>")
        if embed_svg and f["svg"].lstrip().startswith("<svg"):
            parts.append(f'<div style="max-width:100%;overflow-x:auto;">{f["svg"]}</div>')
        if f["caveats"]:
            parts.append(f'<p class="meta">Caveats: {html.escape("; ".join(f["caveats"]))}</p>')
        parts.append("</figure>")
    parts.append("</section>")
    return "\n".join(parts)


def export_cms_html(plan: dict[str, Any]) -> str:
    meta = _piece_meta(plan)
    claims, sources, settled = _index_evidence(plan)
    notes, num_of = _collect_footnotes(meta["body"], claims, sources, settled)
    body_html = _render_html_blocks(meta["body"], num_of, interactive=False)
    tables_html = _render_html_tables(_extraction_tables(plan))
    draft_html = '<p><em>Draft preview: one or more release checks have not cleared yet.</em></p>\n' if meta["draft"] else ""

    fn_items = []
    for n in notes:
        src_links = ", ".join(
            f'<a href="{html.escape(s["url"])}">{html.escape(s["id"])}</a>' if s["url"] else html.escape(s["id"])
            for s in n["sources"]
        )
        tail = f" ({src_links})" if src_links else ""
        meta_txt = f" — {html.escape(n['standing'])}" if n["standing"] else ""
        fn_items.append(f'<li id="fn-{n["num"]}"><strong>{html.escape(n["id"])}</strong>{meta_txt}: {html.escape(n["text"])}{tail}</li>')
    fn_html = f'<section class="footnotes">\n<h2>Notes &amp; evidence</h2>\n<ol>\n{"".join(fn_items)}\n</ol>\n</section>' if fn_items else ""

    src_items = []
    for sid, s in sorted(sources.items()):
        title = html.escape(str(s.get("title") or sid))
        grade = html.escape(str(s.get("grade") or "?"))
        url = str(s.get("url") or "")
        label = f'<a href="{html.escape(url)}">{title}</a>' if url else title
        src_items.append(f"<li><strong>{html.escape(sid)}</strong> (Grade {grade}) — {label}</li>")
    src_html = f'<section class="sources">\n<h2>Sources</h2>\n<ul>\n{"".join(src_items)}\n</ul>\n</section>' if src_items else ""

    return f"<article>\n<h1>{html.escape(meta['title'])}</h1>\n{draft_html}{body_html}\n{tables_html}\n{fn_html}\n{src_html}\n</article>\n"


def export_reader_html(plan: dict[str, Any]) -> str:
    meta = _piece_meta(plan)
    claims, sources, settled = _index_evidence(plan)
    notes, num_of = _collect_footnotes(meta["body"], claims, sources, settled)
    body_html = _render_html_blocks(meta["body"], num_of, interactive=True)
    figures_section = _render_html_figures(_kept_figures(plan), embed_svg=True)
    tables_section = _render_html_tables(_extraction_tables(plan))
    notes_json = json.dumps({str(n["num"]): n for n in notes}).replace("</", "<\\/")

    draft_banner = (
        '<p class="draft-banner" role="note">Draft preview — one or more release checks have not cleared yet.</p>'
        if meta["draft"]
        else ""
    )

    fn_rows = []
    for n in notes:
        src_bits = ", ".join(
            f'<a href="{html.escape(s["url"])}" target="_blank" rel="noreferrer noopener">{html.escape(s["id"])} [{html.escape(s["grade"])}]</a>'
            if s["url"]
            else f"{html.escape(s['id'])} [{html.escape(s['grade'])}]"
            for s in n["sources"]
        )
        settled_txt = f" · settled by {html.escape(n['way'])}" if n["way"] else ""
        fn_rows.append(
            f'<li id="fn-{n["num"]}"><strong>{html.escape(n["id"])}</strong> '
            f'<span class="meta">({html.escape(n["standing"] or "recorded")}{settled_txt})</span>: '
            f'{html.escape(n["text"])}' + (f' <span class="meta">— {src_bits}</span>' if src_bits else "") + "</li>"
        )
    fn_section = f'<section class="appendix"><h2>Notes &amp; evidence</h2><ol>{"".join(fn_rows)}</ol></section>' if fn_rows else ""

    src_rows = []
    for sid, s in sorted(sources.items()):
        title = html.escape(str(s.get("title") or sid))
        grade = html.escape(str(s.get("grade") or "?"))
        url = str(s.get("url") or "")
        label = f'<a href="{html.escape(url)}" target="_blank" rel="noreferrer noopener">{title}</a>' if url else title
        src_rows.append(f"<li><strong>{html.escape(sid)}</strong> <span class=\"meta\">(Grade {grade})</span> — {label}</li>")
    src_section = f'<section class="appendix"><h2>Sources</h2><ul>{"".join(src_rows)}</ul></section>' if src_rows else ""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(meta['title'])}</title>
<style>
  :root {{ --fg: #18181b; --muted: #52525b; --bg: #fafaf9; --card: #ffffff; --border: #e4e4e7; --accent: #1d4ed8; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--fg); font: 18px/1.65 Georgia, "Times New Roman", serif; }}
  main {{ max-width: 44rem; margin: 0 auto; padding: 3rem 1.25rem 5rem; }}
  h1 {{ font-size: 2.1rem; line-height: 1.2; margin: 0 0 1rem; }}
  h2 {{ font-size: 1.3rem; line-height: 1.3; margin: 2.2rem 0 0.75rem; font-family: system-ui, -apple-system, sans-serif; }}
  h3 {{ font-size: 1.05rem; margin: 1.5rem 0 0.5rem; font-family: system-ui, -apple-system, sans-serif; }}
  blockquote {{ margin: 1.25rem 0; padding: 0.25rem 1rem; border-left: 3px solid var(--border); color: var(--muted); }}
  .draft-banner {{ font: 14px/1.4 system-ui, -apple-system, sans-serif; background: #fef3c7; border: 1px solid #f59e0b; padding: 0.65rem 0.9rem; border-radius: 6px; margin-bottom: 1.5rem; }}
  button.cite {{ font: 600 12px/1 system-ui, -apple-system, sans-serif; vertical-align: super; background: transparent; border: 1px solid var(--border); border-radius: 4px; color: var(--accent); padding: 1px 4px; margin: 0 1px; cursor: pointer; }}
  button.cite:hover, button.cite[aria-expanded="true"] {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  #evidence-card {{ position: fixed; right: 1rem; bottom: 1rem; max-width: 24rem; background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 0.9rem 1rem; box-shadow: 0 10px 30px rgba(0,0,0,0.12); font: 14px/1.45 system-ui, -apple-system, sans-serif; display: none; z-index: 50; }}
  #evidence-card.open {{ display: block; }}
  #evidence-card header {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.4rem; }}
  #evidence-card .close {{ border: 0; background: transparent; cursor: pointer; font-size: 16px; color: var(--muted); }}
  .meta {{ font: 13px/1.4 system-ui, -apple-system, sans-serif; color: var(--muted); }}
  .appendix {{ margin-top: 2.5rem; padding-top: 1.5rem; border-top: 1px solid var(--border); font: 14px/1.55 system-ui, -apple-system, sans-serif; }}
  .appendix ol, .appendix ul {{ padding-left: 1.25rem; }}
  .appendix li {{ margin-bottom: 0.5rem; }}
  a {{ color: var(--accent); }}
  @media print {{ body {{ background: #fff; font-size: 12pt; }} main {{ padding: 0; max-width: none; }} #evidence-card {{ display: none !important; }} button.cite {{ border: 0; color: inherit; padding: 0; }} }}
</style>
</head>
<body>
<main>
  <article>
    <h1>{html.escape(meta['title'])}</h1>
    {draft_banner}
    {body_html}
  </article>
  {figures_section}
  {tables_section}
  {fn_section}
  {src_section}
</main>
<aside id="evidence-card" role="dialog" aria-label="Evidence detail"></aside>
<script>
(function() {{
  var NOTES = {notes_json};
  var card = document.getElementById("evidence-card");
  function show(num) {{
    var n = NOTES[String(num)];
    if (!n) return;
    var srcs = (n.sources || []).map(function(s) {{
      var lbl = s.id + " [Grade " + s.grade + "] " + (s.title || "");
      return s.url ? '<li><a href="' + s.url + '" target="_blank" rel="noreferrer noopener">' + lbl + '</a></li>' : '<li>' + lbl + '</li>';
    }}).join("");
    card.innerHTML = '<header><strong>[' + n.num + '] ' + n.id + '</strong><button type="button" class="close" aria-label="Close">×</button></header>'
      + '<div class="meta">' + (n.standing || '') + (n.way ? ' · settled by ' + n.way : '') + '</div>'
      + '<p style="margin:0.45rem 0;">' + (n.text || '') + '</p>'
      + (srcs ? '<ul style="margin:0.4rem 0 0;padding-left:1.1rem;">' + srcs + '</ul>' : '');
    card.classList.add("open");
    card.querySelector(".close").addEventListener("click", function() {{ card.classList.remove("open"); }});
  }}
  document.addEventListener("click", function(e) {{
    var btn = e.target.closest && e.target.closest("button.cite");
    if (btn) show(btn.getAttribute("data-fn"));
  }});
}})();
</script>
</body>
</html>
"""


def _docx_p(text: str, *, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{ppr}<w:r><w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>'


def _docx_table(headers: list[str], rows: list[list[str]]) -> str:
    def row_xml(cells: list[str], *, bold: bool = False) -> str:
        tcs = []
        for cell in cells:
            rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
            tcs.append(f'<w:tc><w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(cell)}</w:t></w:r></w:p></w:tc>')
        return f"<w:tr>{''.join(tcs)}</w:tr>"

    tbl_pr = (
        "<w:tblPr><w:tblBorders>"
        '<w:top w:val="single" w:sz="4" w:color="D4D4D8"/>'
        '<w:bottom w:val="single" w:sz="4" w:color="D4D4D8"/>'
        '<w:insideH w:val="single" w:sz="4" w:color="E4E4E7"/>'
        "</w:tblBorders></w:tblPr>"
    )
    body_rows = [row_xml(headers, bold=True), *(row_xml(r) for r in rows)]
    return f"<w:tbl>{tbl_pr}{''.join(body_rows)}</w:tbl>"


def export_docx(plan: dict[str, Any]) -> bytes:
    """Build a valid OOXML .docx using Python stdlib zipfile (no third-party dependencies)."""
    meta = _piece_meta(plan)
    claims, sources, settled = _index_evidence(plan)
    notes, num_of = _collect_footnotes(meta["body"], claims, sources, settled)
    tables = _extraction_tables(plan)
    figures = _kept_figures(plan)

    def sub_cite(m: re.Match[str]) -> str:
        ids = [s.strip() for s in m.group(1).split(",") if s.strip()]
        return "".join(f"[{num_of[i]}]" for i in ids if i in num_of)

    paras: list[str] = [_docx_p(meta["title"], style="Title")]
    if meta["draft"]:
        paras.append(_docx_p("Draft preview: one or more release checks have not cleared yet."))
    for kind, text in _blocks(meta["body"]):
        rendered = CITE_RE.sub(sub_cite, text)
        if kind == "h1" or kind == "h2":
            paras.append(_docx_p(rendered, style="Heading1"))
        elif kind == "h3":
            paras.append(_docx_p(rendered, style="Heading2"))
        else:
            paras.append(_docx_p(rendered))
    if figures:
        paras.append(_docx_p("Figures", style="Heading1"))
        for f in figures:
            paras.append(_docx_p(f["title"], style="Heading2"))
            if f["caveats"]:
                paras.append(_docx_p(f"Caveats: {'; '.join(f['caveats'])}"))
    if tables:
        paras.append(_docx_p("Data tables", style="Heading1"))
        for t in tables:
            cols = t.get("columns") or []
            if not cols:
                continue
            paras.append(_docx_p(str(t.get("title") or t.get("id") or "Table"), style="Heading2"))
            headers = ["Source", *[str(c.get("label") or c.get("id")) for c in cols]]
            trows = [
                [str(row.get("source") or "—"), *[str(((row.get("cells") or {}).get(c["id"]) or {}).get("value") or "—") for c in cols]]
                for row in (t.get("rows") or [])
            ]
            paras.append(_docx_table(headers, trows))
    if notes:
        paras.append(_docx_p("Notes and evidence", style="Heading1"))
        for n in notes:
            src_str = ", ".join(f"{s['id']} (Grade {s['grade']})" for s in n["sources"])
            line = f"[{n['num']}] {n['id']}"
            if n["standing"]:
                line += f" ({n['standing']})"
            line += f": {n['text']}"
            if src_str:
                line += f" — Sources: {src_str}"
            paras.append(_docx_p(line))
    if sources:
        paras.append(_docx_p("Sources", style="Heading1"))
        for sid, s in sorted(sources.items()):
            line = f"{sid} (Grade {s.get('grade') or '?'}) — {s.get('title') or sid}"
            if s.get("url"):
                line += f" ({s['url']})"
            paras.append(_docx_p(line))

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(paras)}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:rPr><w:b/><w:sz w:val="40"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:rPr><w:b/><w:sz w:val="30"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>'
        "</w:styles>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/styles.xml", styles_xml)
    return buf.getvalue()


def export_bibtex(plan: dict[str, Any]) -> str:
    _, sources, _ = _index_evidence(plan)
    entries: list[str] = []
    for sid, s in sorted(sources.items()):
        title = str(s.get("title") or sid).replace("{", "").replace("}", "")
        url = str(s.get("url") or "")
        grade = str(s.get("grade") or "?")
        fields = [f"  title = {{{title}}}", f"  note = {{Stringer source {sid}, Grade {grade}}}"]
        if url:
            fields.append(f"  url = {{{url}}}")
        if s.get("retrieved_at") or s.get("at"):
            year = str(s.get("retrieved_at") or s.get("at"))[:4]
            if year.isdigit():
                fields.append(f"  year = {{{year}}}")
        entries.append(f"@misc{{{sid},\n" + ",\n".join(fields) + "\n}")
    return "\n\n".join(entries) + ("\n" if entries else "")


def export_ris(plan: dict[str, Any]) -> str:
    _, sources, _ = _index_evidence(plan)
    records: list[str] = []
    for sid, s in sorted(sources.items()):
        title = str(s.get("title") or sid)
        url = str(s.get("url") or "")
        grade = str(s.get("grade") or "?")
        lines = ["TY  - ELEC", f"ID  - {sid}", f"TI  - {title}", f"N1  - Stringer source {sid} (Grade {grade})"]
        if url:
            lines.append(f"UR  - {url}")
        lines.append("ER  -")
        records.append("\n".join(lines))
    return "\n\n".join(records) + ("\n" if records else "")


def export_receipt(plan: dict[str, Any]) -> str:
    """Compact embeddable verification receipt summarizing claim settlement and source custody."""
    from ..logic.custody import audit_notebook

    meta = _piece_meta(plan)
    claims, sources, settled = _index_evidence(plan)
    notes, _ = _collect_footnotes(meta["body"], claims, sources, settled)
    by_way: dict[str, int] = {}
    for n in notes:
        if n["kind"] != "claim":
            continue
        w = n["way"] or "unrecorded"
        by_way[w] = by_way.get(w, 0) + 1
    custody = audit_notebook(sources.values())["counts"]
    status = "Draft preview (release checks open)" if meta["draft"] else "Verified release"
    way_str = ", ".join(f"{v} by {k}" for k, v in sorted(by_way.items())) or "none"
    lines = [
        f"### Verification receipt — {meta['title']}",
        "",
        f"- **Status:** {status}",
        f"- **Cited claims:** {sum(by_way.values())} ({way_str})",
        f"- **Sources:** {custody['total']} ({custody['complete']} complete custody, {custody['partial']} partial, {custody['pointer_only']} pointer-only)",
        "- **Verify independently:** `stringer reproduce <package-dir>`",
        "",
    ]
    return "\n".join(lines)


def render_export(plan: dict[str, Any], fmt: str) -> tuple[bytes, str, str]:
    """Return ``(payload_bytes, media_type, extension)`` for a supported export format."""
    key = fmt.strip().lower()
    if key not in FORMATS:
        raise ValueError(f"Format must be one of: {', '.join(sorted(FORMATS))}.")
    ext, media_type = FORMATS[key]
    if key == "markdown":
        return export_markdown(plan).encode(), media_type, ext
    if key == "html":
        return export_reader_html(plan).encode(), media_type, ext
    if key == "cms":
        return export_cms_html(plan).encode(), media_type, ext
    if key == "bibtex":
        return export_bibtex(plan).encode(), media_type, ext
    if key == "ris":
        return export_ris(plan).encode(), media_type, ext
    if key == "receipt":
        return export_receipt(plan).encode(), media_type, ext
    return export_docx(plan), media_type, ext
