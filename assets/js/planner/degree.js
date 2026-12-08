// Degree logic: read a transcript / DARS text, score a program's requirements against it, and propose what to take next.
// Pure functions, no DOM; programs come from assets/programs/*.json (scripts/fetch_programs.py).

const PASSED = new Set(["A", "AB", "B", "BC", "C", "D", "S", "CR", "P", "T"]);
const NOT_PASSED = new Set(["F", "U", "NR", "NW", "I"]);
const GRADE_RE = /(\d{1,2}\.\d{1,3})\s+(?:(\d{1,2}\.\d{1,3})\s+)?(AB|BC|CR|NR|NW|IP|[ABCDFSUPTI])(?![A-Za-z])/;
const SHORT = { CS: "COMP SCI", STATS: "STAT", ECE: "E C E", BIO: "BIOLOGY", NUTRISCI: "NUTR SCI", POLISCI: "POLI SCI", PSYCH: "PSYCH" };

export const toId = (designation) => designation.trim().replace(/\s+/g, "-");
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** "COMP SCI/MATH 240" → ["COMP-SCI-240", "MATH-240"] */
export function expand(subjects, num) {
  return subjects.split("/").map((s) => toId(`${s.trim()} ${num}`));
}

function subjectRegex(designations, flags = "g") {
  const alt = [...designations].sort((a, b) => b.length - a.length).map((s) => esc(s).replace(/\s+/g, "\\s+")).join("|");
  return new RegExp(`\\b((?:${alt})(?:\\s*/\\s*(?:${alt}))*)\\s*(\\d{3})\\b`, flags);
}

/**
 * Read a UW transcript or DARS dump.
 * A course counts as taken when a credit/grade pair follows it; credits without a grade mean in progress.
 * With no structured lines at all (a typed list like "cs 300, math 221") every mention counts as taken.
 */
/** DARS option lists ("NEEDS: 1 COURSE", "SELECT FROM: MATH 340, 341, 375") name courses nobody took: drop them. */
export function dropOptionLists(text) {
  let skip = false;
  return String(text || "").split(/\r?\n/).filter((line) => {
    if (/\b(SELECT\s+FROM|NEEDS)\s*:/i.test(line)) { skip = true; return false; }
    if (skip && (!line.trim() || /\d\.\d/.test(line))) skip = false;   // a blank line or a line with credits ends the list
    return !skip;
  }).join("\n");
}

export function parseTranscript(text, designations) {
  const out = { done: new Set(), ip: new Set(), failed: new Set(), mentions: 0, structured: false };
  const groups = { done: new Map(), ip: new Map() };      // a cross-listed course (COMP SCI/MATH 240) is one group of ids
  const note = (kind, ids) => { if (!groups[kind].has(ids[0])) groups[kind].set(ids[0], ids); };
  const cr = new Map();                                   // first id of a course -> credits on its line
  const flat = dropOptionLists(text).replace(/​/g, "").replace(/[ \t]+/g, " ");
  const re = subjectRegex(designations);
  const hits = [...flat.matchAll(re)];
  out.mentions = hits.length;
  hits.forEach((m, i) => {
    const end = m.index + m[0].length, stop = Math.min(hits[i + 1] ? hits[i + 1].index : flat.length, end + 170);
    const win = flat.slice(end, stop);
    const ids = expand(m[1].replace(/\s+/g, " "), m[2]);
    const g = win.match(GRADE_RE);
    if (g) {
      out.structured = true;
      const grade = g[3];
      cr.set(ids[0], parseFloat(g[2] ?? g[1]));
      const bucket = PASSED.has(grade) ? out.done : grade === "IP" ? out.ip : NOT_PASSED.has(grade) ? out.failed : null;
      if (bucket) ids.forEach((id) => bucket.add(id));
      if (bucket === out.done) note("done", ids); else if (bucket === out.ip) note("ip", ids);
    } else if (/\d{1,2}\.\d{2,3}/.test(win.slice(0, 90))) {
      out.structured = true;
      ids.forEach((id) => out.ip.add(id));
      note("ip", ids);
      cr.set(ids[0], parseFloat(win.match(/\d{1,2}\.\d{2,3}/)[0]));
    }
  });
  if (!out.structured) hits.forEach((m) => { const ids = expand(m[1].replace(/\s+/g, " "), m[2]); ids.forEach((id) => out.done.add(id)); note("done", ids); });
  const unknown = [];
  if (!out.structured) {  // typed list: "cs 300, stats 240"
    const read = (m) => hits.some((h) => m.index >= h.index && m.index < h.index + h[0].length);
    for (const m of flat.matchAll(/(?<!\d)(\d{3})(?!\d)/g)) {
      if (read(m)) continue;
      const words = flat.slice(Math.max(0, m.index - 24), m.index).toUpperCase().match(/[A-Z]+/g) || [];
      let found = false;
      for (let n = Math.min(3, words.length); n >= 1 && !found; n--) {  // longest subject first: "COMP SCI" before "SCI"
        const raw = words.slice(-n).join(" ");
        const subj = SHORT[raw.replace(/ /g, "")] || (designations.includes(raw) ? raw : null);
        if (subj) { found = true; out.done.add(toId(`${subj} ${m[1]}`)); note("done", [toId(`${subj} ${m[1]}`)]); }
      }
      if (!found && words.length) unknown.push(`${words[words.length - 1]} ${m[1]}`);
    }
  }
  for (const id of out.failed) if (out.done.has(id)) out.failed.delete(id);  // retaken and passed
  const sum = (list) => list.reduce((a, ids) => a + (cr.get(ids[0]) || 0), 0);
  return { done: [...out.done], ip: [...out.ip].filter((id) => !out.done.has(id)), failed: [...out.failed], unknown: [...new Set(unknown)], mentions: out.mentions,
    doneGroups: [...groups.done.values()], ipGroups: [...groups.ip.values()].filter((ids) => !ids.some((id) => out.done.has(id))),
    creditOf: Object.fromEntries(cr),
    credits: out.structured ? { done: sum([...groups.done.values()]), ip: sum([...groups.ip.values()].filter((ids) => !ids.some((id) => out.done.has(id)))) } : null };
}

const credit = (c) => { const n = parseFloat(String(c ?? "").split(/[–-]/)[0]); return Number.isFinite(n) ? n : 3; };   // the Guide gives no credits: 3
/** The courses an option asks for, each as its cross-listed ids ("ECON 101 & ECON 102" has two). */
export const parts = (o) => [o.i, ...(o.and || [])];
const anyIn = (set, opt) => parts(opt).every((ids) => ids.some((id) => set.has(id)));

/**
 * Per block: which items are done / in progress / still to do, and whether the rule is met.
 * `program.exclusive` names a family of blocks (e.g. the CS "Advanced Computer Science Courses" areas) in which one
 * course may count only once: blocks are filled in order, and a course already counted shows as state "used".
 */
export function statusOf(program, done, ip = new Set()) {
  const used = new Set(), coming = new Set([...done, ...ip]);
  const ex = program.exclusive || "";
  return program.blocks.map((block, bi) => {
    const fam = !!ex && block.h.startsWith(ex);
    const taken = (o) => fam && o.i.some((id) => used.has(id));
    const items = block.items.map((item, ii) => {
      const d = item.o.find((o) => anyIn(done, o) && !taken(o)), p = !d && item.o.find((o) => anyIn(coming, o) && !taken(o));
      const u = !d && !p && item.o.find((o) => anyIn(coming, o) && taken(o));
      return { item, key: `${bi}.${ii}`, state: d ? "done" : p ? "ip" : u ? "used" : "todo", via: d || p || u || null, left: item.o.map((o) => parts(o).filter((ids) => !ids.some((id) => coming.has(id)))) };
    });
    const r = block.rule, nDone = items.filter((x) => x.state === "done").length, nIp = items.filter((x) => x.state === "done" || x.state === "ip").length;
    let need = 0, have = 0, haveIp = 0, unit = "courses";
    if (r.t === "all") { need = items.length; have = nDone; haveIp = nIp; }
    else if (r.t === "n") { need = Math.min(r.n, items.length); have = Math.min(need, nDone); haveIp = Math.min(need, nIp); }
    else if (r.t === "cr") {
      need = r.c; unit = "credits";
      have = items.filter((x) => x.state === "done").reduce((a, x) => a + credit(x.via.c), 0);
      haveIp = items.filter((x) => x.state === "done" || x.state === "ip").reduce((a, x) => a + credit(x.via.c), 0);
    }
    if (fam && r.t !== "info") {   // consume only what this block needs; extras stay available to later blocks
      let left = r.t === "n" ? need : Infinity, credits = 0;
      for (const x of items.filter((y) => y.state === "done").concat(items.filter((y) => y.state === "ip"))) {
        if (r.t === "cr" ? credits >= r.c : left <= 0) continue;
        x.via.i.forEach((id) => used.add(id));
        left--; credits += credit(x.via.c);
      }
    }
    const counted = r.t !== "info";
    return { index: bi, block, items, need, have, haveIp, unit, counted, met: counted && have >= need, planned: counted && haveIp >= need };
  });
}
export function progress(statuses) {
  const c = statuses.filter((s) => s.counted && s.need > 0);
  const total = c.length, met = c.filter((s) => s.met).length, planned = c.filter((s) => s.planned).length;
  return { total, met, planned };
}

/** Courses that would move an unmet block forward. `weight` says how much the solver should want each. */
export function candidatesFrom(statuses) {
  const out = [];
  for (const s of statuses) {
    if (!s.counted || s.planned) continue;
    const left = s.unit === "credits" ? Math.ceil((s.need - s.haveIp) / 3) : s.need - s.haveIp;
    const weight = s.block.rule.t === "all" ? 3 : s.block.rule.t === "n" ? 2 : 1.5;
    for (const x of s.items) {
      if (x.state !== "todo") continue;
      x.item.o.forEach((o, k) => {
        const ids = (x.left && x.left[k][0]) || o.i;   // "A & B": the first one not taken yet
        out.push({ id: ids[0], ids, title: o.t, cr: o.c || null, weight, slot: `${s.index}.${x.key}`, block: `b${s.index}`, need: left, h: s.block.h });
      });
    }
  }
  return out;
}

export function blockCaps(statuses) {
  const caps = {};
  for (const s of statuses) if (s.counted && !s.planned) caps[`b${s.index}`] = Math.max(1, s.unit === "credits" ? Math.ceil((s.need - s.haveIp) / 3) : s.need - s.haveIp);
  return caps;
}

/** "MATH 211, 217, or 221" -> "MATH 211 or MATH 217 or MATH 221"; "MATH 221, 222, and 234" -> all joined by "and" (bare numbers inherit the subject). */
function expandLists(text, designations) {
  const re = subjectRegex(designations, "g");
  let out = "", last = 0, m;
  while ((m = re.exec(text))) {
    let end = re.lastIndex, anyOf = false;
    const list = [m[0]];
    for (let rest = text.slice(end), mm; (mm = rest.match(/^\s*(?:,\s*(or\s+)?|\s+(or)\s+)(\d{3})\b/)); rest = rest.slice(mm[0].length)) {
      list.push(`${m[1]} ${mm[3]}`); end += mm[0].length; anyOf ||= !!(mm[1] || mm[2]);
    }
    const last3 = !anyOf && text.slice(end).match(/^,?\s*and\s+(\d{3})\b/i);
    if (last3) { list.push(`${m[1]} ${last3[1]}`); end += last3[0].length; }
    out += text.slice(last, m.index) + list.join(last3 ? " and " : " or "); last = end; re.lastIndex = end;
  }
  return out + text.slice(last);
}

/**
 * Evaluate a requisite sentence against the courses you have: true / false, or null when it names no courses
 * ("sophomore standing", "graduate standing"). "and" binds tighter than "or", and both bind tighter than a comma:
 * "A, B, and C" needs all three; "A, B, or C" and a bare "A, B" need one. Null operands are ignored.
 */
function evalRequisite(text, designations, taken) {
  const toks = expandLists(text, designations).split(/(\(|\)|\band\b|\bor\b|,)/i).map((x) => x.trim()).filter(Boolean);
  let i = 0;
  const combine = (vals, isAnd) => {
    const known = vals.filter((v) => v !== null);
    if (!known.length) return null;
    return isAnd ? known.every(Boolean) : known.some(Boolean);
  };
  const atom = (t) => {
    const ids = [...t.matchAll(subjectRegex(designations))].flatMap((m) => expand(m[1].replace(/\s+/g, " "), m[2]));
    return ids.length ? ids.some((id) => taken.has(id)) : null;
  };
  function factor() {
    if (i >= toks.length || toks[i] === ")") return null;
    if (toks[i] === "(") { i++; const v = expr(); if (toks[i] === ")") i++; return v; }
    const v = atom(toks[i] || ""); i++;
    return v;
  }
  function term() {
    const vals = [factor()];
    while (i < toks.length && /^and$/i.test(toks[i])) { i++; vals.push(factor()); }
    return combine(vals, true);
  }
  function either() {
    const vals = [term()];
    while (i < toks.length && /^or$/i.test(toks[i])) { i++; vals.push(term()); }
    return combine(vals, false);
  }
  function expr() {
    const vals = [either()], ops = [];
    while (toks[i] === ",") {
      i++;
      ops.push(/^(and|or)$/i.test(toks[i] || "") ? toks[i++].toLowerCase() : "");
      vals.push(either());
    }
    for (let k = ops.length - 2; k >= 0; k--) ops[k] ||= ops[k + 1];   // a plain comma means what the list ends with
    return vals.reduce((a, v, k) => combine([a, v], ops[k - 1] === "and"));
  }
  return expr();
}

/**
 * Heuristic, not a prerequisite check: true when the requisite needs someone's consent, or when its course
 * conditions are not met by what you have taken. Only the first sentence counts ("Not open to students with
 * credit for…" is an exclusion); alternatives like "graduate standing" are ignored.
 */
export function prereqRisk(prqText, designations, taken) {
  if (!prqText) return false;
  const first = String(prqText).replace(/​/g, "").split(/\.\s/)[0];
  if (/\bconsent of (the )?(instructor|department|program)\b/i.test(first)) return true;
  return evalRequisite(first, designations, taken) === false;
}

const firstSentence = (prqText) => String(prqText || "").replace(/​/g, "").split(/\.\s/)[0];

/** true / false / null (unknown) for a requisite sentence given the courses `have`; consent-only requisites are unknown. */
export function requisiteState(prqText, designations, have) {
  if (!prqText) return true;
  const first = firstSentence(prqText);
  const v = evalRequisite(first, designations, have);
  if (v === null && /\bconsent of (the )?(instructor|department|program)\b/i.test(first)) return null;
  return v;
}

/** Every course id named by the first sentence of a requisite. */
export function requisiteIds(prqText, designations) {
  if (!prqText) return [];
  return [...expandLists(firstSentence(prqText), designations).matchAll(subjectRegex(designations))].flatMap((m) => expand(m[1].replace(/\s+/g, " "), m[2]));
}
