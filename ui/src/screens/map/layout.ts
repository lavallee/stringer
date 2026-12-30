// A layered left-to-right layout for the story map: one
// lane per kind of node, the story's end on the left and the evidence on the right. Within a
// lane, nodes are ordered by where their neighbours sit (a few barycentre sweeps), which keeps
// most edges short and uncrossed without a graph library. Lanes longer than the cap show their
// most telling nodes and a count of the rest. Also here: the map's shapes (`GET /map`), `walk`
// (everything a node rests on, or everything resting on it) and a node's two-line label.

export type Tone = "bank" | "play" | "aside" | "query" | "plain";
export type MapNode = {
  id: string;
  kind: "beat" | "figure" | "reader" | "question" | "claim" | "source";
  text: string;
  gap?: boolean;
  figure?: string;
  projection?: string;
  beat?: string;
  audience?: string | null;
  standing: { tone: Tone; label: string; state?: string; status?: string; grade?: string; opened?: string; coverage?: string; ready?: boolean; load_bearing?: boolean; value?: string | null; unit?: string | null };
};
export type MapEdge = { id: string; from: string; to: string; kind: string; label: string; inferred?: boolean };
export type Gap = { key: string; type: string; label: string; ids: string[]; text: string; route: string | null; routeLabel: string | null; also?: string[]; weight: number; rank: number; prompt: string };
export type Built = { id: string; text: string; usedBy: string[]; story?: string[] };
export type StoryMap = {
  nodes: MapNode[];
  edges: MapEdge[];
  gaps: Gap[];
  standing: { established: Built[]; unused: Built[]; uncited: { id: string; text: string; noted: boolean }[]; summary: string };
  counts: Record<string, number>;
  notes: string[];
  focus?: { id: string; steps: number; up: number; down: number };
};

export const LANES: { key: string; label: string; kinds: MapNode["kind"][] }[] = [
  { key: "outline", label: "Beats and figures", kinds: ["beat", "figure"] },
  { key: "reader", label: "Reader questions", kinds: ["reader"] },
  { key: "question", label: "Questions", kinds: ["question"] },
  { key: "claim", label: "Claims", kinds: ["claim"] },
  { key: "source", label: "Sources", kinds: ["source"] },
];
export const NODE_W = 176;
export const NODE_H = 38;
const ROW = NODE_H + 7;
const LANE_GAP = 52;
export const HEAD = 30;

export type Placed = { node: MapNode; x: number; y: number };
export type Lane = { key: string; label: string; x: number; placed: Placed[]; hidden: number; total: number };
export type Layout = { lanes: Lane[]; at: Map<string, Placed>; width: number; height: number };

const natural = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true });
const laneOf = (n: MapNode) => LANES.findIndex((l) => l.kinds.includes(n.kind));

export function layout(nodes: MapNode[], edges: MapEdge[], opts: { cap: number; open: Set<string>; keep: Set<string> }): Layout {
  const neighbours = new Map<string, string[]>();
  for (const e of edges) {
    neighbours.set(e.from, [...(neighbours.get(e.from) ?? []), e.to]);
    neighbours.set(e.to, [...(neighbours.get(e.to) ?? []), e.from]);
  }
  const degree = (id: string) => neighbours.get(id)?.length ?? 0;
  // Choose what each lane shows: whatever is asked for, then gaps, then the best connected.
  const shown: MapNode[][] = LANES.map(() => []);
  const hidden: number[] = LANES.map(() => 0);
  LANES.forEach((lane, i) => {
    const all = nodes.filter((n) => laneOf(n) === i);
    if (all.length <= opts.cap || opts.open.has(lane.key)) {
      shown[i] = all;
      return;
    }
    const score = (n: MapNode) => (opts.keep.has(n.id) ? 1e6 : 0) + (n.gap ? 1e3 : 0) + degree(n.id);
    const pick = [...all].sort((a, b) => score(b) - score(a) || natural(a.id, b.id)).slice(0, opts.cap);
    const kept = new Set(pick.map((n) => n.id));
    shown[i] = all.filter((n) => kept.has(n.id));
    hidden[i] = all.length - kept.size;
  });
  // Order: kind, then natural id, then sweeps toward the mean position of each node's neighbours.
  const index = new Map<string, number>();
  const reindex = () => shown.forEach((lane) => lane.forEach((n, j) => index.set(n.id, j)));
  shown.forEach((lane) => lane.sort((a, b) => LANES[laneOf(a)].kinds.indexOf(a.kind) - LANES[laneOf(b)].kinds.indexOf(b.kind) || natural(a.id, b.id)));
  reindex();
  const laneIndex = new Map(nodes.map((n) => [n.id, laneOf(n)]));
  const laneOfId = (id: string) => laneIndex.get(id) ?? 0;
  const sweep = (order: number[]) => {
    for (const i of order) {
      const others = new Set(shown.flatMap((l, k) => (k === i ? [] : l.map((n) => n.id))));
      const centre = new Map<string, number>();
      for (const n of shown[i]) {
        const ys = (neighbours.get(n.id) ?? []).filter((id) => others.has(id)).map((id) => index.get(id)! / Math.max(1, shown[laneOfId(id)]?.length ?? 1));
        centre.set(n.id, ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 2 + index.get(n.id)! / 1e3);
      }
      shown[i].sort((a, b) => (a.kind !== b.kind && LANES[i].kinds.length > 1 ? LANES[i].kinds.indexOf(a.kind) - LANES[i].kinds.indexOf(b.kind) : 0) || centre.get(a.id)! - centre.get(b.id)! || natural(a.id, b.id));
      shown[i].forEach((n, j) => index.set(n.id, j));
    }
  };
  const used = LANES.map((_, i) => i).filter((i) => shown[i].length || hidden[i]);
  for (let pass = 0; pass < 3; pass++) {
    sweep(used.slice(1));
    sweep(used.slice(0, -1).reverse());
  }
  const at = new Map<string, Placed>();
  const lanes: Lane[] = used.map((i, col) => {
    const x = col * (NODE_W + LANE_GAP);
    const placed = shown[i].map((node, j) => ({ node, x, y: HEAD + j * ROW }));
    placed.forEach((p) => at.set(p.node.id, p));
    return { key: LANES[i].key, label: LANES[i].label, x, placed, hidden: hidden[i], total: shown[i].length + hidden[i] };
  });
  const rows = Math.max(1, ...lanes.map((l) => l.placed.length + (l.hidden ? 1 : 0)));
  return { lanes, at, width: Math.max(1, lanes.length) * (NODE_W + LANE_GAP) - LANE_GAP + 48, height: HEAD + rows * ROW + 8 };
}

/** A light curve from the right edge of one node to the left edge of another, or a loop for the same lane. */
export function curve(a: Placed, b: Placed): string {
  const ay = a.y + NODE_H / 2;
  const by = b.y + NODE_H / 2;
  if (a.x === b.x) {
    const x = a.x + NODE_W;
    const bulge = 18 + Math.min(40, Math.abs(by - ay) / 6);
    return `M${x},${ay} C${x + bulge},${ay} ${x + bulge},${by} ${x},${by}`;
  }
  const [l, r, ly, ry] = a.x < b.x ? [a, b, ay, by] : [b, a, by, ay];
  const x1 = l.x + NODE_W;
  const x2 = r.x;
  const dx = Math.max(30, (x2 - x1) / 2);
  return `M${x1},${ly} C${x1 + dx},${ly} ${x2 - dx},${ry} ${x2},${ry}`;
}

/** Every node reachable from `id`: "up" follows what it rests on, "down" what depends on it. */
export function walk(edges: Pick<MapEdge, "from" | "to">[], id: string, way: "up" | "down" = "up"): Set<string> {
  const seen = new Set<string>();
  const stack = [id];
  while (stack.length) {
    const at = stack.pop()!;
    for (const e of edges) {
      const [from, to] = way === "up" ? [e.from, e.to] : [e.to, e.from];
      if (from === at && !seen.has(to) && to !== id) {
        seen.add(to);
        stack.push(to);
      }
    }
  }
  return seen;
}

/** How a node is named on the map: a beat by its projection and beat, a figure as "Figure". */
export const shortId = (n: Pick<MapNode, "kind" | "id" | "projection" | "beat">) => (n.kind === "beat" ? `${n.projection} ${n.beat}` : n.kind === "figure" ? "Figure" : n.id);

const PER_LINE = Math.floor((NODE_W - 22) / 5.9);

/** A node's label in two lines, the id leading the first, cut at a word where it can be. */
export function twoLines(id: string, text: string, perLine = PER_LINE): [string, string] {
  const words = text.replace(/\s+/g, " ").trim().split(" ");
  const lines: string[] = ["", ""];
  let line = 0;
  let room = perLine - id.length - 1;
  for (const w of words) {
    if (lines[line].length + w.length + 1 > room) {
      if (line === 1) {
        lines[1] = (lines[1] + " " + w).slice(0, perLine - 1).trimEnd() + "…";
        return [lines[0], lines[1].trim()];
      }
      line = 1;
      room = perLine;
    }
    lines[line] += (lines[line] ? " " : "") + w;
  }
  return [lines[0], lines[1]];
}

/** What can be picked to centre the map on: claims, questions, reader questions and beats, in that order. */
export function focusable(nodes: MapNode[]): { kind: string; items: MapNode[] }[] {
  const groups: [string, MapNode["kind"]][] = [
    ["Claims", "claim"],
    ["Questions", "question"],
    ["Reader questions", "reader"],
    ["Beats", "beat"],
  ];
  return groups.map(([kind, k]) => ({ kind, items: nodes.filter((n) => n.kind === k).sort((a, b) => natural(a.id, b.id)) })).filter((g) => g.items.length);
}
