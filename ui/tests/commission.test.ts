// The commission form and back: lists by line, standards nested and flattened, the words for
// a tightening, and the server's refusal of a loosening.
import { test } from "vitest";
import assert from "node:assert/strict";
import { budgetProblem, flatten, isLoosening, missingField, nest, paramWords, parseValue, splitLines, toBody, toForm, valueWords } from "@/screens/commission/logic";

test("a commission becomes a form and a body again", () => {
  const form = toForm({
    question: "Q?",
    reader_change: "r",
    smallest_answer: "s",
    answer_standard: "a",
    rivals: ["one", "two"],
    budget: { sources: 8 },
    standards: { rules: { background: { min_independent_origins: 3 } } },
  });
  assert.equal(form.rivals, "one\ntwo");
  assert.deepEqual(form.standards, [{ param: "rules.background.min_independent_origins", value: "3" }]);
  const body = toBody(form);
  assert.deepEqual(body.rivals, ["one", "two"]);
  assert.deepEqual(body.budget, { sources: 8 });
  assert.deepEqual(body.standards, { rules: { background: { min_independent_origins: 3 } } });
});

test("lists drop blank lines and squeeze spaces", () => {
  assert.deepEqual(splitLines("  a   b \n\n c\r\n"), ["a b", "c"]);
});

test("standards rows nest and flatten both ways", () => {
  const nested = nest([
    { param: "sample.rate", value: 0.2 },
    { param: "rules.number.require_pin", value: true },
  ]);
  assert.deepEqual(nested, { sample: { rate: 0.2 }, rules: { number: { require_pin: true } } });
  assert.deepEqual(
    flatten(nested)
      .map((r) => r.param)
      .sort(),
    ["rules.number.require_pin", "sample.rate"],
  );
});

test("a value is read as JSON when it is, and as the words otherwise", () => {
  assert.equal(parseValue("3"), 3);
  assert.equal(parseValue("true"), true);
  assert.deepEqual(parseValue('["A","B"]'), ["A", "B"]);
  assert.equal(parseValue("exception"), "exception");
});

test("the first empty required field is named in the server's words", () => {
  const form = toForm({ question: "Q?" });
  assert.equal(missingField(form), "The commission needs what changes for the reader.");
  assert.equal(missingField(toForm({ question: "a", reader_change: "b", smallest_answer: "c", answer_standard: "d" })), null);
});

test("a budget is a whole number from 0 to 10,000", () => {
  assert.equal(budgetProblem("", "runs"), null);
  assert.equal(budgetProblem("8", "runs"), null);
  assert.match(budgetProblem("2.5", "runs")!, /whole number/);
  assert.match(budgetProblem("-1", "sources")!, /sources/);
});

test("a loosening is recognised from the server's refusal", () => {
  assert.equal(isLoosening("A commission may only tighten the desk's standards. Refused: sample.rate = 0.01."), true);
  assert.equal(isLoosening("The commission needs the exact question."), false);
});

test("tightenings are shown in plain words", () => {
  assert.equal(paramWords("rules.background.min_independent_origins"), "Independent origins a background claim needs");
  assert.equal(paramWords("always_person.absence"), "absence: always a person's");
  assert.equal(paramWords("rules.x.some_new_thing"), "Some new thing");
  assert.equal(valueWords("sample.rate", 0.25), "25 percent");
  assert.equal(valueWords("rules.background.min_independent_origins", 3), "3");
  assert.equal(valueWords("rules.number.require_pin", true), "yes");
});
