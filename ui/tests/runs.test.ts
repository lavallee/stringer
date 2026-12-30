// The Runs screen's reading of the board: what needs a person, what is working, what a run produced.
import { test } from "vitest";
import assert from "node:assert/strict";
import { answerMessage, capacityLine, cardState, digestSince, finishedWork, producedBy, sortBoard, type Board, type Card } from "@/screens/runs/logic";
import type { TrailEvent } from "@/logic/types";

const card = (over: Partial<Card>): Card => ({ id: "AS1", column: "proposed", question: "Q1", route: "records", ...over });

function board(cards: Card[]): Board {
  const columns = { proposed: [], approved: [], running: [], reported: [], done: [], declined: [] } as Board["columns"];
  for (const c of cards) columns[c.column].push(c);
  return { columns, declined: columns.declined, working: columns.running.length, waiting: 0, max_runs: 3, policy: { budget: { runs: 12, used: 3 } } };
}

test("only exceptions need a person: contact, held reports, broken runs, out-of-scope proposals", () => {
  const sorted = sortBoard(
    board([
      card({ id: "AS1", column: "proposed", route: "records", waits: "Q9 is outside the commission's scope (Q1)." }),
      card({ id: "AS2", column: "proposed", route: "interview", waits: "prepares contact with a person" }),
      card({ id: "AS3", column: "running", assignment: "R1", run: { state: "running" } }),
      card({ id: "AS4", column: "reported", assignment: "R2", run: { state: "reported", report: "x" }, held: ["The report asks you: which year?"] }),
      card({ id: "AS5", column: "approved", assignment: "R3", run: { state: "failed", error: "boom" }, notes: ["The last run failed: boom"] }),
      card({ id: "AS6", column: "approved", assignment: "R4", run: { state: "stopped", stopped_by: "human:ann" } }),
      card({ id: "AS7", column: "done", assignment: "R5", closed: { by: "policy:reported@1" } }),
      card({ id: "AS8", column: "proposed", route: "rival" }),
    ]),
  );
  assert.deepEqual(sorted.needs.map((n) => [n.card.id, n.kind]), [["AS2", "contact"], ["AS4", "held"], ["AS5", "broken"], ["AS1", "scope"]]);
  assert.deepEqual(sorted.working.map((c) => c.id), ["AS3"]);
  assert.deepEqual(sorted.rest.map((c) => c.id).sort(), ["AS6", "AS7", "AS8"]);
  assert.equal(cardState(sorted.rest.find((c) => c.id === "AS6")!), "Stopped by a person");
  assert.equal(cardState(sorted.rest.find((c) => c.id === "AS7")!), "Done · closed by the desk's policy");
});

test("what a run produced is read from its assignment's steps and the trail inside its time", () => {
  const c = card({
    column: "done",
    assignment: "R1",
    steps: [{ kind: "finding", text: "found it", source: "A4" }, { kind: "planned", text: "ask" }],
    run: { state: "reported", started_at: "2026-11-24T10:00:00Z", ended_at: "2026-11-24T10:05:00Z" },
  });
  const trail: TrailEvent[] = [
    { at: "2026-11-24T10:01:00Z", by: "agent:codex", op: "claim.add", ref: "C9", verb: "Asserted", text: "" },
    { at: "2026-11-24T10:02:00Z", by: "agent:codex", op: "source.add", ref: "A12", verb: "Captured", text: "", assignment: "R1" },
    { at: "2026-11-24T10:02:00Z", by: "agent:codex", op: "source.add", ref: "A13", verb: "Captured", text: "", assignment: "R2" },
    { at: "2026-11-24T11:00:00Z", by: "agent:codex", op: "claim.add", ref: "C10", verb: "Asserted", text: "" },
    { at: "2026-11-24T10:03:00Z", by: "human:ann", op: "claim.add", ref: "C11", verb: "Asserted", text: "" },
  ];
  const out = producedBy(c, trail);
  assert.deepEqual(out.claims, ["C9"]);
  assert.deepEqual(out.sources.sort(), ["A12", "A4"]);
  assert.equal(out.findings.length, 1);
});

test("the digest reads from the last visit unless the address asks for everything", () => {
  assert.equal(digestSince(null, null), null);
  assert.equal(digestSince("2026-11-24T09:00:00.000Z", null), "2026-11-24T09:00:00.000Z");
  assert.equal(digestSince("2026-11-24T09:00:00.000Z", "all"), null);
  assert.equal(digestSince("nonsense", null), null);
  assert.deepEqual(
    finishedWork({ since: null, assigned: [], started: [], reported: [{ id: "AS1", at: "2026-11-24T09:00:00Z" }], stopped: [{ id: "AS2", at: "2026-11-24T10:00:00Z", stopped: true }], closed: [], reopened: [], declined: [], counts: {} }).map((x) => x.id),
    ["AS2", "AS1"],
  );
});

test("the cap, the budget and an answer to the agent read plainly", () => {
  assert.equal(capacityLine(board([])), "0 of 3 running at once · 9 of 12 runs left in the budget");
  const msg = answerMessage({ text: "Which fiscal year?", default: "FY2027" }, " FY2026 ");
  assert.match(msg, /Which fiscal year\?/);
  assert.match(msg, /went ahead on: FY2027/);
  assert.match(msg, /My answer: FY2026\n/);
});
