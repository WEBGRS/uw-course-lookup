// The page must not let a link choose its API server, and API values must reach the HTML escaped.
import test from "node:test";
import assert from "node:assert/strict";

// Just enough of a browser to import the page modules
const listeners = {};
const el = () => ({ style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, append() {}, innerHTML: "", textContent: "", offsetWidth: 0, offsetHeight: 0 });
const made = [];
globalThis.innerWidth = 1000; globalThis.innerHeight = 800;
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.document = {
  body: el(), documentElement: el(), querySelector: () => null, querySelectorAll: () => [],
  createElement: () => { const e = el(); made.push(e); return e; },
  addEventListener: (k, fn) => { (listeners[k] ||= []).push(fn); },
};
globalThis.window = globalThis;
globalThis.location = new URL("http://localhost/");

const core = await import("../../assets/js/core.js");
const { nowTxt } = await import("../../assets/js/courses.js");
const charts = await import("../../assets/js/charts.js");
const { termShort, termLabel } = await import("../../assets/js/i18n.js");
const { rhoTxt, courseTable } = await import("../../assets/js/insights.js");

const X = `"><img src=x onerror=alert(1)>`;
const clean = (html, what) => assert.ok(!/<img/i.test(html), `${what}: ${html.slice(0, 200)}`);

const LIVE = "https://api.example.workers.dev";
let load = 0;
async function apiAt(href, api = LIVE) {
  globalThis.location = new URL(href); globalThis.UWCL = { api };
  const m = await import(`../../assets/js/core.js?case=${++load}`);
  globalThis.UWCL = undefined; globalThis.location = new URL("http://localhost/");
  return m.API;
}

test("?api= is ignored on the public site", async () => {
  for (const host of ["https://courses.madisonstudents.com", "https://webgrs.github.io/uw-course-lookup", "https://localhost.evil.example", "https://127.0.0.1.evil.example"]) {
    for (const v of ["https://evil.example", "//evil.example", "http://127.0.0.1:8787", "javascript:alert(1)"]) {
      assert.equal(await apiAt(`${host}/?api=${encodeURIComponent(v)}`), LIVE, `${host} ${v}`);
    }
  }
});

test("?api= still works for local development", async () => {
  assert.equal(await apiAt("http://localhost:8787/?api=http://127.0.0.1:8788/"), "http://127.0.0.1:8788");
  assert.equal(await apiAt("http://127.0.0.1:8787/?api=https://staging.example"), "https://staging.example");
  assert.equal(await apiAt("http://localhost:8787/", ""), "");
});

test("numbers in list rows and charts cannot carry markup", () => {
  assert.equal(core.fmt(12345), (12345).toLocaleString());
  assert.equal(core.fmt(null), "0");
  clean(core.fmt(X), "fmt");
  clean(core.fmt([X]), "fmt of an array");
  clean(nowTxt({ now: { open: 1, wait: 0, who: [] }, en: X }), "enrolled count");
  clean(termShort(X), "termShort");
  clean(termLabel(X), "termLabel");
  clean(charts.strip([X, 1, 1, 1, 1, 1, 1]), "strip");
  core.app.meta = { count: 1 };
  const ins = [["A", 3, 50, 0.5, X, 1], ["B", 3.5, 50, 0.5, 1262, 0]];
  clean(charts.instrChart({ code: "A 1", gpa: 3, ins }), "instructor chart");
  core.app.insights = { scatter: [[X, "A 1", "T", 3, 5, 100, 1]] };
  clean(charts.scatter(), "scatter ids");
  clean(charts.dumbbell([{ code: X, spread: 1, low: { name: "a", gpa: 2, n: X }, high: { name: "b", gpa: 3, n: 1 } }]), "dumbbell");
  clean(rhoTxt({ rho: 0.1, p: 0.2, n: X }), "correlation n");
  clean(courseTable([{ code: X }], [["h", () => ""]]), "course table ids");
});

test("links from the API are http(s) only", () => {
  assert.equal(core.safeUrl("https://www.reddit.com/r/UWMadison/comments/1"), "https://www.reddit.com/r/UWMadison/comments/1");
  for (const u of ["javascript:alert(1)", " JavaScript:alert(1)", "data:text/html,x", null]) assert.equal(core.safeUrl(u), "#");
  clean(core.mgUrl({ mg: X, code: "A 1" }), "MadGrades link");
});

test("the tooltip shows bold and line breaks, and everything else as text", () => {
  const over = (tip) => {
    const target = { dataset: { tip } }; target.closest = () => target;
    listeners.pointerover.forEach((fn) => fn({ target, clientX: 0, clientY: 0 }));
    return made.map((e) => e.innerHTML).filter(Boolean)[0];
  };
  clean(over(`<b>${X}</b>`), "tooltip");
  assert.equal(over("<b>A & B</b><br>GPA 3.10"), "<b>A &amp; B</b><br>GPA 3.10");
});
