// Page state that needs no real browser: saved courses and course records.
import test from "node:test";
import assert from "node:assert/strict";

const el = () => ({ style: {}, dataset: {}, classList: { add() {}, remove() {} }, setAttribute() {}, append() {} });
globalThis.document = { body: el(), createElement: el, querySelector: () => null, querySelectorAll: () => [], addEventListener() {} };
globalThis.window = globalThis;
globalThis.location = new URL("http://localhost/");
const { plan, rec, loadRows } = await import("../../assets/js/core.js");

const serve = (rows) => { globalThis.fetch = async () => ({ ok: true, json: async () => ({ rows: structuredClone(rows) }) }); };

test("a course saved under two cross-listed ids becomes one entry", async () => {
  serve([{ id: "ENVIR-ST-120", code: "ENVIR ST 120", al: ["GEOG 120"] }]);
  plan.must.add("GEOG-120"); plan.must.add("ENVIR-ST-120");
  await loadRows([...plan.must]);
  assert.deepEqual([...plan.must], ["ENVIR-ST-120"]);
  assert.equal(rec("GEOG-120").code, "ENVIR ST 120");
});

test("an id the server does not know stays in the plan", async () => {
  serve([]);
  plan.must.add("OLD-999");
  await loadRows([...plan.must]);
  assert.deepEqual([...plan.must], ["ENVIR-ST-120", "OLD-999"]);
});

test("a course with no letter grades has no grade split", async () => {
  serve([{ id: "A-A-E-299", code: "A A E 299", dist: [0, 0, 0, 0, 0, 0, 0] }]);
  await loadRows(["A-A-E-299"]);
  assert.equal(rec("A-A-E-299").dist, null);
});
