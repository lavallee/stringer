// The story map: the layered layout, what a node rests on and what rests on it, and the picker.
import { test } from "vitest";
import assert from "node:assert/strict";
import { curve, focusable, layout, shortId, twoLines, walk, type MapEdge, type MapNode } from "@/screens/map/layout";

const node = (id: string, kind: MapNode["kind"], over: Partial<MapNode> = {}): MapNode => ({ id, kind, text: `${id} text`, standing: { tone: "plain", label: "" }, ...over });
const edge = (from: string, to: string): MapEdge => ({ id: `${from}>${to}`, from, to, kind: "rests-on", label: "rests on" });

test("lanes run from the story to the evidence, empty lanes are dropped", () => {
  const nodes = [node("A1", "source"), node("C1", "claim"), node("Q1", "question")];
  const g = layout(nodes, [edge("Q1", "C1"), edge("C1", "A1")], { cap: 10, open: new Set(), keep: new Set() });
  assert.deepEqual(g.lanes.map((l) => l.key), ["question", "claim", "source"]);
  assert.ok(g.at.get("Q1")!.x < g.at.get("C1")!.x);
  assert.match(curve(g.at.get("Q1")!, g.at.get("C1")!), /^M\d+,\d+ C/);
});

test("a long lane is capped, keeping gaps and what is asked for; show all opens it", () => {
  const nodes = Array.from({ length: 30 }, (_, i) => node(`C${i + 1}`, "claim", { gap: i === 29 }));
  const g = layout(nodes, [], { cap: 5, open: new Set(), keep: new Set(["C20"]) });
  const lane = g.lanes[0];
  assert.equal(lane.placed.length, 5);
  assert.equal(lane.hidden, 25);
  const ids = lane.placed.map((p) => p.node.id);
  assert.ok(ids.includes("C20") && ids.includes("C30"));
  assert.equal(layout(nodes, [], { cap: 5, open: new Set(["claim"]), keep: new Set() }).lanes[0].placed.length, 30);
});

test("walk follows what an item rests on, and what rests on it", () => {
  const edges = [edge("RQ1", "C1"), edge("C1", "A1"), edge("C1", "A2"), edge("B1", "C1")];
  assert.deepEqual([...walk(edges, "C1", "up")].sort(), ["A1", "A2"]);
  assert.deepEqual([...walk(edges, "C1", "down")].sort(), ["B1", "RQ1"]);
  assert.deepEqual([...walk(edges, "RQ1", "up")].sort(), ["A1", "A2", "C1"]);
});

test("labels and the picker", () => {
  assert.equal(shortId(node("P1/B2", "beat", { projection: "P1", beat: "B2" })), "P1 B2");
  const [a, b] = twoLines("C1", "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen", 20);
  assert.ok(a.length <= 20 && b.endsWith("…"));
  const groups = focusable([node("A1", "source"), node("C10", "claim"), node("C2", "claim"), node("Q1", "question")]);
  assert.deepEqual(groups.map((g) => g.kind), ["Claims", "Questions"]);
  assert.deepEqual(groups[0].items.map((n) => n.id), ["C2", "C10"]);
});
