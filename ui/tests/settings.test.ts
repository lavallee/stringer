// Settings and sign-in: how a capability's state reads, roles, and the token in the address.
import { test } from "vitest";
import assert from "node:assert/strict";
import { describeState, rolesWords, sameRoles, sortStates, tokenFromHash, withoutToken } from "@/screens/settings/logic";

test("a capability is ready, a problem, or simply not set up", () => {
  assert.deepEqual(describeState({ id: "a", state: "ready" }), { word: "Ready", kind: "ready" });
  assert.deepEqual(describeState({ id: "a", state: "broken" }), { word: "Not working", kind: "problem" });
  assert.deepEqual(describeState({ id: "a", state: "missing", required: true }), { word: "Missing, and needed", kind: "problem" });
  assert.deepEqual(describeState({ id: "a", state: "optional-missing" }), { word: "Not set up", kind: "absent" });
});

test("problems come first, then what is not set up, then what is ready", () => {
  const order = sortStates([
    { id: "ok", state: "ready" },
    { id: "opt", state: "optional-missing" },
    { id: "bad", state: "broken" },
  ]).map((s) => s.id);
  assert.deepEqual(order, ["bad", "opt", "ok"]);
});

test("roles are compared as sets and said in words", () => {
  assert.equal(sameRoles(["editor", "reporter"], ["reporter", "editor"]), true);
  assert.equal(sameRoles(["reporter"], []), false);
  assert.equal(rolesWords(["reporter", "editor"]), "Reporter and Editor");
  assert.equal(rolesWords([]), "Reading only");
  assert.equal(rolesWords(null), "Set by the sign-in system");
  assert.equal(rolesWords(["editor"], true), "Desk owner");
});

test("the sign-in token is read from the fragment, and taken out of the address", () => {
  assert.equal(tokenFromHash("#token=abc_DEF-123"), "abc_DEF-123");
  assert.equal(tokenFromHash("#/token=abc"), "abc");
  assert.equal(tokenFromHash("#desk"), null);
  assert.equal(tokenFromHash("#signals?open=S1"), null);
  assert.equal(tokenFromHash("#token="), null);
  assert.equal(withoutToken({ pathname: "/app/", search: "?x=1" }), "/app/?x=1#desk");
});
