// The Questions screen's own logic: scopes and filters on notes, what bears on a question and
// how it stands, what changed since an answer was written, the reporting timeline, links,
// stale edits and the comparison pair.
import { test } from "vitest";
import assert from "node:assert/strict";
import {
  answerOf,
  assignmentState,
  bearingClaims,
  citationChanges,
  citedIds,
  defaultPair,
  filterNotes,
  isStale,
  linkedTo,
  noteAuthors,
  orderQuestions,
  parsePair,
  plainMove,
  questionStanding,
  scopeLabel,
  scopeOf,
  sinceWritten,
  timeline,
  towardAnAnswer,
} from "@/screens/questions/logic";
import { questionInView } from "@/screens/questions/reader-actions";
import type { Assessment, Claim, Question, QuestionEvidence, TrailEvent } from "@/logic/types";

const claim = (id: string, over: Partial<Claim> = {}): Claim => ({ id, text: id, status: "asserted", load_bearing: false, sources: [], about: [], corroboration: null, stances: [], rivals: [], tests: [], verified: [], ...over });
const note = (over: Partial<QuestionEvidence>): QuestionEvidence => ({ date: "2026-08-13", text: "", answers: null, zero_yield: null, sources: [], ...over });
const question = (over: Partial<Question> = {}): Question => ({ id: "Q1", text: "Did it fall?", status: "open", path: "q.md", reopen_when: [], ...over });
const assessment = (item: string, over: Partial<Assessment>): Assessment => ({ item, item_type: "claim", way: "default", standing: "probable", rule: null, reasons: [], checks: [], ...over });

test("questions are ordered open, parked, answered, closed, then by number", () => {
  const qs = [question({ id: "Q3", status: "answered" }), question({ id: "Q10", status: "open" }), question({ id: "Q2", status: "closed" }), question({ id: "Q4", status: "dormant" }), question({ id: "Q1", status: "open" })];
  assert.deepEqual(orderQuestions(qs).map((q) => q.id), ["Q1", "Q10", "Q4", "Q3", "Q2"]);
});

test("a note's scope in words, with why a probe came back empty", () => {
  assert.equal(scopeOf(note({ answers: "narrower" })), "narrower");
  assert.equal(scopeOf(note({ answers: "as-worded", zero_yield: "saturated" })), "empty");
  assert.equal(scopeLabel(note({ zero_yield: "corpus-gap" })), "Empty probe: the available records lack the evidence");
  assert.equal(scopeLabel(note({ zero_yield: "new-cause" })), "Empty probe: new cause");
  assert.equal(scopeLabel(note({})), "Scope not recorded");
});

test("notes filter by scope, by cited source and by words, and keep their positions", () => {
  const notes = [note({ answers: "as-worded", sources: ["A9"], text: "budget total" }), note({ answers: "adjacent", sources: ["A2"], text: "ports" }), note({ answers: "as-worded", sources: ["A2", "A9"], text: "levy" })];
  const titles = new Map([["A2", { title: "Station locator" }]]);
  assert.deepEqual(filterNotes(notes, { scope: "as-worded" }, titles).map((n) => n.index), [0, 2]);
  assert.deepEqual(filterNotes(notes, { cites: "A2" }, titles).map((n) => n.index), [1, 2]);
  assert.deepEqual(filterNotes(notes, { term: "a9" }, titles).map((n) => n.index), [0, 2]);
  assert.deepEqual(filterNotes(notes, { term: "station" }, titles).map((n) => n.index), [1, 2]);
});

test("cited ids: bracketed always, bare only when known, never inside a quotation", () => {
  const known = (id: string) => ["C1", "A4"].includes(id);
  assert.deepEqual(citedIds("Fell [C1, verified] per A4 and Q2 2024.", known), ["C1", "A4"]);
  assert.deepEqual(citedIds("> ~~~ quotation\n> see [C9]\n> ~~~\n\nNothing else.", known), []);
  assert.deepEqual(citationChanges("[C1] and A4", "[C1] and [C5]", (id) => ["C1", "A4", "C5"].includes(id)), { added: ["C5"], removed: ["A4"] });
});

test("the claims that bear on a question, and the one line on where it stands", () => {
  const q = question({ status: "answered", answer: "Yes [C1].", evidence: [note({ sources: ["A2"], text: "See C3." })] });
  const claims = [claim("C1"), claim("C2", { sources: ["A2"] }), claim("C3"), claim("C4", { sources: ["A7"] })];
  const known = (id: string) => /^(C[1-4]|A2|A7)$/.test(id);
  assert.deepEqual(bearingClaims(q, { claims, answers: {} }, known).map((r) => [r.claim.id, r.why]), [["C1", "answer"], ["C2", "source"], ["C3", "note"]]);
  const assessments = new Map([
    ["C1", assessment("C1", { way: "standard", standing: "established" })],
    ["C2", assessment("C2", { way: "exception", standing: "contested" })],
    ["A2", assessment("A2", { item_type: "source", way: "exception", standing: null })],
  ]);
  const s = questionStanding(q, { claims, answers: {} }, assessments, known);
  assert.equal(s.line, "1 of 3 claims established; 2 items need you");
  assert.equal(questionStanding(question(), { claims: [], answers: {} }, null, known).line, "Nothing recorded yet");
});

test("toward an answer: established, then what is missing by whose move, in plain words", () => {
  const claims = [claim("C1"), claim("C2"), claim("C3"), claim("C4")];
  const assessments = new Map([
    ["C1", assessment("C1", { way: "standard", standing: "established" })],
    ["C2", assessment("C2", { way: "person", awaiting: true, why: "A claim of absence." })],
    ["C3", assessment("C3", { way: "exception", standing: "contested", why: "The number does not reproduce." })],
    ["C4", assessment("C4", { next: "agent: cite A9 as what C4 is about (flip claim source add C4 --about …) and record the passage" })],
  ]);
  const t = towardAnAnswer(claims.map((c) => ({ claim: c })), assessments);
  assert.deepEqual([t.established, t.yours, t.contested, t.agents].map((g) => g.map((r) => r.claim.id)), [["C1"], ["C2"], ["C3"], ["C4"]]);
  assert.equal(t.agents[0].need, "Cite A9 as what C4 is about and record the passage");
  assert.equal(plainMove(null), "");
});

test("since written: a status moved against the saved record, or contested now", () => {
  const claims = [claim("C1", { status: "verified" }), claim("C2"), claim("C3")];
  const assessments = new Map([["C3", assessment("C3", { way: "exception", standing: "contested" })]]);
  const withReceipt = sinceWritten({ cited: ["C1", "C2", "C3"], claims, assessments, receipt: { C1: { status: "asserted" }, C2: { status: "asserted" } }, at: "2026-08-13", events: [] });
  assert.equal(withReceipt.basis, "receipt");
  assert.deepEqual(withReceipt.rows.map((r) => [r.id, r.was]), [["C1", "asserted"], ["C3", undefined]]);
  const events: TrailEvent[] = [
    { at: "2026-08-12T00:00:00Z", verb: "Verified", ref: "C2", op: "claim.status", text: "old" },
    { at: "2026-09-01T00:00:00Z", verb: "Verified", ref: "C2", op: "claim.status", text: "verified" },
    { at: "2026-09-01T00:00:00Z", verb: "Read", ref: "C2", op: "source.read", text: "" },
  ];
  const fromTrail = sinceWritten({ cited: ["C2"], claims, assessments: null, receipt: null, at: "2026-08-13T00:00:00Z", events });
  assert.deepEqual(fromTrail.rows.map((r) => r.detail), ["Verified verified"]);
  assert.equal(sinceWritten({ cited: ["C2"], claims, assessments: null, at: null, events }).basis, "none");
});

test("a paired exchange shows once, the question asked above the reply", () => {
  const a = {
    id: "R1",
    route: "interview",
    holder: "Press office",
    prompt: "When?",
    steps: [
      { kind: "asked", text: "First email", at: "t1", by: "human:x" },
      { kind: "asked", text: "Same definition?", at: "t2", by: "human:x" },
      { kind: "reply", text: "Unchanged.", at: "t2", by: "human:x", attribution: "spokesperson" },
    ],
  };
  assert.deepEqual(timeline(a).map((s) => [s.step.kind, s.asked ?? null]), [["asked", null], ["reply", "Same definition?"]]);
  assert.equal(assignmentState(a), "Replied");
  assert.equal(assignmentState({ ...a, steps: [] }), "Assigned; nothing done yet");
});

test("a note's author comes from the trail only when one entry matches", () => {
  const notes = [note({ text: "The adopted general fund total matches.", date: "2026-11-24" }), note({ text: "Other", date: "2026-11-24" })];
  const events: TrailEvent[] = [{ at: "2026-11-24T12:52:17Z", by: "human:dev", ref: "Q1", op: "question.note", verb: "Landed evidence on", text: "The adopted general fund total matches." }];
  assert.deepEqual([...noteAuthors("Q1", notes, events)], [[0, "human:dev"]]);
  assert.equal(noteAuthors("Q2", notes, events).size, 0);
});

test("links: reader questions it serves, beats that rest on it, siblings", () => {
  const q = question({ status: "answered", answer: "Yes [C1]." });
  const story = {
    audiences: { audiences: [{ id: "AU1", name: "Drivers", questions: [{ id: "RQ1", audience: "AU1", text: "Can I trust a charger?", question: "Q1" }, { id: "RQ2", text: "x", question: "Q2" }] }], orphans: [] },
    outline: { readerQuestions: [{ id: "RQ1", question: "Q1", text: "dup" }], projections: [{ id: "P1", title: "Piece", beats: [{ id: "B1", reader_questions: ["RQ1"], claims: [] }, { id: "B2", claims: ["C1"] }, { id: "B3", claims: ["C9"] }] }] },
  };
  const links = linkedTo(q, { claims: [claim("C1")], answers: {}, questions: [q, question({ id: "Q2" })] }, story, (id) => id === "C1");
  assert.deepEqual(links.readerQuestions.map((r) => [r.id, r.audienceName]), [["RQ1", "Drivers"]]);
  assert.deepEqual(links.beats.map((b) => [b.id, b.why]), [["B1", "answers RQ1"], ["B2", "uses C1"]]);
  assert.deepEqual(links.siblings.map((s) => s.id), ["Q2"]);
  assert.equal(answerOf(question({ answer: undefined }), { Q1: "From the index" }), "From the index");
});

test("an edit is stale when another version was saved or the text moved", () => {
  assert.equal(isStale({ base: "v2", original: "a" }, "v2", "a "), false);
  assert.equal(isStale({ base: "v2", original: "a" }, "v3", "a"), true);
  assert.equal(isStale({ base: "v2", original: "a" }, "v2", "b"), true);
  assert.deepEqual(parsePair("v1..v3", ["v1", "v2", "v3"]), ["v1", "v3"]);
  assert.equal(parsePair("v1..v9", ["v1", "v2"]), null);
  assert.deepEqual(defaultPair(["v1", "v2", "v3"]), ["v2", "v3"]);
  assert.equal(defaultPair(["v1"]), null);
});

test("a passage from the reader goes to the question on screen, else the first open one", () => {
  const wb = { live: { picture: { snapshot: { questions: [question({ id: "Q1", status: "answered" }), question({ id: "Q2", status: "open" })] } } } } as never;
  assert.equal(questionInView(wb, "#nb/x/questions/Q1?read=extract:A1"), "Q1");
  assert.equal(questionInView(wb, "#nb/x/claims?read=extract:A1"), "Q2");
  assert.equal(questionInView(wb, "#nb/x/questions/Q9"), "Q2");
});
