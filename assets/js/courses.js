// The Courses tab: search, filters and the result list. The server filters; this module asks and draws.
import { $, $$, esc, f2, pct, fmt, api, app, ROW, fill, rec, lastName, plan, on, emit, toast } from "./core.js";
import { t, LANG, termShort, termLabel, brName } from "./i18n.js";
import { strip } from "./charts.js";
import { setBand } from "./band.js";
import { sortValue } from "./facts.js";
import { listParams } from "./zh-terms.js";

export const listState = { rows: [], total: 0, state: "loading", error: "apiError" };
const whyFailed = (e) => (e.status !== 429 ? "apiError" : e.body && e.body.error === "quota" ? "quotaList" : "slowList");
const DEF = { sort: "code", now: true };  // default list: this term's courses by course number
const st = { q: "", sort: DEF.sort, subj: "", lvl: "", br: "", gpa: "", now: DEF.now, sv: false };
let seq = 0, typing;

function readFilters() {
  st.q = $("#q").value.trim().toLowerCase(); st.sort = $("#sort").value; st.subj = $("#fSubj").value; st.lvl = $("#fLvl").value;
  st.br = $("#fBr").value; st.gpa = $("#fGpa").value; st.now = $("#fNow").checked; st.sv = $("#fSaved").checked;
}
const activeFilters = () => [st.subj, st.lvl, st.br, st.gpa].filter(Boolean).length + (st.now && !st.sv ? 1 : 0) + (st.sv ? 1 : 0);

// A Chinese query becomes English words, a lens (水课) or a breadth (人文); null for any other query
let zh = null;
const zhEmpty = () => !!zh && !zh.q && !zh.lens && !zh.ids && !zh.br;   // no word the search can use

function queryParams() {
  const r = listParams(st, st.sv ? [...plan.must].slice(0, 60) : null);
  zh = r.zh;
  return r.p;
}
function zhHint() {
  if (!zh) return "";
  const parts = [zh.shown, zh.idsLabel, zh.brLabel, zh.lensLabel].filter(Boolean);
  return [parts.length ? t("zhAs", parts.join(" + ")) : "", zh.miss ? t("zhMissed", zh.miss) : ""].filter(Boolean).join(LANG === "zh" ? "；" : "; ");
}

function statusOf(c) { return !c.now ? ["off", t("notTerm")] : c.now.open ? ["open", t("open")] : c.now.wait ? ["wait", t("wait")] : ["closed", t("full")]; }
export function nowTxt(c, bare, long) {
  const [cls, lbl] = statusOf(c), en = c.now && c.en && !bare ? c.en : 0;
  return `<span class="status"${en ? ` title="${esc(t("enrolledN", en))}"` : ""}><span class="dot ${cls}"></span>${lbl}${en ? `<span class="muted small">· ${long ? esc(t("enrolledN", en)) : fmt(en)}</span>` : ""}</span>`;
}
// Fewer graded students than this: the GPA is greyed and says why
const THIN = 30;
function gpaCell(c) {
  if (c.gpa == null || c.n >= THIN) return `<b>${f2(c.gpa)}</b>`;
  const why = esc(t("thinRow", c.n));
  return `<b class="thin" data-tip="${why}">${f2(c.gpa)}<span class="sr"> (${why})</span></b>`;
}
// The number the active sort ranks by, when the row does not show it already
function sortVal(c) {
  const v = sortValue(c, st.sort);
  return v ? t(v[0], v[0] === "svGpa" ? f2(v[1]) : fmt(v[1])) : "";
}
function whoLine(c) {
  if (!c.now || !c.now.who.length) return "";
  const w = c.now.who.map(lastName), more = w.length > 3 ? " +" + (w.length - 3) : "";
  return `<div class="who">${t("teachingNow", termShort(app.term))}${esc(w.slice(0, 3).join(", "))}${more}</div>`;
}

export function render() {
  const { rows, total, state } = listState;
  const hint = state === "ok" ? [zhHint(), st.sv ? t("svAll", termLabel(app.term)) : ""].filter(Boolean).join(" · ") : "";
  $("#cnt").textContent = state === "ok" ? t("count", total, app.meta.count) + (hint ? " · " + hint : "") : "";
  const missed = state === "ok" && zh && zh.miss ? t("zhMissed", zh.miss) : "";
  $("#zhMissed").textContent = missed; $("#zhMissed").hidden = !missed;
  const COLS = [["", ""], ["code", t("colCourse")], ["", t("colCr")], ["gpa", t("colGpa")], ["", t("colA")], ["", termLabel(app.term)]];
  const head = `<div class="row head">` + COLS.map(([k, l], i) =>
    `<div class="${i === 2 || i === 4 ? "num" : ""}"${i === 5 ? ` title="${esc(t("seatsAsOf", app.meta.built_at.slice(0, 10)))}"` : ""}>${k ? `<button data-sort="${k}"${st.sort === k ? ' aria-current="true"' : ""}>${esc(l)}</button>` : esc(l)}</div>`).join("") + "</div>";
  const body = state === "error" ? `<div class="empty">${esc(t(listState.error))} <button class="btn" id="retry">${esc(t("retry"))}</button></div>`
    : state === "loading" && !rows.length ? skelRows()
    : zhEmpty() ? `<div class="empty">${esc(zh.miss ? t("zhMiss") : t("zhVague", st.q, zh.note))} <button class="btn" id="clearQ">${esc(t("clearQ"))}</button></div>`
    : !rows.length && st.now && !st.sv ? `<div class="empty">${esc(t("empty"))} <button class="btn" id="allTerms">${esc(t("emptyAll", termLabel(app.term)))}</button></div>`
    : rows.length ? `<div class="rows" role="list" aria-label="${esc(t("tabCourses"))}">` + rows.map((c) => `
    <div class="row" role="listitem" tabindex="0" data-id="${esc(c.id)}">
      <div class="c-star"><button class="addbtn" data-star="${esc(c.id)}" aria-pressed="${plan.must.has(c.id)}" title="${esc(t(plan.must.has(c.id) ? "inTip" : "addTip"))}" aria-label="${esc(t(plan.must.has(c.id) ? "saved" : "save"))} ${esc(c.code)}">${plan.must.has(c.id) ? "✓" : "+"}</button></div>
      <div class="cname"><div><span class="code">${esc(c.code)}</span>${c.al.length ? ` <span class="alias">= ${esc(c.al.join(", "))}</span>` : ""}</div><div class="title">${esc(c.t)}</div>${whoLine(c)}${sortVal(c) ? `<div class="sv">${esc(sortVal(c))}</div>` : ""}</div>
      <div class="c-cr num small">${esc(c.cr || "–")}</div>
      <div class="c-gpa gcell">${gpaCell(c)}${strip(c.dist)}</div>
      <div class="c-pa num">${pct(c.pa)}</div>
      <div class="c-now">${nowTxt(c)}</div>
      <div class="c-meta"><span>${esc(t("cr", c.cr || "?"))}</span><span>A ${pct(c.pa)}</span>${nowTxt(c, false, true)}</div>
    </div>`).join("") + "</div>" : `<div class="empty">${esc(t("empty"))}</div>`;
  $("#list").innerHTML = head + body;
  $("#list").setAttribute("aria-busy", state === "loading");
  $("#fToggle").textContent = t("filters", activeFilters());
  $("#fNow").disabled = st.sv;   // the schedule lists every saved course, offered this term or not
  $("#moreWrap").hidden = state !== "ok" || rows.length >= total;
}

// Placeholder rows shaped like real rows while the list loads
function skelRows(n = 9) {
  const sk = (w, h) => `<span class="sk" style="width:${w}${h ? `;height:${h}px` : ""}"></span>`;
  let h = "";
  for (let i = 0; i < n; i++) {
    h += `<div class="row sk-row" aria-hidden="true"><div class="c-star"><span class="sk sk-box"></span></div>` +
      `<div class="cname"><div>${sk(64 + ((i * 17) % 40) + "px", 14)}</div><div class="title">${sk(38 + ((i * 23) % 34) + "%")}</div><div class="who">${sk(70 + ((i * 11) % 50) + "px", 9)}</div></div>` +
      `<div class="c-cr num">${sk("12px")}</div><div class="c-gpa gcell">${sk("34px", 14)}${sk("100%", 10)}</div>` +
      `<div class="c-pa num">${sk("30px")}</div><div class="c-now">${sk("64px")}</div><div class="c-meta">${sk("150px")}</div></div>`;
  }
  return `<div class="rows sk-rows">${h}</div><p class="sr" role="status">${esc(t("loading"))}</p>`;
}
// Header + placeholder rows before the course index has loaded
export function skeleton() {
  const L = [t("colCourse"), t("colCr"), t("colGpa"), t("colA")];
  return `<div class="row head"><div></div><div>${esc(L[0])}</div><div class="num">${esc(L[1])}</div><div>${esc(L[2])}</div><div class="num">${esc(L[3])}</div><div></div></div>` + skelRows();
}

export async function refresh(append) {
  readFilters();
  const my = ++seq, params = queryParams();
  if (append) params.offset = listState.rows.length;
  else { listState.state = "loading"; if (!listState.rows.length) render(); }
  if (zhEmpty()) { listState.rows = []; listState.total = 0; listState.state = "ok"; render(); emit("list"); return; }
  let r;
  try { r = await api("/api/courses", params); }
  catch (e) { 
    if (my !== seq) return;
    if (append) { toast(t(whyFailed(e)), "err"); return; }   // keep the rows already shown
    listState.state = "error"; listState.error = whyFailed(e); render(); return;
  }
  if (my !== seq) return;
  r.rows.forEach((x) => { ROW[x.id] = fill(x); });
  listState.rows = append ? listState.rows.concat(r.rows) : r.rows; listState.total = r.total; listState.state = "ok";
  render();
  emit("list");
}

function syncQuery() {
  readFilters();
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(st)) if (v && k !== "sv" && k !== "now") p.set(k, v);
  if (st.sort === DEF.sort) p.delete("sort");
  if (st.now !== DEF.now) p.set("now", st.now ? "1" : "0");
  history.replaceState(null, "", location.pathname + (p.toString() ? "?" + p : "") + location.hash);
}
function loadQuery() {
  const p = new URLSearchParams(location.search);
  const map = { q: "#q", sort: "#sort", subj: "#fSubj", lvl: "#fLvl", br: "#fBr", gpa: "#fGpa" };
  $("#sort").value = DEF.sort;
  for (const [k, s] of Object.entries(map)) {
    if (p.get(k)) $(s).value = p.get(k);
    if ($(s).selectedIndex === -1) $(s).value = k === "sort" ? DEF.sort : "";   // not one of the options
  }
  $("#fNow").checked = p.has("now") ? p.get("now") !== "0" : DEF.now;
}
const onFilter = () => { syncQuery(); refresh(); };
export function applyFilter(f) { if (f.subj) $("#fSubj").value = f.subj; onFilter(); }

function fillOptions() {
  const keepSubj = $("#fSubj").value, keepBr = $("#fBr").value;
  $("#fSubj").innerHTML = `<option value="">${esc(t("allSubj"))}</option>` + (app.meta.subjects || []).map((s) => `<option>${esc(s)}</option>`).join("");
  $("#fBr").innerHTML = `<option value="">${esc(t("anyBr"))}</option>` + (app.meta.breadths || []).map((s) => `<option value="${esc(s)}">${esc(brName(s))}</option>`).join("") + `<option value="__es">${esc(t("esOpt"))}</option><option value="__ge">${esc(t("geOpt"))}</option>`;
  $("#fSubj").value = keepSubj; $("#fBr").value = keepBr;
}
export function localize() {
  fillOptions();
  $("#fNowLbl").textContent = t("offered", termLabel(app.term));
  render();
}

export function focusedCourse() {
  const r = document.activeElement && document.activeElement.closest && document.activeElement.closest(".row[data-id]");
  return r ? rec(r.dataset.id) : null;
}
export function init() {
  $("#fToggle").onclick = () => { const o = !$("#filters").classList.contains("open"); $("#filters").classList.toggle("open", o); $("#fToggle").setAttribute("aria-expanded", o); };
  $("#q").addEventListener("input", () => {
    const was = st.q;
    syncQuery();
    if (st.q === was) return;   // only a space was added
    clearTimeout(typing); typing = setTimeout(refresh, 300);
  });
  ["#sort", "#fSubj", "#fLvl", "#fBr", "#fGpa", "#fNow", "#fSaved"].forEach((s) => $(s).addEventListener("change", onFilter));
  $("#reset").onclick = () => { ["#q", "#fSubj", "#fLvl", "#fBr", "#fGpa"].forEach((s) => ($(s).value = "")); $("#fNow").checked = DEF.now; $("#fSaved").checked = false; $("#sort").value = DEF.sort; onFilter(); };
  $("#more").onclick = () => refresh(true);

  const list = $("#list");
  list.addEventListener("click", (e) => {
    if (e.target.closest("#retry")) { refresh(); return; }
    if (e.target.closest("#allTerms")) { $("#fNow").checked = false; onFilter(); return; }
    if (e.target.closest("#clearQ")) { $("#q").value = ""; onFilter(); $("#q").focus(); return; }
    const s = e.target.closest("[data-star]"); if (s) { plan.toggle(s.dataset.star); e.stopPropagation(); return; }
    const h = e.target.closest("[data-sort]"); if (h) { $("#sort").value = h.dataset.sort === "gpa" && st.sort === "gpa" ? "gpaL" : h.dataset.sort; onFilter(); return; }
    const r = e.target.closest(".row[data-id]"); if (r) emit("open", r.dataset.id);
  });
  list.addEventListener("pointerover", (e) => { if (e.pointerType !== "mouse") return; const r = e.target.closest(".row[data-id]"); if (r) setBand(rec(r.dataset.id)); });
  list.addEventListener("pointerleave", () => setBand(app.openCourse || focusedCourse()));
  list.addEventListener("focusin", (e) => { const r = e.target.closest(".row[data-id]"); if (r) setBand(rec(r.dataset.id)); });
  list.addEventListener("focusout", (e) => { if (!list.contains(e.relatedTarget)) setBand(app.openCourse || null); });
  on("plan", () => {
    const focusId = focusedCourse() && focusedCourse().id;
    if (st.sv) refresh(); else render();
    if (focusId) { const r = list.querySelector(`.row[data-id="${CSS.escape(focusId)}"]`); if (r) r.focus(); }
  });
  list.addEventListener("keydown", (e) => {   // Tab to a row, Enter opens it
    if ((e.key === "Enter" || e.key === " ") && e.target.matches(".row[data-id]")) { e.preventDefault(); emit("open", e.target.dataset.id); }
  });
  fillOptions();   // the link's subject and breadth need their options first
  loadQuery();
}

export const start = () => { readFilters(); return refresh(); };
