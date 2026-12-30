// The signals screen's logic: grouping and the look-again words, the eight dimensions side by
// side (never summed), and what accepting a draft would take.
import { test } from "vitest";
import assert from "node:assert/strict";
import { DIMENSIONS, acceptable, historyLines, daysTo, filterSignals, groupSignals, inDays, isOverdue, lookAgain, triageRows, type Signal } from "@/screens/signals/logic";

const sig = (over: Partial<Signal> & { id: string }): Signal => ({ text: "A lead", state: "observed", triage: {}, updated_at: "2026-11-01T00:00:00Z", ...over });

test("watched signals sort by look-again date, overdue first, undated last", () => {
  const g = groupSignals([
    sig({ id: "S1", state: "watching", watch: { note: "n", until: "2026-12-30" } }),
    sig({ id: "S2", state: "watching", watch: { note: "n" } }),
    sig({ id: "S3", state: "watching", watch: { note: "n", until: "2026-11-10" } }),
  ]);
  assert.deepEqual(
    g.watching.map((s) => s.id),
    ["S3", "S1", "S2"],
  );
});

test("the other groups are newest first and every state has a list", () => {
  const g = groupSignals([sig({ id: "S1", updated_at: "2026-11-01T00:00:00Z" }), sig({ id: "S2", updated_at: "2026-11-05T00:00:00Z" }), sig({ id: "S10", updated_at: "2026-11-05T00:00:00Z" })]);
  assert.deepEqual(
    g.observed.map((s) => s.id),
    ["S10", "S2", "S1"],
  );
  assert.deepEqual(g.closed, []);
  assert.deepEqual(Object.keys(g), ["observed", "watching", "routed", "commissioned", "closed"]);
});

test("a look-again date is overdue only while watching and past", () => {
  assert.equal(daysTo("2026-11-20", "2026-11-24"), -4);
  assert.equal(isOverdue({ state: "watching", watch: { note: "", until: "2026-11-20" } }, "2026-11-24"), true);
  assert.equal(isOverdue({ state: "watching", watch: { note: "", until: "2026-11-24" } }, "2026-11-24"), false);
  assert.equal(isOverdue({ state: "routed", watch: { note: "", until: "2026-11-01" } }, "2026-11-24"), false);
  assert.deepEqual(lookAgain({ watch: { note: "", until: "2026-11-21" } }, "2026-11-24"), { text: "Overdue by 3 days", overdue: true });
  assert.deepEqual(lookAgain({ watch: { note: "", until: "2026-11-25" } }, "2026-11-24"), { text: "Look again in 1 day", overdue: false });
  assert.deepEqual(lookAgain({ watch: { note: "" } }, "2026-11-24"), { text: "No date to look again", overdue: false });
});

test("quick dates count from the desk's today", () => {
  assert.equal(inDays("2026-11-24", 14), "2026-12-08");
  assert.equal(inDays("nonsense", 14), "");
});

test("the eight dimensions are listed in order with the person's mark and the draft side by side", () => {
  const s = sig({ id: "S1", triage: { harm: { mark: "weak", note: "mine" } }, draft: { triage: { harm: { mark: "strong", note: "theirs" }, timing: { mark: "some", note: "x" } } } });
  const rows = triageRows(s);
  assert.equal(rows.length, 8);
  assert.deepEqual(
    rows.map((r) => r.id),
    DIMENSIONS.map((d) => d.id),
  );
  const harm = rows.find((r) => r.id === "harm")!;
  assert.equal(harm.mine?.mark, "weak");
  assert.equal(harm.draft?.mark, "strong");
  assert.equal(rows.find((r) => r.id === "timing")!.mine, undefined);
});

test("nothing sums the dimensions: no total or score is part of a row", () => {
  const row = triageRows(sig({ id: "S1" }))[0];
  assert.deepEqual(Object.keys(row).sort(), ["ask", "draft", "id", "label", "mine"]);
});

test("accepting a draft takes only the dimensions the person has not marked", () => {
  const s = sig({ id: "S1", triage: { harm: { mark: "weak" } }, draft: { triage: { harm: { mark: "some" }, timing: { mark: "some" }, novelty: { mark: "weak" } } } });
  assert.deepEqual(acceptable(s), { take: ["novelty", "timing"], keep: ["harm"] });
  assert.deepEqual(acceptable(sig({ id: "S2" })), { take: [], keep: [] });
});

test("search looks in the words, the source, the note and the reason", () => {
  const list = [sig({ id: "S1", text: "Chargers" }), sig({ id: "S2", state: "closed", closed: { reason: "Already published" } }), sig({ id: "S3", source: { url: "https://example.org/x" } })];
  assert.deepEqual(
    filterSignals(list, "published").map((s) => s.id),
    ["S2"],
  );
  assert.deepEqual(
    filterSignals(list, "example.org").map((s) => s.id),
    ["S3"],
  );
  assert.equal(filterSignals(list, "  ").length, 3);
});

test("a run of marks by one person is one line in the history, newest first", () => {
  const lines = historyLines([
    { event: "add", by: "human:a", at: "2026-11-24T10:00:00Z" },
    { event: "triage", by: "human:a", at: "2026-11-24T10:01:00Z", dimension: "harm", mark: "weak" },
    { event: "triage", by: "human:a", at: "2026-11-24T10:01:01Z", dimension: "timing", mark: "some" },
    { event: "watch", by: "human:a", at: "2026-11-24T10:05:00Z", note: "when the docket opens", until: "2026-12-01" },
  ]);
  assert.deepEqual(
    lines.map((l) => l.text),
    ["set it to watch, when the docket opens: look again 2026-12-01", "marked 2 dimensions", "added it"],
  );
  assert.equal(historyLines([{ event: "triage", dimension: "harm", mark: "weak" }])[0].text, "marked Harm");
});
