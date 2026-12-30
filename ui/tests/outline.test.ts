// The Outline screen's reading of a projection: the next move, readiness in words, the piece read
// whole, the review split and the sign-off's conditions.
import { test } from "vitest";
import assert from "node:assert/strict";
import { draftable, moveTarget, nextMove, pieceWhole, readinessWords, signoffConditions, splitReview, type Beat, type Projection } from "@/screens/outline/logic";
import type { Assessment } from "@/logic/types";

const beat = (over: Partial<Beat>): Beat => ({ id: "B1", function: "answer", says: "", reader_questions: [], claims: [], ...over });
const projection = (over: Partial<Projection>): Projection => ({ id: "P1", audience: null, form: "answer", title: "T", state: "planned", beats: [], definitions: [], unknowns: [], findings: [], ...over });

test("the next move names exactly what it needs; signing off is not a move", () => {
  const p = projection({ state: "planned", track: [{ state: "planned", needs: [] }, { state: "outlined", needs: ["B1 needs one sentence saying what it tells the reader."] }] });
  assert.deepEqual(nextMove(p), { to: "outlined", needs: ["B1 needs one sentence saying what it tells the reader."] });
  assert.equal(nextMove(projection({ state: "verification" })), null);
});

test("readiness reads in words, naming what holds a beat back", () => {
  assert.equal(readinessWords(beat({ readiness: { state: "waiting", ready: false, held: [{ id: "C4", why: "asserted, not verified" }], note: "" } })).text, "Held back by C4 (asserted, not verified)");
  assert.equal(readinessWords(beat({ readiness: { state: "ready", ready: true, held: [], note: "" } })).ready, true);
});

test("the piece read whole puts proposals in place, and only ready beats without text are draftable", () => {
  const ready = { state: "ready" as const, ready: true, held: [], note: "" };
  const beats = [beat({ id: "B1", draft: "kept", readiness: ready }), beat({ id: "B2", proposal: { text: "proposed" }, readiness: ready }), beat({ id: "B3", readiness: ready }), beat({ id: "B4" })];
  assert.deepEqual(pieceWhole(beats).map((x) => x.from), ["kept", "proposed", "none", "none"]);
  assert.deepEqual(draftable(beats).map((b) => b.id), ["B3"]);
  assert.equal(moveTarget(0, 4, -1), null);
  assert.equal(moveTarget(3, 4, 1), null);
  assert.equal(moveTarget(1, 4, 1), 2);
});

test("the review splits into what blocks, what needs a ruling and what only warns", () => {
  const split = splitReview({
    layers: [
      { id: "truth", label: "Truth", ruling: true, findings: [{ layer: "truth", kind: "uncited", message: "m", key: "t1" }] },
      { id: "publishability", label: "Publishability", ruling: true, held: "Held until the truth findings are settled.", findings: [] },
      { id: "evidence", label: "Evidence", ruling: false, findings: [{ layer: "evidence", kind: "unopened", message: "m", key: "e1" }, { layer: "evidence", kind: "unopened", message: "m", key: "e2", ruling: { ruling: "dismissed" } }] },
    ],
  });
  assert.equal(split.truth.length, 1);
  assert.equal(split.held, "Held until the truth findings are settled.");
  assert.equal(split.warnings, 1);
});

test("sign-off conditions: the lede needs acknowledging unless a person ruled it established", () => {
  const p = projection({ state: "verification", beats: [beat({ claims: ["C1", "C2"], draft: "x" })], gate: { pass: true, count: 0, sentences: 3, unread_passages: 0 }, manuscriptCurrent: true, manuscript: { version: "v2" } });
  const review = splitReview({ layers: [{ id: "truth", label: "Truth", ruling: true, findings: [] }, { id: "publishability", label: "Publishability", ruling: true, findings: [] }] });
  const ruled = new Map<string, Assessment>([["C2", { item: "C2", item_type: "claim", way: "person", standing: "established", rule: null, reasons: [], checks: [], awaiting: false }]]);
  const before = signoffConditions(p, review, ruled, new Set());
  assert.deepEqual(before.lede, ["C1"]);
  assert.equal(before.conditions.find((c) => c.id === "lede")!.met, false);
  const after = signoffConditions(p, review, ruled, new Set(["C1"]));
  assert.ok(after.conditions.every((c) => c.met));
});
