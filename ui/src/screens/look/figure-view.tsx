// "This figure": the interactive explorer for a figure in the notebook's explorer format (areas
// with values for several measures, and map outlines when it has them). Ported in behaviour from
// the first version's Visuals: measure maps that pan and zoom together, the upper-quartile
// overlap, the regional association (each region's rank correlation, optionally accounting for
// a third measure, or each area's nearest neighbours), the three-factor joint fit, the
// scatterplot with its adjustment, and the two-factor comparison table; an area inspector; and
// "discuss this selection" with the agent. Every choice is in the address.
//
// Colour comes only from theme tokens: a measure is a light-to-dark ramp of the chart tokens;
// a correlation's sign is a shape (hatched for negative) and its size the darkness; the overlap
// classes are light, mid, hatched and dark. Each legend says it in words.
import { useEffect, useId, useLayoutEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { Refs } from "@/workbench/evidence";
import { readFigure, type Area, type Figure, type Metric } from "@/screens/look/figure";
import { mapNavigation, useMapGestures, type Camera, type Navigation } from "@/screens/look/navigation";
import { useTalk } from "@/screens/look/parts";
import { association, bin, boundaryCenter, jointRankFit, quantiles } from "@/screens/look/stats";

/** A fill: a token colour, a hatch, or nothing. */
type Fill = { kind: "solid"; color: string } | { kind: "hatch"; dense: boolean } | { kind: "none" };

const RAMP: Fill[] = [1, 2, 3, 4, 5].map((n) => ({ kind: "solid", color: `var(--chart-${n})` }));
const DIVERGING: Fill[] = [{ kind: "hatch", dense: true }, { kind: "hatch", dense: false }, { kind: "solid", color: "var(--muted)" }, { kind: "solid", color: "var(--chart-2)" }, { kind: "solid", color: "var(--chart-5)" }];
const OVERLAP: Fill[] = [{ kind: "solid", color: "var(--chart-1)" }, { kind: "solid", color: "var(--chart-3)" }, { kind: "hatch", dense: false }, { kind: "solid", color: "var(--chart-5)" }];
const BLANK: Fill = { kind: "none" };

const number = (n: number | null | undefined, digits = 2) => (typeof n === "number" && Number.isFinite(n) ? n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—");
const value = (r: Area, m: Metric) => number(r.values[m.id], m.digits);

/** Change the figure's parameters in the address, as one step of history. */
function setView(fields: Record<string, string>) {
  const [path, query = ""] = location.hash.split("?");
  const q = new URLSearchParams(query);
  for (const [k, v] of Object.entries(fields)) {
    if (v) q.set(k, v);
    else q.delete(k);
  }
  const next = path + (q.toString() ? "?" + q.toString() : "");
  if (next !== location.hash) location.hash = next;
}

/** The camera, in the address without a history entry. */
function saveCamera(c: Camera) {
  const [path, query = ""] = location.hash.split("?");
  const q = new URLSearchParams(query);
  for (const [k, n] of Object.entries({ zoom: c.zoom, cx: c.x, cy: c.y })) {
    if (c.zoom === 1) q.delete(k);
    else q.set(k, String(Number(n.toFixed(4))));
  }
  history.replaceState(history.state, "", location.pathname + location.search + path + (q.toString() ? "?" + q.toString() : ""));
}

export function FigureView({ live, id, q }: { live: Live; id: string; q: URLSearchParams }) {
  const [figure, setFigure] = useState<{ id: string; f: Figure } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let on = true;
    setError("");
    readFigure(live.base, id).then(
      (f) => on && setFigure({ id, f }),
      (e) => on && setError(e instanceof Error ? e.message : "The figure could not be read."),
    );
    return () => {
      on = false;
    };
  }, [live.base, id]);
  if (error) return <ErrorBanner message={error} />;
  if (!figure || figure.id !== id) return <Loading what="the figure" />;
  return <Explorer live={live} f={figure.f} q={q} />;
}

function Swatch({ fill, id }: { fill: Fill; id: string }) {
  return (
    <svg width="14" height="10" aria-hidden="true" className="shrink-0">
      <Patterns id={id} />
      <rect x=".5" y=".5" width="13" height="9" rx="2" fill={paint(fill, id)} stroke="var(--border)" />
    </svg>
  );
}

function Patterns({ id }: { id: string }) {
  return (
    <defs>
      <pattern id={`${id}-sparse`} width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="4" height="4" fill="var(--background)" />
        <line x1="0" y1="0" x2="0" y2="4" stroke="var(--foreground)" strokeWidth="1" />
      </pattern>
      <pattern id={`${id}-dense`} width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="3" height="3" fill="var(--chart-2)" />
        <line x1="0" y1="0" x2="0" y2="3" stroke="var(--foreground)" strokeWidth="1.6" />
      </pattern>
    </defs>
  );
}

function paint(fill: Fill | undefined, id: string): string {
  if (!fill || fill.kind === "none") return "var(--background)";
  if (fill.kind === "solid") return fill.color;
  return `url(#${id}-${fill.dense ? "dense" : "sparse"})`;
}

function Legend({ fills, labels, blank = "No value, or outside the selection" }: { fills: Fill[]; labels: string[]; blank?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {labels.map((label, i) => (
        <li key={i} className="inline-flex items-center gap-1">
          <Swatch fill={fills[i]} id={`${id}-${i}`} />
          {label}
        </li>
      ))}
      <li className="inline-flex items-center gap-1">
        <Swatch fill={BLANK} id={`${id}-b`} />
        {blank}
      </li>
    </ul>
  );
}

function MapCard({ map, f, title, subtitle, fills, legend, shade, pick, selected, describe }: { map: Navigation; f: Figure; title: string; subtitle: string; fills: Fill[]; legend: string[]; shade: (r: Area) => number; pick: (r: Area) => void; selected?: Area; describe?: (r: Area) => string }) {
  const ref = useMapGestures(map);
  const id = useId().replace(/:/g, "");
  return (
    <section className="min-w-0 space-y-1.5 rounded-md border p-3" aria-label={title}>
      <h3 className="text-sm font-medium">{title}</h3>
      <p className="text-xs text-muted-foreground">{subtitle}</p>
      <svg className="max-h-[30rem] w-full cursor-grab touch-none rounded-sm bg-background outline-none focus-visible:ring-2 focus-visible:ring-ring" style={{ aspectRatio: `${f.width}/${f.height}` }} role="img" aria-label={`${title}, by area`} ref={ref} tabIndex={0} aria-describedby="map-help">
        <Patterns id={id} />
        {f.rows.map((r) => (
          <path key={r.id} d={r.path} fill={paint(fills[shade(r)] ?? BLANK, id)} fillRule="evenodd" stroke="var(--border)" vectorEffect="non-scaling-stroke" strokeWidth=".5" onClick={() => pick(r)}>
            <title>
              {r.label} · {r.id} · {describe?.(r) ?? legend[shade(r)] ?? "No value, or outside the selection"}
            </title>
          </path>
        ))}
        {selected && <path d={selected.path} fill="none" stroke="var(--foreground)" vectorEffect="non-scaling-stroke" strokeWidth="2.2" pointerEvents="none" />}
      </svg>
      <Legend fills={fills} labels={legend} />
    </section>
  );
}

function Scatter({ rows, x, y, c, breaks, selected, pick }: { rows: Area[]; x: Metric; y: Metric; c?: Metric; breaks: number[]; selected?: Area; pick: (r: Area) => void }) {
  const pairs = rows.filter((r) => Number.isFinite(r.values[x.id]) && Number.isFinite(r.values[y.id]));
  if (!pairs.length) return <Empty>No area in this selection has both values.</Empty>;
  const extent = (m: Metric) => [Math.min(...pairs.map((r) => r.values[m.id]!)), Math.max(...pairs.map((r) => r.values[m.id]!))];
  const [x0, x1] = extent(x);
  const [y0, y1] = extent(y);
  const px = (r: Area) => 52 + ((r.values[x.id]! - x0) / (x1 - x0 || 1)) * 320;
  const py = (r: Area) => 186 - ((r.values[y.id]! - y0) / (y1 - y0 || 1)) * 150;
  const tone = (r: Area) => (c ? (["var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"][bin(r.values[c.id], breaks)] ?? "var(--chart-1)") : "var(--foreground)");
  const mark = (r: Area, active = false) => (
    <circle key={r.id + (active ? "-on" : "")} cx={px(r)} cy={py(r)} r={active ? 5 : 3.2} fill={active ? "var(--foreground)" : tone(r)} opacity={active ? 1 : 0.75} stroke={active ? "var(--background)" : "none"} onClick={() => pick(r)}>
      <title>
        {r.label} · {r.id}: {value(r, x)} {x.unit}, {value(r, y)} {y.unit}
      </title>
    </circle>
  );
  return (
    <section className="min-w-0 space-y-1.5 rounded-md border p-3" aria-label="Scatterplot">
      <h3 className="text-sm font-medium">
        {y.label} against {x.label.toLowerCase()}
      </h3>
      <p className="text-xs text-muted-foreground">One point per area · {pairs.length} areas with both values</p>
      <svg role="img" aria-label={`Scatterplot of ${y.label} against ${x.label}, ${pairs.length} areas`} viewBox="0 0 400 228" className="w-full text-[9px]">
        {[0, 0.5, 1].map((t) => (
          <g key={t} className="fill-muted-foreground">
            <line x1="52" x2="372" y1={186 - 150 * t} y2={186 - 150 * t} stroke="var(--border)" />
            <text x="46" y={190 - 150 * t} textAnchor="end">
              {number(y0 + (y1 - y0) * t, y.digits)}
            </text>
            <text x={52 + 320 * t} y="204" textAnchor="middle">
              {number(x0 + (x1 - x0) * t, x.digits)}
            </text>
          </g>
        ))}
        <text x="52" y="18" className="fill-foreground">
          {y.label} ({y.unit})
        </text>
        <text x="212" y="224" textAnchor="middle" className="fill-foreground">
          {x.label} ({x.unit})
        </text>
        {pairs.map((r) => mark(r))}
        {selected && pairs.includes(selected) && mark(selected, true)}
      </svg>
      {c && (
        <Legend
          fills={[2, 3, 4, 5].map((n) => ({ kind: "solid", color: `var(--chart-${n})` }) as Fill)}
          labels={["Q1", "Q2", "Q3", "Q4"].map((v) => `${v} ${c.label.toLowerCase()}`)}
          blank="Missing"
        />
      )}
    </section>
  );
}

const MODES: [string, string][] = [
  ["maps", "Measure maps"],
  ["overlap", "High-value overlap"],
  ["association", "Regional association"],
  ["joint", "Three-factor map"],
  ["scatter", "Scatterplot and adjustment"],
  ["matrix", "Two-factor comparison"],
];

function Explorer({ live, f, q }: { live: Live; f: Figure; q: URLSearchParams }) {
  const [search, setSearch] = useState("");
  const map = useMemo(() => mapNavigation(f.width, f.height, saveCamera), [f.width, f.height]);
  const camera = `${q.get("zoom")}|${q.get("cx")}|${q.get("cy")}`;
  useLayoutEffect(() => map.restore(q), [map, camera]); // eslint-disable-line react-hooks/exhaustive-deps
  const metric = (key: string, i: number) => f.metrics.find((m) => m.id === q.get(key)) ?? f.metrics[i];
  const x = metric("x", 0);
  const requested = metric("y", 1);
  const y = requested.id === x.id ? f.metrics.find((m) => m.id !== x.id)! : requested;
  const third = f.metrics.find((m) => m.id !== x.id && m.id !== y.id);
  const geographic = f.rows.some((r) => r.path);
  const modes = MODES.filter(([id]) => (geographic || !["maps", "overlap", "association", "joint"].includes(id)) && (third || !["joint", "matrix"].includes(id)));
  const mode = modes.some(([id]) => id === q.get("chart")) ? q.get("chart")! : geographic ? "maps" : "scatter";
  const region = q.get("region") ?? "";
  const stratum = q.get("quartile") ?? "";
  const xBand = q.get("xquartile") ?? "";
  const xQuartiles = useMemo(() => quantiles(f.rows.map((r) => r.values[x.id]), [0.25, 0.5, 0.75]), [f, x]);
  const select = (r: Area) => setView({ area: r.id });
  const selected = f.rows.find((r) => r.id === q.get("area"));
  const valid = (r: Area, m: Metric) => Number.isFinite(r.values[m.id]);
  const cuts = useMemo(() => Object.fromEntries(f.metrics.map((m) => [m.id, quantiles(f.rows.map((r) => r.values[m.id]), [0.2, 0.4, 0.6, 0.8])])), [f]);
  const quartiles = useMemo(() => (third ? quantiles(f.rows.map((r) => r.values[third.id]), [0.25, 0.5, 0.75]) : []), [third, f]);
  const cohort = f.rows.filter((r) => (!region || region === r.region) && (!stratum || (third && bin(r.values[third.id], quartiles) + 1 === Number(stratum))) && (!xBand || bin(r.values[x.id], xQuartiles) + 1 === Number(xBand)));
  const displayed = new Set(cohort);
  const groupNames = useMemo(() => [...new Set(f.rows.map((r) => r.region))].sort(), [f]);
  const unadjusted = association(cohort, x.id, y.id);
  const complete = third ? association(cohort, x.id, y.id, third.id) : null;
  const joint = mode === "joint" && geographic && Boolean(third);
  const adjusted = q.get("adjust") === "1" && Boolean(third);
  const centers = useMemo(() => new Map(f.rows.map((r) => [r.id, boundaryCenter(r.path)])), [f]);
  const canLocal = geographic && f.rows.every((r) => !r.path || centers.get(r.id));
  const local = canLocal && q.get("scale") === "local" && (joint || mode === "association");
  const neighbors = 25;
  const control = joint || adjusted ? third!.id : "";
  const nearby = useMemo(() => {
    const fits = new Map<string, { score: ReturnType<typeof association>; ids: string[] }>();
    if (!local) return fits;
    const eligible = cohort.filter((r) => centers.get(r.id) && [x.id, y.id, control].filter(Boolean).every((k) => Number.isFinite(r.values[k])));
    for (const target of eligible) {
      const origin = centers.get(target.id)!;
      const distance = (r: Area) => {
        const point = centers.get(r.id)!;
        return (point[0] - origin[0]) ** 2 + (point[1] - origin[1]) ** 2;
      };
      const nearest = eligible
        .filter((r) => r !== target)
        .map((r) => ({ r, d: distance(r) }))
        .sort((a, b) => a.d - b.d || a.r.id.localeCompare(b.r.id))
        .slice(0, neighbors - 1);
      const sample = [target, ...nearest.map((v) => v.r)];
      fits.set(target.id, { score: association(sample, x.id, y.id, control), ids: sample.map((r) => r.id) });
    }
    return fits;
  }, [local, centers, f, x, y, control, region, stratum, xBand]); // eslint-disable-line react-hooks/exhaustive-deps
  const localValue = (r: Area) => {
    const s = nearby.get(r.id)?.score;
    return s ? (joint ? jointRankFit(s) : adjusted ? s.adjusted : s.raw) : null;
  };
  const formatLocal = (n: number | null) => (n === null ? "Unavailable" : joint ? number(100 * n, 1) + "%" : number(n, 3));
  const areaName = f.geography.includes("ZIP Code Tabulation") ? "ZIP area" : "area";
  const regionScores = useMemo(
    () => new Map(groupNames.map((name) => [name, association(cohort.filter((r) => r.region === name), x.id, y.id, control)])),
    [groupNames, f, region, stratum, xBand, x, y, control], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const zones = [...regionScores].filter(([, s]) => Number.isFinite(adjusted ? s.adjusted : s.raw)).sort((a, b) => Math.abs((adjusted ? b[1].adjusted : b[1].raw)!) - Math.abs((adjusted ? a[1].adjusted : a[1].raw)!));
  const differing = zones.find(([, score]) => unadjusted.raw !== null && score.raw !== null && Math.sign(score.raw) !== Math.sign(unadjusted.raw));
  const chosen = [x, y, ...(third ? [third] : [])];
  const labelBreaks = (m: Metric) => (cuts[m.id].length ? cuts[m.id].map((v: number, i: number) => (i === 0 ? "≤ " + number(v, m.digits) : number(cuts[m.id][i - 1], m.digits) + "–" + number(v, m.digits))).concat("> " + number(cuts[m.id][3], m.digits)) : []);
  const highX = quantiles(f.rows.map((r) => r.values[x.id]), [0.75])[0];
  const highY = quantiles(f.rows.map((r) => r.values[y.id]), [0.75])[0];
  const overlap = (r: Area) => (displayed.has(r) && valid(r, x) && valid(r, y) ? Number(r.values[x.id]! >= highX) + 2 * Number(r.values[y.id]! >= highY) : -1);
  const both = cohort.filter((r) => overlap(r) === 3);
  const highlighted = search.trim() ? f.rows.filter((r) => (r.id + " " + r.label).toLowerCase().includes(search.trim().toLowerCase())) : [];
  const prompt =
    `In the notebook figure "${f.title}", compare ${x.label} with ${y.label}${third ? " and examine " + third.label : ""}. Selected geography: ${region || f.geography}; stratum: ${stratum || "all"}; horizontal quartile: ${xBand || "all"}; view: ${mode}; geographic scale: ${local ? "local neighbourhood of up to 25 complete areas" : f.regionLabel}; ${local && selected ? "Selected local fit: " + formatLocal(localValue(selected)) : ""}; selected area: ${selected?.id ?? "none"}. Paired areas: ${unadjusted.n}, Spearman rho: ${number(unadjusted.raw, 3)}. ` +
    `${complete ? "Same complete-case sample n=" + complete.n + ", crude rho=" + number(complete.raw, 3) + ", partial rank correlation accounting for " + third!.label + "=" + number(complete.adjusted, 3) + "." : ""} ` +
    `${joint && complete ? "Regional map uses within-region two-predictor rank regression; joint R-squared across the entire selected cohort is " + number(jointRankFit(complete), 3) + "." : ""} Check the underlying sources, give an alternative explanation, and propose one reporting check. Do not change claim status.`;
  const { talk, said } = useTalk(live);
  const measure = (key: "x" | "y", label: string, current: Metric, other: Metric) => (
    <label className="grid gap-1 text-xs text-muted-foreground">
      {label}
      <NativeSelect size="sm" value={current.id} onChange={(e) => setView({ [key]: e.target.value, [key === "x" ? "y" : "x"]: e.target.value === other.id ? current.id : other.id, quartile: "", xquartile: "" })}>
        {f.metrics.map((m) => (
          <NativeSelectOption key={m.id} value={m.id}>
            {m.label}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </label>
  );
  const divergingLegend = ["≤ −0.5", "−0.5 to −0.2", "−0.2 to +0.2", "+0.2 to +0.5", "> +0.5"];
  const fitLegend = ["0–20%", "20–40%", "40–60%", "60–80%", "80–100%"];

  return (
    <div className="space-y-4">
      <div className="space-y-0.5">
        <p className="text-xs text-muted-foreground">{f.geography}</p>
        <h3 className="text-base font-medium">{f.title}</h3>
      </div>
      <nav aria-label="How to show it" className="flex flex-wrap gap-1">
        {modes.map(([id, label]) => (
          <Button key={id} size="xs" variant={mode === id ? "secondary" : "ghost"} aria-pressed={mode === id} onClick={() => setView({ chart: id })}>
            {label}
          </Button>
        ))}
      </nav>
      <div className="flex flex-wrap items-end gap-3">
        {measure("x", joint ? "First predictor" : "Across (x)", x, y)}
        {measure("y", joint ? "Outcome" : "Up (y)", y, x)}
        <label className="grid gap-1 text-xs text-muted-foreground">
          {f.regionLabel}
          <NativeSelect size="sm" value={region} onChange={(e) => setView({ region: e.target.value })}>
            <NativeSelectOption value="">Every {f.regionLabel.toLowerCase()}</NativeSelectOption>
            {groupNames.map((n) => (
              <NativeSelectOption key={n} value={n}>
                {n}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        {third && (
          <label className="grid gap-1 text-xs text-muted-foreground">
            {third.label} quartile
            <NativeSelect size="sm" value={stratum} onChange={(e) => setView({ quartile: e.target.value })}>
              <NativeSelectOption value="">Every area</NativeSelectOption>
              {[1, 2, 3, 4].map((i) => (
                <NativeSelectOption key={i} value={String(i)}>
                  Q{i}
                  {i === 1 ? " · lowest" : i === 4 ? " · highest" : ""}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        )}
        {canLocal && (joint || mode === "association") && (
          <label className="grid gap-1 text-xs text-muted-foreground">
            Calculate across
            <NativeSelect size="sm" value={local ? "local" : "region"} onChange={(e) => setView({ scale: e.target.value })}>
              <NativeSelectOption value="region">Each {f.regionLabel.toLowerCase()}</NativeSelectOption>
              <NativeSelectOption value="local">The nearest {areaName}s</NativeSelectOption>
            </NativeSelect>
          </label>
        )}
      </div>
      {xBand && (
        <p className="text-sm">
          Across (x) restricted to Q{xBand}.{" "}
          <Button size="xs" variant="ghost" onClick={() => setView({ xquartile: "" })}>
            Clear that filter
          </Button>
        </p>
      )}
      <p className="text-sm" aria-live="polite">
        {joint && third ? (
          <>
            How closely do <b>{x.label.toLowerCase()}</b> and <b>{third.label.toLowerCase()}</b> together track <b>{y.label.toLowerCase()}</b> {local ? `across nearby ${areaName}s` : `across areas within each ${f.regionLabel.toLowerCase()}`}?
          </>
        ) : (
          <>
            <b className="tabular-nums">{unadjusted.n}</b> paired areas of {cohort.length} selected · Spearman ρ <b className="tabular-nums">{number(unadjusted.raw, 3)}</b>
          </>
        )}
      </p>
      {selected && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border px-3 py-1.5 text-sm">
          <b>
            {selected.label} · {selected.id}
          </b>
          {chosen.map((m) => (
            <span key={m.id} className="tabular-nums">
              {m.label} {value(selected, m)} {m.unit}
            </span>
          ))}
          <Button size="xs" variant="ghost" onClick={() => setView({ area: "" })}>
            Clear the selection
          </Button>
        </p>
      )}
      {mode === "scatter" && third && complete && complete.adjusted !== null && complete.raw !== null && (
        <p className="text-sm">
          Among the same {complete.n} areas, the rank association goes from <b className="tabular-nums">{number(complete.raw, 3)}</b> to <b className="tabular-nums">{number(complete.adjusted, 3)}</b> after accounting for {third.label.toLowerCase()}. This is an area-level comparison.
        </p>
      )}
      {geographic && ["maps", "association", "overlap", "joint"].includes(mode) && (
        <p id="map-help" className="text-xs text-muted-foreground">
          Drag to pan; scroll or pinch to zoom{mode === "maps" ? "; the maps move together" : ""}. From the keyboard: arrows pan, plus and minus zoom, Home resets.{" "}
          <Button size="xs" variant="ghost" onClick={() => (map.move(0.5, 0.5, 1), map.save())}>
            Reset the view
          </Button>
        </p>
      )}

      {mode === "matrix" && third ? (
        <section className="space-y-2 rounded-md border p-3" aria-label="Two-factor comparison">
          <h3 className="text-sm font-medium">
            {y.label} by {x.label.toLowerCase()} and {third.label.toLowerCase()}
          </h3>
          <p className="text-xs text-muted-foreground">Each cell shows the median {y.label.toLowerCase()} ({y.unit}) and the number of areas. Rows and columns use quartiles over every area. Select a cell to see its areas as a scatterplot.</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[28rem] text-center text-xs">
              <caption className="pb-1 text-left text-muted-foreground">
                {region || `Every ${f.regionLabel.toLowerCase()}`} · {third.label} down, {x.label.toLowerCase()} across
              </caption>
              <thead>
                <tr>
                  <th className="p-1 text-left font-medium">{third.label}</th>
                  {[1, 2, 3, 4].map((i) => (
                    <th key={i} className="p-1 font-medium">
                      Q{i}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[4, 3, 2, 1].map((i) => (
                  <tr key={i}>
                    <th className="p-1 text-left font-medium">
                      Q{i}
                      {i === 4 ? " · high" : i === 1 ? " · low" : ""}
                    </th>
                    {[1, 2, 3, 4].map((j) => {
                      const cell = cohort.filter((r) => bin(r.values[third.id], quartiles) === i - 1 && bin(r.values[x.id], xQuartiles) === j - 1 && valid(r, y));
                      const median = cell.length >= 10 ? quantiles(cell.map((r) => r.values[y.id]), [0.5])[0] : null;
                      const shade = bin(median, cuts[y.id]);
                      return (
                        <td key={j} className="p-0.5">
                          <button
                            type="button"
                            className={cn("grid w-full gap-0.5 rounded-sm border px-1 py-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-50", shade >= 3 && "text-background")}
                            style={{ background: shade >= 0 ? `var(--chart-${shade + 1})` : undefined }}
                            disabled={!cell.length}
                            aria-label={`${third.label} Q${i}, ${x.label} Q${j}: ${cell.length} areas, median ${number(median, y.digits)}`}
                            onClick={() => setView({ quartile: String(i), xquartile: String(j), chart: "scatter" })}
                          >
                            <strong className="tabular-nums">{number(median, y.digits)}</strong>
                            <span className="tabular-nums">n = {cell.length}</span>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted-foreground">
            Q1 is lowest and Q4 highest. A median needs 10 areas. Read across a row to compare {x.label.toLowerCase()} at similar levels of {third.label.toLowerCase()}.
            <br />
            {x.label} cut points: {xQuartiles.map((v) => number(v, x.digits)).join(" / ")} {x.unit}. {third.label} cut points: {quartiles.map((v) => number(v, third.digits)).join(" / ")} {third.unit}.
          </p>
        </section>
      ) : mode === "maps" && geographic ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {chosen.map((m) => (
            <MapCard key={m.id} map={map} f={f} title={m.label} subtitle={`${m.period} · ${m.unit}`} fills={RAMP} legend={labelBreaks(m)} describe={(r) => `${value(r, m)} ${m.unit} · ${r.region}`} shade={(r) => (displayed.has(r) ? bin(r.values[m.id], cuts[m.id]) : -1)} selected={selected} pick={select} />
          ))}
        </div>
      ) : mode === "overlap" && geographic ? (
        <div className="grid gap-3 md:grid-cols-2">
          <MapCard map={map} f={f} title="Upper-quartile overlap" subtitle="Thresholds fixed across regions and filters" fills={OVERLAP} legend={["Neither high", `${x.label} high`, `${y.label} high`, "Both high"]} shade={overlap} selected={selected} pick={select} />
          <section className="space-y-2 rounded-md border p-3 text-sm" aria-label="High on both measures">
            <h3 className="font-medium">High on both measures</h3>
            <p>
              {both.length} of {unadjusted.n} paired areas meet both thresholds: {x.label} ≥ {number(highX, x.digits)} {x.unit} and {y.label} ≥ {number(highY, y.digits)} {y.unit}.
            </p>
            <p className="text-muted-foreground">These are leads for reporting. The regional association view tests whether ranks move together across all paired areas.</p>
            <div className="flex max-h-64 flex-wrap gap-1 overflow-y-auto">
              {both.map((r) => (
                <Button key={r.id} size="xs" variant="outline" onClick={() => select(r)}>
                  {r.id} {r.id === r.label ? "" : r.label}
                </Button>
              ))}
            </div>
          </section>
        </div>
      ) : local ? (
        <div className="grid gap-3 md:grid-cols-2">
          <MapCard
            map={map}
            f={f}
            title={joint ? "Local three-factor fit" : "Local rank correlation"}
            subtitle={`Each ${areaName} and its nearest eligible neighbours`}
            fills={joint ? RAMP : DIVERGING}
            legend={joint ? fitLegend : divergingLegend}
            shade={(r) => bin(localValue(r), joint ? [0.2, 0.4, 0.6, 0.8] : [-0.5, -0.2, 0.2, 0.5])}
            describe={(r) => formatLocal(localValue(r)) + " · " + (nearby.get(r.id)?.score.n ?? 0) + " complete areas"}
            selected={selected}
            pick={select}
          />
          <section className="space-y-2 rounded-md border p-3 text-sm" aria-label="The selected local fit">
            <h3 className="font-medium">{selected ? `${selected.label} · ${selected.id}` : "Inspect a local relationship"}</h3>
            <p className="text-muted-foreground">
              Each shade uses up to {neighbors} complete {areaName}s, including the selected one. Neighbours are ranked by the distance between their outlines' centres and may cross {f.regionLabel.toLowerCase()} lines. Filters limit the eligible areas; at least 10 are needed.
            </p>
            <p className="text-muted-foreground">{joint ? "R² measures how closely both predictors together fit the outcome's ranks." : adjusted ? "Partial ρ measures the association after accounting for the third measure." : "Spearman ρ measures how closely the two rankings move together."} Neighbouring fits share areas.</p>
            {!joint && third && (
              <label className="flex items-center gap-2">
                <input type="checkbox" className="size-3.5 accent-foreground" checked={adjusted} onChange={(e) => setView({ adjust: e.target.checked ? "1" : "" })} /> Account for {third.label.toLowerCase()}
              </label>
            )}
            {selected ? (
              <>
                <p className="font-medium tabular-nums">
                  {joint ? "Local R²" : "Local ρ"}: {formatLocal(localValue(selected))}
                </p>
                {nearby.has(selected.id) && (
                  <details>
                    <summary className="cursor-pointer text-xs">{nearby.get(selected.id)!.score.n} areas in this fit</summary>
                    <p className="text-xs">{nearby.get(selected.id)!.ids.join(", ")}</p>
                  </details>
                )}
              </>
            ) : (
              <p>Select an area on the map to see its result and the areas used.</p>
            )}
          </section>
        </div>
      ) : joint && third ? (
        <div className="grid gap-3 md:grid-cols-2">
          <MapCard
            map={map}
            f={f}
            title={`${y.label} · joint fit`}
            subtitle={`Share of the variation in the outcome's ranks fitted by both predictors within each ${f.regionLabel.toLowerCase()}`}
            fills={RAMP}
            legend={fitLegend}
            shade={(r) => (displayed.has(r) && chosen.every((m) => valid(r, m)) ? bin(jointRankFit(regionScores.get(r.region)!), [0.2, 0.4, 0.6, 0.8]) : -1)}
            describe={(r) => {
              const score = regionScores.get(r.region)!;
              const fit = jointRankFit(score);
              return `${r.region} · ${fit === null ? "Unavailable" : number(100 * fit, 1) + "% joint fit"} · ${score.n} complete areas`;
            }}
            selected={selected}
            pick={select}
          />
          <section className="space-y-2 rounded-md border p-3 text-sm" aria-label="Joint fit and direction">
            <h3 className="font-medium">Joint fit and direction</h3>
            <p className="text-muted-foreground">A higher R² means the two predictors together fit more of the variation in {y.label.toLowerCase()} ranks. The two ρ columns give each predictor's direction with the outcome, over the same areas.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th className="py-1 pr-2 text-left font-medium">{f.regionLabel}</th>
                    <th className="py-1 pr-2 text-right font-medium">Areas</th>
                    <th className="py-1 pr-2 text-right font-medium">R²</th>
                    <th className="py-1 pr-2 text-right font-medium">{x.label} ρ</th>
                    <th className="py-1 text-right font-medium">{third.label} ρ</th>
                  </tr>
                </thead>
                <tbody>
                  {[...regionScores]
                    .filter(([name]) => !region || name === region)
                    .map(([name, score]) => {
                      const fit = jointRankFit(score);
                      return (
                        <tr key={name} className="border-b last:border-0">
                          <th className="py-1 pr-2 text-left font-normal">{name}</th>
                          <td className="py-1 pr-2 text-right tabular-nums">{score.n}</td>
                          <td className="py-1 pr-2 text-right tabular-nums">{fit === null ? "—" : number(100 * fit, 1) + "%"}</td>
                          <td className="py-1 pr-2 text-right tabular-nums">{number(score.raw, 2)}</td>
                          <td className="py-1 text-right tabular-nums">{number(score.yControl, 2)}</td>
                        </tr>
                      );
                    })}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-muted-foreground">Each fit needs 10 complete areas, variation in each measure and two distinct predictor rank patterns. R² describes the observed areas. A strong fit can come from one predictor alone and does not establish cause.</p>
          </section>
        </div>
      ) : mode === "association" && geographic ? (
        <>
          <p className="text-sm">Each area takes the correlation of its {f.regionLabel.toLowerCase()}. Compare how the two measures vary together within each. At least 10 paired areas are needed.</p>
          {third && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-3.5 accent-foreground" checked={adjusted} onChange={(e) => setView({ adjust: e.target.checked ? "1" : "" })} /> Account for {third.label.toLowerCase()} within each {f.regionLabel.toLowerCase()}
            </label>
          )}
          <div className="grid gap-3 md:grid-cols-2">
            <MapCard
              map={map}
              f={f}
              title={adjusted ? "Partial rank correlation" : `Spearman correlation within each ${f.regionLabel.toLowerCase()}`}
              subtitle="Negative (hatched) through positive (solid)"
              fills={DIVERGING}
              legend={divergingLegend}
              shade={(r) => {
                const s = regionScores.get(r.region);
                return displayed.has(r) && valid(r, x) && valid(r, y) && (!adjusted || valid(r, third!)) ? bin(adjusted ? s?.adjusted : s?.raw, [-0.5, -0.2, 0.2, 0.5]) : -1;
              }}
              selected={selected}
              pick={select}
            />
            <section className="space-y-2 rounded-md border p-3 text-sm" aria-label="Strongest associations">
              <h3 className="font-medium">Strongest associations</h3>
              <p className="text-xs text-muted-foreground">By size, in either direction.</p>
              <table className="w-full text-xs">
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th className="py-1 pr-2 text-left font-medium">{f.regionLabel}</th>
                    <th className="py-1 pr-2 text-right font-medium">Areas</th>
                    <th className="py-1 text-right font-medium">ρ</th>
                  </tr>
                </thead>
                <tbody>
                  {zones.map(([name, s]) => (
                    <tr key={name} className="border-b last:border-0">
                      <td className="py-1 pr-2">
                        <button type="button" className="underline underline-offset-2" onClick={() => setView({ region: name, chart: "scatter" })}>
                          {name}
                        </button>
                      </td>
                      <td className="py-1 pr-2 text-right tabular-nums">{s.n}</td>
                      <td className="py-1 text-right tabular-nums">{number(adjusted ? s.adjusted : s.raw, 3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!zones.length && <Small>No {f.regionLabel.toLowerCase()} has an estimable correlation in this selection.</Small>}
            </section>
          </div>
        </>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          <Scatter rows={cohort} x={x} y={y} c={third} breaks={quartiles} selected={selected} pick={select} />
          {third && complete && (
            <section className="space-y-2 rounded-md border p-3 text-sm" aria-label={`Accounting for ${third.label}`}>
              <h3 className="font-medium">Accounting for {third.label.toLowerCase()}</h3>
              <p className="text-xs text-muted-foreground">The same {complete.n} areas with all three values.</p>
              <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-0.5 text-xs">
                <dt>Rank correlation, unadjusted</dt>
                <dd className="text-right tabular-nums">{number(complete.raw, 3)}</dd>
                <dt>Partial rank correlation</dt>
                <dd className="text-right tabular-nums">{number(complete.adjusted, 3)}</dd>
                <dt>
                  {third.label} × {x.label.toLowerCase()}
                </dt>
                <dd className="text-right tabular-nums">{number(complete.xControl, 3)}</dd>
                <dt>
                  {third.label} × {y.label.toLowerCase()}
                </dt>
                <dd className="text-right tabular-nums">{number(complete.yControl, 3)}</dd>
              </dl>
              <p className="text-xs text-muted-foreground">Ranks are adjusted for their linear relationship with {third.label.toLowerCase()}. Compare within quartiles to see whether the pattern holds across groups.</p>
              <table className="w-full text-xs">
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th className="py-1 pr-2 text-left font-medium">Quartile</th>
                    <th className="py-1 pr-2 text-right font-medium">Paired areas</th>
                    <th className="py-1 text-right font-medium">ρ</th>
                  </tr>
                </thead>
                <tbody>
                  {[1, 2, 3, 4].map((i) => {
                    const a = association(f.rows.filter((r) => (!region || r.region === region) && bin(r.values[third.id], quartiles) + 1 === i), x.id, y.id);
                    return (
                      <tr key={i} className="border-b last:border-0">
                        <td className="py-1 pr-2">
                          <button type="button" className="underline underline-offset-2" onClick={() => setView({ quartile: String(i), xquartile: "" })}>
                            Q{i}
                          </button>
                        </td>
                        <td className="py-1 pr-2 text-right tabular-nums">{a.n}</td>
                        <td className="py-1 text-right tabular-nums">{number(a.raw, 3)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>
          )}
        </div>
      )}

      {(mode === "maps" || mode === "scatter") && !region && !stratum && !xBand && differing && (
        <p className="text-sm">
          A contrast: {differing[0]} has a rank correlation of {number(differing[1].raw, 3)} across {differing[1].n} paired areas, the opposite sign to the whole.{" "}
          <Button size="xs" variant="outline" onClick={() => setView({ region: differing[0], chart: "scatter" })}>
            Look at {differing[0]}
          </Button>{" "}
          <span className="text-xs text-muted-foreground">It was picked for its contrasting sign, so it is a lead, not a finding.</span>
        </p>
      )}
      {third && mode === "maps" && (
        <Button size="xs" variant="ghost" onClick={() => setView({ chart: "matrix" })}>
          Compare {y.label.toLowerCase()} across {x.label.toLowerCase()} within {third.label.toLowerCase()} quartiles
        </Button>
      )}

      <section aria-label="Inspect an area" className="grid gap-3 rounded-md border p-3 sm:grid-cols-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          Inspect an area
          <NativeSelect size="sm" value={selected?.id ?? ""} onChange={(e) => setView({ area: e.target.value })}>
            <NativeSelectOption value="">Choose an area</NativeSelectOption>
            {f.rows.map((r) => (
              <NativeSelectOption key={r.id} value={r.id}>
                {r.id}
                {r.label !== r.id ? " · " + r.label : ""}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Find by code or place name
          <Input type="search" className="h-7" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {search && (
          <div className="flex flex-wrap items-center gap-1 text-xs sm:col-span-2">
            {highlighted.length} match{highlighted.length === 1 ? "" : "es"}
            {highlighted.slice(0, 8).map((r) => (
              <Button key={r.id} size="xs" variant="outline" onClick={() => (select(r), setSearch(""))}>
                {r.id} {r.label === r.id ? "" : r.label}
              </Button>
            ))}
          </div>
        )}
        {selected && (
          <div aria-live="polite" className="space-y-1 text-sm sm:col-span-2">
            <p className="font-medium">
              {selected.label}
              {selected.label !== selected.id ? " · " + selected.id : ""}
            </p>
            <p className="text-xs text-muted-foreground">
              {selected.region}
              {!displayed.has(selected) ? " · outside the current selection" : ""}
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-xs">
              {chosen.map((m) => (
                <div key={m.id} className="contents">
                  <dt>{m.label}</dt>
                  <dd className="tabular-nums">
                    {value(selected, m)} {m.unit}
                  </dd>
                </div>
              ))}
            </dl>
            {selected.detail && <p className="text-xs">{selected.detail}</p>}
          </div>
        )}
      </section>

      <details className="text-sm">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Sources and method</summary>
        <div className="mt-2 space-y-2">
          <p>{f.method}</p>
          <p className="text-xs text-muted-foreground">
            Map shades use quintiles of every available value of each measure. Quartiles use every available value of the third measure; ties stay together. A dash means too few observations or no variation. Regional rankings are exploratory and can turn on a few areas.
          </p>
          <Refs ids={f.sources} />
        </div>
      </details>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" onClick={() => talk(prompt, `About the figure “${f.title}”`)}>
          Discuss this selection with the agent
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() =>
            talk(prompt + " Suggest a different representation that would tell two plausible interpretations apart. Explain the axes, denominator, missingness and what a reporter could learn. Ask which direction to pursue before saving a new figure.", "Another way to show it")
          }
        >
          Suggest another view
        </Button>
        {said && (
          <span role="status" className="text-xs text-muted-foreground">
            {said}
          </span>
        )}
      </div>
    </div>
  );
}
