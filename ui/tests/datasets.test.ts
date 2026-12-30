// The Datasets screen's reading of the data feature: rights in words, caveats, derivations, and
// bringing a dataset in as one decision.
import { test } from "vitest";
import assert from "node:assert/strict";
import {
  acquireSteps,
  caveatsFor,
  describeSpec,
  excludedWords,
  handOfDerivation,
  idFrom,
  needsWords,
  prohibition,
  redistributionWords,
  shown,
  summarizeInferred,
  tallyNumbers,
  unrecorded,
  type Dataset,
  type NumberRow,
} from "@/screens/datasets/logic";

const dataset = (over: Partial<Dataset> = {}): Dataset => ({
  id: "eji",
  title: "EJI 2024",
  publisher: "CDC",
  release_id: "r1",
  current_release: "r1",
  pinned_at: null,
  pinned_by: null,
  rows: 10,
  redistribution: "allowed",
  redistribute_to: [],
  license: "Public domain",
  attribution: null,
  prohibited_uses: ["do not rank tracts by health"],
  issues: [{ id: "I1", title: "Modelled", severity: "warning", effect: "smooths", misuse: "reading as measured", instead: "say modelled", fields: [] }],
  fields: [],
  read: "pallet show",
  ...over,
});

test("rights are said in plain words, and an unknown is never read as allowed", () => {
  assert.equal(redistributionWords("allowed"), "may be republished");
  assert.equal(redistributionWords("prohibited"), "may not be republished");
  assert.equal(redistributionWords("restricted", ["the desk"]), "may be shared only with the desk");
  assert.equal(redistributionWords(null), "not known whether it may be republished");
  assert.equal(prohibition("do not rank tracts"), "Do not rank tracts");
});

test("caveats travel with a dataset id, and an id that is not pinned says so", () => {
  const out = caveatsFor(["dataset:eji", "eji", "other"], { datasets: [dataset()] });
  assert.equal(out.length, 2);
  assert.equal(out[0].known, true);
  assert.deepEqual(out[0].prohibited, ["do not rank tracts by health"]);
  assert.equal(out[1].known, false);
});

test("a derivation reads as one line, with what was left out", () => {
  assert.equal(describeSpec({ from: "figure:town-air", op: "median", metric: "income", where: { county: "Dunmore" } }), "median of income over figure town-air where county = Dunmore");
  assert.equal(describeSpec({ from: "dataset:eji", op: "partial", x: "a", y: "b", control: "c" }), "partial Spearman ρ of a and b, accounting for c over dataset eji");
  assert.equal(excludedWords({ no_value: 11, other: 0 }), "Left out for having no value: 11 no value.");
  assert.equal(shown(0.0066324836123), "0.0066324836");
});

test("whose a derivation is, and the tally shows the agent's kept drafts apart", () => {
  const rows: NumberRow[] = [
    { id: "C1", status: "asserted", text: "", value: null, unit: null, numbers: [{ value: 587, digits: 0, text: "587", recorded: false }, { value: 40, digits: 0, text: "40", recorded: false }], derivations: [{ from: "figure:x", op: "count", number: "587", by: "agent:codex" }] },
    { id: "C2", status: "asserted", text: "", value: "9.4", unit: "%", numbers: [{ value: 9.4, digits: 1, text: "9.4", recorded: true }], derivations: [{ from: "figure:x", op: "max", by: "human:ana" }] },
    { id: "C3", status: "asserted", text: "", value: null, unit: null, numbers: [{ value: 12, digits: 0, text: "12", recorded: false }], derivations: [] },
  ];
  assert.equal(handOfDerivation(rows[0].derivations[0]), "agent");
  assert.deepEqual(tallyNumbers(rows), { claims: 3, recorded: 2, byAgent: 1, byPerson: 1, missing: 1 });
  assert.deepEqual(unrecorded(rows[0]).map((n) => n.text), ["40"]);
  assert.deepEqual(unrecorded(rows[1]), []);
});

test("what was inferred reads as a summary, and the rights are asked apart", () => {
  const s = summarizeInferred([
    { field: "title", value: "EJI", by: "stringer", how: "the source's title" },
    { field: "publisher", value: "eji.cdc.gov", by: "stringer", how: "the site" },
    { field: "shape.fields.geoid.type", value: "integer", by: "pallet", how: "cells" },
    { field: "shape.fields.rate.type", value: "number", by: "pallet", how: "cells" },
    { field: "shape.fields.name.type", value: "string", by: "pallet", how: "cells" },
    { field: "shape.fields.rate.tokens.-999", value: "suppressed", by: "pallet", how: "marker" },
    { field: "shape.key", value: ["geoid"], by: "pallet", how: "unique" },
    { field: "shape.review_tokens", value: "NA?", by: "pallet", how: "unsure" },
  ]);
  assert.deepEqual(s.about.map((a) => a.label), ["Title", "Publisher"]);
  assert.deepEqual(s.types.map(([t]) => t), ["integer", "number", "string"]);
  assert.deepEqual(s.markers, [{ field: "rate", token: "-999", state: "suppressed" }]);
  assert.equal(s.key, "geoid");
  assert.deepEqual(s.review, ["NA?"]);
  assert.deepEqual(needsWords(["rights.redistribution", "publisher"]), ["Who publishes it: neither the file nor the notebook's record says"]);
});

test("the acquire job's steps, from progress and from the result", () => {
  assert.deepEqual(acquireSteps("shape", null, false).map((s) => s.state), ["done", "running", "waiting", "waiting"]);
  assert.deepEqual(acquireSteps("release", null, true).map((s) => s.state), ["done", "done", "failed", "waiting"]);
  const done = acquireSteps("pin", { ok: true, steps: [{ step: "capture", ok: true }, { step: "shape", ok: true }, { step: "release", ok: true }] }, false);
  assert.deepEqual(done.map((s) => s.state), ["done", "done", "done", "done"]);
  const stopped = acquireSteps("shape", { ok: false, steps: [{ step: "capture", ok: true }, { step: "shape", ok: false, message: "bad rows" }] }, false);
  assert.deepEqual(stopped.map((s) => s.state), ["done", "failed", "waiting", "waiting"]);
  assert.equal(stopped[1].message, "bad rows");
  assert.equal(idFrom("AIR_2024_New_Westmark.csv"), "air_2024_new_westmark");
});

import { lastDraftWords, openExceptions, viaWords, type DataPicture as Pic } from "@/screens/datasets/logic";

test("exceptions come from the record and are shown only while their number has no derivation", () => {
  const row = (id: string, derived: boolean) => ({
    id,
    status: "asserted",
    text: "",
    value: null,
    unit: null,
    numbers: [{ value: 82, digits: 0, text: "82", recorded: false }],
    derivations: derived ? [{ from: "figure:x", op: "sum", number: "82" }] : [],
  });
  const pic = {
    numbers: [row("C2", false), row("C3", true)],
    exceptions: [
      { claim: "C2", number: "82", result: 27.3, reason: "It gives 27.3", via: "story/proposals/derivations.jsonl" },
      { claim: "C3", number: "82", result: 1, reason: "x", via: "derivation-draft" },
      { claim: "C9", number: "1", result: null, reason: "gone" },
    ],
  } as unknown as Pic;
  assert.deepEqual(openExceptions(pic).map((x) => x.claim), ["C2"]);
  assert.equal(viaWords("story/proposals/derivations.jsonl"), "from the agent's work");
  assert.equal(viaWords("derivation-draft"), "asked for a draft");
  assert.equal(lastDraftWords({ ts: "", by: "human:a", proposed: 3, kept: 1, refused: 2 }), "The agent proposed 3 derivations; each was run against the data: 1 reproduced its number and was kept as the agent's, and 2 did not reproduce.");
  assert.equal(lastDraftWords({ ts: "", by: "human:a", proposed: 0, kept: 0, refused: 0, message: "Could not be reached." }), "Could not be reached.");
});
