"""Static renderings of a notebook figure.

A choropleth per measure from the projected paths the figure already holds, and a scatterplot of
the first two measures, for a package that must be read without JavaScript. The output is
deterministic, so ``reproduce`` can render the published rows again and compare the bytes; every
coordinate is printed as JavaScript prints the same double.

| JavaScript      | Python          |
|-----------------|-----------------|
| ``fmt``         | ``fmt``         |
| ``choropleth``  | ``choropleth``  |
| ``scatterplot`` | ``scatterplot`` |
| ``renderFigure``| ``render_figure``|
"""

from __future__ import annotations

import math
from typing import Any

from ..logic import js_compat as js
from ..logic.figure_stats import bin as bin_of
from ..logic.figure_stats import quantiles
from ..logic.js_compat import UNDEF, is_finite, is_integer, num, num_str, prop, to_number
from ..logic.package import escape_html as esc
from ._js import S, fmt, js_round, precision, truthy

__all__ = ["fmt", "choropleth", "scatterplot", "render_figure"]

RAMPS = [
    ["#e8f1ef", "#b9d8d2", "#7fb7ae", "#3f8f86", "#1d5f5a"],
    ["#f2ece4", "#e1c9ab", "#c99b6c", "#a06a3c", "#6b4120"],
    ["#ece9f2", "#cbc1dc", "#a593c2", "#7a64a0", "#4e3b70"],
]
BLANK = "#e4e2dc"
INK = "#1b2630"
MUTED = "#5c6670"
FONT = "font-family='system-ui, -apple-system, Segoe UI, Roboto, sans-serif'"


def _at(xs: list[Any], i: int) -> Any:
    if i < 0:
        i += len(xs)
    return xs[i] if 0 <= i < len(xs) else UNDEF


def _value(r: Any, k: Any) -> Any:
    return prop(prop(r, "values"), k)


def choropleth(figure: Any, rows: list[Any], metric: Any, ramp_index: int = 0) -> str:
    """One map per measure, coloured by the measure's quintiles across all areas with a value."""
    ramp = RAMPS[ramp_index % len(RAMPS)]
    mid = prop(metric, "id")
    digits = prop(metric, "digits")
    unit = prop(metric, "unit")
    values = [_value(r, mid) for r in rows]
    breaks = quantiles(values, [0.2, 0.4, 0.6, 0.8])
    W = prop(figure, "width")
    H = prop(figure, "height")
    pad = 8
    legend_h = 22 + 5 * 16 + 14
    total = H + pad * 2 + legend_h + 34
    paths = []
    for r in rows:
        if not truthy(prop(r, "path")):
            continue
        k = bin_of(_value(r, mid), breaks)
        tip = f"{S(prop(r, 'label'))} · {S(prop(r, 'id'))}: {fmt(_value(r, mid), digits)} {S(unit)}"
        paths.append(f'<path d="{esc(prop(r, "path"))}" fill="{BLANK if k < 0 else ramp[k]}" fill-rule="evenodd" stroke="#fff" stroke-width="0.35"><title>{esc(tip)}</title></path>')
    labels = [f"up to {fmt(_at(breaks, 0), digits)}"]
    for k, b in enumerate(breaks[:-1]):
        labels.append(f"{fmt(b, digits)} to {fmt(_at(breaks, k + 1), digits)}")
    labels.append(f"over {fmt(_at(breaks, -1), digits)}")
    top = H + pad * 2 + 34
    legend = "".join(
        f'<rect x="{pad}" y="{S(top + 20 + k * 16)}" width="12" height="12" fill="{S(ramp[k]) if k < len(ramp) else "undefined"}"/><text x="{pad + 18}" y="{S(top + 30 + k * 16)}" font-size="11" fill="{INK}">{esc(label)} {esc(unit)}</text>'
        for k, label in enumerate(labels)
    )
    with_value = sum(1 for v in values if is_finite(v))
    sub = S(prop(metric, "period")) + " · " + S(unit)
    body = (
        _title(pad, 16, prop(metric, "label"), sub)
        + f'<g transform="translate({pad},{pad + 34})">{"".join(paths)}</g>'
        + f'<text x="{pad}" y="{S(top + 10)}" font-size="11" fill="{MUTED}">Quintiles of {with_value} areas with a value</text>{legend}'
        + f'<rect x="{pad}" y="{S(top + 20 + 5 * 16)}" width="12" height="12" fill="{BLANK}"/><text x="{pad + 18}" y="{S(top + 30 + 5 * 16)}" font-size="11" fill="{INK}">No value</text>'
    )
    return _svg(W + pad * 2, total, body, f"{S(prop(metric, 'label'))} by {S(prop(figure, 'geography'))}")


def scatterplot(figure: Any, rows: list[Any], x: Any, y: Any, stats: Any = None) -> str:
    """The first two measures against each other, one dot per area with both values."""
    stats = {} if stats is None else stats
    W = 560
    H = 420
    ml, mr, mt, mb = 62, 16, 52, 56
    xid, yid = prop(x, "id"), prop(y, "id")
    pairs = [r for r in rows if is_finite(_value(r, xid)) and is_finite(_value(r, yid))]
    xs = [num(_value(r, xid)) for r in pairs]
    ys = [num(_value(r, yid)) for r in pairs]
    x0, x1 = _extent(xs)
    y0, y1 = _extent(ys)
    dx = _or1(x1 - x0)
    dy = _or1(y1 - y0)

    def px(v: float) -> float:
        return ml + ((v - x0) / dx) * (W - ml - mr)

    def py(v: float) -> float:
        return H - mb - ((v - y0) / dy) * (H - mt - mb)

    xt = "".join(
        f'<line x1="{S(_r1(px(t)))}" x2="{S(_r1(px(t)))}" y1="{mt}" y2="{H - mb}" stroke="#e6e3dc"/><text x="{S(_r1(px(t)))}" y="{H - mb + 16}" font-size="11" text-anchor="middle" fill="{MUTED}">{esc(fmt(t, _decimals(t)))}</text>'
        for t in _nice_ticks(x0, x1, 5)
    )
    yt = "".join(
        f'<line x1="{ml}" x2="{W - mr}" y1="{S(_r1(py(t)))}" y2="{S(_r1(py(t)))}" stroke="#e6e3dc"/><text x="{ml - 6}" y="{S(_r1(py(t)) + 4)}" font-size="11" text-anchor="end" fill="{MUTED}">{esc(fmt(t, _decimals(t)))}</text>'
        for t in _nice_ticks(y0, y1, 5)
    )
    xl, yl = S(prop(x, "label")), S(prop(y, "label"))
    xu, yu = S(prop(x, "unit")), S(prop(y, "unit"))
    xd, yd = prop(x, "digits"), prop(y, "digits")
    dots = []
    for r in pairs:
        vx, vy = num(_value(r, xid)), num(_value(r, yid))
        tip = S(prop(r, "label")) + " · " + S(prop(r, "id")) + ": " + fmt(vx, xd) + " " + xu + ", " + fmt(vy, yd) + " " + yu
        dots.append(f'<circle cx="{S(_r1(px(vx)))}" cy="{S(_r1(py(vy)))}" r="2.6" fill="#286e78" fill-opacity="0.62"><title>{esc(tip)}</title></circle>')
    spearman = prop(stats, "spearman") if isinstance(stats, dict) else UNDEF
    note = f"{len(pairs)} areas with both values" + (" · Spearman ρ = " + fmt(spearman, 3) if is_finite(spearman) else "")
    body = (
        _title(8, 16, yl + " against " + xl, note)
        + xt
        + yt
        + f'<rect x="{ml}" y="{mt}" width="{W - ml - mr}" height="{H - mt - mb}" fill="none" stroke="#c9c5bb"/>'
        + "".join(dots)
        + f'<text x="{S((ml + W - mr) / 2)}" y="{H - 14}" font-size="12" text-anchor="middle" fill="{INK}">{esc(xl + " (" + xu + ")")}</text>'
        + f'<text transform="translate(14,{S((mt + H - mb) / 2)}) rotate(-90)" font-size="12" text-anchor="middle" fill="{INK}">{esc(yl + " (" + yu + ")")}</text>'
    )
    return _svg(W, H, body, f"{yl} against {xl}, {S(prop(figure, 'geography'))}")


def render_figure(figure: Any, rows: list[Any], stats: Any = None) -> dict[str, str]:
    """Every rendering a figure gets: name → SVG text."""
    out: dict[str, str] = {}
    metrics = prop(figure, "metrics")
    metrics = metrics if isinstance(metrics, list) else []
    geographic = any(truthy(prop(r, "path")) for r in rows) and to_number(prop(figure, "width")) > 0 and to_number(prop(figure, "height")) > 0
    if geographic:
        for k, m in enumerate(metrics):
            out[f"map-{S(prop(m, 'id'))}.svg"] = choropleth(figure, rows, m, k)
    if len(metrics) >= 2:
        out["scatter.svg"] = scatterplot(figure, rows, metrics[0], metrics[1], stats)
    return out


def _svg(w: Any, h: Any, body: str, label: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S(w)} {S(h)}" width="{S(w)}" height="{S(h)}" role="img" aria-label="{esc(label)}" {FONT}><rect width="100%" height="100%" fill="#fbfaf7"/>{body}</svg>\n'


def _title(x: Any, y: Any, main: Any, sub: Any) -> str:
    return f'<text x="{S(x)}" y="{S(y)}" font-size="14" font-weight="600" fill="{INK}">{esc(main)}</text><text x="{S(x)}" y="{S(y + 16)}" font-size="11" fill="{MUTED}">{esc(sub)}</text>'


def _r1(v: float) -> float:
    return js_round(v * 10) / 10


def _or1(d: float) -> float:
    return d if (d == d and d != 0) else 1


def _extent(v: list[float]) -> tuple[float, float]:
    if not v:
        return 0, 1
    a = js.js_min(*v)
    b = js.js_max(*v)
    if a == b:
        a, b = a - 1, b + 1
    return a, b


def _nice_ticks(a: float, b: float, n: int) -> list[float]:
    step0 = (b - a) / n
    mag = js.js_pow(10, math.floor(math.log10(step0)) if step0 > 0 else (-math.inf if step0 == 0 else math.nan))
    step = next((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= step0), 10 * mag)
    out = []
    t = math.ceil(a / step) * step
    while t <= b + step * 1e-9:
        out.append(precision(t, 12))
        t += step
    return out


def _decimals(t: float) -> int:
    if is_integer(t):
        return 0
    s = num_str(t)
    return min(4, len(s.split(".")[1]) if "." in s else 0)
