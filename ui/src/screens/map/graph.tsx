// The story map drawn with the layered layout: reader questions, questions, claims,
// sources, beats and figures in lanes. A claim's standing is a shape and a word as well as a
// tone (the workbench's marks); a source shows its grade letter. Hovering or focusing a node
// lights what it rests on and what depends on it; selecting opens it in the reader (a beat or a
// reader question centres the map on it; a figure opens in "Look at the data").
import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { STANDING_LABEL, standingOf, type StandingView } from "@/logic/standing";
import type { Claim } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { HEAD, NODE_H, NODE_W, curve, layout, shortId, twoLines, walk, type MapEdge, type MapNode } from "@/screens/map/layout";

/** A node's standing in the design's words: a claim's from the standards, the rest from the map. */
export function nodeWord(n: MapNode, claim: (id: string) => StandingView | null): string {
  if (n.kind === "claim") {
    const v = claim(n.id);
    return v ? STANDING_LABEL[v.standing] : n.standing.label;
  }
  return n.standing.label;
}

type Mark = "established" | "probable" | "contested" | "not established" | "set aside";

/** The workbench's standing marks, drawn in SVG at (x, y). */
function StandingMark({ standing, x, y }: { standing: Mark; x: number; y: number }) {
  switch (standing) {
    case "established":
      return <circle cx={x} cy={y} r={3.5} className="fill-foreground" />;
    case "probable":
      return (
        <g>
          <circle cx={x} cy={y} r={3.5} className="fill-background stroke-foreground" strokeWidth={1} />
          <path d={`M${x},${y - 3.5} A3.5,3.5 0 0 0 ${x},${y + 3.5} Z`} className="fill-foreground" />
        </g>
      );
    case "contested":
      return <rect x={x - 3} y={y - 3} width={6} height={6} transform={`rotate(45 ${x} ${y})`} className="fill-destructive" />;
    case "set aside":
      return <rect x={x - 4} y={y - 0.75} width={8} height={1.5} className="fill-muted-foreground" />;
    default:
      return <circle cx={x} cy={y} r={3.5} className="fill-background stroke-muted-foreground" strokeWidth={1} strokeDasharray="2 1.5" />;
  }
}

export function Graph({ nodes, edges, cap, claims, focus, onCentre }: { nodes: MapNode[]; edges: MapEdge[]; cap: number; claims: Map<string, Claim>; focus?: string; onCentre: (id: string) => void }) {
  const wb = useWorkbench()!;
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const [active, setActive] = useState<string | null>(null);
  const [last, setLast] = useState<string | null>(focus ?? null);
  const keep = useMemo(() => new Set(focus ? [focus] : []), [focus]);
  const g = useMemo(() => layout(nodes, edges, { cap, open: opened, keep }), [nodes, edges, cap, opened, keep]);
  const claimView = (id: string) => {
    const c = claims.get(id);
    return c ? standingOf(c, wb.live.assessments) : null;
  };
  const at = active;
  const reach = useMemo(() => {
    if (!at) return null;
    const up = walk(edges, at, "up");
    const down = walk(edges, at, "down");
    return { all: new Set([at, ...up, ...down]), up, down };
  }, [at, edges]);
  const edgeLit = (e: MapEdge) => {
    if (!reach || !at) return false;
    return ((e.from === at || reach.up.has(e.from)) && reach.up.has(e.to)) || ((e.to === at || reach.down.has(e.to)) && reach.down.has(e.from));
  };
  const activate = (n: MapNode) => {
    if (n.kind === "claim" || n.kind === "question" || n.kind === "source") wb.open({ kind: n.kind, id: n.id });
    else if (n.kind === "figure") location.hash = nbHref(wb.slug, "look", ["figure"], { figure: n.figure });
    else onCentre(n.id);
  };
  const detail = (at ?? last) ? nodes.find((n) => n.id === (at ?? last)) : null;
  const up = detail ? walk(edges, detail.id, "up").size : 0;
  const down = detail ? walk(edges, detail.id, "down").size : 0;

  return (
    <div className="space-y-2">
      <div className="min-h-12 text-sm" aria-live="polite">
        {detail ? (
          <>
            <p className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-medium">{shortId(detail)}</span>
              <span className="text-xs text-muted-foreground">{nodeWord(detail, claimView)}</span>
              <span className="text-xs text-muted-foreground tabular-nums">
                rests on {up} · {down} rest{down === 1 ? "s" : ""} on it
              </span>
              {detail.id !== focus && detail.kind !== "source" && (
                <Button size="xs" variant="ghost" onClick={() => onCentre(detail.id)}>
                  Centre the map on {shortId(detail)}
                </Button>
              )}
            </p>
            <p className="line-clamp-2 text-muted-foreground md:line-clamp-1">{detail.text}</p>
          </>
        ) : (
          <p className="text-xs text-muted-foreground">
            {nodes.length} items, {edges.length} links. Hover or focus an item to light what it rests on and what rests on it; select it to open it. Dashed links are inferred from shared sources, not recorded.
          </p>
        )}
      </div>
      <div className="max-h-[78vh] overflow-auto rounded-md border" onMouseLeave={() => setActive(null)}>
        <svg width={g.width} height={g.height} role="group" aria-label="Story map" className="block">
          {g.lanes.map((l) => (
            <text key={l.key} x={l.x + 2} y={16} fontSize="12" fontWeight={600} className="fill-muted-foreground">
              {l.label} {l.total}
            </text>
          ))}
          <g fill="none">
            {edges.map((e) => {
              const a = g.at.get(e.from);
              const b = g.at.get(e.to);
              if (!a || !b) return null;
              const on = edgeLit(e);
              return (
                <path key={e.id} d={curve(a, b)} className={on ? "stroke-foreground" : "stroke-border"} strokeWidth={on ? 1.6 : 1} strokeDasharray={e.inferred ? "3 3" : undefined} opacity={reach && !on ? 0.3 : 1}>
                  <title>{`${e.from} ${e.label} ${e.to}${e.inferred ? " (inferred)" : ""}`}</title>
                </path>
              );
            })}
          </g>
          {g.lanes.flatMap((l) =>
            l.placed.map(({ node: n, x, y }) => {
              const v = n.kind === "claim" ? claimView(n.id) : null;
              const dim = reach && !reach.all.has(n.id);
              const word = nodeWord(n, claimView);
              const lead = n.kind === "claim" || n.kind === "source" ? 16 : 7;
              const [first, second] = twoLines(shortId(n), n.text);
              const centred = n.id === focus;
              const contested = v?.standing === "contested";
              const settledLine = n.kind === "question" && n.standing.status === "answered";
              return (
                <g
                  key={n.id}
                  transform={`translate(${x},${y})`}
                  opacity={dim ? 0.25 : 1}
                  tabIndex={0}
                  role="button"
                  aria-label={`${shortId(n)}, ${word}${n.gap ? ", has a gap" : ""}: ${n.text}`}
                  className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-ring [&:focus-visible>rect]:[stroke-width:2.5]"
                  onMouseEnter={() => (setActive(n.id), setLast(n.id))}
                  onFocus={() => (setActive(n.id), setLast(n.id))}
                  onBlur={() => setActive(null)}
                  onClick={() => activate(n)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      activate(n);
                    }
                  }}
                >
                  <rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={3}
                    className={cn("fill-background", contested ? "stroke-destructive" : centred || at === n.id ? "stroke-foreground" : v?.standing === "established" || settledLine ? "stroke-foreground/60" : "stroke-border")}
                    strokeWidth={centred || at === n.id ? 2 : 1}
                    strokeDasharray={v?.standing === "not established" || (n.kind === "source" && n.standing.grade === "?") ? "4 3" : undefined}
                  />
                  {v && <StandingMark standing={v.standing as Mark} x={9} y={11} />}
                  {n.kind === "source" && (
                    <g>
                      <rect x={3.5} y={5} width={9} height={11} rx={1.5} className={n.standing.grade === "A" ? "fill-primary" : "fill-background stroke-border"} />
                      <text x={8} y={13.5} fontSize="8" fontWeight={700} textAnchor="middle" className={n.standing.grade === "A" ? "fill-primary-foreground" : "fill-foreground"}>
                        {n.standing.grade ?? "?"}
                      </text>
                    </g>
                  )}
                  <text x={lead} y={15} fontSize="11.5" className={cn(v?.standing === "set aside" ? "fill-muted-foreground" : "fill-foreground")} textDecoration={v?.standing === "set aside" ? "line-through" : undefined}>
                    <tspan fontWeight={700}>{shortId(n)}</tspan> {first}
                    <tspan x={7} y={30} className="fill-muted-foreground">
                      {second}
                    </tspan>
                  </text>
                  {n.gap && (
                    <path d={`M${NODE_W - 9},2 l6,0 l-3,6 z`} className="fill-destructive">
                      <title>Has a gap</title>
                    </path>
                  )}
                  <title>{`${shortId(n)} · ${word}${n.gap ? " · has a gap" : ""}\n${n.text}`}</title>
                </g>
              );
            }),
          )}
          {g.lanes.length === 0 && (
            <text x={8} y={HEAD + 12} fontSize="12" className="fill-muted-foreground">
              Nothing to draw.
            </text>
          )}
        </svg>
        {g.lanes.some((l) => l.hidden) && (
          <div className="flex flex-wrap gap-2 border-t p-2">
            {g.lanes
              .filter((l) => l.hidden)
              .map((l) => (
                <Button key={l.key} size="xs" variant="outline" onClick={() => setOpened(new Set([...opened, l.key]))}>
                  Show all {l.total} {l.label.toLowerCase()} ({l.hidden} not shown)
                </Button>
              ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** The map's key: what each shape means, in words. */
export function MapKey() {
  const item = (mark: Mark | "gap" | "grade", label: string) => (
    <span className="inline-flex items-center gap-1">
      <svg width="12" height="12" aria-hidden="true">
        {mark === "gap" ? (
          <path d="M3,3 l6,0 l-3,6 z" className="fill-destructive" />
        ) : mark === "grade" ? (
          <>
            <rect x={1.5} y={0.5} width={9} height={11} rx={1.5} className="fill-primary" />
            <text x={6} y={9} fontSize="8" fontWeight={700} textAnchor="middle" className="fill-primary-foreground">
              A
            </text>
          </>
        ) : (
          <StandingMark standing={mark} x={6} y={6} />
        )}
      </svg>
      {label}
    </span>
  );
  return (
    <p className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {item("established", "established")}
      {item("probable", "probable")}
      {item("contested", "contested")}
      {item("not established", "not established")}
      {item("grade", "a source's grade")}
      {item("gap", "has a gap")}
    </p>
  );
}
