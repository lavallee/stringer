"""The package's pages. Each is one self-contained HTML file:
inline CSS, no scripts, no requests to anywhere, readable on a phone and on paper. Links between
pages are relative so the directory works from any host or straight from the disk.
"""

from __future__ import annotations

import re
from typing import Any

from ..logic.package import escape_html as esc
from ._js import UNDEF, S, nullish, truthy

CSS = """
:root{--ink:#1b2630;--ink2:#56616b;--rule:#d9d5cc;--wash:#f4f1ea;--paper:#fffefb;--bank:#1d5f5a;--bankw:#e3f0ed;--query:#8a5a00;--queryw:#fbf0d9;--strike:#9b2f2f;--strikew:#f8e4e1}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:18px/1.6 Charter,"Bitstream Charter","Sitka Text",Cambria,Georgia,serif}
main{max-width:42rem;margin:0 auto;padding:1.25rem 1.1rem 4rem}
nav.top{font:14px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;border-bottom:1px solid var(--rule);background:var(--wash)}
nav.top div{max-width:42rem;margin:0 auto;padding:.55rem 1.1rem;display:flex;flex-wrap:wrap;gap:.25rem 1rem}
nav.top a{color:var(--ink);text-decoration:none}
nav.top a[aria-current]{font-weight:700;text-decoration:underline;text-underline-offset:3px}
h1{font-size:2rem;line-height:1.15;margin:1.2rem 0 .6rem;letter-spacing:-.01em}
h2{font-size:1.35rem;line-height:1.25;margin:2.2rem 0 .5rem}
h3{font-size:1.08rem;margin:1.6rem 0 .4rem}
p,li{hyphens:auto;overflow-wrap:break-word}
a{color:var(--bank)}
.sans,table,.meta,.banner,.chip,figcaption,dl{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.meta{color:var(--ink2);font-size:14px}
.banner{border:2px solid var(--query);background:var(--queryw);padding:.7rem .9rem;margin:1rem 0;font-size:15px;line-height:1.45}
.banner.stop{border-color:var(--strike);background:var(--strikew)}
.banner strong{display:block;font-size:16px;margin-bottom:.2rem}
.table{overflow-x:auto;margin:1rem 0;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;font-size:14px;line-height:1.4;min-width:100%}
th,td{border-bottom:1px solid var(--rule);padding:.35rem .5rem;text-align:left;vertical-align:top}
th{background:var(--wash);font-weight:600}
td.right,th.right{text-align:right;font-variant-numeric:tabular-nums}
td.center,th.center{text-align:center}
code{font:.85em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--wash);padding:.05em .3em;border-radius:3px;overflow-wrap:anywhere}
pre{overflow-x:auto;background:var(--wash);padding:.6rem;font-size:14px}
blockquote{margin:1rem 0;padding-left:1rem;border-left:3px solid var(--rule);color:var(--ink2)}
a.ref,span.ref{font:600 .72em/1 system-ui,-apple-system,sans-serif;text-decoration:none;border:1px solid var(--rule);border-radius:3px;padding:.12em .3em;background:var(--wash);color:var(--ink);white-space:nowrap;vertical-align:.12em}
a.ref:hover{border-color:var(--bank)}
span.ref.unknown{border-style:dashed;color:var(--strike)}
.chip{display:inline-block;font-size:12px;font-weight:600;border-radius:3px;padding:.1em .4em;border:1px solid var(--rule);background:var(--wash);white-space:nowrap}
.chip.ok{border-color:var(--bank);background:var(--bankw);color:var(--bank)}
.chip.warn{border-color:var(--query);background:var(--queryw);color:var(--query)}
.chip.bad{border-color:var(--strike);background:var(--strikew);color:var(--strike)}
.entry{border-top:1px solid var(--rule);padding:.8rem 0;scroll-margin-top:1rem}
.entry:target{background:var(--queryw);box-shadow:0 0 0 .5rem var(--queryw)}
.entry h3{margin:0 0 .3rem;font-size:1rem}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.15rem .8rem;font-size:14px;margin:.4rem 0}
dt{color:var(--ink2)}dd{margin:0;overflow-wrap:anywhere}
figure{margin:1.5rem 0}
figure img{max-width:100%;height:auto;border:1px solid var(--rule);background:#fbfaf7}
figcaption{font-size:14px;color:var(--ink2);margin-top:.4rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:1rem}
.hash{font:12px ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere;color:var(--ink2)}
footer{margin-top:3rem;border-top:1px solid var(--rule);padding-top:.8rem}
@media (max-width:600px){body{font-size:17px}h1{font-size:1.6rem}dl{grid-template-columns:1fr}dt{margin-top:.3rem}}
@media print{nav.top{display:none}body{font-size:11pt;background:#fff}main{max-width:none;padding:0}a{color:inherit}a.ref{border:none;padding:0;background:none}.entry:target{background:none;box-shadow:none}figure,table,.entry{break-inside:avoid}h2,h3{break-after:avoid}.table{overflow:visible}}
"""

PAGES = [
    ("index.html", "The story"),
    ("evidence.html", "Evidence"),
    ("data.html", "Data"),
    ("derivations.html", "Numbers"),
    ("method.html", "How it was reported"),
]


def page(*, title: Any, current: str, body: str, banners: list[dict[str, Any]] | None = None, release: dict[str, Any], depth: int = 0) -> str:
    """One page of the package. ``depth`` is how many directories below the package root it sits."""
    up = "../" * depth
    current_attr = ' aria-current="page"'
    nav = "".join(f'<a href="{up}{href}"{current_attr if href == current else ""}>{esc(label)}</a>' for href, label in PAGES)
    preview = " · preview, not a release" if release.get("kind") == "preview" else ""
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="referrer" content="no-referrer">\n'
        f"<title>{esc(title)}</title>\n"
        f"<style>{CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        f'<nav class="top" aria-label="Package"><div>{nav}</div></nav>\n'
        "<main>\n"
        f"{chr(10).join(banner(b) for b in (banners or []))}\n"
        f"{body}\n"
        f'<footer class="meta">Release {esc(release.get("id"))} · {esc(release.get("date"))}{preview} · <a href="{up}package.json">manifest</a> · <a href="{up}corrections.jsonl">corrections</a> · Check this package with <code>stringer reproduce &lt;this directory&gt;</code>.</footer>\n'
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


def banner(b: dict[str, Any]) -> str:
    inner = b["html"] if not nullish(b.get("html", UNDEF)) else esc(b.get("text") if not nullish(b.get("text", UNDEF)) else "")
    return f'<div class="banner{" stop" if b.get("stop") else ""}" role="note"><strong>{esc(b.get("title"))}</strong>{inner}</div>'


def list_(items: list[str]) -> str:
    return f"<ul>{''.join(f'<li>{x}</li>' for x in items)}</ul>" if items else ""


def dl(pairs: list[tuple[str, Any]]) -> str:
    return f"<dl>{''.join(f'<dt>{esc(k)}</dt><dd>{S(v)}</dd>' for k, v in pairs if not nullish(v) and v != '')}</dl>"


def chip(text: Any, tone: str = "") -> str:
    return f'<span class="chip {tone}">{esc(text)}</span>'


def table(head: list[str], rows: list[list[Any]], align: list[Any] | None = None) -> str:
    align = align or []

    def a(k: int) -> str:
        return f' class="{align[k]}"' if k < len(align) and align[k] else ""

    th = "".join(f"<th{a(k)}>{esc(h)}</th>" for k, h in enumerate(head))
    tb = "".join("<tr>" + "".join(f"<td{a(k)}>{S(c)}</td>" for k, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="table"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>'


_WHEN = re.compile(r"(:[0-9][0-9])(\.[0-9]+)?Z\Z")


def when(iso: Any) -> str:
    """A timestamp as people read it: "2026-11-22 12:00:00 UTC"."""
    if not truthy(iso):
        return ""
    return esc(_WHEN.sub(r"\1 UTC", S(iso).replace("T", " ", 1), count=1))


def link(href: Any, text: Any) -> str:
    return f'<a href="{esc(href)}">{esc(text)}</a>'
