// Looking at the data: the history of what was looked at, the contact sheet, the quiet line, the
// statistics behind "This figure", following a job, and reading a figure.
import { test } from "vitest";
import assert from "node:assert/strict";
import { back, forward, groupViews, honestyLine, inputKey, splitGroup, startHistory, statLine, step, toolNotes, describeInput, orderOptions, type View } from "@/screens/look/logic";
import { association, bin, boundaryCenter, jointRankFit, quantiles, ranks } from "@/screens/look/stats";
import { isJob, newer, stepOf, type JobRecord } from "@/screens/look/job";
import { checkAreas, checkFigure, checkIndex } from "@/screens/look/figure";
import { bounded, viewBox } from "@/screens/look/navigation";
import { parseCsv } from "@/screens/look/parts";

const view = (over: Partial<View>): View => ({ id: "v", kind: "relationship", title: "t", what: "", fields: [], form: "scatterplot", file: "a.svg", url: "/u", n: 10, stat: null, caution: null, show_args: {}, ...over });

test("every re-cut is a step; back and forward walk them; the same look is not a new step", () => {
  let h = startHistory();
  h = step(h, { focus: "income" });
  h = step(h, { by: "county" });
  assert.equal(h.steps.length, 3);
  assert.equal(step(h, { by: "county" }), h);
  h = back(back(h));
  assert.equal(h.at, 0);
  assert.equal(back(h), h);
  h = forward(h);
  assert.equal(h.steps[h.at].focus, "income");
  h = step(h, { x: "traffic" });
  assert.equal(h.steps.length, 3, "a new look after going back drops the old future");
  assert.notEqual(inputKey("t", h.steps[1]), inputKey("t", h.steps[2]));
  assert.equal(describeInput(h.steps[2]), "centred on income, across traffic");
});

test("the contact sheet puts relationships first and drops what was not drawn", () => {
  const g = groupViews([view({ id: "d", kind: "distribution" }), view({ id: "r", kind: "relationship" }), view({ id: "x", kind: "breakdown", url: null })]);
  assert.deepEqual(g.map((x) => x.kind), ["relationship", "distribution"]);
});

test("a view's numbers carry their n and what the extreme rows do", () => {
  assert.equal(statLine(view({ n: 562, stat: { name: "spearman_rho", value: -0.615, n: 562, without_top_rows: { dropped: 10, value: -0.594 } } })), "n = 562 · Spearman ρ -0.615 · without the 10 most extreme rows: -0.594");
});

test("the quiet line counts what was compared and says a pattern is a lead", () => {
  const line = honestyLine({ mode: "explore", comparisons_examined: { pairs: 3, breakdowns: 1 } }, 4);
  assert.match(line, /3 pairs of measures and 1 breakdown/);
  assert.match(line, /4 views opened/);
  assert.match(line, /lead to test, not a finding/);
  assert.match(honestyLine({ mode: "reduced", comparisons_examined: { pairs: null, breakdowns: null } }, 0), /Only the views drawn/);
  assert.deepEqual(toolNotes(["3 pairs looked at. A pattern found by looking at many is a lead to test, not a finding.", "Small multiples share scales."]), ["3 pairs looked at.", "Small multiples share scales."]);
});

test("a split view says which group it is", () => {
  assert.equal(splitGroup("by-calder-county-rel-income--traffic", ["Calder County"]), "Calder County");
  assert.equal(splitGroup("by-north-alder-county-dist-income", []), "North Alder County");
  assert.equal(splitGroup("rel-income--traffic"), null);
});

test("the best option first", () => {
  const o = (rank: number) => ({ rank }) as never;
  const { best, rest } = orderOptions({ spec: { claim: null, chosen: 2, options: [o(1), o(2), o(3)], caveats: [], vizier_version: null } });
  assert.equal((best as { rank: number }).rank, 2);
  assert.deepEqual(rest.map((x) => (x as { rank: number }).rank), [1, 3]);
});

test("rank statistics: ties, Spearman, partial and joint fit", () => {
  assert.deepEqual(ranks([10, 20, 20, 30]), [1, 2.5, 2.5, 4]);
  const rows = Array.from({ length: 12 }, (_, i) => ({ values: { x: i, y: i * 2 + (i % 3), z: i % 4 } }));
  const a = association(rows, "x", "y", "z");
  assert.equal(a.n, 12);
  assert.ok(a.raw! > 0.95);
  assert.ok(a.adjusted !== null && a.adjusted > 0.9);
  const fit = jointRankFit(a)!;
  assert.ok(fit >= 0 && fit <= 1);
  assert.equal(association(rows.slice(0, 9), "x", "y").raw, null, "under ten rows there is no estimate");
  assert.deepEqual(quantiles([4, 1, 3, 2, null], [0.5]), [2.5]);
  assert.equal(bin(5, [1, 4, 9]), 2);
  assert.equal(bin(null, [1]), -1);
  assert.deepEqual(boundaryCenter("M0,0L10,0L10,20Z"), [5, 10]);
  assert.equal(boundaryCenter("M0,0C1,1,2,2,3,3"), null);
});

test("following a job: a finished record wins, and steps are read from progress", () => {
  const running: JobRecord = { id: "job-1", state: "running", progress: { step: "build" } };
  const done: JobRecord = { id: "job-1", state: "done", result: 1 };
  assert.equal(newer(running, done), done);
  assert.equal(newer(done, running), done);
  assert.equal(newer(running, { id: "job-2", state: "done" }), running);
  assert.equal(stepOf(running), "build");
  assert.ok(isJob(running));
  assert.ok(!isJob({ id: "x", state: "running" }));
});

test("a figure is checked before it is drawn", () => {
  assert.throws(() => checkIndex({ version: 2, figures: [] }));
  assert.deepEqual(checkIndex({ version: 1, figures: [{ id: "town-air", title: "T" }] }), [{ id: "town-air", title: "T" }]);
  const def = checkFigure({ title: "T", geography: "G", regionLabel: "County", method: "", sources: ["F1"], width: 10, height: 10, parts: ["a.json"], metrics: [{ id: "a", label: "A", unit: "u", period: "p", digits: 1 }, { id: "b", label: "B", unit: "u", period: "p", digits: 1 }] });
  assert.throws(() => checkFigure({ ...def, metrics: def.metrics.slice(0, 1) }));
  const f = checkAreas(def, [{ id: "1", label: "One", region: "R", values: { a: 1, b: null }, path: "M0,0L1,0L1,1Z" }]);
  assert.equal(f.rows.length, 1);
  assert.ok(!("parts" in f));
  assert.throws(() => checkAreas(def, [{ id: "1", label: "One", region: "R", values: { a: Number.NaN, b: 1 }, path: "" }]));
});

test("the map camera stays inside the frame", () => {
  assert.deepEqual(bounded(0, 0, 2), { zoom: 2, x: 0.25, y: 0.25 });
  assert.equal(bounded(0.5, 0.5, 100).zoom, 16);
  assert.equal(viewBox({ x: 0.5, y: 0.5, zoom: 2 }, 100, 200), "25 50 50 100");
});

test("CSV with quotes and newlines inside them", () => {
  assert.deepEqual(parseCsv('a,b\n"x, y","he said ""hi"""\r\n1,"two\nlines"\n'), [["a", "b"], ["x, y", 'he said "hi"'], ["1", "two\nlines"]]);
});
