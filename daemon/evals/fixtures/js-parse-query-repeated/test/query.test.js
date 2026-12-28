const { test } = require("node:test");
const assert = require("node:assert");
const { parseQuery } = require("../src/query.js");

test("repeated keys collect into an array", () => {
  assert.deepStrictEqual(parseQuery("a=1&a=2"), { a: ["1", "2"] });
});

test("single keys stay plain values", () => {
  assert.deepStrictEqual(parseQuery("a=1&b=2"), { a: "1", b: "2" });
});
