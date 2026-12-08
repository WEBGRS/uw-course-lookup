// Shared plumbing: DOM helpers, formatting, storage, the API client and the few bits of state every module reads.
import { shares } from "./facts.js";

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
export const f2 = (v) => (v == null ? "–" : v.toFixed(2));
export const pct = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
export const fmt = (n) => Number(n ?? 0).toLocaleString();   // always a number, so it is safe inside HTML
export const MOB = () => matchMedia("(max-width:640px)").matches;
export const lastName = (n) => n.split(/\s+/).slice(-1)[0];
export { sameName } from "./facts.js";   // nicknames count (Tom = Thomas)

export const store = {
  get(k, d) { try { const v = localStorage.getItem("uwcl." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("uwcl." + k, JSON.stringify(v)); } catch { /* private mode */ } },
};

/** Tiny pub/sub so modules do not import each other in circles. */
const bus = new EventTarget();
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, fn) => bus.addEventListener(name, (e) => fn(e.detail));

// State filled in by main.boot()
export const app = { tab: "courses", meta: null, term: 0, first: 2006, campusDist: [1, 1, 1, 1, 1, 1, 1], campusTotal: 7, campusGpa: null, insights: {}, designations: [] };

const cfg = window.UWCL || {};
// ?api=<url> picks another server during local development only; a link must not choose it on the public site
const local = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
export const API = ((local && new URLSearchParams(location.search).get("api")) || cfg.api || "").replace(/\/$/, "");
export const BASE = new URL(".", location.href).href;

// On the public site every data call carries a session token from an invisible human check (guard-client.js)
const guard = API && cfg.sitekey && window.WebgrsGuard ? window.WebgrsGuard.create({ api: API, sitekey: cfg.sitekey, site: "courses" }) : null;
if (guard) guard.session().catch(() => {});

export async function api(path, params, opts = {}) {
  const u = new URL(API + path, location.href);
  if (params) u.search = new URLSearchParams(params).toString();
  if (guard && path !== "/api/meta" && path !== "/api/insights") {
    try {
      return await guard.call(path + u.search, { method: opts.method, body: opts.body ? JSON.parse(opts.body) : undefined });
    } catch (err) {
      const e = new Error("HTTP " + (err.status || 0)); e.status = err.status; e.body = err.data;
      throw e;
    }
  }
  const r = await fetch(u, { headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}) }, ...opts });
  if (!r.ok) {
    const e = new Error("HTTP " + r.status); e.status = r.status;
    try { e.body = await r.json(); } catch { /* no body */ }
    throw e;
  }
  return r.json();
}

// Course records: list rows are slim, details are full; both get the same defaults
export const ROW = {}, DET = {};
const PRIMARY = {};   // cross-listed id -> the id the server files the course under
export const primaryId = (id) => PRIMARY[id] || id;
export const rec = (id) => DET[id] || ROW[id] || DET[PRIMARY[id]] || ROW[PRIMARY[id]];
export const fill = (c) => {
  c.al ||= []; c.br ||= []; c.ins ||= []; c.rd ||= []; c.terms ||= [];
  c.m ||= 0; c.pos ||= 0; c.neg ||= 0; c.rdn ||= 0; c.n ||= 0; c.es ||= 0; c.sn ??= ""; c.t ??= "";
  if (c.dist && !c.dist.some(Boolean)) c.dist = null;   // no letter grades at all
  Object.assign(c, shares(c));   // 0% A or 0% D/F, not "–"
  return c;
};
const detailReq = {};
export function loadDetail(id) {
  if (DET[id]) return Promise.resolve(DET[id]);
  return (detailReq[id] ||= api("/api/course/" + encodeURIComponent(id)).then((c) => (DET[id] = fill(c))).finally(() => { delete detailReq[id]; }));
}
export async function loadRows(ids) {
  const need = ids.filter((id) => !rec(id));
  for (let i = 0; i < need.length; i += 60) {
    const chunk = need.slice(i, i + 60), r = await api("/api/courses", { ids: chunk.join(",") });
    r.rows.forEach((x) => { ROW[x.id] = fill(x); });
    for (const id of chunk) {
      const c = !ROW[id] && r.rows.find((x) => x.al.some((a) => a.replace(/\s+/g, "-") === id));
      if (c) PRIMARY[id] = c.id;
    }
  }
  plan.tidy();
}

export const G = ["A", "AB", "B", "BC", "C", "D", "F"];
export const GV = ["--gA", "--gAB", "--gB", "--gBC", "--gC", "--gD", "--gF"];

// Links out
export const safeUrl = (u) => (/^https?:\/\//i.test(String(u ?? "")) ? String(u) : "#");   // a link that came from the API
export const mgUrl = (c) => (c.mg ? "https://madgrades.com/courses/" + encodeURIComponent(c.mg) : "https://madgrades.com/search?query=" + encodeURIComponent(c.code));
export const enrollUrl = (code) => "https://public.enroll.wisc.edu/search?term=" + app.term + "&keywords=" + encodeURIComponent(code);
export const guideUrl = (code) => "https://guide.wisc.edu/search/?P=" + encodeURIComponent(code);
export const rmpUrl = (n) => "https://www.ratemyprofessors.com/search/professors/18418?q=" + encodeURIComponent(n);
export const redditUrl = (c) => "https://www.reddit.com/r/UWMadison/search/?q=" + encodeURIComponent('"' + c.code + '"');

/** A panel that covers the page gets one step of history, so Back closes it. */
export function panelHistory(name, isOpen, close) {
  addEventListener("popstate", (e) => { if (isOpen() && !(e.state && e.state.panel === name)) close(); });
  return {
    opened() { if (!(history.state && history.state.panel === name)) history.pushState({ ...history.state, panel: name }, ""); },
    closed() { if (history.state && history.state.panel === name) history.back(); },
  };
}

// Toast: one short line at the bottom that says an action went through
let toastTimer = 0;
const toastEl = document.createElement("div");
toastEl.id = "toast"; toastEl.setAttribute("role", "status"); toastEl.setAttribute("aria-live", "polite");
document.body.append(toastEl);
export function toast(msg, kind = "", action) {   // action: [label, fn] adds a button
  toastEl.className = "toast on" + (kind ? " " + kind : "");
  toastEl.textContent = msg;
  if (action) {
    const b = document.createElement("button");
    b.textContent = action[0]; b.onclick = () => { toastEl.classList.remove("on"); action[1](); };
    toastEl.append(b); toastEl.classList.add("act");
  }
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove("on"), action ? 9000 : 3400);
}

// Tooltip: any element with data-tip. Only <b> and <br> are markup; the rest is shown as text
const tipHtml = (s) => esc(s).replace(/&lt;(b|\/b|br)&gt;/g, "<$1>");
const tip = document.createElement("div");
tip.className = "tip"; tip.setAttribute("aria-hidden", "true");
document.body.append(tip);
function moveTip(e) {
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 14, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14;
  if (y + h > innerHeight - 8) y = e.clientY - h - 14;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
export const hideTip = () => tip.classList.remove("on");
document.addEventListener("pointerover", (e) => { const el = e.target.closest("[data-tip]"); if (el) { tip.innerHTML = tipHtml(el.dataset.tip); tip.classList.add("on"); moveTip(e); } });
document.addEventListener("pointermove", (e) => { if (tip.classList.contains("on")) moveTip(e); });
document.addEventListener("pointerout", (e) => { const el = e.target.closest("[data-tip]"); if (el && !el.contains(e.relatedTarget)) hideTip(); });

/** Plan state shared by the list stars, the drawer and the Plan tab. */
const saved = store.get("plan", null) || { must: store.get("saved", []) };
export const plan = {
  must: new Set((saved.must || []).filter((id) => typeof id === "string")),
  done: new Set(saved.done || []),
  ip: new Set(saved.ip || []),
  program: saved.program || "",
  crMin: saved.crMin ?? saved.credits ?? 12,
  crMax: saved.crMax ?? (saved.credits ? Math.max(saved.credits, 16) : 16),
  mainMax: saved.mainMax || 0,   // most main courses per semester in the roadmap; 0 = no limit
  creditOf: saved.creditOf && typeof saved.creditOf === "object" ? saved.creditOf : {},   // credits per imported course, keyed by its first id
  grad: saved.grad || 0,         // last semester (term code); 0 = estimate from credits earned
  earned: saved.earned ?? null,  // credits earned so far when the user typed them (AP, transfer); null = estimate
  fill: saved.fill !== false,
  prefs: saved.prefs || {},
  wechat: typeof saved.wechat === "string" ? saved.wechat : "",   // optional, for find classmates
  save() { store.set("plan", { must: [...this.must], done: [...this.done], ip: [...this.ip], program: this.program, crMin: this.crMin, crMax: this.crMax, mainMax: this.mainMax, creditOf: this.creditOf, grad: this.grad, earned: this.earned, fill: this.fill, prefs: this.prefs, wechat: this.wechat }); },
  toggle(id) { const added = !this.must.has(id); added ? this.must.add(id) : this.must.delete(id); this.save(); emit("plan"); emit("plan-change", { id, added }); },
  add(id) { if (!this.must.has(id)) { this.must.add(id); this.save(); emit("plan"); emit("plan-change", { id, added: true }); } },
  remove(id) { if (this.must.delete(id)) { this.save(); emit("plan"); emit("plan-change", { id, added: false }); } },
  /** One course saved under two cross-listed ids becomes one entry. */
  tidy() {
    const ids = [...this.must], now = new Set(ids.map(primaryId));
    if (ids.every((id) => now.has(id))) return;
    this.must.clear(); now.forEach((id) => this.must.add(id));
    this.save(); emit("plan");
  },
  /** Credits from the imported transcript: null when it carried none (a typed list). */
  transcriptCredits() {
    const ids = Object.keys(this.creditOf);
    if (!ids.length) return null;
    const sum = (set) => ids.filter((id) => set.has(id)).reduce((a, id) => a + (+this.creditOf[id] || 0), 0);
    return { done: sum(this.done), ip: sum(this.ip) };
  },
};
