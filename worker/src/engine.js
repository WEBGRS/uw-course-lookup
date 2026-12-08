// Query engine for the course API. Pure JS (no Workers APIs) so it runs in Node tests too.
// Everything expensive happens once in buildIndex(); a request only scans typed arrays.

const norm = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const toks = (s) => s.split(/[^a-z0-9]+/).filter(Boolean);
const SHORT = { cs: "compsci", compsci: "compsci", stats: "stat", ece: "ece", polisci: "polisci", psych: "psych", bio: "biology", nutrisci: "nutrsci", ee: "ece", me: "me" };

export const SORT_KEYS = ["m", "gpa", "gpaL", "pa", "tr", "tl", "sp", "rd", "en", "code"];
export const LENS_KEYS = ["easy", "intro", "instr", "harder", "easier", "open", "reddit"];
export const LIMITS = { rows: 60, ids: 60, compare: 8, plan: 40 };

const nz = (v, d) => (v == null ? d : v);
const size = (c) => c.en || c.sz || 0;  // this term's enrollment, else the kept term's

// Records may omit empty fields (catalog tier); fill them so every course has one shape.
function fill(c) {
  c.al ||= []; c.br ||= []; c.ins ||= []; c.rd ||= []; c.terms ||= [];
  c.m ||= 0; c.pos ||= 0; c.neg ||= 0; c.rdn ||= 0; c.n ||= 0; c.es ||= 0; c.sn ??= ""; c.t ??= "";
  // The export drops zero shares (no A, no D or F): take them from the distribution
  const tot = c.dist ? c.dist.reduce((a, b) => a + b, 0) : 0;
  if (tot) { c.pa ??= Math.round((c.dist[0] / tot) * 1000) / 1000; c.pdf ??= Math.round(((c.dist[5] + c.dist[6]) / tot) * 1000) / 1000; }
  return c;
}

const LENSES = {
  easy: (c) => c.gs != null && c.gs >= 3.7 && c.n >= 500 && c.num < 500,   // undergraduate only (水课 in Chinese search)
  intro: (c) => c.num < 300 && size(c) >= 250,
  instr: (c) => c.sp != null && c.sp >= 0.6,
  harder: (c) => c.tr != null && c.tr <= -0.03,
  easier: (c) => c.tr != null && c.tr >= 0.03,
  open: (c) => !!(c.now && c.now.open > 0),
  reddit: (c) => c.rdn >= 8,
};

export const MIN_GRADED = 50;  // GPA and A-share sorts rank courses with fewer graded students last
export const MIN_FILTER = 30;  // the minimum-GPA filter skips courses with fewer graded students
const INDEPENDENT = /^(independent|directed)\b|\b(independent study|directed study|independent reading)\b/i;
const ranked = (c) => c.n >= MIN_GRADED && !INDEPENDENT.test(c.t);  // one student per supervisor: no grading signal
const gsr = (c) => (ranked(c) ? c.gs : null);   // adjusted GPA (About page); rows show it as the sort value
const par = (c) => (ranked(c) ? c.pa : null);

const SORTS = {
  m: (a, b) => b.m - a.m || b.rdn - a.rdn || size(b) - size(a),
  gpa: (a, b) => nz(gsr(b), -1) - nz(gsr(a), -1) || b.n - a.n,
  gpaL: (a, b) => nz(gsr(a), 9) - nz(gsr(b), 9) || b.n - a.n,
  pa: (a, b) => nz(par(b), -1) - nz(par(a), -1) || b.n - a.n,
  tr: (a, b) => nz(b.tr, -9) - nz(a.tr, -9),
  tl: (a, b) => nz(a.tr, 9) - nz(b.tr, 9),
  sp: (a, b) => nz(b.sp, -1) - nz(a.sp, -1),
  rd: (a, b) => b.rdn - a.rdn || b.m - a.m,
  en: (a, b) => (size(b) || -1) - (size(a) || -1),
  code: (a, b) => a.code.localeCompare(b.code, "en", { numeric: true }),
};

// The slim record the list needs; everything else is fetched per course.
function toRow(c) {
  const r = { id: c.id, code: c.code, t: c.t, num: c.num, src: c.src };
  if (c.al.length) r.al = c.al;
  if (c.sa) r.sa = c.sa;
  if (c.cr) r.cr = c.cr;
  if (c.br.length) r.br = c.br;
  if (c.n) r.n = c.n;
  for (const k of ["gpa", "gs", "pa", "tr", "sp", "en", "sz"]) if (c[k] != null) r[k] = c[k];
  if (c.dist) r.dist = c.dist;
  const sk = c.terms.filter((x) => x[2] >= 10 && x[0] % 10 !== 6).slice(-12).map((x) => x[1]);
  if (sk.length >= 3) r.sk = sk;
  if (c.m) r.m = c.m;
  if (c.ms) r.ms = 1;
  if (c.rdn) r.rdn = c.rdn;
  if (c.now) r.now = { open: c.now.open, wait: c.now.wait, who: c.now.who };
  return r;
}

export function buildIndex(data) {
  const detailJson = data.courses.map((c) => JSON.stringify(c));  // as exported, before defaults are filled
  const C = data.courses.map(fill);
  const n = C.length;
  const ix = { n, C, meta: data.meta, insights: data.insights, detailJson };

  ix.ids = new Map(C.map((c, i) => [c.id, i]));
  C.forEach((c, i) => c.al.forEach((a) => { const k = a.replace(/\s+/g, "-"); if (!ix.ids.has(k)) ix.ids.set(k, i); }));  // cross-listed designations resolve too
  ix.rowJson = C.map((c) => JSON.stringify(toRow(c)));
  ix.secPk = new Map(Object.entries(data.sections || {}));

  // numeric columns
  ix.num = Int32Array.from(C, (c) => c.num);
  ix.gpa = Float32Array.from(C, (c) => (c.gpa != null && c.n >= MIN_FILTER ? c.gpa : NaN));
  ix.hasNow = Uint8Array.from(C, (c) => (c.now ? 1 : 0));
  ix.sa = C.map((c) => c.sa || "");
  // every subject a course is listed under (COMP SCI 240 is also MATH 240)
  ix.subjs = C.map((c) => new Set([c.sa, ...[c.code, ...c.al].map((x) => x.replace(/\s*\d[\w]*$/, ""))].filter(Boolean)));
  ix.es = Uint8Array.from(C, (c) => (c.es ? 1 : 0));
  ix.ge = Uint8Array.from(C, (c) => (c.ge ? 1 : 0));
  ix.lens = {};
  for (const k of LENS_KEYS) ix.lens[k] = Uint8Array.from(C, (c) => (LENSES[k](c) ? 1 : 0));

  // text columns
  ix.codes = C.map((c) => [c.code, ...c.al].map(norm));
  ix.main = C.map((c) => " " + toks([c.code, ...c.al, c.t, c.sn].join(" ").toLowerCase()).join(" "));
  ix.people = C.map((c) => {
    const names = new Set([...c.ins.map((i) => i[0]), ...(c.now ? c.now.who : [])]);
    return [...names].map((nm) => " " + toks(nm.toLowerCase()).join(" "));
  });
  ix.subjNorm = C.map((c) => new Set([c.code, ...c.al].map((x) => norm(x.replace(/\s*\d.*$/, "")))));
  ix.subjKeys = [...new Set(ix.subjNorm.flatMap((s) => [...s]))];

  // one pre-sorted order per sort key (stable, so ties keep the export order)
  ix.order = {};
  const base = Array.from({ length: n }, (_, i) => i);
  for (const k of SORT_KEYS) ix.order[k] = Int32Array.from(base.slice().sort((a, b) => SORTS[k](C[a], C[b])));

  ix.metaJson = JSON.stringify(makeMeta(ix));
  ix.insightsJson = JSON.stringify(data.insights || {});
  return ix;
}

function makeMeta(ix) {
  const lens = { "": ix.n };
  for (const k of LENS_KEYS) lens[k] = ix.lens[k].reduce((a, b) => a + b, 0);
  const first = Math.min(...ix.C.filter((c) => c.terms.length).map((c) => c.terms[0][0]));
  return {
    built_at: ix.meta.built_at, term: ix.meta.term, term_range: ix.meta.term_range || "", campusDist: ix.meta.campusDist, campusGpa: ix.meta.campusGpa,
    count: ix.n, first, lens,
    subjects: [...new Set(ix.C.map((c) => c.sa).filter(Boolean))].sort(),
    breadths: [...new Set(ix.C.flatMap((c) => c.br))].sort(),
    designations: [...new Set(ix.C.flatMap((c) => [c.code, ...c.al]).map((x) => x.replace(/\s*\d[\w]*$/, "")))].sort(),  // every subject prefix, cross-listings included
    featured: ix.C.filter((c) => c.src !== "catalog").length,
  };
}

// "cs 5", "math 23", "ece" read as a course-code prefix, not as title words
function codeLike(ix, nq) {
  const m = nq.match(/^([a-z]+)(\d{0,3})$/);
  return !!m && (!!m[2] || m[1].length <= 3) && ix.subjKeys.some((k) => k.startsWith(SHORT[m[1]] || m[1]));
}

// Shorthand that is a topic, not a code prefix: bare "ai" matched "air", "ml" found no machine learning course
const TOPIC = { ai: "artificial intelligence", ml: "machine learning" };
// Shorthand that means one subject only: "cs" is COMP SCI, not CS&D or CSCS
const ONLY = new Set(["cs"]);

function makeMatcher(ix, q) {
  q = (q || "").trim().toLowerCase().split(/\s+/).map((w) => TOPIC[w] || w).join(" ");
  if (!q) return null;
  const nq = norm(q);
  if (!nq) return null;
  const lead = (nq.match(/^[a-z]+/) || [""])[0], only = ONLY.has(lead);
  const expanded = nq.replace(/^([a-z]+)/, (m) => SHORT[m] || m);
  const hit = (x) => (!only && x.startsWith(nq)) || x.startsWith(expanded);
  if (codeLike(ix, nq)) {
    const code = (i) => ix.codes[i].some(hit);
    if (!/^[a-z]+$/.test(q) || ix.subjKeys.includes(expanded)) return code;
    // "li", "pop": no subject has this name, so it may be a surname (0), the start of a subject (1) or a title word (2)
    const word = " " + q + " ";
    const tier = (i) => (ix.people[i].some((p) => p.endsWith(" " + q)) ? 0 : code(i) ? 1 : (ix.main[i] + " ").includes(word) ? 2 : -1);
    const short = (i) => tier(i) >= 0;
    short.tier = tier;
    return short;
  }
  // "cs577" is two words; "cs", "ece", "stats" each mean a subject the course is listed under
  const ws = q.replace(/\b([a-z]+)(\d{3})\b/g, "$1 $2").split(/\s+/).map((w) => w.replace(/[^a-z0-9]/g, "")).filter(Boolean);
  const inMain = (i, w) => ix.subjNorm[i].has(SHORT[w] || w) || (!ONLY.has(w) && ix.main[i].includes(" " + w));
  const fn = (i) => {
    if (ix.codes[i].some((x) => x.includes(nq))) return true;
    const rest = ws.filter((w) => !inMain(i, w));
    if (!rest.length) return true;
    return ix.people[i].some((p) => rest.every((w) => p.includes(" " + w)));
  };
  // "comp sci", "math": own code starts with the query (0), then a cross-listing does (1), then the rest (2)
  fn.tier = (i) => (hit(ix.codes[i][0]) ? 0 : ix.codes[i].some(hit) ? 1 : 2);
  return fn;
}

const int = (v, d, lo, hi) => {
  const x = Number.parseInt(v, 10);
  return Number.isFinite(x) ? Math.min(hi, Math.max(lo, x)) : d;
};

// params: URLSearchParams-like (get). Returns {total, rows: [json strings]}.
export function query(ix, params) {
  const g = (k) => params.get(k) || "";
  const sort = SORT_KEYS.includes(g("sort")) ? g("sort") : "m";
  const lens = LENS_KEYS.includes(g("lens")) ? ix.lens[g("lens")] : null;
  const subj = g("subj"), lvl = g("lvl"), br = g("br"), minGpa = g("gpa") ? parseFloat(g("gpa")) : null;
  const now = g("now") === "1";
  const idSet = g("ids") ? new Set(g("ids").split(",").slice(0, LIMITS.ids).map((s) => ix.ids.get(s)).filter((v) => v != null)) : null;
  const match = makeMatcher(ix, g("q"));
  const offset = int(g("offset"), 0, 0, ix.n);
  const limit = int(g("limit"), LIMITS.rows, 1, LIMITS.rows);

  const order = ix.order[sort], C = ix.C;
  let total = 0;
  const rows = [];
  const passes = match && match.tier ? [0, 1, 2] : [null];
  for (const want of passes) {
    for (let k = 0; k < order.length; k++) {
      const i = order[k];
      if (idSet && !idSet.has(i)) continue;
      if (lens && !lens[i]) continue;
      if (subj && !ix.subjs[i].has(subj)) continue;
      if (lvl && !(lvl === "5" ? ix.num[i] >= 500 : lvl === "u" ? ix.num[i] < 500 : Math.floor(ix.num[i] / 100) === +lvl)) continue;
      if (br && !(br === "__es" ? ix.es[i] : br === "__ge" ? ix.ge[i] : C[i].br.includes(br))) continue;
      if (minGpa != null && !(ix.gpa[i] >= minGpa)) continue;
      if (now && !ix.hasNow[i]) continue;
      if (match && !match(i)) continue;
      if (want !== null && match.tier(i) !== want) continue;
      if (total >= offset && rows.length < limit) rows.push(ix.rowJson[i]);
      total++;
    }
  }
  return { total, rows };
}

export function detail(ix, id) {
  const i = ix.ids.get(id);
  return i == null ? null : ix.detailJson[i];
}

export function details(ix, ids) {
  return ids.slice(0, LIMITS.compare).map((id) => detail(ix, id)).filter(Boolean);
}

// Everything the planner needs per course: facts, instructors' past GPA and this term's packages with meeting times.
// `map` says which primary id answers each requested alias (MATH-240 -> COMP-SCI-240).
// Which semesters (F = fall, S = spring) the course ran in over the last three years, e.g. "FS" or "F".
function seasons(ix, c) {
  const now = Number(ix.meta.term) || 0, from = now ? now - 60 : 0;
  let f = 0, s = 0;
  for (const x of c.terms) {
    if (x[0] < from || !(x[2] >= 5)) continue;
    if (x[0] % 10 === 2) f = 1; else if (x[0] % 10 === 4) s = 1;
  }
  return (f ? "F" : "") + (s ? "S" : "");
}

export function planData(ix, ids) {
  const courses = new Map(), map = {};
  for (const id of ids.slice(0, LIMITS.plan)) {
    const i = ix.ids.get(id);
    if (i == null) continue;
    const c = ix.C[i];
    if (c.id !== id) map[id] = c.id;
    if (courses.has(c.id)) continue;
    courses.set(c.id, JSON.stringify({ code: c.code, t: c.t, cr: c.cr || null, gpa: c.gpa ?? null, prq: c.prq || null, br: c.br, ts: seasons(ix, c),
      ins: c.ins.slice(0, 14).map((x) => [x[0], x[1], x[2]]), pk: ix.secPk.get(c.id) || [] }));
  }
  return `{"courses":{${[...courses].map(([k, v]) => JSON.stringify(k) + ":" + v).join(",")}},"map":${JSON.stringify(map)}}`;
}
