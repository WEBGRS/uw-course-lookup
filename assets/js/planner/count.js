// Count what a student has against one program's requirement blocks. Pure functions, no DOM.
// A block is one list (`rule`) or a tree of lists (`req`: "one course from each area", "Option A or Option B").
// One course is never used twice inside a block, nor twice among blocks with the same `x`. In doubt it counts less.

/** The courses an option asks for, each as its cross-listed ids ("ECON 101 & ECON 102" has two). */
export const parts = (o) => [o.i, ...(o.and || [])];

const BUDGET = 4000;

/* ── Courses ──────────────────────────────────────────────────────────── */

/** Cross-listed ids of one program -> one name per course. */
const names = new WeakMap();
function canonOf(program) {
  if (names.has(program)) return names.get(program);
  const up = new Map();
  const find = (id) => { while (up.has(id)) id = up.get(id); return id; };
  for (const b of program.blocks) for (const item of b.items) for (const o of item.o) for (const ids of parts(o)) {
    for (const id of ids) { const a = find(ids[0]), c = find(id); if (a !== c) up.set(c, a); }
  }
  names.set(program, find);
  return find;
}

const range = (c) => { const n = String(c ?? "").match(/\d+(?:\.\d+)?/g); return n ? [+n[0], +n[n.length - 1]] : null; };

/** The Guide asks for 3 credits of a 1-4 credit course and the transcript shows fewer. */
function short(o, credits) {
  const got = o.m ? o.i.map((id) => +credits[id]).find((n) => n > 0) : 0;
  return got > 0 && got < o.m;
}

/** Credits of an option: what the transcript says, at most the Guide's number; without a transcript the Guide's low end. */
function creditsOf(o, credits) {
  const r = range(o.c), got = parts(o).map((ids) => ids.map((id) => +credits[id]).find((n) => n > 0));
  if (got.every(Boolean)) return Math.min(got.reduce((a, b) => a + b, 0), r ? r[1] : Infinity);
  return r ? r[0] : 1;
}

/* ── One list ─────────────────────────────────────────────────────────── */

/** Options of a list that `avail` satisfies: [{x, o, at: courses, cr}], least wanted elsewhere first. */
function owned(node, avail, ctx) {
  const out = [];
  for (const x of node.items) {
    const opts = x.opts.filter((y) => !y.no && y.at.every((id) => avail.has(id)));
    if (opts.length) out.push({ x, opts: opts.sort((a, b) => ctx.wanted(a.at) - ctx.wanted(b.at) || a.at.length - b.at.length) });
  }
  return out.sort((a, b) => ctx.wanted(a.opts[0].at) - ctx.wanted(b.opts[0].at) || a.opts[0].at.length - b.opts[0].at.length);
}

/** Rows that can be met at the same time without using a course twice, up to `n`. */
function distinct(rows, n) {
  let best = [], budget = BUDGET;
  const used = new Set(), cur = [];
  const go = (i) => {
    if (cur.length > best.length) best = [...cur];
    if (best.length >= n || i >= rows.length || cur.length + rows.length - i <= best.length || budget-- < 0) return;
    for (const y of rows[i].opts) {
      if (y.at.some((id) => used.has(id))) continue;
      y.at.forEach((id) => used.add(id)); cur.push({ x: rows[i].x, ...y });
      go(i + 1);
      cur.pop(); y.at.forEach((id) => used.delete(id));
      if (best.length >= n) return;
    }
    go(i + 1);
  };
  go(0);
  return best;
}

const sum = (l, f) => l.reduce((a, x) => a + f(x), 0);
const usedBy = (picks) => new Set(picks.flatMap((p) => p.at));

/** Result of a list with these rows picked. */
function listResult(node, picks, avail) {
  const cr = sum(picks, (p) => p.cr), res = { node, avail, picks, used: usedBy(picks) };
  if (node.t === "cr") return { ...res, unit: "credits", need: node.c, have: Math.min(node.c, cr), met: cr >= node.c };
  const need = node.t === "all" ? node.items.length : node.n, k = Math.min(need, picks.length);
  if (node.c && k >= need && cr < node.c) return { ...res, unit: "credits", need: node.c, have: cr, met: false };   // enough courses, too few credits
  return { ...res, unit: "courses", need, have: k, met: k >= need };
}

function evalList(node, avail, ctx, skip = 0) {
  const rows = owned(node, avail, ctx);
  if (skip) rows.push(...rows.splice(0, skip % rows.length));
  if (node.t === "all") return listResult(node, distinct(rows, node.items.length), avail);
  const tries = [rows, [...rows].sort((a, b) => b.opts[0].cr - a.opts[0].cr)].map((l) => {
    const all = distinct(l, node.t === "n" && !node.c ? node.n : Infinity), picks = [];
    for (const p of all) {
      if ((node.t === "cr" || picks.length >= node.n) && sum(picks, (q) => q.cr) >= (node.c || 0)) break;
      picks.push(p);
    }
    return listResult(node, picks, avail);
  });
  return tries.find((r) => r.met) || tries.sort((a, b) => b.have / b.need - a.have / a.need)[0];
}

/* ── Several lists ────────────────────────────────────────────────────── */

const leaves = (node) => (node.g ? node.g.flatMap(leaves) : [node]);
const minus = (set, used) => { const s = new Set(set); used.forEach((id) => s.delete(id)); return s; };
const left = (r) => r.need - r.have;

/** Different ways to meet one group, few at most. */
function ways(node, avail, ctx) {
  if (node.g) return [evalNode(node, avail, ctx)].filter((r) => r.met);
  if (node.n === 0 && node.t === "n") return [listResult(node, [], avail)];
  const n = owned(node, avail, ctx).length, out = [];
  for (let i = 0; i < Math.min(n, 12); i++) { const r = evalList(node, avail, ctx, i); if (r.met) out.push(r); }
  return out;
}

function evalGroup(node, avail, ctx) {
  let kids;
  if (node.n === 1 && !node.tn && !node.tc) {      // alternatives: follow the one closest to done
    const all = node.g.map((k) => evalNode(k, avail, ctx));
    const best = all.find((r) => r.met) || [...all].sort((a, b) => b.have / b.need - a.have / a.need || left(a) - left(b))[0];
    return { node, avail, kids: all, best: [best], used: best.used, unit: best.unit, need: best.need, have: best.have, met: best.met };
  }
  const order = node.g.map((k, i) => ({ k, i, w: ways(k, avail, ctx).length })).filter((x) => x.w).sort((a, b) => a.w - b.w);
  let best = new Map(), budget = BUDGET;
  const cur = new Map();
  const go = (j, av) => {
    if (cur.size > best.size) best = new Map(cur);
    if (best.size >= node.n || j >= order.length || cur.size + order.length - j <= best.size || budget-- < 0) return;
    for (const r of ways(order[j].k, av, ctx)) {
      cur.set(order[j].i, r);
      go(j + 1, minus(av, r.used));
      cur.delete(order[j].i);
      if (best.size >= node.n) return;
    }
    go(j + 1, av);
  };
  go(0, avail);
  let rest = avail;
  best.forEach((r) => { rest = minus(rest, r.used); });
  kids = node.g.map((k, i) => {
    if (best.has(i)) return best.get(i);
    const r = evalNode(k, rest, ctx);
    return r.met && best.size < node.n ? { ...r, met: false, have: 0, used: new Set() } : r;
  });
  const open = kids.filter((_, i) => !best.has(i)).sort((a, b) => left(a) / a.need - left(b) / b.need);
  const chosen = [...best.values(), ...open.slice(0, node.n - best.size)], missing = chosen.filter((r) => !r.met);
  const used = new Set();
  for (const r of chosen) if (![...r.used].some((id) => used.has(id))) r.used.forEach((id) => used.add(id));
  const units = new Set(chosen.filter((r) => r.need).map((r) => r.unit));
  const out = { node, avail, kids, best: chosen, used };
  if (node.tn || node.tc) {
    const picks = distinct(leaves(node).flatMap((l) => owned(l, avail, ctx)), Infinity);
    const total = node.tc ? sum(picks, (p) => p.cr) : picks.length, need = node.tc || node.tn;
    const own = picks.filter((p) => p.at.every((id) => used.has(id)));
    let have = node.tc ? sum(own, (p) => p.cr) : own.length;
    for (const p of picks) {      // extra courses from any of the lists
      if (have >= need) break;
      if (p.at.some((id) => used.has(id))) continue;
      p.at.forEach((id) => used.add(id)); have += node.tc ? p.cr : 1;
    }
    const gap = Math.max(need - Math.min(total, have), missing.length ? Math.max(1, sum(missing, (r) => (node.tc && r.unit === "courses" ? 3 * left(r) : left(r)))) : 0);
    return { ...out, unit: node.tc ? "credits" : "courses", need, have: Math.max(0, need - gap), met: gap <= 0 };
  }
  const met = best.size >= node.n;
  if (units.size > 1) return { ...out, unit: "parts", need: node.n, have: best.size, met };
  return { ...out, unit: [...units][0] || "courses", need: sum(chosen, (r) => r.need), have: sum(chosen, (r) => r.have), met };
}

const evalNode = (node, avail, ctx) => (node.g ? evalGroup(node, avail, ctx) : evalList(node, avail, ctx));

/* ── A whole program ──────────────────────────────────────────────────── */

/** Rows of a block as evaluable nodes. */
function treeOf(block, rows) {
  const build = (r) => (r.t === "g" ? { ...r, g: r.g.map(build) } : { ...r, items: rows.slice(r.k[0], r.k[1]) });
  return block.req ? build(block.req) : block.rule.t === "info" ? null : { ...block.rule, items: rows };
}

/** What is still open: [{all, left, unit, items}]. `one` keeps only what is needed; otherwise every open list is offered. */
function asksOf(r, one) {
  if (r.met) return [];
  if (!r.kids) return [{ all: r.node.t === "all", left: left(r), unit: r.unit, items: r.node.items, used: r.used }];
  const small = r.kids.every((k) => k.met || (!k.kids && k.unit === "courses" && left(k) === 1 && k.node.t === "n"));
  const list = one || !small ? r.best : r.kids;
  const out = list.filter((k) => !k.met).flatMap((k) => asksOf(k, one));
  if (r.node.tn || r.node.tc) {
    const own = sum(r.best.filter((k) => !k.met), (k) => (r.unit === "credits" && k.unit === "courses" ? 3 * left(k) : left(k))), more = left(r) - own;
    if (more > 0) out.push({ all: false, left: more, unit: r.unit, items: leaves(r.node).flatMap((l) => l.items), used: r.used });
  }
  return out;
}

/**
 * Per block: which rows are done / in progress / still to do, and whether the rule is met.
 * `credits` maps course ids to the credits on the transcript.
 * Row states: done, ip, todo, used (the course already counts elsewhere), check (a topics course: the number alone is no proof).
 */
export function statusOf(program, done, ip = new Set(), credits = {}) {
  const canon = canonOf(program), both = new Set([...done, ...ip]);
  const hasX = program.blocks.some((b) => b.x), ex = program.exclusive || "";
  const fam = (b) => (hasX ? b.x || "" : ex && b.h.startsWith(ex) ? "x" : "");
  const twice = new Set((program.twice || []).map(canon));
  const blocks = program.blocks.map((block, index) => {
    const items = block.items.map((item, ii) => ({ item, key: `${index}.${ii}`, opts: item.o.map((o) => ({ o, at: parts(o).map((ids) => canon(ids[0])), cr: creditsOf(o, credits), no: o.chk || short(o, credits) })) }));
    return { block, index, fam: fam(block), items, tree: treeOf(block, items) };
  });
  const demand = new Map();
  for (const b of blocks) if (b.fam && b.tree) for (const id of new Set(b.items.flatMap((x) => x.opts.flatMap((y) => y.at)))) demand.set(`${b.fam} ${id}`, (demand.get(`${b.fam} ${id}`) || 0) + 1);
  // required rows first, then short lists, then long credit lists
  const rank = (b) => (b.tree.t === "all" ? 0 : b.tree.t === "cr" ? 2e4 : 1e4) + b.items.length;
  const order = hasX ? blocks.filter((b) => b.tree).sort((a, b) => rank(a) - rank(b) || a.index - b.index) : blocks.filter((b) => b.tree);
  const own = (set) => new Set([...set].map(canon));
  const run = (have, keep) => {
    const spent = new Map(), out = new Map();
    const spend = (b, r) => { if (b.fam) r.used.forEach((id) => { if (!twice.has(id)) (spent.get(b.fam) || spent.set(b.fam, new Set()).get(b.fam)).add(id); }); };
    for (const b of order) if (keep && keep.get(b).met) { out.set(b, keep.get(b)); spend(b, keep.get(b)); }
    for (const b of order) {
      if (out.has(b)) continue;
      const r = evalNode(b.tree, minus(have, spent.get(b.fam) || []), { wanted: (at) => Math.max(...at.map((id) => demand.get(`${b.fam} ${id}`) || 0)) });
      out.set(b, r); spend(b, r);
    }
    return out;
  };
  const now = run(own(done), null), soon = run(own(both), now), ownDone = own(done), ownBoth = own(both);

  return blocks.map((b) => {
    const a = now.get(b), z = soon.get(b), at = new Map();
    const visit = (r, f) => { if (r.kids) r.kids.forEach((k) => visit(k, f)); else r.node.items.forEach((x) => f(x, r)); };
    if (z) visit(z, (x, r) => at.set(x, r));
    const items = b.items.map((x) => {
      const has = (set, y) => y.at.every((id) => set.has(id)), r = at.get(x);
      const fine = (y) => !r || [...r.picks].some((p) => p.o === y.o) || has(r.avail, y);
      const ok = x.opts.filter((y) => !y.no), picked = r && r.picks.find((p) => p.x === x);
      const d = (picked && has(ownDone, picked) && picked) || ok.find((y) => has(ownDone, y) && fine(y));
      const p = !d && ((picked && has(ownBoth, picked) && picked) || ok.find((y) => has(ownBoth, y) && fine(y)));
      const u = !d && !p && ok.find((y) => has(ownBoth, y)), c = !d && !p && !u && x.opts.find((y) => has(ownBoth, y));
      const via = d || p || u || c;
      return { item: x.item, key: x.key, state: d ? "done" : p ? "ip" : u ? "used" : c ? "check" : "todo", via: via ? via.o : null,
        left: x.item.o.map((o) => parts(o).filter((ids) => !ownBoth.has(canon(ids[0])))) };
    });
    if (!b.tree) return { index: b.index, block: b.block, items, need: 0, have: 0, haveIp: 0, unit: "courses", counted: false, met: false, planned: false, free: false, asks: [], offers: [] };
    const of = new Map(b.items.map((x, i) => [x, items[i]]));
    const view = (r, s) => ({ h: r.node.h || "", node: r.node, unit: s.unit, need: s.need, have: r.unit === s.unit && r.need === s.need ? r.have : 0, met: r.met, planned: s.met,
      ...(s.kids ? { kids: s.kids.map((k, i) => view(r.kids[i], k)) } : { items: s.node.items.map((x) => of.get(x)) }) });
    const asks = (one) => asksOf(z, one).map((q) => ({ ...q, items: q.items.map((x) => of.get(x)) }));
    const same = a.unit === z.unit && a.need === z.need;
    return { index: b.index, block: b.block, items, unit: a.unit, need: a.need, have: a.have, haveIp: z.met ? a.need : same ? Math.max(a.have, z.have) : a.have,
      counted: true, met: a.met, planned: z.met, free: hasX && !b.fam, asks: asks(true), offers: asks(false), tree: b.block.req ? view(a, z) : null };
  });
}
