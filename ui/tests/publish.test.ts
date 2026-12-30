// Publish: the checklist in the order a person would fix it, how each fact was settled, rights
// left after the rules, and the reproduce coverage.
import { test } from "vitest";
import assert from "node:assert/strict";
import { checklist, coverageLine, remaining, resultTone, settledOrder, type Settled, type SourceRow } from "@/screens/publish/logic";

test("blocks are grouped per item and what only a person can clear comes first", () => {
  const list = checklist([
    { code: "not-established", ref: "C4", text: "C4 is asserted, not established." },
    { code: "figure-rights", ref: "town-air", text: "Figure town-air needs rights." },
    { code: "standards", ref: "C4", text: "The standards do not establish C4." },
    { code: "person", ref: "C1", text: "A person must settle C1." },
  ]);
  assert.deepEqual(list.map((b) => b.ref), ["C1", "C4", "town-air"]);
  assert.equal(list[0].where, "queue");
  assert.equal(list[1].texts.length, 2);
  assert.equal(list[2].where, "rights");
});

test("how each fact was settled: only cited claims, open ones first", () => {
  const row = (id: string, standing: string, way: Settled["way"], cited = true): Settled => ({ id, text: "", cited, standing, way, by: null, rule: null, standards: null, at: null, checks: [], how: "" });
  const out = settledOrder([row("C1", "established", "standard"), row("C2", "probable", "person"), row("C3", "not established", "default"), row("C4", "established", "person", false)]);
  assert.deepEqual(out.map((r) => r.id), ["C2", "C3", "C1"]);
});

test("rights left once the rules are applied", () => {
  const src = (id: string, decided = false): SourceRow => ({ id, title: id, url: null, grade: "A", kind: null, held: true, bytes: 1, dataset: false, figure: [], rights: { decided, publish: decided, reason: null }, suggestion: null });
  const left = remaining([src("A1"), src("A2"), src("A3", true)], [{ id: "us-federal-works", says: "", licence: "", sources: ["A1"], skipped: [] }]);
  assert.deepEqual(left.map((s) => s.id), ["A2"]);
});

test("the coverage line says recomputed, traced and neither", () => {
  assert.equal(coverageLine({ total: 97, reproduced: 2, traced: 59, notDerivable: 36, mismatched: 0 }), "Of 97 numbers the piece prints: 2 recomputed from the data, 59 only traced to a source or a claim, 36 neither.");
  assert.match(coverageLine({ total: 1, reproduced: 0, traced: 0, notDerivable: 0, mismatched: 1 }), /1 did not match/);
  assert.match(coverageLine(null), /did not report/);
  assert.equal(resultTone("MISMATCH"), "failed");
  assert.equal(resultTone("reproduced"), "passed");
  assert.equal(resultTone("traced"), "quiet");
});

