// The Overview, Review and Sources screens' own logic: the line of standing, claims by question,
// what does not fit, whose move, ruling choices, the digest's groups and undo state, "last
// looked", sample rates and why they moved, passages, and the sources table's rows and filters.
import { test } from "vitest";
import assert from "node:assert/strict";
import { activeSettlements, advanceLooked, byQuestion, digestGroups, doesNotFit, inquiryLine, meetsButHeld, move, ruleWords, rulings, standingCounts } from "@/screens/overview/logic";
import type { SettlementRow } from "@/screens/overview/reads";
import { claimId, passagesOf, rateWords, whyRate } from "@/screens/review/logic";
import { filterRows, sourceRows } from "@/screens/sources/logic";
import type { Assessment, Claim, Source } from "@/logic/types";
import type { StandingView } from "@/logic/standing";

const view = (standing: StandingView["standing"]): StandingView => ({ standing, settled: "default", rule: null, reasons: [], checks: [], provisional: false });

test("one line of standing for the inquiry", () => {
  const counts = standingCounts([view("established"), view("probable"), view("probable"), view("set aside")]);
  assert.equal(inquiryLine(counts, 1, [{ status: "open" }, { status: "answered" }]), "3 claims: 1 established, 2 probable. 1 item waits on a person. 1 of 2 questions open.");
  assert.equal(inquiryLine(standingCounts([]), 0, []), "No claims yet. Nothing waits on a person.");
});

test("established claims are grouped under the question whose answer cites them", () => {
  const questions = [
    { id: "Q1", text: "One?", answer: "Yes [C2], and C3." },
    { id: "Q2", text: "Two?", answer: null },
  ];
  const groups = byQuestion(["C1", "C2", "C3"], questions, { Q2: "C1 says so" });
  assert.deepEqual(groups, [
    { question: { id: "Q1", text: "One?" }, ids: ["C2", "C3"] },
    { question: { id: "Q2", text: "Two?" }, ids: ["C1"] },
  ]);
  assert.deepEqual(byQuestion(["C9"], questions), [{ question: null, ids: ["C9"] }]);
});

test("what does not fit: claims citing nothing, sources nothing cites", () => {
  const claims = [
    { id: "C1", status: "asserted", sources: [], about: [] },
    { id: "C2", status: "asserted", sources: ["A1"], about: ["A2"] },
    { id: "C3", status: "retracted", sources: [], about: [] },
    { id: "C4", status: "asserted", sources: [], about: [], citations: [{ ref: "T1§x", role: "evidence" }] },
  ] as unknown as Claim[];
  const sources = [{ id: "A1" }, { id: "A2" }, { id: "A3", cited_by: [] }, { id: "T1" }] as unknown as Source[];
  assert.deepEqual(doesNotFit({ claims, sources }), { unsourced: ["C1", "C4"], uncited: ["A3"] });
});

test("whose move: the record's agent marker becomes words", () => {
  assert.deepEqual(move("person", "Rule on C8: why"), { who: "you", text: "Rule on C8: why" });
  assert.deepEqual(move(undefined, "agent: cite A9 as what C2 is about"), { who: "agent", text: "Cite A9 as what C2 is about" });
  assert.deepEqual(move("agent", "Find a second source"), { who: "agent", text: "Find a second source" });
});

test("ruling: the derived standing needs no reason; establishing what meets a rule agrees with it", () => {
  const plain = rulings("probable", []);
  assert.deepEqual(plain.map((r) => [r.standing, r.derived, Boolean(r.given)]), [
    ["established", false, false],
    ["probable", true, false],
    ["not established", false, false],
    ["contested", false, false],
  ]);
  const held = rulings("probable", ["2 sources of independent origin", "Meets background.v2, but a person must read it."]);
  assert.equal(meetsButHeld(held.length ? ["Meets background.v2, but a person must read it."] : []), "background.v2");
  assert.equal(held[0].given, "Read by a person; it meets background.v2.");
  assert.equal(rulings(null)[2].derived, true);
});

const row = (over: Partial<SettlementRow>): SettlementRow => ({ id: "x", act: "settle", item: "C1", ...over });

test("the digest groups settlements by way and rule, and knows which are still in force", () => {
  const rows = [
    row({ id: "s1", item: "C2", item_type: "claim", way: "standard", rule: "document.v2", at: "2026-11-24T10:00:00Z" }),
    row({ id: "s2", item: "C3", item_type: "claim", way: "standard", rule: "document.v2", at: "2026-11-24T10:00:01Z" }),
    row({ id: "s3", item: "A1", item_type: "source", way: "standard", rule: "grade.v1", at: "2026-11-24T10:00:02Z" }),
    row({ id: "r1", act: "reopen", item: "C2", at: "2026-11-24T11:00:00Z" }),
    row({ id: "p1", act: "person", item: "C2", standing: "not established", at: "2026-11-24T11:00:00Z" }),
    row({ id: "old", item: "C9", item_type: "claim", way: "standard", rule: "document.v2", at: "2026-11-20T10:00:00Z" }),
  ];
  const d = digestGroups(rows, "2026-11-23T00:00:00Z");
  assert.deepEqual(d.settled.map((g) => [g.way, g.rule, g.rows.length]), [
    ["standard", "document.v2", 2],
    ["standard", "grade.v1", 1],
  ]);
  assert.deepEqual(d.settled[0].rows.map((r) => [r.item, r.inForce]), [["C2", false], ["C3", true]]);
  assert.equal(d.ruled.length, 1);
  assert.equal(d.reopened.length, 1);
  assert.equal(d.total, 5);
  assert.equal(digestGroups(rows, "").settled[0].rows.length, 3);
  assert.deepEqual([...activeSettlements(rows).keys()].sort(), ["A1", "C3", "C9"]);
  assert.equal(ruleWords("document.v2+number.v1"), "claims about what a document says and computed numbers");
});

test("last looked moves on only after a gap, so a reload keeps the same window", () => {
  const first = advanceLooked(null, "2026-11-24T09:00:00Z");
  assert.deepEqual(first, { last: "2026-11-24T09:00:00Z", previous: "" });
  const reload = advanceLooked(first, "2026-11-24T09:10:00Z");
  assert.equal(reload.previous, "");
  const later = advanceLooked(reload, "2026-11-24T15:00:00Z");
  assert.deepEqual(later, { last: "2026-11-24T15:00:00Z", previous: "2026-11-24T09:10:00Z" });
});

test("sample rates in words, and why a rule's rate moved", () => {
  assert.equal(rateWords(0.1), "1 in 10");
  assert.equal(rateWords(0.25), "1 in 4");
  assert.equal(rateWords(1), "every item");
  assert.equal(rateWords(0.3), "30 percent");
  assert.equal(whyRate(undefined, undefined), "The starting rate: no audit has moved it yet.");
  assert.equal(whyRate({ mode: "tightened", switches: [{ from: "normal", to: "tightened", after: 4 }] }, undefined), "Tightened after two of the last five audits disagreed.");
  assert.equal(whyRate({ mode: "normal", results: ["disagree", "agree", "agree"] }, { settled: 3, audited: 3, agreed: 2, disagreed: 1, escapes: 0, error_rate: 0.33 }), "2 agreements in a row; ten in a row relax it.");
});

test("passages of a claim, and a typed claim id", () => {
  const json = JSON.stringify({ passages: [{ claim: "C3", source: "A9", text: "a" }, { claim: "C3", source: "A9", text: "b", withdrawn: { at: "x" } }, { claim: "C4", source: "A9", text: "c" }] });
  assert.deepEqual(passagesOf(json, "C3").map((p) => p.text), ["a"]);
  assert.deepEqual(passagesOf("not json", "C3"), []);
  assert.equal(claimId(" c3 "), "C3");
  assert.equal(claimId("A3"), null);
});

test("sources: what cites each, who read it, its origin, and the filters", () => {
  const sources = [
    { id: "A1", title: "One", grade: "A", kind: "web", cited_by: [], read_by: [{ actor: "human:ana", ts: "t" }, { actor: "agent:x", ts: "t" }], custody: { ts: "t", sha256: "ab" } },
    { id: "A2", title: "Two", grade: "?", cited_by: ["C9"], read_by: [], custody: null },
    { id: "A3", title: "Three", grade: "C", cited_by: [], custody: { ts: "t" } },
  ] as unknown as Source[];
  const claims = [{ id: "C1", sources: ["A1"], about: [] }] as unknown as Claim[];
  const assessments = new Map<string, Assessment>([
    ["A1", { item: "A1", item_type: "source", way: "exception", standing: null, rule: "grade.v1", reasons: [], checks: [], why: "The only support for C1.", evidence: { same_origin_as: ["A3"] } }],
  ]);
  const rows = sourceRows(sources, claims, assessments);
  assert.deepEqual(rows.map((r) => [r.source.id, r.citedBy, r.readers, r.held, r.exception]), [
    ["A1", ["C1"], ["ana"], true, "The only support for C1."],
    ["A2", ["C9"], [], false, null],
    ["A3", [], [], false, null],
  ]);
  assert.deepEqual(rows[0].sameOrigin, ["A3"]);
  const none = { grade: "", cited: "", read: "", kind: "", q: "", flag: "" };
  assert.deepEqual(filterRows(rows, { ...none, cited: "no" }).map((r) => r.source.id), ["A3"]);
  assert.deepEqual(filterRows(rows, { ...none, grade: "?" }).map((r) => r.source.id), ["A2"]);
  assert.deepEqual(filterRows(rows, { ...none, read: "person" }).map((r) => r.source.id), ["A1"]);
  assert.deepEqual(filterRows(rows, { ...none, flag: "1" }).map((r) => r.source.id), ["A1"]);
  assert.deepEqual(filterRows(rows, { ...none, kind: "not recorded" }).map((r) => r.source.id), ["A2", "A3"]);
  assert.deepEqual(filterRows(rows, { ...none, q: "c9" }).map((r) => r.source.id), ["A2"]);
});
