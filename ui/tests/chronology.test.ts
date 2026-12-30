// The chronology and cast screens' pure logic: timeline headings with mixed precision, the line
// that says how the record was built, and reading the dates a picked passage states.
import { test } from "vitest";
import assert from "node:assert/strict";
import { builtLine, datesIn, findAll, headings, monthHeading, query, sentenceAround, type EventRow } from "@/screens/chronology/model";

const row = (id: string, date: string | null, precision: EventRow["when"]["precision"]): EventRow => {
  const [y, m] = (date ?? "").split("-").map(Number);
  return {
    id,
    what: id,
    when: { date, precision, as_stated: "" },
    label: "",
    support: { level: "stated", why: "" },
    year: date ? y : null,
    month: date && m ? m : null,
    status: "kept",
    by: "agent:codex",
    at: "",
    held: [],
    merged_from: [],
    sources: [],
    cast: [],
    names: [],
    claims: [],
    members: [],
    conflicts: [],
  };
};

test("headings keep the server's order and put a year-only event under its year with no month", () => {
  const rows = [row("E4", "2025-12-31", "day"), row("E2", "2026", "year"), row("E6", "2026-01-02", "day"), row("E3", "2026-05", "month"), row("E1", "2026-05-04", "day")];
  const h = headings(rows);
  assert.deepEqual(
    h.map((y) => [y.year, y.count, y.months.map((m) => [m.month, m.rows.map((r) => r.id)])]),
    [
      [2025, 1, [[12, ["E4"]]]],
      [2026, 4, [[null, ["E2"]], [1, ["E6"]], [5, ["E3", "E1"]]]],
    ],
  );
  assert.equal(monthHeading(2026, null), "2026, month not stated");
  assert.equal(monthHeading(2026, 5), "May 2026");
});

test("undated rows have no heading", () => {
  assert.deepEqual(headings([row("E9", null, "undated")]), []);
});

test("the built line says how many, from what, by whom and what needs a person", () => {
  assert.equal(builtLine({ events: 142, sources: 31, by_agent: 142, need_you: 6 }, "events"), "142 events from 31 sources, read by the agent; 6 need you.");
  assert.equal(builtLine({ events: 1, sources: 1, by_agent: 0, need_you: 1 }, "events"), "1 event from 1 source, added by people; 1 needs you.");
  assert.equal(builtLine({ entries: 12, sources: 9, by_agent: 10, need_you: 0 }, "cast"), "12 people and organisations from 9 sources, 10 read by the agent, the rest added by people; nothing needs you.");
});

test("datesIn reads the dates a passage states, at the precision it states them", () => {
  const p = "WHEREAS, the Board adopted a TENTATIVE budget on March 24, 2026, and the 2026-27 levy; approved 14 August 2024; due 06/30/2027; in June 2025; in 2019.";
  assert.deepEqual(datesIn(p), [
    { as_stated: "March 24, 2026", date: "2026-03-24", precision: "day" },
    { as_stated: "2026-27", date: "2026", end: "2027", precision: "range" },
    { as_stated: "14 August 2024", date: "2024-08-14", precision: "day" },
    { as_stated: "06/30/2027", date: "2027-06-30", precision: "day" },
    { as_stated: "June 2025", date: "2025-06", precision: "month" },
    { as_stated: "2019", date: "2019", precision: "year" },
  ]);
  assert.deepEqual(datesIn("on May 4 the board met"), []);
});

test("a passage is the sentence around a find, widened a sentence at a time", () => {
  const text = "First one. The board adopted the budget on May 4, 2026. Then it adjourned. Last.";
  const at = text.indexOf("adopted");
  const s = sentenceAround(text, at, at + 7);
  assert.equal(text.slice(s.start, s.end), "The board adopted the budget on May 4, 2026.");
  const w = sentenceAround(text, at, at + 7, 1);
  assert.equal(text.slice(w.start, w.end), "First one. The board adopted the budget on May 4, 2026. Then it adjourned.");
});

test("findAll finds every exact phrase, case aside, and ignores a phrase too short to mean anything", () => {
  assert.deepEqual(findAll("Board met. The board voted.", "board"), [
    [0, 5],
    [15, 20],
  ]);
  assert.deepEqual(findAll("abc", "ab"), []);
});

test("query keeps only what is set", () => {
  assert.equal(query({ cast: "PE1", source: "", q: undefined }), "?cast=PE1");
  assert.equal(query({}), "");
});
