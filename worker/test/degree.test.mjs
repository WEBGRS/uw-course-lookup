import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { parseTranscript, statusOf, progress, candidatesFrom, blockCaps, prereqRisk, requisiteState, requisiteIds } from "../../assets/js/planner/degree.js";
import { solve } from "../../assets/js/planner/schedule.js";

const SUBJ = ["COMP SCI", "MATH", "E C E", "STAT", "ECON", "MUSIC", "CHEM", "ASIAN", "PHYSICS"];

// Shaped like the Student Center unofficial transcript (credits, earned, grade)
const TRANSCRIPT = `
Course Description Attempted Earned Grade Points
CHEM 103 PEC General Chemistry I 4.000 4.000 BC 12.000
COMP SCI 220 NEC Data Sci Programming I 4.000 4.000 B
MATH 221 NIC r Calculus&Analytic Geometry 1 5.000 5.000 B 15.000
COMP SCI/MATH 240 NICx Intro to Discrete Mathematics 3.000 3.000 A 12.000
ECON 101 Principles-Microeconomics 3.000 3.000 T 0.000
MUSIC 113 HEC Music in Performance 1.000 1.000 F
COMP SCI 354 Machine Organization 3.000
Spring: advised to take COMP SCI 577 next
`;

test("transcript: passed, in progress, failed, cross-listings, noise", () => {
  const r = parseTranscript(TRANSCRIPT, SUBJ);
  assert.deepEqual(r.done.sort(), ["CHEM-103", "COMP-SCI-220", "COMP-SCI-240", "ECON-101", "MATH-221", "MATH-240"]);
  assert.deepEqual(r.ip, ["COMP-SCI-354"]);
  assert.deepEqual(r.failed, ["MUSIC-113"]);
  assert.ok(!r.done.includes("COMP-SCI-577"));          // a mention without credits is not a course taken
});

test("a retaken course that passed is not failed", () => {
  const r = parseTranscript("MUSIC 113 1.000 1.000 F\nMUSIC 113 1.000 1.000 A", SUBJ);
  assert.deepEqual(r.done, ["MUSIC-113"]);
  assert.deepEqual(r.failed, []);
});

test("a plain typed list counts everything it names", () => {
  const r = parseTranscript("cs 300, stats 240 and math 221; ece 252", ["COMP SCI", "STAT", "MATH", "E C E"]);
  assert.deepEqual(r.done.sort(), ["COMP-SCI-300", "E-C-E-252", "MATH-221", "STAT-240"]);
});

const PROGRAM = {
  blocks: [
    { h: "Math", rule: { t: "all" }, note: "", items: [{ o: [{ i: ["MATH-221"], t: "Calc 1", c: "5" }] }, { o: [{ i: ["MATH-222"], t: "Calc 2", c: "4" }] }] },
    { h: "Linear Algebra", rule: { t: "n", n: 1 }, note: "", items: [{ o: [{ i: ["MATH-320"], t: "LA+DE", c: "3" }] }, { o: [{ i: ["MATH-340"], t: "Matrix", c: "3" }] }] },
    { h: "Electives", rule: { t: "cr", c: 6 }, note: "", items: [{ o: [{ i: ["COMP-SCI-407"], t: "A", c: "3" }] }, { o: [{ i: ["COMP-SCI-412"], t: "B", c: "3" }] }, { o: [{ i: ["COMP-SCI-535"], t: "C", c: "3" }] }] },
    { h: "Notes", rule: { t: "info" }, note: "see advisor", items: [{ o: [{ i: ["ART-100"], t: "x", c: "3" }] }] },
  ],
};

test("status: rules count done vs planned and ignore info blocks", () => {
  const st = statusOf(PROGRAM, new Set(["MATH-221", "COMP-SCI-407"]), new Set(["MATH-340"]));
  assert.deepEqual(st.map((s) => [s.need, s.have, s.haveIp, s.met, s.planned]),
    [[2, 1, 1, false, false], [1, 0, 1, false, true], [6, 3, 3, false, false], [0, 0, 0, false, false]]);
  assert.deepEqual(progress(st), { total: 3, met: 0, planned: 1 });
});

test("candidates only come from unmet blocks, with caps and slots", () => {
  const st = statusOf(PROGRAM, new Set(["MATH-221"]), new Set(["MATH-340"]));
  const c = candidatesFrom(st);
  assert.deepEqual(c.map((x) => x.id).sort(), ["COMP-SCI-407", "COMP-SCI-412", "COMP-SCI-535", "MATH-222"]);
  assert.equal(c.find((x) => x.id === "MATH-222").weight, 3);
  assert.deepEqual(blockCaps(st), { b0: 1, b2: 2 });
});

test("pool slots and caps stop the solver from over-taking one requirement", () => {
  const pk = (id, d, s, e) => ({ id, st: "O", seats: 9, wait: 0, s: [{ t: "LEC", n: "1", m: [[d, s, e, ""]], i: [] }] });
  const pool = [
    { id: "MATH-320", code: "MATH 320", cr: "3", weight: 2, slot: "1.0", block: "b1", packages: [pk("a", "MWF", 540, 590)] },
    { id: "MATH-340", code: "MATH 340", cr: "3", weight: 2, slot: "1.0", block: "b1", packages: [pk("b", "TR", 540, 615)] },
    { id: "MATH-341", code: "MATH 341", cr: "3", weight: 2, slot: "1.1", block: "b1", packages: [pk("c", "TR", 700, 775)] },
  ];
  const r = solve({ must: [], pool, credits: [6, 9], caps: { b1: 1 } });
  assert.equal(r.schedules[0].picks.length, 1);                                    // cap of one course can never reach 6 credits
  assert.equal(r.schedules[0].short, 3);
  const r2 = solve({ must: [], pool, credits: [3, 9], caps: { b1: 1 } });
  assert.equal(r2.schedules[0].picks.length, 1);
  const r3 = solve({ must: [], pool, credits: [6, 9], caps: { b1: 2 } });
  const slots = r3.schedules[0].picks.map((p) => p.slot);
  assert.equal(new Set(slots).size, slots.length);        // 320 and 340 are the same slot: never both
});

test("prereq risk: flagged only when none of the named courses is taken", () => {
  assert.equal(prereqRisk("COMP SCI 300 or 301, MATH 221", SUBJ, new Set(["MATH-221"])), false);
  assert.equal(prereqRisk("COMP SCI 300 or 301, MATH 221", SUBJ, new Set()), true);
  assert.equal(prereqRisk("Sophomore standing", SUBJ, new Set()), false);
  assert.equal(prereqRisk("Consent of Instructor", SUBJ, new Set(["MATH-221"])), true);       // needs a person, whatever you have taken
  assert.equal(prereqRisk("MATH 221 or consent of instructor", SUBJ, new Set(["MATH-221"])), true);
});

test("prereq risk reads 'and' conditions, shorthand lists and exclusions", () => {
  const S = [...SUBJ, "COMP SCI", "E C E"];
  const CS552 = "(COMP SCI/E C E 352 and COMP SCI/E C E 354) or graduate/professional standing";
  const CS537 = "COMP SCI/E C E 354 and (COMP SCI 367 or 400) or graduate/professional standing or declared in the Capstone Certificate in Computer Sciences for Professionals";
  const STAT340 = "(MATH 211, 217, or 221) and STAT 240";
  const MATH320 = "MATH 222 or graduate/professional standing. Not open to students with credit for MATH 319, 340, 341, 345, or 375.";
  const have = (...ids) => new Set(ids);
  assert.equal(prereqRisk(CS552, S, have("COMP-SCI-354")), true);         // needs 352 AND 354
  assert.equal(prereqRisk(CS552, S, have("COMP-SCI-354", "COMP-SCI-352")), false);
  assert.equal(prereqRisk(CS537, S, have("COMP-SCI-354", "COMP-SCI-400")), false);
  assert.equal(prereqRisk(CS537, S, have("COMP-SCI-354")), true);          // 367 or 400 missing
  assert.equal(prereqRisk(CS537, S, have("E-C-E-354", "COMP-SCI-367")), false);   // cross-listed designation and the other alternative
  assert.equal(prereqRisk(STAT340, S, have("MATH-221", "STAT-240")), false);      // "211, 217, or 221" inherits MATH
  assert.equal(prereqRisk(STAT340, S, have("MATH-221")), true);                   // STAT 240 missing
  assert.equal(prereqRisk(MATH320, S, have("MATH-222", "MATH-340")), false);      // the exclusion sentence is not a requirement
  assert.equal(prereqRisk(MATH320, S, have("MATH-340")), true);
});

test("commas in a requisite mean what the list ends with", () => {
  const S = [...SUBJ, "M E"], have = (...ids) => new Set(ids);
  // COMP SCI 540, as the catalog words it
  const CS540 = "(COMP SCI 300 or 320), (MATH 320, 340, 341, 345, 375 or E C E/COMP SCI/M E 532), and (STAT 311, 324, 333, 340, 371, STAT/MATH 309, 431, MATH 331, 531, or E C E 331), or grad/professional standing, or declared in Capstone Cert in Computer Science for Prof";
  for (const one of ["COMP-SCI-300", "MATH-340", "STAT-340"]) {
    assert.equal(prereqRisk(CS540, S, have(one)), true, one);
    assert.equal(requisiteState(CS540, S, have(one)), false, one);
  }
  assert.equal(prereqRisk(CS540, S, have("COMP-SCI-300", "MATH-340")), true);
  assert.equal(prereqRisk(CS540, S, have("COMP-SCI-300", "MATH-340", "STAT-340")), false);
  assert.equal(prereqRisk(CS540, S, have("COMP-SCI-320", "COMP-SCI-532", "MATH-431")), false);
  assert.equal(prereqRisk("MATH 222, STAT 340, and COMP SCI 300", S, have("MATH-222")), true);
  assert.equal(prereqRisk("MATH 221, 222, and 234", S, have("MATH-221", "MATH-222")), true);
  assert.equal(prereqRisk("MATH 221, 222, and 234", S, have("MATH-221", "MATH-222", "MATH-234")), false);
  assert.equal(prereqRisk("CHEM 344 and 345", S, have("CHEM-344")), true);
  assert.deepEqual(requisiteIds("CHEM 344 and 345", S), ["CHEM-344", "CHEM-345"]);
  assert.equal(prereqRisk("MATH 222 or 276, and STAT 240", S, have("MATH-222")), true);
  assert.equal(prereqRisk("MATH 222, STAT 340, or COMP SCI 300", S, have("STAT-340")), false);
  assert.equal(prereqRisk("MATH 222 and STAT 340, or COMP SCI 300", S, have("COMP-SCI-300")), false);
});

test("a course counts once inside an exclusive family (CS major areas), but freely in other programs", () => {
  const blocks = [
    { h: "Advanced Computer Science Courses › Applications", rule: { t: "n", n: 1 }, note: "", items: [{ o: [{ i: ["COMP-SCI-412"], t: "Num", c: "3" }] }, { o: [{ i: ["COMP-SCI-540"], t: "AI", c: "3" }] }] },
    { h: "Advanced Computer Science Courses › Electives", rule: { t: "n", n: 2 }, note: "", items: [{ o: [{ i: ["COMP-SCI-407"], t: "Mobile", c: "3" }] }, { o: [{ i: ["COMP-SCI-412"], t: "Num", c: "3" }] }, { o: [{ i: ["COMP-SCI-540"], t: "AI", c: "3" }] }] },
    { h: "Other", rule: { t: "all" }, note: "", items: [{ o: [{ i: ["COMP-SCI-540"], t: "AI", c: "3" }] }] },
  ];
  const shared = { blocks }, exclusive = { blocks, exclusive: "Advanced Computer Science Courses" };
  const have = (st) => st.map((s) => [s.have, s.items.map((x) => x.state).join(",")]);
  // freely shared (other programs): 540 satisfies Applications AND Electives AND Other
  assert.deepEqual(have(statusOf(shared, new Set(["COMP-SCI-540"]))), [[1, "todo,done"], [1, "todo,todo,done"], [1, "done"]]);
  // exclusive: Applications takes 540; Electives sees it as used; the unrelated block still counts it
  assert.deepEqual(have(statusOf(exclusive, new Set(["COMP-SCI-540"]))), [[1, "todo,done"], [0, "todo,todo,used"], [1, "done"]]);
  // a spare course flows on: with 412 and 540 both done, one fills Applications, the other counts toward Electives
  const st = statusOf(exclusive, new Set(["COMP-SCI-540", "COMP-SCI-412", "COMP-SCI-407"]));
  assert.equal(st[0].met, true);
  assert.equal(st[1].have, 2);                 // 407 + the spare one
  assert.equal(st[1].met, true);
  // used courses are never suggested as things to take
  assert.ok(!candidatesFrom(statusOf(exclusive, new Set(["COMP-SCI-540"]))).some((c) => c.id === "COMP-SCI-540"));
});

test("every shipped program parses into blocks the status code understands", { skip: !existsSync(new URL("../../assets/programs/index.json", import.meta.url)) }, () => {
  const idx = JSON.parse(readFileSync(new URL("../../assets/programs/index.json", import.meta.url), "utf8"));
  assert.ok(idx.length > 150);
  const cs = JSON.parse(readFileSync(new URL("../../assets/programs/computer-sciences-bs.json", import.meta.url), "utf8"));
  const st = statusOf(cs, new Set(["MATH-221", "COMP-SCI-240"]));
  assert.equal(st[0].items.find((x) => x.via).via.i[0], "MATH-221");
  assert.ok(candidatesFrom(st).some((c) => c.id === "COMP-SCI-300"));
  assert.equal(cs.exclusive, "Advanced Computer Science Courses");
  const mine = statusOf(cs, new Set(["COMP-SCI-540", "COMP-SCI-577", "COMP-SCI-240", "COMP-SCI-400", "COMP-SCI-300", "COMP-SCI-252", "MATH-221", "MATH-222"]), new Set(["COMP-SCI-354"]));
  const byName = (name) => mine.find((s) => s.block.h.endsWith(name));
  assert.equal(byName("Applications").met, true);
  assert.equal(byName("Electives").have, 0);   // 540 is already spent on Applications
  for (const e of idx) {
    const p = JSON.parse(readFileSync(new URL(`../../assets/programs/${e.id}.json`, import.meta.url), "utf8"));
    assert.ok(p.blocks.length > 0 && p.blocks.every((b) => (b.items.length > 0 || (b.rule.t === "info" && b.note)) && b.items.every((i) => i.o.length && i.o[0].i.length)), e.id);
    statusOf(p, new Set(), new Set());
  }
});

test("transcript: credits earned and in progress are summed once per course", () => {
  const r = parseTranscript(TRANSCRIPT, SUBJ);
  // 4+4+5+3+3(T)+0 for the failed 1-credit MUSIC course
  assert.equal(r.credits.done, 19);
  assert.equal(r.credits.ip, 3);
});

test("transcript: a typed list has no credit information", () => {
  assert.equal(parseTranscript("cs 300, math 221", SUBJ).credits, null);
});

test("\"ECON 101 & ECON 102\" needs both courses, and the plan asks for the missing one", async () => {
  const { pickRequired } = await import("../../assets/js/planner/roadmap.js");
  const prog = { blocks: [{ h: "Intro", rule: { t: "all" }, items: [{ o: [{ i: ["ECON-101"], and: [["ECON-102"]], t: "Principles", c: "8" }, { i: ["ECON-111"], t: "Accelerated", c: "4" }] }] }] };
  assert.equal(statusOf(prog, new Set(["ECON-101"]))[0].met, false);
  assert.equal(statusOf(prog, new Set(["ECON-101", "ECON-102"]))[0].met, true);
  assert.equal(statusOf(prog, new Set(["ECON-101"]), new Set(["ECON-102"]))[0].planned, true);
  const half = statusOf(prog, new Set(["ECON-101"]));
  assert.deepEqual(candidatesFrom(half).map((c) => c.id), ["ECON-102", "ECON-111"]);
  assert.deepEqual(pickRequired(statusOf(prog, new Set()), new Map([["ECON-101", { gpa: 4 }]])).map((p) => p.id), ["ECON-101", "ECON-102"]);
  assert.deepEqual(pickRequired(half, new Map([["ECON-101", { gpa: 4 }]])).map((p) => p.id), ["ECON-102"]);
});

test("a typed list may mix shorthand and official subjects, and says what it could not read", () => {
  const r = parseTranscript("CS 300, MATH 221, STATS 240, foo 999", ["COMP SCI", "STAT", "MATH"]);
  assert.deepEqual(r.done.sort(), ["COMP-SCI-300", "MATH-221", "STAT-240"]);
  assert.deepEqual(r.unknown, ["FOO 999"]);
});

test("every program has its own file, and none requires more than 130 credits", async () => {
  const { pickRequired } = await import("../../assets/js/planner/roadmap.js");
  const load = (f) => JSON.parse(readFileSync(new URL(`../../assets/programs/${f}.json`, import.meta.url), "utf8"));
  const idx = load("index");
  assert.equal(new Set(idx.map((p) => p.id)).size, idx.length);
  for (const e of idx) {
    const p = load(e.id), cr = pickRequired(statusOf(p, new Set()), new Map()).reduce((a, x) => a + x.cr, 0);
    assert.equal(p.name, e.name);
    assert.ok(cr <= 130, `${e.id}: ${cr}`);
  }
  assert.deepEqual(load("economics-bs").blocks.find((b) => /Two Core ECON/.test(b.h)).rule, { t: "n", n: 2, c: 6 });
});

/* ── Choose-N, credit and group requirements ─────────────────────────── */
const opt = (id, c = "3", more = {}) => ({ o: [{ i: id.split("="), t: id, c, ...more }] });
const group = (req, ids, more = {}) => ({ h: "G", rule: { t: "info" }, req, note: "", items: ids.map((x) => (typeof x === "string" ? opt(x) : x)), ...more });
const one = (b, done, ip, credits, more = {}) => { const s = statusOf({ blocks: [b], ...more }, new Set(done), new Set(ip || []), credits)[0]; return [s.have, s.need, s.unit, s.met]; };

test("options: one complete option is needed, not pieces of two", () => {
  const b = group({ t: "g", n: 1, g: [{ t: "all", k: [0, 2], h: "Option 1" }, { t: "all", k: [2, 5], h: "Option 2" }] }, ["B-151", "B-152", "Z-101", "Z-102", "B-130"]);
  assert.equal(one(b, ["B-151", "Z-101", "Z-102"])[3], false);
  assert.equal(one(b, ["B-151", "B-152"])[3], true);
  assert.equal(one(b, ["Z-101", "Z-102", "B-130"])[3], true);
});

test("one course from each area: a course listed in two areas fills one", () => {
  const b = group({ t: "g", n: 2, g: [{ t: "n", n: 1, k: [0, 2] }, { t: "n", n: 1, k: [2, 4] }] }, ["A-1", "X-9", "X-9", "B-1"]);
  assert.equal(one(b, ["X-9"])[3], false);
  assert.equal(one(b, ["X-9", "A-1"])[3], true);
  assert.equal(one(b, ["X-9", "B-1"])[3], true);
});

test("group totals: four courses from at least two themes, areas with a credit total", () => {
  const ids = ["A-1", "A-2", "A-3", "A-4", "B-1", "B-2"], g = [{ t: "n", n: 1, k: [0, 4] }, { t: "n", n: 1, k: [4, 6] }];
  const tn = group({ t: "g", n: 2, tn: 4, g }, ids), tc = group({ t: "g", n: 2, tc: 9, g }, ids);
  assert.equal(one(tn, ["A-1", "A-2", "A-3", "A-4"])[3], false);
  assert.equal(one(tn, ["A-1", "B-1"])[3], false);
  assert.equal(one(tn, ["A-1", "A-2", "A-3", "B-1"])[3], true);
  assert.equal(one(tc, ["A-1", "B-1"])[3], false);
  assert.equal(one(tc, ["A-1", "B-1", "B-2"])[3], true);
});

test("an extra pool counts toward the total only", () => {
  const b = group({ t: "g", n: 2, tn: 2, g: [{ t: "n", n: 1, k: [0, 2] }, { t: "n", n: 0, k: [2, 4] }] }, ["D-1", "D-2", "E-1", "E-2"]);
  assert.equal(one(b, ["E-1", "E-2"])[3], false);
  assert.equal(one(b, ["D-1", "E-2"])[3], true);
  assert.equal(one(b, ["D-1", "D-2"])[3], true);
});

test("one course never counts twice inside a list, also under its cross-listed name", () => {
  const b = { h: "L", rule: { t: "n", n: 2 }, note: "", items: [opt("A-1=B-1"), opt("B-1"), opt("C-1")] };
  assert.deepEqual(one(b, ["A-1", "B-1"]), [1, 2, "courses", false]);
  assert.deepEqual(one(b, ["A-1", "C-1"]), [2, 2, "courses", true]);
});

test("credits: the low end of a range, or what the transcript says", () => {
  const b = { h: "L", rule: { t: "cr", c: 6 }, note: "", items: [opt("A-1", "1-3"), opt("A-2", "3")] };
  assert.deepEqual(one(b, ["A-1", "A-2"]), [4, 6, "credits", false]);
  assert.equal(one(b, ["A-1", "A-2"], [], { "A-1": 3 })[3], true);
  const both = { h: "L", rule: { t: "n", n: 2, c: 6 }, note: "", items: [opt("A-1", "2"), opt("A-2", "3"), opt("A-3", "3")] };
  assert.equal(one(both, ["A-1", "A-2"])[3], false);
  assert.equal(one(both, ["A-2", "A-3"])[3], true);
});

test("a course taken for fewer credits than the Guide asks is shown to check", () => {
  const b = { h: "L", rule: { t: "all" }, note: "", items: [opt("B-699", "3", { m: 3 }), opt("B-1")] };
  assert.equal(one(b, ["B-699", "B-1"], [], { "B-699": 1 })[3], false);
  assert.equal(one(b, ["B-699", "B-1"], [], { "B-699": 3 })[3], true);
  assert.equal(one(b, ["B-699", "B-1"])[3], true);
  const g = group({ t: "g", n: 1, g: [{ t: "all", k: [0, 2], c: 3 }, { t: "all", k: [2, 3] }] }, [opt("G-699", "1-3"), opt("G-567", "1"), opt("G-564")]);
  assert.equal(one(g, ["G-699", "G-567"], [], { "G-699": 1, "G-567": 1 })[3], false);
  assert.equal(one(g, ["G-699", "G-567"], [], { "G-699": 2, "G-567": 1 })[3], true);
});

test("a topic row is shown to check, never counted", () => {
  const b = { h: "L", rule: { t: "n", n: 1 }, note: "", items: [opt("H-201", "3", { chk: 1 }), opt("H-110")] };
  const s = statusOf({ blocks: [b] }, new Set(["H-201"]))[0];
  assert.deepEqual([s.have, s.met, s.items[0].state], [0, false, "check"]);
});

test("a course counts once among blocks with the same x, unless the Guide lets it count twice", () => {
  const blocks = [{ h: "A", rule: { t: "n", n: 1 }, x: "m", note: "", items: [opt("A-1"), opt("A-2")] }, { h: "B", rule: { t: "n", n: 1 }, x: "m", note: "", items: [opt("A-1"), opt("B-2")] },
    { h: "College", rule: { t: "n", n: 1 }, x: "c", note: "", items: [opt("A-1")] }];
  const met = (more, ...ids) => statusOf({ blocks, ...more }, new Set(ids)).map((s) => s.met);
  assert.equal(met({}, "A-1").slice(0, 2).filter(Boolean).length, 1);
  assert.equal(met({}, "A-1")[2], true);
  assert.deepEqual(met({}, "A-1", "A-2"), [true, true, true]);
  assert.deepEqual(met({ twice: ["A-1"] }, "A-1"), [true, true, true]);
});

test("the planner offers the listed courses of an unfinished group", () => {
  const b = group({ t: "g", n: 2, g: [{ t: "n", n: 1, k: [0, 2] }, { t: "n", n: 1, k: [2, 4] }] }, ["A-1", "A-2", "B-1", "B-2"]);
  assert.deepEqual(candidatesFrom(statusOf({ blocks: [b] }, new Set(["A-1"]))).map((c) => c.id).sort(), ["B-1", "B-2"]);
});
