// Course detail drawer: grades, instructors, this term's sections with times, what students say.
import { $, $$, esc, f2, pct, fmt, app, plan, DET, loadDetail, mgUrl, enrollUrl, guideUrl, rmpUrl, redditUrl, safeUrl, hideTip, on, emit } from "./core.js";
import { t, termLabel, termShort, termYear, brName, lvlName } from "./i18n.js";
import { distChart, lineChart, instrChart, trendTxt } from "./charts.js";
import { nowTxt, listState } from "./courses.js";
import { setBand } from "./band.js";
import { loadPlanData, planOf } from "./planner/data.js";
import { fmtRange, daysText, DAY_LETTERS } from "./planner/schedule.js";
import { mount as mountReviews } from "./reviews.js";
import { mount as mountMates } from "./mates.js";
import { historyOf, mergeInstructors, lectureGroups } from "./facts.js";

export let cur = null;
let lastFocus = null, lastFocusId = null, showAllIns = false, seq = 0;

const courseUrl = (id) => location.pathname + location.search + "#/c/" + id;
export const openCourse = (id) => { history.pushState({ drawer: 1 }, "", courseUrl(id)); emit("route"); };
export function stepCourse(d) {
  const L = listState.rows, i = cur ? L.findIndex((r) => r.id === cur.id) : -1;
  if (i < 0) return;
  history.replaceState(history.state, "", courseUrl(L[(i + d + L.length) % L.length].id)); emit("route");
}
export const isOpen = () => $("#drawer").classList.contains("on");

function setModal(on_) {
  $$("body > .skip, body > .ms-sub, body > header, body > .band, body > main, body > footer, body > .plan, body > .agent").forEach((e) => (e.inert = on_));
  $("#drawer").inert = !on_;
  document.body.classList.toggle("modal", on_);
}

/** This term's sections: one row per lecture with its time, room, instructor and seats. */
const SEC_SHOWN = 10;
function sectionsTable(pk) {
  if (!pk || !pk.length) return "";
  const groups = lectureGroups(pk);
  const rows = groups.slice(0, SEC_SHOWN).map(({ lead, pkgs }) => {
    const open = pkgs.some((p) => p.st === "O"), wait = pkgs.some((p) => p.st === "W");
    const cls = open ? "open" : wait ? "wait" : "closed", lbl = open ? t("open") : wait ? t("wait") : t("full");
    const when = lead.m.length ? lead.m.map((m) => `${daysText([...m[0]].map((ch) => DAY_LETTERS.indexOf(ch)))} ${fmtRange(m[1], m[2])}`).join(", ") : t("online");
    return `<tr><td><b>${esc(lead.t)} ${esc(lead.n)}</b></td><td>${esc(when)}${lead.m[0] && lead.m[0][3] ? `<div class="muted small">${esc(lead.m[0][3])}</div>` : ""}</td><td>${esc((lead.i || []).join(", "))}</td><td><span class="status"><span class="dot ${cls}"></span>${esc(lbl)}</span></td></tr>`;
  });
  return `<div class="tw"><table class="itable"><tbody>${rows.join("")}</tbody></table></div>` +
    (groups.length > SEC_SHOWN ? `<p class="small muted" style="margin:6px 0 0">${esc(t("secMore", groups.length - SEC_SHOWN))}</p>` : "");
}
// The line above the table counts the lectures it lists (the export's count includes sections no package uses)
const nowLineHtml = (c, lec) => `${nowTxt(c, true)} &nbsp;${esc(t("nowLine", c.en, lec, c.now.open, c.now.pk, c.now.wait, c.sz))}`;

function openDrawerError(id) {
  const dr = $("#drawer"); cur = null;
  dr.innerHTML = `<div class="d-head"><div class="d-nav"><button class="icon-btn" id="dClose" aria-label="${esc(t("close"))}">✕</button></div><h2 class="d-title serif" id="dTitle">${esc(t("apiError"))}</h2></div><div class="d-body"><p><button class="btn" id="dRetry">${esc(t("retry"))}</button></p></div>`;
  dr.setAttribute("aria-label", t("apiError")); setModal(true); dr.classList.add("on"); $("#scrim").classList.add("on");
  $("#dClose").onclick = closeDrawer; $("#dRetry").onclick = () => openDrawer(id); $("#dClose").focus();
}

export async function openDrawer(id, keepScroll) {
  const my = ++seq;
  let c = DET[id];
  if (!c) {
    try { c = await loadDetail(id); }
    catch (e) {
      if (my !== seq) return;
      if (e.status === 404) { emit("not-found", id); return; }
      openDrawerError(id); return;
    }
    if (my !== seq) return;
  }
  const dr = $("#drawer"), wasOpen = isOpen(), fid = dr.contains(document.activeElement) ? document.activeElement.id : "";
  if (!wasOpen) { lastFocus = document.activeElement; const fr = lastFocus && lastFocus.closest && lastFocus.closest(".row[data-id]"); lastFocusId = fr ? fr.dataset.id : null; }
  if (cur !== c) showAllIns = false;
  cur = c; app.openCourse = c;
  const top = keepScroll ? dr.scrollTop : 0, L = listState.rows, idx = L.findIndex((r) => r.id === c.id);
  const saved = plan.must.has(c.id);
  const chips = [c.cr && t("credits", c.cr), lvlName(c.lvl), ...c.br.map(brName), c.ge, c.es && brName("Ethnic Studies"), c.typ && c.typ !== "Not Applicable" && t("usually", c.typ)].filter(Boolean);
  let h = `<div class="d-head">
    <div class="d-nav"><button class="icon-btn" id="dClose" aria-label="${esc(t("close"))}">✕</button></div>
    <div class="d-code">${esc(c.code)}${c.al.length ? " · " + esc(t("alsoAs")) + " " + esc(c.al.join(", ")) : ""} · ${esc(c.sn)}</div>
    <h2 class="d-title serif" id="dTitle">${esc(c.t)}</h2>
    <div class="chips">${chips.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div><div class="d-body">`;
  const prq = c.prq ? String(c.prq).split(/(?<=\.)\s+/).filter(Boolean) : [];
  h += `<div class="d-sec d-actions"><button class="btn big${saved ? "" : " primary"}" id="dSave" aria-pressed="${saved}">${esc(saved ? t("saved") : t("save"))}</button></div>`;
  h += '<div class="d-sec rv-top"><div id="dRevTop"></div><div id="dMates"></div></div>';
  if (c.d || prq.length) h += `<div class="d-sec">${c.d ? `<p class="desc">${esc(c.d)}</p>` : ""}${prq.length ? `<div class="prq-card"><b>${esc(t("prqTitle"))}</b> ${prq.map((x, i) => `<span${i ? ' class="more"' : ""}>${esc(x)}</span>`).join(" ")}</div>` : ""}</div>`;
  if (c.dist) h += `<div class="d-sec"><div class="kpis">
    <div class="kpi"><b>${f2(c.gpa)}</b><span>${esc(t("kGpa"))}</span></div><div class="kpi"><b>${f2(c.gr)}</b><span>${esc(t("kRecent"))}</span></div>
    <div class="kpi"><b>${pct(c.pa)}</b><span>${esc(t("kA"))}</span></div><div class="kpi"><b>${c.pdf == null ? "–" : (c.pdf * 100).toFixed(1) + "%"}</b><span>${esc(t("kDF"))}</span></div></div></div>`;
  h += `<div class="d-sec"><h3>${esc(termLabel(app.term))}</h3>`;
  if (c.now) {
    const known = planOf(c.id);
    h += `<p style="margin:0 0 6px" id="dNowLine">${nowLineHtml(c, known && known.pk.length ? lectureGroups(known.pk).length : null)}</p>`;
    h += `<div id="dSections"></div>`;
    if (c.now.who.length) h += `<p class="small" style="margin:8px 0 0;color:var(--ink-2)">${esc(t("teaching"))}` + c.now.who.map((n) => {
      const m = historyOf(c.ins, n);
      return esc(n) + ` <span class="muted">${esc(m ? t("pastHere", f2(m[1])) : t("noHist"))}</span>`;
    }).join(", ") + "</p>";
  } else h += `<p class="muted" style="margin:0">${esc(t("notOffered", c.last ? termLabel(c.last) : ""))}</p>`;
  h += "</div>";
  if (c.dist && c.terms.length) {
    h += `<div class="d-sec"><h3>${esc(t("grades"))} <span class="muted">${esc(t("studentsRange", c.n, termLabel(c.terms[0][0]), termLabel(c.terms[c.terms.length - 1][0])))}</span></h3>${distChart(c)}</div>`;
    const pts = c.terms.filter((x) => x[2] >= 10 && x[0] % 10 !== 6).map((x) => ({ x: termYear(x[0]), y: x[1], label: `<b>${termLabel(x[0])}</b><br>GPA ${x[1].toFixed(2)} · ${fmt(x[2])}` }));
    if (pts.length >= 3) {
      h += `<details class="d-sec d-fold"><summary><span>${esc(t("byTerm"))}</span><span class="muted">${c.tr != null ? `${trendTxt(c.tr)} ${esc(t("since2016"))}` : ""}</span></summary>`;
      h += lineChart([{ name: c.code, color: "var(--series)", points: pts }], { label: c.code, ref: app.campusGpa, refLabel: t("trackedAvg", f2(app.campusGpa)) });
      h += "</details>";
    }
  } else h += `<div class="d-sec"><h3>${esc(t("grades"))}</h3><p class="muted">${esc(t("noGrades"))}</p></div>`;
  if (c.ins.length) {
    // identical numbers = the same students (TAs, co-teachers): one row with every name
    const groups = mergeInstructors(c.ins, c.now ? c.now.who : []);
    const mxN = Math.max(...c.ins.map((i) => i[2])), LIM = 8, rows = showAllIns ? groups : groups.slice(0, LIM);
    const badge = (p) => (p.now ? `<span class="badge">${termShort(app.term)}</span>` : "");
    h += `<div class="d-sec"><h3>${esc(t("instructors"))}</h3>`;
    h += `<table class="itable"><thead><tr><th>${esc(t("thName"))}</th><th class="r">${esc(t("thGpa"))}</th><th class="r">${esc(t("thA"))}</th><th>${esc(t("thN"))}</th><th class="r">${esc(t("thLast"))}</th><th><span class="sr">${esc(t("thLinks"))}</span></th></tr></thead><tbody>` +
      rows.map(({ i, people }) => `<tr${people.length > 1 ? ' class="merged"' : ""}><td>${people.map((p) => esc(p.name) + badge(p)).join("<br>")}${people.length > 1 ? `<div class="small muted">${esc(t("sameStudents"))}</div>` : ""}</td><td class="r"><b>${f2(i[1])}</b></td><td class="r">${pct(i[3])}</td><td><div class="bar" data-tip="${fmt(i[2])}"><i style="width:${(i[2] / mxN) * 100}%"></i></div></td><td class="r small muted">${termShort(i[4])}</td><td class="small">${people.map((p) => `<a target="_blank" rel="noopener" href="${rmpUrl(p.name)}" aria-label="${esc("RMP: " + p.name)}">RMP</a>`).join("<br>")}</td></tr>`).join("") + "</tbody></table>";
    if (groups.length > LIM) h += `<p style="margin:8px 0 0"><button class="linkbtn" id="dAllIns">${esc(showAllIns ? t("showFewer") : t("showAll", groups.length))}</button></p>`;
    if (c.ins.some((i) => i[2] < 30)) h += `<p class="small muted" style="margin:8px 0 0">${esc(t("thin"))}</p>`;
    h += "</div>";
    if (c.ins.length > 1) h += `<details class="d-sec d-fold"><summary><span>${esc(t("instrChartTitle"))}</span></summary>${instrChart(c)}</details>`;
  }
  h += '<div id="dRev"></div>';
  const tone = c.rdt == null ? "" : c.rdt > 0.15 ? t("tonePos") : c.rdt < -0.15 ? t("toneNeg") : t("toneMix");
  const sayHead = `<summary><span>${esc(t("say"))}</span><span class="muted">${esc(t("reddit", c.rdn))}</span></summary>`;
  if (c.src !== "catalog") {   // catalog-tier courses have no discussion or Reddit data: no fold to open
    h +=`<details class="d-sec d-fold">${sayHead}<p class="small" style="margin:0 0 10px;color:var(--ink-2)">${c.src === "enrollment" ? esc(t("sayEnroll")) : c.ms ? esc(t("sayChatFew")) : t("sayChat", +c.m, +c.pos, +c.neg)}${t("sayReddit", +c.rdn, tone)}</p>`;
    if (c.rd.length) h += `<ul class="threads">` + c.rd.map((x) => `<li><a target="_blank" rel="noopener" href="${esc(safeUrl(x[1]))}">${esc(x[0])}</a><span class="tone ${x[3] > 0 ? "up" : x[3] < 0 ? "down" : "muted"}">${esc([x[3] > 0 ? t("tUp") : x[3] < 0 ? t("tDown") : "", x[2] || ""].filter(Boolean).join(" · "))}</span></li>`).join("") + "</ul>";
    h += "</details>";
  }
  h += `<div class="d-sec d-links"><a target="_blank" rel="noopener" href="${mgUrl(c)}">${esc(t("mg"))}</a><a target="_blank" rel="noopener" href="${enrollUrl(c.code)}">${esc(t("cse"))}</a><a target="_blank" rel="noopener" href="${guideUrl(c.code)}">${esc(t("guide"))}</a><a target="_blank" rel="noopener" href="${redditUrl(c)}">${esc(t("searchReddit"))}</a><button class="linkbtn" id="dShare">${esc(t("copy"))}</button></div>`;
  h += "</div>";
  dr.innerHTML = h; dr.scrollTop = top;
  mountReviews(c);
  mountMates();
  $("#dClose").onclick = closeDrawer;
  $("#dSave").onclick = () => plan.toggle(c.id);
  if ($("#dAllIns")) $("#dAllIns").onclick = () => { showAllIns = !showAllIns; openDrawer(c.id, true); };
  $("#dShare").onclick = () => { const u = location.origin + location.pathname + "#/c/" + c.id; (navigator.clipboard ? navigator.clipboard.writeText(u) : Promise.reject()).then(() => ($("#dShare").textContent = t("copied")), () => prompt(t("copy"), u)); };
  dr.setAttribute("aria-label", c.code + " " + c.t);
  setModal(true); dr.classList.add("on"); $("#scrim").classList.add("on");
  if (!wasOpen) $("#dClose").focus(); else if (fid && document.getElementById(fid)) document.getElementById(fid).focus();
  setBand(c);
  document.title = c.code + " · UW Course Lookup";
  if (idx >= 0) [L[idx + 1], L[idx - 1]].filter(Boolean).forEach((r) => loadDetail(r.id).catch(() => {}));
  if (c.now) {
    loadPlanData([c.id]).then(() => {
      const el = $("#dSections"), p = planOf(c.id);
      if (el && cur === c && p) {
        el.innerHTML = sectionsTable(p.pk);
        $("#dNowLine").innerHTML = nowLineHtml(c, p.pk.length ? lectureGroups(p.pk).length : c.now.lec);
      }
    }).catch(() => { if (cur === c && $("#dNowLine")) $("#dNowLine").innerHTML = nowLineHtml(c, c.now.lec); });
  }
}

export function hideDrawer() {
  $("#drawer").classList.remove("on"); $("#scrim").classList.remove("on"); setModal(false); cur = null; app.openCourse = null; hideTip(); setBand(null);
  document.title = "UW Course Lookup";
  const r = lastFocusId && $(`#list .row[data-id="${CSS.escape(lastFocusId)}"]`);
  if (r) r.focus(); else if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
}
export function closeDrawer() {
  if (history.state && history.state.drawer) { history.back(); return; }
  if (location.hash.startsWith("#/c/")) history.replaceState(null, "", location.pathname + location.search + "#/" + (app.tab || "courses"));
  hideDrawer();
}

export function init() {
  $("#scrim").onclick = closeDrawer;
  on("plan", () => { if (cur && isOpen()) openDrawer(cur.id, true); });
  document.addEventListener("keydown", (e) => {
    if (!isOpen() || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
    const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
    if (e.key === "Escape") closeDrawer();
    else if (!typing && (e.key === "ArrowRight" || e.key === "ArrowLeft")) stepCourse(e.key === "ArrowRight" ? 1 : -1);
  });
}
