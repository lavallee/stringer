// The audience screen's counts: "answered" means the answer's claims are established.
import { test } from "vitest";
import assert from "node:assert/strict";
import { breakdown, headline, nextMove, tally, type ReaderQuestion } from "@/screens/audience/logic";

const rq = (id: string, over: Partial<ReaderQuestion> & { standing?: string | null } = {}): ReaderQuestion => {
  const { standing, ...rest } = over;
  return {
    id,
    audience: "AU1",
    text: "?",
    claims: ["C1"],
    coverage: { state: "in play", verified: [], open: [], aside: [], missing: [], standing: (standing ?? "not established") as never },
    ...rest,
  };
};

test("the header line counts established answers, and withdrawn questions do not count", () => {
  const t = tally({
    questions: [
      rq("RQ1", { standing: "established" }),
      rq("RQ2", { standing: "established" }),
      rq("RQ3", { standing: "probable" }),
      rq("RQ4", { standing: "contested" }),
      rq("RQ5", { claims: [], standing: null }),
      rq("RQ6", { withdrawn: { at: "", by: "", reason: "x" }, standing: "established" }),
    ],
  });
  assert.equal(headline(t), "2 of 5 answered");
  assert.deepEqual(breakdown(t), ["1 contested", "1 probable", "1 not pursued yet"]);
});

test("no questions says so, and locks are counted", () => {
  assert.equal(headline(tally({ questions: [] })), "No questions yet");
  const t = tally({ questions: [rq("RQ1", { locked_at: "2026-11-24T00:00:00Z" }), rq("RQ2")] });
  assert.equal(t.locked, 1);
  assert.equal(t.unlocked, 1);
});

test("each question says what it needs next", () => {
  assert.match(nextMove(rq("RQ1", { claims: [], standing: null })), /Not pursued yet/);
  assert.match(nextMove(rq("RQ1", { claims: [], standing: null, question: "Q2" })), /no claim answers it/);
  assert.equal(nextMove(rq("RQ1", { standing: "established" })), "Answered.");
  assert.match(nextMove(rq("RQ1", { standing: "contested" })), /contested/);
});
