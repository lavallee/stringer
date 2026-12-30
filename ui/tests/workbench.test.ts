// The workbench's own logic: addresses (and the first version's), the stream reducer, and
// the provisional standing read from flip's status.
import { test } from "vitest";
import assert from "node:assert/strict";
import { fromLegacy, localPassage, readTrail, readerAddress, writeTrail } from "@/logic/reading";
import { NotebookEvents } from "@/logic/events";
import { indexAssessments, provisional, standingOf } from "@/logic/standing";
import type { Claim } from "@/logic/types";

test("a first-version address opens the same screen, question and reader", () => {
  assert.equal(fromLegacy("?nb=quayside&view=claims&read=claim:C2&read=source:A1"), "#nb/quayside/claims?read=claim%3AC2&read=source%3AA1");
  assert.equal(fromLegacy("?nb=quayside&view=pursuit&q=Q3&note=abc"), "#nb/quayside/questions/Q3?note=abc");
  assert.equal(fromLegacy("?nb=quayside"), "#nb/quayside/overview");
  assert.equal(fromLegacy("?nb=quayside&view=evidence&sourceFilter=ungraded"), "#nb/quayside/sources?filter=ungraded");
  assert.equal(fromLegacy("?nb=quayside&view=board"), "#runs?nb=quayside");
  assert.equal(fromLegacy("?nb=quayside&read=passage:T1%C2%A7coverage&pin=2-3.x"), "#nb/quayside/overview?read=passage%3AT1%C2%A7coverage&pin=2-3.x");
  assert.equal(fromLegacy("?view=claims"), null);
});

test("the reading trail round-trips through a hash route's parameters", () => {
  const params = new URLSearchParams("q=x");
  writeTrail(params, [{ kind: "claim", id: "C2" }, { kind: "passage", id: "T1§coverage", pin: "2-3.y" }]);
  assert.deepEqual(readTrail(params), [{ kind: "claim", id: "C2" }, { kind: "passage", id: "T1§coverage", pin: "2-3.y" }]);
  assert.equal(params.get("q"), "x");
  assert.equal(readerAddress("https://d.invalid/#nb/a/claims?read=claim:C1"), readerAddress("https://d.invalid/#nb/a/claims?read=claim%3AC1"));
});

test("passage links in either form stay in the notebook being read", () => {
  const here = "https://desk.invalid/#nb/quayside/claims?read=claim%3AC1";
  assert.deepEqual(localPassage("#nb/quayside/questions/Q1?read=passage:T1%C2%A7coverage", here), { kind: "passage", id: "T1§coverage" });
  assert.deepEqual(localPassage("?nb=quayside&read=passage:T1%C2%A7coverage", here), { kind: "passage", id: "T1§coverage" });
  assert.equal(localPassage("#nb/east/claims?read=passage:T1%C2%A7coverage", here), null);
  assert.equal(localPassage("https://other.invalid/#nb/quayside/claims?read=passage:T1%C2%A7coverage", here), null);
});

const message = (id: string, event: object) => [id, JSON.stringify(event)] as const;

test("the stream reducer drops replays, lets history replace, and keeps runs apart", () => {
  const e = new NotebookEvents();
  e.apply(...message("4", { type: "history", events: [{ type: "user", text: "hello", seq: 3 }] }));
  assert.equal(e.conversation().messages.length, 1);
  e.apply(...message("4", { type: "user", text: "replayed", seq: 4 }));
  e.apply(...message("5", { type: "user", text: "new", seq: 5 }));
  assert.equal(e.conversation().messages.length, 2);
  e.apply(...message("5", { type: "user", text: "duplicate", seq: 5 }));
  assert.equal(e.conversation().messages.length, 2);
  e.apply(...message("6", { type: "turn", status: "inProgress", run: "R1", seq: 6 }));
  e.apply(...message("7", { type: "run", run: "R1", state: "failed", error: "budget", seq: 7 }));
  assert.equal(e.conversation().messages.length, 2);
  assert.deepEqual(e.runList().map((r) => [r.id, r.state, r.error]), [["R1", "failed", "budget"]]);
  assert.deepEqual(e.apply("", JSON.stringify({ type: "rev", changed: ["picture", "story/board"] })).rev, ["picture", "story/board"]);
  e.apply("", JSON.stringify({ type: "queue", items: ["next"] }));
  assert.deepEqual(e.queued, ["next"]);
  // A server that restarted sends a history cut at a lower position: it becomes the baseline.
  e.apply(...message("1", { type: "history", events: [] }));
  e.apply(...message("2", { type: "user", text: "after restart", seq: 2 }));
  assert.equal(e.conversation().messages.length, 1);
  assert.deepEqual(e.apply("", "not json"), {});
});

const claim = (over: Partial<Claim>): Claim => ({ id: "C1", text: "x", status: "asserted", load_bearing: false, sources: ["A1"], about: [], corroboration: 1, stances: [], rivals: [], tests: [], verified: [], ...over });

test("without the standards, standing is read from flip's status and says so", () => {
  assert.equal(provisional(claim({})).standing, "not established");
  assert.equal(provisional(claim({ status: "verified" })).settled, "unknown");
  assert.equal(provisional(claim({ status: "verified", verified: [{ by: "human:editor" }] })).settled, "person");
  assert.equal(provisional(claim({ status: "verified", exposure: "refuted" })).standing, "contested");
  assert.equal(provisional(claim({ status: "retracted" })).standing, "set aside");
  assert.ok(provisional(claim({})).provisional);
  const assessed = indexAssessments({ assessments: [{ item: "C1", item_type: "claim", way: "exception", standing: "contested", rule: "document.v1", reasons: ["r"], checks: [] }] });
  const view = standingOf(claim({}), assessed);
  assert.equal(view.settled, "waiting");
  assert.equal(view.provisional, false);
});

import { kindOf } from "@/workbench/context";
import { policyName, handOf, refHref } from "@/workbench/evidence";

test("every id resolves to its own kind, never a source by default", () => {
  const cases: Record<string, string> = {
    A3: "source", F2: "source", T1: "source", K4: "source", R9: "source", C3: "claim", Q2: "question", D1: "decision",
    E4: "event", PE2: "person", OG7: "organisation", RL1: "relationship", AS3: "card", S5: "signal",
    AU1: "audience", RQ2: "reader question", P1: "projection", B4: "beat", "T1§coverage": "passage", "A3§minutes": "source",
    ZZ9: "unknown", hello: "unknown",
  };
  for (const [id, kind] of Object.entries(cases)) assert.equal(kindOf(id), kind, id);
});

test("an id the reader does not open links to the screen that holds it", () => {
  assert.equal(refHref("nb", "E4"), "#nb/nb/chronology/E4");
  assert.equal(refHref("nb", "PE2"), "#nb/nb/cast/PE2");
  assert.equal(refHref("nb", "OG7"), "#nb/nb/cast/OG7");
  assert.equal(refHref("nb", "RL1"), "#nb/nb/cast/RL1");
  assert.equal(refHref("nb", "B4"), "#nb/nb/outline/B4");
  assert.match(refHref("nb", "AS3")!, /^#runs\/AS3\?nb=nb$/);
  assert.match(refHref("nb", "S5")!, /^#signals\?open=S5$/);
  assert.equal(refHref("nb", "ZZ9"), null);
});

import { visibleScreens, SCREENS } from "@/workbench/routes";

test("core mode focuses the sidebar on the core workflow while keeping an active deep-link visible", () => {
  const core = visibleScreens("core").map((s) => s.id);
  assert.ok(core.includes("overview"));
  assert.ok(core.includes("sources"));
  assert.ok(core.includes("claims"));
  assert.ok(core.includes("outline"));
  assert.ok(core.includes("publish"));
  assert.ok(!core.includes("chronology"));
  const deep = visibleScreens("core", "chronology").map((s) => s.id);
  assert.ok(deep.includes("chronology"));
  assert.equal(visibleScreens("full").length, SCREENS.length);
});

test("a policy reads as the desk's policy, a standard-like hand", () => {
  assert.equal(policyName("policy:research-in-scope@1"), "the desk's policy: research inside the commission");
  assert.equal(policyName("policy:reported@1"), "the desk's policy: close a run that reported a finding");
  assert.equal(policyName("policy:auto-suggest@1"), "the desk's policy: propose from the gaps");
  assert.equal(policyName("policy:keep-going@2"), "the desk's policy: keep going");
  assert.equal(policyName("tool:stringer-policy"), "the desk's policy");
  assert.deepEqual(handOf("policy:reported@1"), { kind: "standard", name: "the desk's policy: close a run that reported a finding" });
  assert.deepEqual(handOf("tool:stringer-policy"), { kind: "standard", name: "the desk's policy" });
  assert.equal(handOf("human:ana").kind, "person");
});
