// Family website front end. Plain JavaScript, no build step; data from data/public.json
// plus, from the sign-in app, /api/me and /api/private (living relatives this reader may see).
// Settings (the site's name, whose name the pages use, regions and countries) come from
// site-src/site.json through public.json; see site-src/README.md. Claude, 9 November 2026;
// reworked for readers who are not researchers, 15 November 2026; made project-neutral, 17 November 2026.
"use strict";

const $ = (s, el = document) => (el && typeof el.querySelector === "function") ? el.querySelector(s) : null;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const fold = s => String(s || "").replace(/[ßẞ]/g, "ss").replace(/[łŁ]/g, "l").replace(/[æÆ]/g, "ae").replace(/[œŒ]/g, "oe").replace(/[øØ]/g, "o").replace(/[đĐðÐ]/g, "d").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const Y0 = 1450, Y1 = 2030;
function safeHref(u) {
  const s = String(u || "").trim();
  if (!s) return "#/";
  if (/^https?:\/\//i.test(s) || /^#\//.test(s)) return s;
  if (/^(?:api\/mfile|p?img)\/[\w./-]+$/i.test(s) || /^(?:signin|admin|auth\/signout)$/i.test(s)) return s;
  return "#/";
}
function safeCssUrl(u) {
  const s = String(u || "").trim();
  return /^(?:p?img|api\/mfile)\/[\w./-]+$/i.test(s) ? s : "";
}
// Dark or white text, whichever reads better on a fill colour.
function inkOn(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex).trim()); if (!m) return "#fff";
  const c = [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16) / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const L = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  return L > 0.2 ? "#1b1916" : "#fff";   // above 0.2 the dark ink has the higher contrast
}
// Country legend: [colour variable, label], in palette-slot order (adjacent slots stay distinct), set in boot().
let COUNTRIES = [], COUNTRY_MATCH = [], REGION_WORDS = [];
// Whose name the pages use for the root person ("Alex's ancestors"), and who receives contributions.
let ROOTNAME = "", OWNER = "";

let D, ME = {}, P, F, PL, IMG, H, LINES;
const FILEKEY = {};   // saved file name -> image key, for links in the research notes
let PRIV_RAW = null, ARCHIVE_PROMISE = null, ARCHIVE_LOADED = false;
let NAV_DEPTH = 0, LAST_WIN_W = 0, BOOT_HASH_READY = false;
const LIGHT_BOOT_ROUTES = new Set(["", "tree", "kin", "timeline", "related", "tangled"]);

function invalidateDerivedCaches() {
  for (const k of Object.keys(UPC)) delete UPC[k];
  for (const k of Object.keys(UPPREV_CACHE)) delete UPPREV_CACHE[k];
  for (const k of Object.keys(MYLINES_CACHE)) delete MYLINES_CACHE[k];
  ANCDAG = {};
  FAMSCOPE = null;
  if (typeof VY !== "undefined") VY.cache = null;
  ALL_SERVICE_CACHE = null;
}

function registerFileKeys() {
  for (const k of Object.keys(FILEKEY)) delete FILEKEY[k];
  for (const [k, v] of Object.entries(IMG || {})) {
    if (v && v.file) {
      FILEKEY[v.file] = k;
      FILEKEY["sources/" + v.file] = k;
    }
  }
}

function rebuildSearchIndices() {
  if (!P) return;
  searchIndex = Object.keys(P).filter(known).map(k => {
    const p = P[k];
    const pPlaces = [
      p.bpk ? (PL?.[p.bpk]?.name || p.bpk) : "",
      p.dpk ? (PL?.[p.dpk]?.name || p.dpk) : "",
      ...((p.ev || []).map(e => e.pl || e.pk || "")),
    ].filter(Boolean).join(" ");
    const yrs = [p.by, p.dy].filter(Boolean).join(" ");
    return {k, s: fold([p.n, ...(p.alt || []), yrs, pPlaces].join(" "))};
  });
  topicIndex = buildTopicIndex();
}

function applyPrivate(pv) {
  if (!pv || !D) return;
  PRIV_RAW = pv;
  for (const [k, v] of Object.entries(pv.people || {})) {
    const prev = D.people[k] || {};
    const mergedImg = v.img ? [...new Set([...(prev.img || []), ...v.img])] : prev.img;
    D.people[k] = Object.assign({}, prev, v, mergedImg ? {img: mergedImg} : {});
  }
  for (const [k, v] of Object.entries(pv.fams || {})) {
    D.fams[k] = Object.assign({h: null, w: null, c: [], ev: []}, D.fams[k] || {}, v);
  }
  Object.assign(D.images, pv.images || {});
  if (pv.memories) D.memories = pv.memories;
  const mergeByKey = (arrName, items, keyField) => {
    if (!Array.isArray(items) || !items.length) return;
    const cur = [...(D[arrName] || [])];
    const idxBy = new Map(cur.map((it, idx) => [it[keyField], idx]));
    for (const it of items) {
      const kv = it[keyField];
      if (kv && idxBy.has(kv)) cur[idxBy.get(kv)] = it;
      else { if (kv) idxBy.set(kv, cur.length); cur.push(it); }
    }
    D[arrName] = cur;
  };
  mergeByKey("stories", pv.stories, "slug");
  mergeByKey("curiosities", pv.curiosities, "slug");
  mergeByKey("service", pv.service, "person");
  mergeByKey("signatures", pv.signatures, "slug");
  if (Array.isArray(pv.neighborhoods) && pv.neighborhoods.length) {
    const curNb = (D.neighborhoods || []).map(nb => ({...nb, stops: [...(nb.stops || [])]}));
    const bySlug = new Map(curNb.map((nb, idx) => [nb.slug, idx]));
    for (const pnb of pv.neighborhoods) {
      if (pnb.slug && bySlug.has(pnb.slug)) {
        const target = curNb[bySlug.get(pnb.slug)];
        const haveStop = new Set(target.stops.map(s => `${s.title || ""}|${s.place || ""}|${s.years || ""}`));
        for (const st of (pnb.stops || [])) {
          const sk = `${st.title || ""}|${st.place || ""}|${st.years || ""}`;
          if (!haveStop.has(sk)) { haveStop.add(sk); target.stops.push(st); }
        }
      } else {
        if (pnb.slug) bySlug.set(pnb.slug, curNb.length);
        curNb.push({...pnb, stops: [...(pnb.stops || [])]});
      }
    }
    D.neighborhoods = curNb;
  }
  invalidateDerivedCaches();
}

function mergeArchiveData(arch) {
  if (!arch || !D) return;
  const privPeople = PRIV_RAW?.people || {};
  for (const [k, av] of Object.entries(arch.people || {})) {
    const cur = D.people[k];
    if (!cur || cur.lv) continue;
    const pvP = privPeople[k] || {};
    if (!pvP.ev && av.ev) cur.ev = av.ev;
    if (!pvP.notes && av.notes) cur.notes = av.notes;
    if (!pvP.story && av.story) cur.story = av.story;
  }
  const privFams = PRIV_RAW?.fams || {};
  for (const [f, evs] of Object.entries(arch.fams || {})) {
    if (D.fams[f] && !privFams[f]?.ev) D.fams[f].ev = evs;
  }
  for (const [ik, iv] of Object.entries(arch.images || {})) {
    if (D.images[ik]) Object.assign(D.images[ik], iv);
  }
  D.stories = [...(arch.stories || [])];
  if (arch.stories) D.stories = [...arch.stories];
  if (arch.service) D.service = [...arch.service];
  if (arch.neighborhoods) D.neighborhoods = arch.neighborhoods.map(nb => ({...nb, stops: [...(nb.stops || [])]}));
  if (arch.voyages) D.voyages = [...arch.voyages];
  if (arch.villages) D.villages = [...arch.villages];
  if (arch.plats) D.plats = [...arch.plats];
  if (arch.curiosities) D.curiosities = [...arch.curiosities];
  if (arch.signatures) D.signatures = [...arch.signatures];
  D.partial = 0;
  ARCHIVE_LOADED = true;
  if (PRIV_RAW) applyPrivate(PRIV_RAW);
  else invalidateDerivedCaches();
  registerFileKeys();
  rebuildSearchIndices();
  const tabsEl = $("#navtabs") || $(".tabs");
  if (tabsEl) {
    tabsEl.innerHTML = navHtml();
    const r0 = normalizeRouteHead(location.hash.replace(/^#\/?/, "").split("/")[0]);
    syncNavActive(r0, TAB_OF[r0] || "");
  }
}

function ensureArchive() {
  if (!D || !D.partial || ARCHIVE_LOADED) return Promise.resolve();
  if (ARCHIVE_PROMISE) return ARCHIVE_PROMISE;
  const archUrl = (typeof document !== "undefined" && document.documentElement?.dataset?.archive) || "data/public.json";
  ARCHIVE_PROMISE = fetch(archUrl)
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(arch => { mergeArchiveData(arch); })
    .catch(() => { ARCHIVE_PROMISE = null; });
  return ARCHIVE_PROMISE;
}

function normalizeRouteHead(raw) {
  if (raw === "person") return "p";
  return raw || "";
}

// ---------- data ----------
async function boot() {
  const bootUrl = (typeof document !== "undefined" && document.documentElement?.dataset?.boot) || "data/public.json";
  const pData = fetch(bootUrl);
  const pMe = fetch("api/me").catch(() => null);
  const pPriv = fetch("api/private").catch(() => null);
  try {
    const r0 = await pData;
    if (!r0.ok) throw new Error(r0.status);
    D = await r0.json();
  } catch (e) {
    $("#view").innerHTML = `<div class="home"><h1>The family history could not be loaded</h1><p class="lead">You may have been signed out. <a href="signin">Sign in again</a>, or try once more in a minute.</p></div>`;
    return;
  }
  ARCHIVE_LOADED = !D.partial;
  try { const r = await pMe; if (r && r.ok) ME = await r.json(); } catch (e) { /* no app: read-only preview */ }
  D.memories = {};
  try {
    const r = await pPriv;
    if (r && r.ok) applyPrivate(await r.json());
  } catch (e) { /* ignore */ }
  P = D.people; F = D.fams; PL = D.places; IMG = D.images; H = D.history; LINES = D.lines;
  const site = D.site || {};
  ROOTNAME = site.root_name || "the family"; OWNER = site.owner_name || "the family historian";
  const cs = (site.countries || []).filter(c => c.color >= 1 && c.color <= 6);
  COUNTRY_MATCH = cs.map(c => [new RegExp(c.match), `--c-${c.color}`]);
  COUNTRIES = [...cs].sort((a, b) => a.color - b.color).map(c => [`--c-${c.color}`, c.label]).concat([["--c-un", "Not known"]]);
  REGION_WORDS = (site.regions || []).map(([re, code]) => [new RegExp(re), code]);
  registerFileKeys();
  ME.anchor = ME.anchor || D.root;
  // Saved pre-signin destination hash, applied before deciding whether initial route needs archive bundle.
  try {
    const n = JSON.parse(localStorage.getItem("family_next") || "null");
    localStorage.removeItem("family_next");
    if (n && Date.now() - n.t < 3 * 3600e3 && /^#\/[\w\/%.~-]*$/.test(n.h) && (!location.hash || location.hash === "#/")) history.replaceState(null, "", n.h);
  } catch (e) { /* storage not available */ }
  const initParts = location.hash.replace(/^#\/?/, "").split("/");
  const initHead = (initParts[0] === "stories" && initParts[1]) ? "story" : normalizeRouteHead(initParts[0]);
  if (D.partial && !LIGHT_BOOT_ROUTES.has(initHead)) {
    await ensureArchive();
  }
  renderMe();
  setupComfortMenu();
  setupHeader();
  $("#view").addEventListener("click", viewClick);
  LAST_WIN_W = typeof innerWidth === "number" ? innerWidth : 0;
  addEventListener("hashchange", () => { if (BOOT_HASH_READY) NAV_DEPTH++; route(); });
  addEventListener("popstate", () => { if (!(history.state && history.state.lightbox)) hideLightbox(); });
  addEventListener("pagehide", () => { stopActiveVoice(); });
  addEventListener("resize", () => {
    clearTimeout(J.rz);
    J.rz = setTimeout(() => {
      const wNow = typeof innerWidth === "number" ? innerWidth : LAST_WIN_W;
      const widthChanged = Math.abs(wNow - LAST_WIN_W) >= 4;
      LAST_WIN_W = wNow;
      if (widthChanged) {
        if (current === "journey") drawTimeline();
        if (current === "lives") drawLives();
        if (current === "work") showWork();
        if (current === "years") showYears({keepState: true});
        if (current === "numbers") { const sy = window.scrollY; showNumbers(); window.scrollTo(0, sy); }
      }
      lbFit();
    }, 150);
  });
  document.addEventListener("pointerdown", e => { if (!e.target.closest("svg")) tip(); });
  route();
  BOOT_HASH_READY = true;
  if (D.partial) setTimeout(() => { ensureArchive().then(() => { if (current === "home") showHome(); }); }, 40);
}

const isLiving = k => P[k] && P[k].lv;
const known = k => P[k] && P[k].n;
const nameOf = k => known(k) ? P[k].n : "Living relative";
const yearsOf = k => {
  const p = P[k]; if (!p || !p.n) return "";
  const b = p.by ? (p.bq || "") + p.by : (p.est ? "about " + p.est : "?");
  const d = p.dy ? (p.dq || "") + p.dy : "?";
  return p.lv ? `born ${b}` : `${b} – ${d}`;
};
const parentsOf = k => (P[k]?.famc || []).flatMap(f => [F[f]?.h, F[f]?.w]).filter(Boolean);
const childrenOf = k => (P[k]?.fams || []).flatMap(f => F[f]?.c || []);
const spousesOf = k => (P[k]?.fams || []).map(f => F[f].h === k ? F[f].w : F[f].h).filter(Boolean);
const siblingsOf = k => [...new Set((P[k]?.famc || []).flatMap(f => F[f]?.c || []))].filter(x => x !== k);
const birthYear = k => P[k]?.by || P[k]?.est || null;
const endYear = k => P[k]?.dy || (birthYear(k) ? Math.min(birthYear(k) + 70, new Date().getFullYear()) : null);

// ---------- relationships ----------
function upMap(k) {
  const d = {[k]: 0}, q = [k];
  while (q.length) { const x = q.shift(); for (const p of parentsOf(x)) if (!(p in d)) { d[p] = d[x] + 1; q.push(p); } }
  return d;
}
const UPC = {};
const upMapC = k => UPC[k] || (UPC[k] = upMap(k));   // filled only after the private data is merged
const ord = n => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
function word(sx, m, f, n) { return sx === "M" ? m : sx === "F" ? f : n; }
function greats(n, base) { return n <= 0 ? base : n === 1 ? "great-" + base : ord(n) + " great-" + base; }
function relation(from, to, noSpouse) {
  if (!from || !to || from === to) return from === to ? "you" : "";
  const a = upMapC(from), b = upMapC(to), sx = P[to]?.sx;
  let best = null;
  for (const x in a) if (x in b && (!best || a[x] + b[x] < a[best] + b[best])) best = x;
  if (best) {
    const da = a[best], dt = b[best];
    if (dt === 0) return da === 1 ? word(sx, "father", "mother", "parent") : da === 2 ? word(sx, "grandfather", "grandmother", "grandparent") : greats(da - 2, word(sx, "grandfather", "grandmother", "grandparent"));
    if (da === 0) return dt === 1 ? word(sx, "son", "daughter", "child") : dt === 2 ? word(sx, "grandson", "granddaughter", "grandchild") : greats(dt - 2, word(sx, "grandson", "granddaughter", "grandchild"));
    if (da === 1 && dt === 1) return word(sx, "brother", "sister", "sibling");
    if (da === 1) return greats(dt - 2, word(sx, "nephew", "niece", "nephew or niece"));
    if (dt === 1) return greats(da - 2, word(sx, "uncle", "aunt", "uncle or aunt"));
    const deg = Math.min(da, dt) - 1, rem = Math.abs(da - dt);
    return `${ord(deg)} cousin${rem ? (rem === 1 ? " once removed" : rem === 2 ? " twice removed" : ` ${rem} times removed`) : ""}`;
  }
  if (noSpouse) return "";
  for (const s of spousesOf(to)) {
    const r = relation(from, s, true);
    if (r && r !== "you" && !r.includes(" of ")) return `${word(sx, "husband", "wife", "spouse")} of your ${r}`;
    if (r === "you") return word(sx, "husband", "wife", "spouse");
  }
  // Related through the reader's own husband or wife: "your husband's 9th great-grandfather".
  for (const s of spousesOf(from)) {
    const r = relation(s, to, true);
    if (r && r !== "you") return `${word(P[s]?.sx, "husband", "wife", "spouse")}'s ${r}`;
  }
  return "";
}
// Whose point of view the pages take (Ryan, 23 November 2026: everything on the site from the perspective of the person
// viewing it). A reader the admin has linked to their own person in the tree reads "you" and "your"; anyone else (not signed
// in, or not yet linked) reads the site's root person by name, never "you" for someone who is not them.
const viewYou = () => !!ME.self;
const viewName = () => ME.anchor === D?.root || !known(ME.anchor) ? ROOTNAME : firstName(ME.anchor);
const youName = () => viewYou() ? "You" : viewName();
const yourWord = cap => viewYou() ? (cap ? "Your" : "your") : viewName() + "'s";   // plain text: esc() it in HTML

let SIDE = "own", FAMSCOPE = null;
function _guestJoinedBridge() {
  const me = ME.anchor;
  if (viewYou() || !me || me !== D?.root || known(me) || !(D?.joined || []).length) return null;
  const ps = fanParents(me).filter(Boolean);
  if (ps.length !== 2 || !parentsOf(ps[0]).length || !parentsOf(ps[1]).length) return null;
  const j = D.joined[0];
  const sameSet = new Set(j?.same || []);
  const sp = ps.find(p => sameSet.has(p) && parentsOf(p).some(gp => joinedEntryFor(gp))) || ps[1];
  const own = ps.find(p => p !== sp) || ps[0];
  const ownSn = Object.keys(upMapC(own)).map(x => P?.[x]?.sn).find(Boolean) || OWNER || "Main";
  const spName = (j?.label && j.label.endsWith("'s family") ? j.label.slice(0, -9).trim() : "")
    || Object.keys(upMapC(sp)).map(x => P?.[x]?.sn).find(Boolean) || "Partner";
  return {me: own, sp, both: D.root, spName, myLabel: `${ownSn} side`, guestBridge: true};
}
function sideInfo() {
  const gb = _guestJoinedBridge();
  if (gb) return gb;
  const me = ME.anchor;
  if (!me || !P?.[me] || !parentsOf(me).length) return null;
  const sp = spousesOf(me).find(s => parentsOf(s).length > 0);
  if (!sp) return null;
  const both = childrenOf(me).find(c => parentsOf(c).includes(sp)) || null;
  const spName = known(sp) ? firstName(sp) : word(P[sp]?.sx, "Husband", "Wife", "Spouse");
  const myLabel = viewYou() ? "Your side" : `${viewName()}'s side`;
  return {me, sp, both, spName, myLabel};
}
function anchorTreeRoot() {
  const me = ME.anchor;
  if (me && P?.[me]) {
    if (parentsOf(me).length) return me;
    const sp = spousesOf(me).find(s => parentsOf(s).length > 0);
    if (sp) return sp;
  }
  return D?.root || me;
}
function sideTreeRoot() {
  const si = sideInfo();
  if (!si) return anchorTreeRoot();
  if (SIDE === "own") return si.me;
  if (SIDE === "spouse") return si.sp;
  return si.both || si.me;
}
function syncSideFromPerson(k) {
  const si = sideInfo();
  if (!si || !k) return;
  if (k === si.me) SIDE = "own";
  else if (k === si.sp) SIDE = "spouse";
  else if (si.both && k === si.both) SIDE = "both";
  else {
    const inMe = k in upMapC(si.me), inSp = k in upMapC(si.sp);
    if (inSp && !inMe) SIDE = "spouse";
    else if (inMe && !inSp) SIDE = "own";
  }
}
function activeRoots(mode = SIDE) {
  const si = sideInfo();
  if (!si) return [anchorTreeRoot()].filter(Boolean);
  if (mode === "spouse") return [si.sp];
  if (mode === "both") return [si.me, si.sp];
  return [si.me];
}
function sideWhosePlain(mode = SIDE) {
  const si = sideInfo();
  if (!si) {
    if (parentsOf(ME.anchor).length) return yourWord(false);
    const sp = ME.anchor && P?.[ME.anchor] ? spousesOf(ME.anchor).find(s => parentsOf(s).length > 0) : null;
    if (sp) return known(sp) ? `${firstName(sp)}'s` : yourWord(false);
    return ROOTNAME + "'s";
  }
  if (mode === "spouse") return `${si.spName}'s`;
  if (mode === "both") return si.guestBridge ? `both sides'` : viewYou() ? `your and ${si.spName}'s` : `${viewName()} and ${si.spName}'s`;
  return si.guestBridge ? `${si.myLabel.replace(/\s+side$/, "")}'s` : yourWord(false);
}
function hasOwnBranchFilter() {
  if (sideInfo()) return true;
  if (!viewYou() || !ME.anchor || !P?.[ME.anchor]) return false;
  return parentsOf(ME.anchor).length > 0 || spousesOf(ME.anchor).some(s => parentsOf(s).length > 0);
}
function sideSwitchHtml(forChart = false) {
  const si = sideInfo();
  if (!si) return "";
  const items = [["own", si.myLabel], ["spouse", `${si.spName}'s side`]];
  if (!forChart || si.both) items.push(["both", "Both sides"]);
  return `<div class="sideswitch" role="group" aria-label="Whose side of the family">${items.map(([id, lab]) => `<button type="button" data-side="${id}" aria-pressed="${SIDE === id}">${esc(lab)}</button>`).join("")}</div>`;
}
function branchSwitchHtml(allFlag, forSideFn) {
  const si = sideInfo();
  if (si) {
    const base = sideSwitchHtml();
    if (allFlag && forSideFn && forSideFn("both", false).filtered) {
      return `${base} <button type="button" class="btn ghost" data-allbranch="0" style="min-height:40px;padding:0 12px;font-size:.88rem">Back to ${esc(sideWhosePlain("both"))} family</button>`;
    }
    return base;
  }
  if (!hasOwnBranchFilter() || !forSideFn) return "";
  const own = forSideFn(SIDE, false);
  if (!own.filtered) return "";
  const w = sideWhosePlain();
  const ownLab = `${w[0].toUpperCase() + w.slice(1)} side (${own.list.length})`;
  const allLab = `All family (${own.total})`;
  return `<div class="sideswitch" role="group" aria-label="Whose side of the family"><button type="button" data-allbranch="0" aria-pressed="${!allFlag}">${esc(ownLab)}</button><button type="button" data-allbranch="1" aria-pressed="${!!allFlag}">${esc(allLab)}</button></div>`;
}
function scopeExpandLabel(total, noun) {
  const si = sideInfo();
  if (si && SIDE === "both") return `Include extended in-law branches (${total} ${noun})`;
  if (si) return `Show all ${total} ${noun} across both sides`;
  return `Show all ${total} ${noun} across the wider family`;
}
function familyScope() {
  if (FAMSCOPE) return FAMSCOPE;
  const me = ME.anchor;
  const seeds = me && P?.[me] && (parentsOf(me).length || spousesOf(me).some(s => parentsOf(s).length))
    ? [me, ...spousesOf(me)] : [D?.root].filter(Boolean);
  const set = new Set(), qUp = [...seeds];
  while (qUp.length) {
    const x = qUp.pop();
    if (!x || set.has(x)) continue;
    set.add(x);
    for (const p of parentsOf(x)) if (!set.has(p)) qUp.push(p);
  }
  const qDn = [...set];
  while (qDn.length) {
    const x = qDn.pop();
    for (const c of childrenOf(x)) if (!set.has(c)) { set.add(c); qDn.push(c); }
  }
  for (const x of [...set]) {
    for (const s of spousesOf(x)) if (s) set.add(s);
  }
  return (FAMSCOPE = set);
}
function joinedEntryFor(k) {
  const list = D?.joined || [];
  if (!list.length || !/^I\d+$/.test(k)) return null;
  const id = parseInt(k.slice(1), 10);
  let hit = null;
  for (const j of list) if (id >= j.offset && (!hit || j.offset > hit.offset)) hit = j;
  return hit;
}
const relLabel = k => {
  const r = relation(ME.anchor, k);
  if (r) {
    if (r === "you") return youName();
    const out = r.includes(" of your ") ? r.replace(" of your ", ` of ${yourWord(false)} `) : `${yourWord(true)} ${r}`;
    return out[0].toUpperCase() + out.slice(1);
  }
  const viaBridge = (j, allowLabel) => {
    const same = (j?.same || []).filter(s => P?.[s]);
    for (const bloodOnly of [true, false]) {
      for (const s of same) {
        const rs = relation(s, k, bloodOnly);
        if (!rs || rs === "you") continue;
        if (!bloodOnly && /^(?:husband|wife|spouse)'s /.test(rs)) continue;
        const base = known(s) ? `${firstName(s)}'s` : (allowLabel && j.label && j.label.endsWith("'s family") ? j.label.slice(0, -7).trim() : "");
        if (base) {
          const out = rs.includes(" of your ") ? rs.replace(" of your ", ` of ${base} `) : `${base} ${rs}`;
          return out[0].toUpperCase() + out.slice(1);
        }
      }
    }
    return allowLabel && j?.label ? j.label : "";
  };
  const j = joinedEntryFor(k);
  if (j) return viaBridge(j, true);
  const jm = ME.anchor ? joinedEntryFor(ME.anchor) : null;
  if (jm) return viaBridge(jm, false);
  return "";
};
// Phrases in the biographies and stories marked by the build (tools/build_site.py, mark_perspective) as being about one
// person, such as "Ryan's 9th great-grandparents on his father's father's side", rewritten for the reader. A reader who
// does not descend from that person reads it through their spouse if possible, else for the site's root person.
function viewRel(box) {
  const spViews = spousesOf(ME.anchor).map(sp => [sp, false, viewYou() ? word(P[sp]?.sx, "your husband", "your wife", "your spouse") : (known(sp) ? firstName(sp) : ROOTNAME)]);
  box.querySelectorAll(".vrel").forEach(s => {
    const k = s.dataset.k.split(" ").find(x => P[x]);
    if (!k) return;
    for (const [v, you, name] of [[ME.anchor, viewYou(), viewName()], ...spViews, [D.root, false, ROOTNAME]]) {
      const up = upPrev(v);
      if (!(k in up.d)) continue;
      const cap = "cap" in s.dataset, w = s.dataset.w;
      if (up.d[k] === 0) {
        if (you && !/^ancestor/.test(w)) { s.textContent = cap ? "You" : "you"; return; }
        continue;
      }
      const who = you ? (cap ? "Your" : "your") : (cap ? name[0].toUpperCase() + name.slice(1) : name) + "'s";
      let t;
      if (/^ancestor/.test(w)) t = `${who} ${w}`;
      else {
        const r = relation(v, k);
        if (!/(father|mother|parent)$/.test(r)) continue;
        t = `${who} ${r.replace(/(?:grand)?(?:father|mother|parent)$/, m => (m.startsWith("grand") ? "grand" : "") + w.replace(/^grand/, ""))}`;
        const n = +s.dataset.side || 0;
        if (n) {
          const path = [k]; while (path[0] !== v) path.unshift(up.prev[path[0]]);   // v, a parent of v, ..., k
          const steps = path.slice(1, 1 + n).map(x => word(P[x]?.sx, "father's", "mother's", "parent's"));
          if (steps.length === n && path.length > n + 1) t += ` on ${you ? "your" : word(P[v]?.sx, "his", "her", "their")} ${steps.join(" ")} side`;
        }
      }
      s.textContent = t;
      return;
    }
  });
}

// ---------- header, reading comfort (Aa), unified search ----------
function readPrefs() {
  try { return JSON.parse(localStorage.getItem("fh_prefs") || "{}") || {}; } catch (e) { return {}; }
}
function savePrefs(next) {
  const cur = Object.assign(readPrefs(), next);
  try { localStorage.setItem("fh_prefs", JSON.stringify(cur)); } catch (e) { /* ignore */ }
  const rootEl = document.documentElement;
  if (cur.theme === "light" || cur.theme === "dark") rootEl.setAttribute("data-theme", cur.theme);
  else rootEl.removeAttribute("data-theme");
  if (cur.size === "large" || cur.size === "xlarge") rootEl.setAttribute("data-size", cur.size);
  else rootEl.removeAttribute("data-size");
  return cur;
}
function setupComfortMenu() {
  const btn = $("#aabtn"), pop = $("#aapop"), wrap = $("#aawrap");
  if (!btn || !pop || !wrap) return;
  const renderPop = (pwMsg = "", focusSel = "") => {
    const pr = readPrefs(), sz = pr.size || "normal", th = pr.theme || "auto";
    pop.innerHTML = `
      <div class="aarow">
        <span class="aalab">Text size</span>
        <div class="aachoice" role="group" aria-label="Text size">
          <button type="button" data-aasz="normal" aria-pressed="${sz === "normal"}">Standard</button>
          <button type="button" data-aasz="large" aria-pressed="${sz === "large"}">Large</button>
          <button type="button" data-aasz="xlarge" aria-pressed="${sz === "xlarge"}">Extra large</button>
        </div>
      </div>
      <div class="aarow">
        <span class="aalab">Reading background</span>
        <div class="aachoice" role="group" aria-label="Page theme">
          <button type="button" data-aath="light" aria-pressed="${th === "light"}">Warm paper</button>
          <button type="button" data-aath="dark" aria-pressed="${th === "dark"}">Night</button>
          <button type="button" data-aath="auto" aria-pressed="${th === "auto"}">Auto</button>
        </div>
      </div>
      ${ME.email ? `<div class="aarow">
        <label class="aalab" for="aapwin">${ME.has_password ? "Change your password" : "Save a password for easy sign-in"}</label>
        <form class="aapwform" id="aapwform">
          ${ME.has_password ? `<label class="hint" for="aacurpwin" style="font-size:.82rem">Current password</label>
          <div class="aapwrow"><input id="aacurpwin" type="password" name="current_password" required autocomplete="current-password" placeholder="Current password"><button type="button" class="btn ghost aapwtog" data-pwtog="aacurpwin" aria-pressed="false">Show</button></div>` : ""}
          ${ME.has_password ? `<label class="hint" for="aapwin" style="font-size:.82rem">New password</label>` : ""}
          <div class="aapwrow"><input id="aapwin" type="password" name="password" minlength="6" maxlength="256" required autocomplete="new-password" placeholder="At least 6 characters"><button type="button" class="btn ghost aapwtog" data-pwtog="aapwin" aria-pressed="false">Show</button></div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <button type="submit" class="btn">Save password</button>
            <span class="hint" id="aapwout" role="status" aria-live="polite">${esc(pwMsg)}</span>
          </div>
        </form>
      </div>` : ""}`;
    pop.querySelectorAll("[data-aasz]").forEach(b => b.addEventListener("click", () => {
      const v = b.dataset.aasz;
      savePrefs({size: v});
      renderPop("", `[data-aasz="${v}"]`);
    }));
    pop.querySelectorAll("[data-aath]").forEach(b => b.addEventListener("click", () => {
      const v = b.dataset.aath;
      savePrefs({theme: v});
      renderPop("", `[data-aath="${v}"]`);
    }));
    pop.querySelectorAll("[data-pwtog]").forEach(b => b.addEventListener("click", () => {
      const inp = document.getElementById(b.dataset.pwtog);
      if (!inp) return;
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      b.textContent = show ? "Hide" : "Show";
      b.setAttribute("aria-pressed", String(show));
    }));
    $("#aapwform", pop)?.addEventListener("submit", async ev => {
      ev.preventDefault();
      const fd = new FormData(ev.target), out = $("#aapwout", pop);
      if (out) out.textContent = "Saving…";
      try {
        const r = await fetch("api/password", {method: "POST", body: fd});
        if (!r.ok) throw new Error((await r.text()) || r.status);
        ME.has_password = true;
        renderPop("Saved!", "#aapwform button[type=submit]");
      } catch (err) {
        if (out) out.textContent = err.message;
      }
    });
    if (focusSel) $(focusSel, pop)?.focus({preventScroll: true});
  };
  const closePop = () => { pop.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  btn.addEventListener("click", ev => {
    ev.stopPropagation();
    const open = pop.hidden;
    if (open) { renderPop(); pop.hidden = false; btn.setAttribute("aria-expanded", "true"); pop.querySelector("button")?.focus({preventScroll: true}); }
    else closePop();
  });
  document.addEventListener("click", ev => { if (!pop.hidden && !wrap.contains(ev.target)) closePop(); });
  document.addEventListener("keydown", ev => { if (ev.key === "Escape" && !pop.hidden) { closePop(); btn.focus(); } });
}
function renderMe() {
  const el = $("#me");
  if (!el) return;
  if (!ME.email) { el.textContent = ""; return; }
  el.innerHTML = `<span class="who">${esc(ME.name || ME.email)}</span>${ME.admin ? ' <a href="admin">Admin</a>' : ""} <form method="post" action="auth/signout" class="signoutform"><button type="submit" class="signoutbtn">Sign out</button></form>`;
}
let searchIndex = [], topicIndex = [];
function buildTopicIndex() {
  const items = [];
  const scope = familyScope(), ownFilter = hasOwnBranchFilter();
  const inScopeList = pids => !ownFilter || !(pids || []).length || pids.some(p => scope.has(String(p).replace(/^@|@$/g, "")));
  for (const st of (D?.stories || [])) {
    const pids = [...(st.people || []), ...(st.steps || []).map(s => s.person).filter(Boolean)];
    if (!inScopeList(pids)) continue;
    items.push({href: `#/story/${encodeURIComponent(st.slug)}`, tag: "Story", title: st.title, sub: st.subtitle || (st.line ? `The ${st.line} line` : ""), s: fold(`${st.title} ${st.subtitle || ""} ${st.line || ""} story chapter`)});
  }
  for (const nb of (D?.neighborhoods || [])) {
    const pids = (nb.stops || []).flatMap(s => s.people || []);
    if (!inScopeList(pids)) continue;
    const stopTxt = (nb.stops || []).map(s => `${s.title || ""} ${s.addr || ""}`).join(" ");
    items.push({href: `#/neighborhoods/${encodeURIComponent(nb.slug)}`, tag: "City walk", title: nb.title || nb.city, sub: nb.subtitle || `${(nb.stops || []).length} stops`, s: fold(`${nb.title || ""} ${nb.city || ""} ${nb.short || ""} ${stopTxt} neighborhood street walk`)});
  }
  for (const vl of (D?.villages || [])) {
    const pids = [...(vl.places || []).flatMap(p => p.people || []), ...(vl.ties || []).flatMap(t => t.people || [])];
    if (!inScopeList(pids)) continue;
    const pTxt = (vl.places || []).map(p => p.name || p.place || "").join(" ");
    items.push({href: `#/villages/${encodeURIComponent(vl.slug)}`, tag: "Villages", title: vl.title || vl.short, sub: vl.region || pTxt, s: fold(`${vl.title || ""} ${vl.short || ""} ${vl.region || ""} ${pTxt} village parish godparent`)});
  }
  for (const vy of buildAllVoyages()) {
    if (!inScopeList(vy.people)) continue;
    if (!vy.ship && !vy.origin) continue;
    items.push({href: `#/voyages/${encodeURIComponent(vy.slug)}`, tag: vy.ship ? "Ship" : "Crossing", title: vy.ship ? `Ship ${vy.ship} (${Math.floor(vy.y || 0)})` : vy.title, sub: [vy.origin || vy.from, vy.to].filter(Boolean).join(" to "), s: fold(`${vy.title || ""} ${vy.ship || ""} ${vy.origin || ""} ${vy.from || ""} ${vy.to || ""} immigrant ship voyage passenger`)});
  }
  for (const cu of (D?.curiosities || [])) {
    if (!inScopeList(cu.people)) continue;
    items.push({href: `#/curiosities/${encodeURIComponent(cu.slug)}`, tag: "Scene", title: cu.title, sub: [cu.date || cu.y, cu.region].filter(Boolean).join(" · "), s: fold(`${cu.title} ${cu.short || ""} ${cu.region || ""} ${cu.text || ""}`)});
  }
  items.push(
    {href: "#/years", tag: "Tool", title: "Time machine & Same age as you", sub: "See who was alive in any year, or ancestors at your age", s: "time machine year age alive same age"},
    {href: "#/almanac", tag: "Calendar", title: "Family almanac", sub: "Birthdays, weddings & milestones across all 12 months", s: "almanac birthday calendar wedding anniversary month day"},
    {href: "#/related", tag: "Tool", title: "How are we related?", sub: "Kinship paths, double cousins & tangled roots", s: "related cousin double cousin relationship"},
    {href: "#/work", tag: "Page", title: "Work & wealth", sub: "Occupations, farms, trades & estates", s: "work wealth occupation trade farmer weaver printer carpenter"},
    {href: "#/service", tag: "Map", title: "Military service", sub: "Wartime service across generations", s: "military service war army navy civil war revolutionary wwii wwi"}
  );
  if (ME.email) items.push({href: "#/memories", tag: "Share", title: "Share memories & photos", sub: "Guided prompts & 1-tap voice recording", s: "memory memories photo voice record share prompt"});
  // Index mapped ancestral places so readers can search towns, parishes, and counties directly.
  const byPlace = new Map();
  for (const [k, p] of Object.entries(P || {})) {
    if (!known(k) || p.lv || (ownFilter && !scope.has(k))) continue;
    const pks = new Set([p.bpk, p.dpk, ...((p.ev || []).map(e => e.pk))].filter(pk => pk && PL?.[pk]));
    for (const pk of pks) {
      const g = byPlace.get(pk) || {pk, name: PL[pk].name || pk, count: 0, sample: k};
      g.count++;
      byPlace.set(pk, g);
    }
  }
  for (const g of byPlace.values()) {
    items.push({
      href: `#/map/${g.sample}`,
      tag: "Place",
      title: g.name,
      sub: `${g.count} ${g.count === 1 ? "relative" : "relatives"} recorded here`,
      s: fold(`${g.name} ${g.pk}`),
    });
  }
  return items;
}
const SEARCH_CLOSERS = new Map();
let SEARCH_DOC_WIRED = false;
// A search on any input: results show people (with years & relationship) and, unless peopleOnly, matching places, stories, ships & pages.
function attachSearch(q, box, onPick, {keepValue = false, peopleOnly = false} = {}) {
  if (!q || !box) return;
  let hi = 0, choices = [];
  const boxId = box.id || `qres-${Math.random().toString(36).slice(2, 7)}`;
  if (!box.id) box.id = boxId;
  q.setAttribute("role", "combobox");
  q.setAttribute("aria-autocomplete", "list");
  q.setAttribute("aria-expanded", "false");
  q.setAttribute("aria-controls", boxId);
  const close = () => {
    box.style.display = "none";
    q.setAttribute("aria-expanded", "false");
    q.removeAttribute("aria-activedescendant");
  };
  SEARCH_CLOSERS.set(q, {box, close});
  if (!SEARCH_DOC_WIRED) {
    SEARCH_DOC_WIRED = true;
    document.addEventListener("click", e => {
      for (const [inp, entry] of SEARCH_CLOSERS.entries()) {
        if (!inp.isConnected) { SEARCH_CLOSERS.delete(inp); continue; }
        if (e.target !== inp && !entry.box.contains(e.target)) entry.close();
      }
    });
  }
  const syncActive = () => {
    box.querySelectorAll("a[data-cidx]").forEach(a => {
      const on = +a.dataset.cidx === hi;
      a.classList.toggle("hi", on);
      a.setAttribute("aria-selected", String(on));
    });
    if (choices[hi]) q.setAttribute("aria-activedescendant", `${boxId}-opt-${hi}`);
    else q.removeAttribute("aria-activedescendant");
  };
  const show = () => {
    const mine = upMapC(ME.anchor), scope = familyScope();
    const t = fold(q.value).trim().split(/\s+/).filter(Boolean);
    if (!t.length) { choices = []; close(); return; }
    const pHits = searchIndex.filter(x => t.every(w => x.s.includes(w)));
    pHits.sort((a, b) => (a.k in mine ? mine[a.k] : 90) - (b.k in mine ? mine[b.k] : 90) || (scope.has(a.k) ? 0 : 1) - (scope.has(b.k) ? 0 : 1) || P[a.k].n.localeCompare(P[b.k].n));
    const pLimit = peopleOnly ? 12 : 8;
    const moreP = pHits.length - pLimit;
    const pShown = pHits.slice(0, pLimit);
    const tShown = peopleOnly ? [] : topicIndex.filter(x => t.every(w => x.s.includes(w))).slice(0, 5);
    choices = [
      ...pShown.map(x => ({kind: "p", k: x.k, href: `#/p/${x.k}`})),
      ...tShown.map(x => ({kind: "t", href: x.href, item: x})),
    ];
    hi = 0;
    let html = "";
    if (pShown.length && tShown.length) html += `<div class="qcat" role="presentation">People</div>`;
    html += pShown.map((x, idx) => `<a id="${boxId}-opt-${idx}" href="#/p/${x.k}" data-cidx="${idx}" role="option" aria-selected="${idx === hi}" class="${idx === hi ? "hi" : ""}">${esc(P[x.k].n)} <small>${esc(yearsOf(x.k))}</small><span class="r">${esc(relLabel(x.k))}</span></a>`).join("");
    if (moreP > 0) html += `<div class="qcat" role="presentation">+ ${moreP} more people: type more of the name</div>`;
    if (tShown.length) {
      html += `<div class="qcat" role="presentation">Places, stories &amp; pages</div>`;
      html += tShown.map((x, j) => {
        const idx = pShown.length + j;
        return `<a id="${boxId}-opt-${idx}" href="${esc(x.href)}" data-cidx="${idx}" role="option" aria-selected="${idx === hi}" class="${idx === hi ? "hi" : ""}"><span class="qtag">${esc(x.tag)}</span><b>${esc(x.title)}</b>${x.sub ? `<span class="r">${esc(x.sub)}</span>` : ""}</a>`;
      }).join("");
    }
    if (!choices.length) html = `<div class="qempty" role="status">Nothing found for &ldquo;${esc(q.value.trim())}&rdquo;</div>`;
    box.innerHTML = html;
    box.style.display = "block";
    q.setAttribute("aria-expanded", "true");
    syncActive();
  };
  const choose = c => {
    if (!c) return;
    if (c.kind === "p") {
      q.value = keepValue && P[c.k]?.n ? P[c.k].n : "";
      close();
      onPick(c.k);
    } else {
      q.value = "";
      close();
      closeMenu();
      location.hash = c.href;
    }
  };
  if (keepValue) q.addEventListener("focus", () => q.select());
  q.addEventListener("input", show);
  q.addEventListener("keydown", e => {
    if (e.key === "Enter" && choices[hi]) { e.preventDefault(); choose(choices[hi]); }
    if (e.key === "Escape") { if (!keepValue) q.value = ""; close(); }
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && choices.length) {
      hi = Math.max(0, Math.min(choices.length - 1, hi + (e.key === "ArrowDown" ? 1 : -1)));
      syncActive();
      box.querySelector(`#${CSS.escape(`${boxId}-opt-${hi}`)}`)?.scrollIntoView({block: "nearest"});
      e.preventDefault();
    }
  });
  box.addEventListener("click", e => {
    const a = e.target.closest("a[data-cidx]");
    if (!a) return;
    e.preventDefault();
    choose(choices[+a.dataset.cidx]);
  });
}
function navGroups() {
  const scope = familyScope(), ownFilter = hasOwnBranchFilter();
  const hasInScope = (arr, getPids) => {
    if (!(arr || []).length) return false;
    if (!ownFilter) return true;
    return arr.some(it => (getPids(it) || []).some(p => scope.has(String(p).replace(/^@|@$/g, ""))));
  };
  const cnt = k => (D?.counts && D.partial) ? (D.counts[k] || 0) : 0;
  const mapItems = [
    {href: "#/map", routes: ["map", "line"], label: "Family journeys", sub: "Follow branches from Europe to America"},
  ];
  if (hasInScope(D?.neighborhoods, nb => (nb.stops || []).flatMap(s => s.people || [])) || cnt("neighborhoods") > 0)
    mapItems.push({href: "#/neighborhoods", routes: ["neighborhoods"], label: "Old neighborhoods", sub: "Walk family streets, churches & homes"});
  if ((hasVoyages() && (!ownFilter || voyagesForSide("both").list.length || voyagesForSide("own").list.length)) || cnt("voyages") > 0)
    mapItems.push({href: "#/voyages", routes: ["voyages"], label: "Across the Atlantic", sub: "Immigrant ships, ports & manifests"});
  if (hasInScope(D?.villages, vl => [...(vl.places || []).flatMap(p => p.people || []), ...(vl.ties || []).flatMap(t => t.people || [])]) || cnt("villages") > 0)
    mapItems.push({href: "#/villages", routes: ["villages"], label: "Ancestral villages", sub: "Parishes, godparents & neighbors"});
  if (hasInScope(D?.plats, pl => [...(pl.people || []), ...(pl.transfers || []).flatMap(t => t.people || [])]) || cnt("plats") > 0)
    mapItems.push({href: "#/plats", routes: ["plats"], label: "Land & plats", sub: "Frontier land grants & survey maps"});

  const storyItems = [];
  if (!ownFilter || storiesForSide("own").list.length || storiesForSide("both").list.length || !(D?.curiosities || []).length || cnt("stories") > 0)
    storyItems.push({href: "#/stories", routes: ["stories", "story"], label: "Branch chapters", sub: "Illustrated histories of each line"});
  if (hasInScope(D?.curiosities, c => c.people) || cnt("curiosities") > 0)
    storyItems.push({href: "#/curiosities", routes: ["curiosities"], label: "Cabinet of curiosities", sub: "Short true scenes from old records"});
  if ((buildAllService().length && (!ownFilter || serviceForSide("own").list.length || serviceForSide("both").list.length)) || cnt("service") > 0)
    storyItems.push({href: "#/service", routes: ["service"], label: "Military service", sub: "Relatives' wartime routes on a map"});

  const recItems = [];
  if (!ownFilter || recordsForSide("own").list.length || recordsForSide("both").list.length || !ME.email)
    recItems.push({href: "#/records", routes: ["records"], label: "Original documents", sub: "Saved censuses, registers & photographs"});
  if (ME.email)
    recItems.push({href: "#/memories", routes: ["memories"], label: "Share memories & photos", sub: "Questions only you can answer, or record voice"});
  if (hasInScope(D?.signatures, s => s.people) || cnt("signatures") > 0)
    recItems.push({href: "#/signatures", routes: ["signatures"], label: "In their own hand", sub: "Signatures, house marks & seals"});

  return [
    {tab: "home", label: "Home", href: "#/", routes: [""], items: []},
    {
      tab: "tree", label: "Family tree", href: "#/tree",
      items: [
        {href: "#/tree", routes: ["tree"], label: "Fan chart", sub: "All ancestors in one wheel"},
        {href: "#/kin", routes: ["kin"], label: "Tree with siblings", sub: "Parents, brothers, and sisters"},
        {href: "#/timeline", routes: ["timeline"], label: "Lifespan timeline", sub: "Every life century by century"},
        {href: "#/related", routes: ["related", "tangled"], label: "How are we related?", sub: "Kinship paths, double cousins & tangled roots"},
      ],
    },
    {tab: "map", label: mapItems.length > 1 ? "Places & maps" : "Map", href: mapItems[0].href, items: mapItems},
    {tab: "stories", label: "Stories", href: (storyItems[0] || {href: "#/stories"}).href, items: storyItems},
    {
      tab: "work", label: "Life & work", href: "#/work",
      items: [
        {href: "#/work", routes: ["work"], label: "Work & wealth", sub: "Trades, workplaces, farms & estates"},
        {href: "#/years", routes: ["years", "timemachine"], label: "Time machine & ages", sub: "Any year in the family, or ancestors at your age"},
        {href: "#/almanac", routes: ["almanac"], label: "Family almanac", sub: "366-day calendar of births, weddings & milestones"},
        {href: "#/numbers", routes: ["numbers", "medicine"], label: "Numbers & patterns", sub: "Lifespans, seasonal rhythms, medicine & survival"},
      ],
    },
    {tab: "records", label: "Records", href: (recItems[0] || {href: "#/records"}).href, items: recItems},
  ];
}
function navHtml() {
  const groups = navGroups();
  const caret = `<svg class="navcaret" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.5L6 8l3.5-3.5"/></svg>`;
  return groups.map((g, gi) => {
    if (g.items.length <= 1) {
      const only = g.items[0];
      const rts = (only ? only.routes : g.routes || []).join(",");
      return `<a href="${esc(only ? only.href : g.href)}" data-tab="${esc(g.tab)}" data-routes="${esc(rts)}">${esc(g.label)}</a>`;
    }
    const alignRight = gi >= groups.length - 2 ? " align-right" : "";
    return `<div class="navgroup" data-tab="${esc(g.tab)}">
      <button type="button" class="navbtn" data-navbtn="${esc(g.tab)}" aria-expanded="false">${esc(g.label)}${caret}</button>
      <div class="navdrop${alignRight}">
        ${g.items.map(it => `<a href="${esc(it.href)}" data-routes="${esc(it.routes.join(","))}"><b>${esc(it.label)}</b><span>${esc(it.sub)}</span></a>`).join("")}
      </div>
    </div>`;
  }).join("");
}
function closeNavGroups() {
  document.querySelectorAll(".navgroup.open").forEach(g => {
    g.classList.remove("open");
    g.querySelector(".navbtn")?.setAttribute("aria-expanded", "false");
  });
}
function syncNavActive(routeKey, tab) {
  document.querySelectorAll(".tabs > a[data-tab], .tabs > .navgroup[data-tab]").forEach(el => {
    const on = el.dataset.tab === tab;
    el.classList.toggle("on", on);
    if (el.tagName === "A") {
      if (on) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
    }
  });
  document.querySelectorAll(".navdrop a[data-routes]").forEach(a => {
    const on = (a.dataset.routes || "").split(",").includes(routeKey);
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}
function setupHeader() {
  rebuildSearchIndices();
  const tabsEl = $("#navtabs") || $(".tabs");
  if (tabsEl) {
    tabsEl.innerHTML = navHtml();
    tabsEl.addEventListener("click", e => {
      const btn = e.target.closest(".navbtn");
      if (btn) {
        const grp = btn.closest(".navgroup");
        const wasOpen = grp.classList.contains("open");
        closeNavGroups();
        if (!wasOpen) {
          grp.classList.add("open");
          btn.setAttribute("aria-expanded", "true");
        }
        return;
      }
      if (e.target.closest("a")) closeMenu();
    });
    tabsEl.addEventListener("keydown", e => {
      const grp = e.target.closest(".navgroup");
      if (!grp) return;
      const links = [...grp.querySelectorAll(".navdrop a")];
      if (!links.length) return;
      if (e.target.classList.contains("navbtn") && e.key === "ArrowDown") {
        e.preventDefault();
        closeNavGroups();
        grp.classList.add("open");
        e.target.setAttribute("aria-expanded", "true");
        links[0].focus();
      } else if (grp.classList.contains("open") && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        const idx = links.indexOf(e.target);
        if (idx >= 0) {
          e.preventDefault();
          links[(idx + (e.key === "ArrowDown" ? 1 : links.length - 1)) % links.length].focus();
        }
      }
    });
  }
  attachSearch($("#q"), $("#qres"), k => { closeMenu(); location.hash = "#/p/" + k; });
  const top = $("#top"), mb = $("#menubtn");
  mb.addEventListener("click", () => {
    const o = !top.classList.contains("open");
    top.classList.toggle("open", o);
    mb.setAttribute("aria-expanded", String(o));
    mb.textContent = o ? "Close" : "Menu";
    closeNavGroups();
    if (o) {
      const activeGrp = top.querySelector(".navgroup.on");
      if (activeGrp) {
        activeGrp.classList.add("open");
        activeGrp.querySelector(".navbtn")?.setAttribute("aria-expanded", "true");
      }
    }
  });
  document.addEventListener("click", e => {
    if (top.classList.contains("open") && !top.contains(e.target)) closeMenu();
    else if (!top.classList.contains("open") && !e.target.closest(".navgroup")) closeNavGroups();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      const openGrp = top.querySelector(".navgroup.open");
      if (top.classList.contains("open")) { closeMenu(); mb.focus(); }
      else if (openGrp) { const b = openGrp.querySelector(".navbtn"); closeNavGroups(); b?.focus(); }
    }
  });
}
function closeMenu() {
  closeNavGroups();
  $("#top").classList.remove("open");
  const mb = $("#menubtn");
  mb.setAttribute("aria-expanded", "false");
  mb.textContent = "Menu";
}

// ---------- routing ----------
let current = null;
const TAB_OF = {"": "home", stories: "stories", story: "stories", curiosities: "stories", service: "stories", tree: "tree", kin: "tree", timeline: "tree", related: "tree", tangled: "tree", map: "map", line: "map", voyages: "map", villages: "map", plats: "map", neighborhoods: "map", work: "work", years: "work", timemachine: "work", almanac: "work", numbers: "work", medicine: "work", records: "records", signatures: "records", memories: "records", p: "", person: ""};
function findStoryBySlug(rawSlug) {
  const s = decodeURIComponent(rawSlug || "").trim();
  if (!s) return null;
  const clean = s.replace(/^\d+-/, "");
  return (D?.stories || []).find(x => x.slug === s || x.slug === clean) || null;
}
function route() {
  hideLightbox(); closeMenu(); tip(); stopActiveVoice();
  const h = location.hash.replace(/^#\/?/, "").split("/");
  let r0 = normalizeRouteHead(h[0]);
  if (r0 === "stories" && h[1]) r0 = "story";
  const tab = TAB_OF[r0] || "";
  syncNavActive(r0, tab);
  const journey = r0 === "map" || r0 === "line";
  if (current === "tree" && r0 !== "tree") endTree();
  if (current === "kin" && r0 !== "kin") endKin();
  if (current === "story" && r0 !== "story") endStory();
  if (current === "service") endService();
  if (current === "voyages" && r0 !== "voyages") endVoyages();
  if (current === "villages" && r0 !== "villages") endVillages();
  if (current === "plats" && r0 !== "plats") endPlats();
  if (current === "neighborhoods" && r0 !== "neighborhoods") endNeighborhoods();
  if (current === "journey" && !journey) endJourney();
  if (D?.partial && !LIGHT_BOOT_ROUTES.has(r0)) {
    const requestedHash = location.hash;
    $("#view").innerHTML = `<div class="loading" role="status">Loading archive details…</div>`;
    ensureArchive().then(() => { if (location.hash === requestedHash) route(); });
    return;
  }
  if (!journey) window.scrollTo(0, 0);
  if (r0 === "service") return showService(h[1] && P[h[1]] ? h[1] : null);
  if (r0 === "voyages") return showVoyages(decodeURIComponent(h[1] || "") || null);
  if (r0 === "villages") return showVillages(decodeURIComponent(h[1] || "") || null);
  if (r0 === "plats") return showPlats(decodeURIComponent(h[1] || "") || null);
  if (r0 === "neighborhoods") return showNeighborhoods(decodeURIComponent(h[1] || "") || null, h[2] != null && h[2] !== "" ? +h[2] : null);
  if (r0 === "work") return showWork();
  if (r0 === "years" || r0 === "timemachine") {
    const a1 = decodeURIComponent(h[1] || ""), a2 = decodeURIComponent(h[2] || "");
    if (a1 === "age") return showYears({mode: "age", val: a2 !== "" && !isNaN(+a2) ? +a2 : null});
    if (a1 === "in" && a2 !== "" && !isNaN(+a2)) return showYears({mode: "year", val: +a2});
    if (/^\d{3,4}$/.test(a1)) return showYears({mode: "year", val: +a1});
    if (/^\d{1,2}$/.test(a1) || a1 === "100") return showYears({mode: "age", val: +a1});
    return showYears({});
  }
  if (r0 === "almanac") return showAlmanac({monArg: decodeURIComponent(h[1] || ""), dayArg: decodeURIComponent(h[2] || "")});
  if (r0 === "curiosities") return showCuriosities(decodeURIComponent(h[1] || "") || null);
  if (r0 === "stories") return showStories();
  if (r0 === "numbers" || r0 === "medicine") return showNumbers({focus: r0 === "medicine" || h[1] === "medicine" ? "medicine" : ""});
  if (r0 === "story") {
    const st = findStoryBySlug(h[1]);
    if (!st) { if (current === "story") endStory(); return showStories(); }
    return showStory(st);
  }
  if (r0 === "tree") return showTree(h[1] && P[h[1]] ? h[1] : sideTreeRoot());
  if (r0 === "kin") return showKin(h[1] && P[h[1]] ? h[1] : sideTreeRoot(), h[2] && P[h[2]] ? h[2] : null);
  if (r0 === "timeline") return showLives(h[1] && P[h[1]] ? h[1] : sideTreeRoot());
  if (r0 === "related" || r0 === "tangled") return showRelated(P[h[1]] ? h[1] : null, P[h[2]] ? h[2] : null);
  if (r0 === "records") return showRecords();
  if (r0 === "memories") return showMemories(P[h[1]] ? h[1] : null);
  if (r0 === "signatures") return showSignatures(decodeURIComponent(h[1] || "") || null);
  if (r0 === "p" && P[h[1]]) return showPerson(h[1]);
  if (r0 === "map") return showJourney({person: P[h[1]] ? h[1] : null});
  if (r0 === "line") return showJourney({line: decodeURIComponent(h[1] || ""), person: h[2]});
  showHome();
}
// One click handler for every page: buttons marked with data- attributes.
function viewClick(ev) {
  const t = ev.target;
  const sb = t.closest("[data-side]");
  if (sb) {
    const next = sb.dataset.side, si = sideInfo();
    if (!si) return;
    SIDE = next;
    const target = next === "spouse" ? si.sp : next === "both" ? (si.both || si.me) : si.me;
    if (current === "tree") { if (location.hash === "#/tree/" + target) showTree(target); else location.hash = "#/tree/" + target; return; }
    if (current === "kin") { if (location.hash === "#/kin/" + target) showKin(target); else location.hash = "#/kin/" + target; return; }
    if (current === "lives") { if (location.hash === "#/timeline/" + target) showLives(target); else location.hash = "#/timeline/" + target; return; }
    if (current === "journey") {
      const sel = $("#linesel"), lines = myLines();
      if (sel) sel.innerHTML = lines.map(l => `<option value="${esc(l.sn)}">${esc(l.sn)} (${l.gens} generations)</option>`).join("");
      const allsel = $("#allsel");
      if (allsel && allsel.options[2]) allsel.options[2].textContent = `All ${sideWhosePlain()} ancestors`;
      const L = lines.find(l => J.line && l.sn === J.line.sn) || lines[0];
      if (L) { setLine(L); select(L.chain[0], false); }
      if (J.allMode === "me") drawAll(true);
      document.querySelectorAll(".journey [data-side]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.side === SIDE)));
      return;
    }
    if (current === "work") { WORK.line = ""; WORK.region = ""; WORK.sector = ""; WORK.pick = null; WORK.ledgerN = 20; showWork(); return; }
    if (current === "years") { TM.limit = 48; showYears({keepState: true, syncUrl: true}); return; }
    if (current === "almanac") { showAlmanac({keepState: true}); return; }
    if (current === "voyages") { VY.allSides = false; VY.filter = ""; VY.port = ""; VY.i = -1; showVoyages(null); return; }
    if (current === "villages") {
      VL.allClusters = false;
      const keepVl = VL.slug && villagesForSide(SIDE).list.some(x => x.slug === VL.slug) ? VL.slug : null;
      if (!keepVl && location.hash !== "#/villages") history.replaceState(null, "", "#/villages");
      showVillages(keepVl);
      return;
    }
    if (current === "plats") { LP.allSides = false; LP.reg = ""; LP.i = -1; showPlats(null); return; }
    if (current === "curiosities") { CU.allSides = false; CU.spot = ""; showCuriosities(null); return; }
    if (current === "stories") { ST.allSides = false; showStories(); return; }
    if (current === "service") { SV.allSides = false; if (location.hash !== "#/service") history.replaceState(null, "", "#/service"); showService(null); return; }
    if (current === "signatures") { SG.allSides = false; SG.spot = ""; showSignatures(null); return; }
    if (current === "records") { REC.all = false; showRecords(); return; }
    if (current === "memories") { showMemories(null); return; }
    if (current === "neighborhoods") {
      NB.allCities = false;
      const keepNb = NB.slug && neighborhoodsForSide(SIDE).list.some(x => x.slug === NB.slug) ? NB.slug : null;
      if (!keepNb && location.hash !== "#/neighborhoods") history.replaceState(null, "", "#/neighborhoods");
      showNeighborhoods(keepNb, null);
      return;
    }
    if (current === "numbers") { MED.cat = "all"; showNumbers({focus: location.hash.startsWith("#/medicine") ? "medicine" : ""}); return; }
    if (current === "related") {
      const roots = new Set([si.me, si.sp, si.both, D?.root].filter(Boolean));
      const nextA = known(target) ? target : (known(si.me) ? si.me : null);
      if (REL.b && nextA && (REL.b in upMapC(nextA)) && (!REL.a || roots.has(REL.a))) {
        const nh = `#/related/${nextA}/${REL.b}`;
        if (location.hash === nh) showRelated(nextA, REL.b); else location.hash = nh;
      } else {
        if (location.hash === "#/related") showRelated(nextA, null); else location.hash = "#/related";
      }
      return;
    }
  }
  const ab = t.closest("[data-allbranch]");
  if (ab) {
    const wantAll = ab.dataset.allbranch === "1";
    if (current === "stories") { ST.allSides = wantAll; showStories(); return; }
    if (current === "curiosities") { CU.allSides = wantAll; CU.spot = ""; showCuriosities(null); return; }
    if (current === "service") { SV.allSides = wantAll; if (location.hash !== "#/service") history.replaceState(null, "", "#/service"); showService(null); return; }
    if (current === "neighborhoods") {
      NB.allCities = wantAll;
      const keepNb = wantAll ? NB.slug : (NB.slug && neighborhoodsForSide(SIDE, false).list.some(x => x.slug === NB.slug) ? NB.slug : null);
      if (!keepNb && location.hash !== "#/neighborhoods") history.replaceState(null, "", "#/neighborhoods");
      showNeighborhoods(keepNb, null);
      return;
    }
    if (current === "voyages") { VY.allSides = wantAll; VY.filter = ""; VY.port = ""; VY.i = -1; showVoyages(null); return; }
    if (current === "villages") {
      VL.allClusters = wantAll;
      const keepVl = wantAll ? VL.slug : (VL.slug && villagesForSide(SIDE, false).list.some(x => x.slug === VL.slug) ? VL.slug : null);
      if (!keepVl && location.hash !== "#/villages") history.replaceState(null, "", "#/villages");
      showVillages(keepVl);
      return;
    }
    if (current === "plats") { LP.allSides = wantAll; LP.reg = ""; LP.i = -1; showPlats(null); return; }
    if (current === "signatures") { SG.allSides = wantAll; SG.spot = ""; showSignatures(null); return; }
    if (current === "records") { REC.all = wantAll; showRecords(); return; }
  }
  const mt = t.closest("[data-maptoggle]");
  if (mt) {
    const box = mt.closest(".storymap");
    if (box) {
      const col = box.classList.toggle("collapsed");
      mt.setAttribute("aria-expanded", String(!col));
      mt.textContent = col ? "Show map" : "Hide map";
      if (!col) setTimeout(() => (S.map || SV.map || NB.map || VY.map || VL.map || LP.map)?.invalidateSize(), 60);
    }
    return;
  }
  const sh = t.closest("[data-share]");
  if (sh) {
    const url = location.origin + location.pathname + (sh.dataset.share || location.hash);
    const title = sh.dataset.sharetitle || D?.site?.name || "Our Family History";
    const text = sh.dataset.sharetext || title;
    if (navigator.share) {
      navigator.share({title, text, url}).catch(() => {});
    } else if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(`${text}: ${url}`).then(() => {
        const orig = sh.textContent;
        sh.textContent = "Copied link!";
        setTimeout(() => { sh.textContent = orig; }, 2000);
      }).catch(() => {});
    }
    return;
  }
  const g = t.closest("[data-go]"); if (g && g.dataset.go) return go(g.dataset.go);
  const im = t.closest("[data-img]"); if (im) return openImage(im.dataset.img);
  if (t.closest("[data-back]")) {
    if (NAV_DEPTH > 0) { NAV_DEPTH = Math.max(0, NAV_DEPTH - 2); history.back(); }
    else location.hash = "#/";
    return;
  }
  if (t.closest("[data-print]")) return window.print();
  if (t.closest("[data-add]")) { const f = $("#add"); if (f) { f.scrollIntoView({behavior: "smooth", block: "start"}); $("textarea", f).focus({preventScroll: true}); } return; }
  if (t.closest("[data-surprise]")) return surprise();
  if (t.closest("[data-crumbs]")) return t.closest(".crumbs").classList.add("all");
  if (t.closest("[data-closesel]")) return showSelCard(null);
  const li = t.closest(".panel li.placed");
  if (li && J.map && coords(li.dataset.pk)) J.map.flyTo(coords(li.dataset.pk), 10, {duration: 1});
}

// ---------- journey view ----------
const J = {map: null, line: null, chain: [], sel: null, year: 1600, playing: null, pinned: false, region: null, layers: null};

// The family lines from the reader's own ancestors (Ryan, 23 November 2026), worked out as tools/build_site.py works out
// D.lines for the site's root person: per surname with two or more ancestors born in a known year, the earliest of them,
// and the line from that person down to the reader. Another line stays reachable from a person's page or a story.
const MYLINES_CACHE = {};
function effBirthYear(k, memo = {}) {
  if (k in memo) return memo[k];
  memo[k] = null;
  if (P[k]?.by) return (memo[k] = P[k].by);
  if (P[k]?.est) return (memo[k] = P[k].est);
  const cys = childrenOf(k).map(c => effBirthYear(c, memo)).filter(Boolean);
  if (cys.length) return (memo[k] = Math.min(...cys) - 30);
  if (P[k]?.dy) return (memo[k] = P[k].dy - 60);
  return null;
}
function linesForRoots(roots) {
  const key = roots.join(",");
  if (MYLINES_CACHE[key]) return MYLINES_CACHE[key];
  const anc = {};
  for (const r of roots) Object.assign(anc, upMapC(r));
  const rootSet = new Set(roots), by = {}, memo = {};
  for (const k in anc) {
    const s = P[k]?.sn;
    if (!rootSet.has(k) && s && effBirthYear(k, memo)) (by[s] ||= []).push(k);
  }
  const out = [];
  for (const [sn, ks] of Object.entries(by)) {
    if (ks.length < 2) continue;
    const founder = ks.reduce((a, b) => effBirthYear(b, memo) < effBirthYear(a, memo) ? b : a), chain = [founder];
    for (let cur = founder, nx; !rootSet.has(cur) && (nx = childrenOf(cur).find(c => c in anc)); cur = nx) chain.push(nx);
    out.push({sn, founder, chain: chain.filter(k => known(k) && !P[k].lv), gens: ks.length});
  }
  out.sort((a, b) => b.gens - a.gens || (effBirthYear(a.founder, memo) || 9999) - (effBirthYear(b.founder, memo) || 9999));
  return (MYLINES_CACHE[key] = out.length ? out : LINES);
}
function myLines(mode = SIDE) {
  return linesForRoots(activeRoots(mode));
}
function lineFor(k) {
  return myLines("both").find(l => l.chain.includes(k)) || myLines().find(l => l.chain.includes(k)) || LINES.find(l => l.chain.includes(k));
}
function showJourney({line, person}) {
  if (person && P[person]) syncSideFromPerson(person);
  let L = line ? myLines().find(l => l.sn === line) || myLines("both").find(l => l.sn === line) || LINES.find(l => l.sn === line) : person ? lineFor(person) : null;
  if (!L) L = J.line || myLines()[0];
  if (current !== "journey") buildJourneyShell();
  if (J.line !== L) setLine(L);
  select(person && P[person] ? person : (J.sel && J.chain.includes(J.sel) && !line ? J.sel : L.chain[0]), !!person);
}
// The map's tiles: Esri's gray canvas, and over it the matching reference layer with the names of towns, rivers, states and
// countries (the canvas alone has none). Both sit under the site's lines and pins.
function isDarkTheme() {
  const th = document.documentElement.dataset.theme;
  return th === "dark" || (th !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
}
function initLeafletMap(id, opts) {
  if (typeof window !== "undefined" && !window.L) {
    const el = document.getElementById(id);
    if (el) el.innerHTML = `<div class="cuempty" style="margin:18px"><p>Interactive map unavailable offline; the timeline and narrative below remain readable.</p></div>`;
    return null;
  }
  if (typeof L === "undefined") return null;
  return L.map(id, opts);
}
function baseTiles(map, dark) {
  if (!map || typeof L === "undefined") return;
  const url = kind => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${dark ? "Dark" : "Light"}_Gray_${kind}/MapServer/tile/{z}/{y}/{x}`;
  L.tileLayer(url("Base"), {maxZoom: 16, attribution: "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors"}).addTo(map);
  L.tileLayer(url("Reference"), {maxZoom: 16}).addTo(map);
}
function mapSwitchHtml(mode) {
  const scope = familyScope(), ownFilter = hasOwnBranchFilter();
  const scopeHit = (arr, fn) => (arr || []).length > 0 && (!ownFilter || arr.some(it => (fn(it) || []).some(p => scope.has(String(p).replace(/^@|@$/g, "")))));
  const hasVy = hasVoyages() && (mode === "voyages" || !ownFilter || voyagesForSide("own").list.length > 0 || voyagesForSide("both").list.length > 0);
  const hasVl = mode === "villages" || scopeHit(D?.villages, vl => [...(vl.places || []).flatMap(p => p.people || []), ...(vl.ties || []).flatMap(t => t.people || [])]);
  const hasLp = mode === "plats" || scopeHit(D?.plats, pl => [...(pl.people || []), ...(pl.transfers || []).flatMap(t => t.people || [])]);
  const hasNb = mode === "neighborhoods" || scopeHit(D?.neighborhoods, nb => (nb.stops || []).flatMap(s => s.people || []));
  const hasSv = mode === "service" || (buildAllService().length > 0 && (!ownFilter || serviceForSide("own").list.length > 0 || serviceForSide("both").list.length > 0));
  if (!hasVy && !hasVl && !hasLp && !hasNb && !hasSv) return "";
  return `<div class="treeswitch mapswitch" role="group" aria-label="Map view"><a href="#/map" class="${mode === "journey" ? "on" : ""}">Family journeys</a>${hasVy ? `<a href="#/voyages" class="${mode === "voyages" ? "on" : ""}">Atlantic voyages</a>` : ""}${hasVl ? `<a href="#/villages" class="${mode === "villages" ? "on" : ""}">Ancestral villages</a>` : ""}${hasLp ? `<a href="#/plats" class="${mode === "plats" ? "on" : ""}">Land &amp; plats</a>` : ""}${hasNb ? `<a href="#/neighborhoods" class="${mode === "neighborhoods" ? "on" : ""}">Old neighborhoods</a>` : ""}${hasSv ? `<a href="#/service" class="${mode === "service" ? "on" : ""}">Military service</a>` : ""}</div>`;
}
function buildJourneyShell() {
  current = "journey";
  $("#view").innerHTML = `
  <div class="journey">
    <section class="mapwrap" aria-label="Map">
      <div class="mapctl">
        <div class="mapctlrow">${mapSwitchHtml("journey")}${sideSwitchHtml()}</div>
        <label class="linepick">Family line <select id="linesel">${myLines().map(l => `<option value="${esc(l.sn)}">${esc(l.sn)} (${l.gens} generations)</option>`).join("")}</select></label>
        <label class="linepick">Show <select id="allsel"><option value="">This family line only</option><option value="sel">Every ancestor of the person selected</option><option value="me">All ${esc(sideWhosePlain())} ancestors</option></select></label>
        <div class="allnote" id="allnote" hidden></div></div>
      <div class="mapbox"><div class="map" id="map"></div><div class="yearbig" id="yearbig"></div></div></section>
    <section class="timeline" aria-label="Timeline">
      <div class="controls">
        <button class="btn" id="play" type="button">Play the journey</button>
        <button class="btn ghost" id="restart" type="button">Start again</button>
        <span class="hint">Drag the timeline, or tap a bar to meet that person.</span>
        <span class="legend" id="tllegend"></span>
      </div>
      <svg class="tl" id="tl" role="slider" tabindex="0" aria-label="Year" aria-valuemin="${Y0}" aria-valuemax="${Y1}"></svg>
    </section>
    <aside class="panel" id="panel" aria-live="polite"></aside>
  </div>`;
  J.map = initLeafletMap("map", {zoomControl: true});
  if (J.map) {
    baseTiles(J.map, isDarkTheme());
    J.all = L.layerGroup().addTo(J.map);
    J.layers = L.layerGroup().addTo(J.map);
    J.allMode = "";
    J.hl = L.layerGroup().addTo(J.map);
    J.here = L.marker([0, 0], {icon: L.divIcon({className: "", html: '<div class="pulse"></div>', iconSize: [18, 18], iconAnchor: [9, 9]}), interactive: false, keyboard: false});
  } else {
    const noopLayer = {clearLayers() {}, addTo() { return this; }};
    J.all = noopLayer; J.layers = noopLayer; J.hl = noopLayer; J.allMode = "";
    J.here = {setLatLng() { return this; }, addTo() {}};
  }
  J.line = null;
  $("#linesel").addEventListener("change", e => { location.hash = "#/line/" + encodeURIComponent(e.target.value); });
  $("#allsel").addEventListener("change", e => { J.allMode = e.target.value; drawAll(true); });
  $("#play").addEventListener("click", togglePlay);
  $("#restart").addEventListener("click", () => { stop(); J.pinned = false; setYear(J.start); if (J.map && J.bounds) J.map.flyToBounds(J.bounds, {padding: [30, 30], duration: 1}); });
  const svg = $("#tl");
  J.ro = new ResizeObserver(() => { clearTimeout(J.rz); J.rz = setTimeout(() => { if (current === "journey" && Math.abs(svg.getBoundingClientRect().height - J.HT) > 2) drawTimeline(); }, 120); });
  J.ro.observe(svg);
  const scrub = ev => { const r = svg.getBoundingClientRect(); J.pinned = false; setYear(tlYear((ev.clientX - r.left) * J.W / r.width)); };
  svg.addEventListener("pointerdown", ev => { if (ev.target.closest(".life")) return; stop(); svg.setPointerCapture(ev.pointerId); scrub(ev); svg.onpointermove = scrub; });
  svg.addEventListener("pointerup", () => { svg.onpointermove = null; });
  svg.addEventListener("keydown", ev => { if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") { J.pinned = false; setYear(J.year + (ev.key === "ArrowRight" ? 5 : -5)); ev.preventDefault(); } });
}
function endJourney() { stop(); if (J.ro) J.ro.disconnect(); if (J.map) J.map.remove(); J.map = null; J.line = null; J.chain = []; J.sel = null; }
const coords = pk => PL[pk] ? [PL[pk].lat, PL[pk].lon] : null;
const isEurope = c => c[1] > -30;
const regionsOf = pk => REGION_WORDS.filter(([re]) => re.test(pk || "")).map(([, r]) => r);
function arc(a, b) {
  const pts = [], n = 32, lift = Math.abs(b[1] - a[1]) * 0.18;
  for (let i = 0; i <= n; i++) { const t = i / n; pts.push([a[0] + (b[0] - a[0]) * t + Math.sin(Math.PI * t) * lift, a[1] + (b[1] - a[1]) * t]); }
  return pts;
}
function setLine(Lc) {
  J.line = Lc; J.chain = Lc.chain.filter(k => known(k));
  const sel = $("#linesel");
  if (![...sel.options].some(o => o.value === Lc.sn))   // a line reached from a page or story that is not the reader's
    sel.add(new Option(`${Lc.sn} (not one of ${viewYou() ? "your" : viewName() + "'s"} lines)`, Lc.sn));
  sel.value = Lc.sn;
  // Each person's part of the route runs from about age 22 until the next generation reaches 22.
  const take = i => i === 0 ? -Infinity : (birthYear(J.chain[i]) || 0) + 22;
  const path = [], all = [];
  J.chain.forEach((k, i) => (P[k].ev || []).forEach(e => {
    const c = coords(e.pk); if (!c || !e.y) return;
    all.push({y: e.y, pk: e.pk, k});
    if (e.y >= take(i) && (i === J.chain.length - 1 || e.y < take(i + 1))) path.push({y: e.y, pk: e.pk, k});
  }));
  path.sort((a, b) => a.y - b.y);
  J.route = path.filter((s, i) => i === 0 || s.pk !== path[i - 1].pk);
  J.layers.clearLayers(); J.hl.clearLayers(); J.segs = []; J.markers = {};
  if (J.map) {
    for (let i = 1; i < J.route.length; i++) {
      const a = coords(J.route[i - 1].pk), b = coords(J.route[i].pk);
      const pts = isEurope(a) !== isEurope(b) ? arc(a, b) : [a, b];
      L.polyline(pts, {color: css("--muted"), weight: 1.5, opacity: .45, dashArray: "4 6"}).addTo(J.layers);
      J.segs.push({y: J.route[i].y, line: L.polyline(pts, {color: css("--accent"), weight: 3, opacity: 0}).addTo(J.layers)});
    }
    const keys = [...new Set(all.map(s => s.pk))];
    keys.forEach(pk => {
      const c = coords(pk);
      J.markers[pk] = L.circleMarker(c, {radius: 5, color: css(isEurope(c) ? "--map-europe" : "--map-america"), weight: 2, fillColor: css("--surface"), fillOpacity: 1})
        .bindTooltip(esc(PL[pk].name) + (PL[pk].approx ? " (approximate)" : ""), {direction: "top"}).addTo(J.layers)
        .on("click", () => { const s = all.filter(s => s.pk === pk); if (s.length) go(s[s.length - 1].k); });
    });
    J.bounds = keys.length ? L.latLngBounds(keys.map(coords)) : L.latLngBounds([[25, -100], [60, 20]]);
    J.map.fitBounds(J.bounds, {padding: [30, 30], maxZoom: 9});
  }
  J.start = Math.floor((birthYear(J.chain[0]) || 1600) - 5);
  J.lanes = [];
  J.chain.forEach(k => { const b = birthYear(k) || 1600; let l = J.lanes.findIndex(end => end < b - 2); if (l < 0) { J.lanes.push(0); l = J.lanes.length - 1; } J.lanes[l] = endYear(k) || b + 60; P[k]._lane = l; });
  const regs = new Set(["world"]); J.chain.forEach(k => (P[k].regions || []).forEach(r => regs.add(r)));
  J.hist = H.filter(h => h.regions.some(r => regs.has(r)) && !h.near || (h.people || []).some(x => J.chain.includes(x)) || h.near && J.chain.some(k => (P[k].ev || []).some(e => e.pk && new RegExp(h.near).test(e.pk) && e.y >= h.y - 30 && e.y <= (h.y2 || h.y) + 30)));
  J.y0 = J.start < Y0 ? Math.floor((J.start - 10) / 10) * 10 : Math.max(Y0, J.start - 10);
  J.y1 = Math.min(Y1, new Date().getFullYear() + 5);
  $("#tl")?.setAttribute("aria-valuemin", String(J.y0));
  J.year = J.start; J.region = null;
  drawTimeline();
}
const tlX = y => 14 + (y - J.y0) / (J.y1 - J.y0) * (J.W - 28);
const tlYear = x => Math.round(J.y0 + (x - 14) / (J.W - 28) * (J.y1 - J.y0));
const colorFor = k => {
  const b = (P[k]?.ev || []).find(e => /Born|Christened|Baptized/.test(e.t) && e.pk);
  const pk = b ? b.pk : (P[k]?.bpk || "");
  const br = pk ? regionKey(pk) : null;
  return css(br || "--c-un");
};
function regionKey(place) {
  if (!place) return null;
  const hit = COUNTRY_MATCH.find(([re]) => re.test(place));
  return hit ? hit[1] : null;
}
function drawTimeline() {
  const svg = $("#tl"), NS = "http://www.w3.org/2000/svg";
  const r = svg.getBoundingClientRect(); J.W = r.width || 800; const HT = J.HT = r.height || 160;
  svg.setAttribute("viewBox", `0 0 ${J.W} ${HT}`); svg.innerHTML = "";
  const el = (t, a, p = svg) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); p.appendChild(e); return e; };
  const laneTop = 34, laneH = Math.min(32, (HT - laneTop - 24) / Math.max(1, J.lanes.length));
  const step = (J.y1 - J.y0) > 300 ? 50 : 25;
  for (let y = Math.ceil(J.y0 / step) * step; y <= J.y1; y += step) {
    el("line", {x1: tlX(y), x2: tlX(y), y1: laneTop - 4, y2: HT - 22, stroke: css("--line")});
    el("text", {x: tlX(y), y: HT - 5, "text-anchor": "middle", "font-size": 14, fill: css("--muted")}).textContent = y;
  }
  J.hist.forEach((h, i) => {
    const x = tlX(h.y), w = h.y2 ? Math.max(3, tlX(h.y2) - x) : 3;
    const g = el("g", {});
    el("rect", {x, y: 6 + (i % 2) * 11, width: w, height: 8, rx: 2, fill: css("--history"), opacity: .55}, g);
    g.addEventListener("pointerenter", ev => tip(ev, `<b>${esc(h.title)}</b> ${h.y}${h.y2 ? "–" + h.y2 : ""}<br>${esc(h.text)}`));
    g.addEventListener("pointerleave", () => tip());
  });
  J.chain.forEach(k => {
    const b = birthYear(k) || 1600, x = tlX(b), x2 = tlX(endYear(k) || b + 60), y = laneTop + P[k]._lane * laneH;
    const g = el("g", {class: "life" + (J.sel === k ? " sel" : ""), "data-id": k});
    el("rect", {x, y, width: Math.max(4, x2 - x), height: laneH - 6, rx: 3, fill: colorFor(k), "stroke-dasharray": P[k].dy ? "" : "3 2"}, g);
    el("text", {x: x + 6, y: y + (laneH - 6) / 2 + 1, "font-size": 14, fill: inkOn(colorFor(k)), "dominant-baseline": "middle", "pointer-events": "none"}, g).textContent = (x2 - x) > P[k].n.split(" ")[0].length * 8 + 12 ? P[k].n.split(" ")[0] : "";
    g.addEventListener("pointerdown", ev => { ev.stopPropagation(); go(k); });
    g.addEventListener("pointerenter", ev => tip(ev, `<b>${esc(P[k].n)}</b><br>${esc(yearsOf(k))}`));
    g.addEventListener("pointerleave", () => tip());
  });
  const head = el("g", {id: "head", "pointer-events": "none"});
  el("line", {x1: 0, x2: 0, y1: 2, y2: HT - 20, stroke: css("--ink"), "stroke-width": 2}, head);
  el("circle", {cx: 0, cy: 4, r: 5, fill: css("--ink")}, head);
  const used = new Set(J.chain.map(k => colorFor(k)));
  $("#tllegend").innerHTML = COUNTRIES.map(([v, t]) => [v, v === "--c-un" ? "Birthplace unknown" : "Born in " + t])
    .filter(([v]) => used.has(css(v))).map(([v, t]) => `<span><i style="background:var(${v})"></i>${esc(t)}</span>`).join("") + '<span><i style="background:var(--history)"></i>History</span>';
  setYear(J.year, true);
}
function focusFor(y) { let f = J.chain[0]; J.chain.forEach(k => { if ((birthYear(k) || 9999) + 22 <= y) f = k; }); return f; }
function setYear(y, quiet) {
  J.year = Math.max(J.y0, Math.min(J.y1, y));
  $("#yearbig").textContent = Math.floor(J.year);
  $("#tl").setAttribute("aria-valuenow", Math.floor(J.year));
  const h = $("#head"); if (h) h.setAttribute("transform", `translate(${tlX(J.year)},0)`);
  J.segs.forEach(s => s.line.setStyle({opacity: s.y <= J.year + 0.01 ? .9 : 0}));
  const done = J.route.filter(s => s.y <= J.year + 0.01), cur = done[done.length - 1];
  if (J.map) {
    if (cur) {
      J.here.setLatLng(coords(cur.pk)).addTo(J.map);
      const reg = isEurope(coords(cur.pk)) ? "eu" : "am";
      if (J.playing && reg !== J.region) {
        J.region = reg;
        const pts = J.route.map(s => coords(s.pk)).filter(c => isEurope(c) === (reg === "eu"));
        J.map.flyToBounds(L.latLngBounds(pts), {padding: [40, 40], duration: 1.6, maxZoom: 8});
      }
    } else J.map.removeLayer(J.here);
  }
  if (!J.pinned && !quiet) { const f = focusFor(J.year); if (f !== J.sel) select(f, false); }
}
function togglePlay() {
  if (J.playing) return stop();
  if (J.year >= (endYear(J.chain[J.chain.length - 1]) || J.y1) - 1) setYear(J.start);
  J.pinned = false; J.region = null; $("#play").textContent = "Pause";
  let last = performance.now();
  const span = (J.y1 - J.start), speed = Math.max(6, span / 35);
  const tick = now => { const dt = (now - last) / 1000; last = now; setYear(J.year + dt * speed); if (J.year >= J.y1 - 1) return stop(); J.playing = requestAnimationFrame(tick); };
  J.playing = requestAnimationFrame(tick);
}
function stop() { if (J.playing) cancelAnimationFrame(J.playing); J.playing = null; const b = $("#play"); if (b) b.textContent = "Play the journey"; }
const go = k => { location.hash = "#/map/" + k; };
// Pins for every ancestor of one person, one pin per place, at their birthplace (or earliest place on the map).
function homeOf(k) {
  const ev = (P[k].ev || []).filter(e => coords(e.pk));
  const b = ev.find(e => /Born|Christened|Baptized/.test(e.t)) || [...ev].sort((a, c) => (a.y || 9999) - (c.y || 9999))[0];
  if (b) return b.pk;
  if (P[k]?.bpk && coords(P[k].bpk)) return P[k].bpk;
  if (P[k]?.dpk && coords(P[k].dpk)) return P[k].dpk;
  return null;
}
function drawAll(fly) {
  J.all.clearLayers();
  const note = $("#allnote");
  if (!J.allMode) { note.hidden = true; return; }
  const roots = J.allMode === "me" ? activeRoots() : [J.sel];
  const rootSet = new Set(roots);
  const anc = [...new Set(roots.flatMap(r => Object.keys(upMap(r))))].filter(k => !rootSet.has(k) && known(k));
  const by = {}; let unmapped = 0;
  anc.forEach(k => { const pk = homeOf(k); if (pk) (by[pk] ||= []).push(k); else unmapped++; });
  Object.entries(by).forEach(([pk, ks]) => {
    ks.sort((a, b) => (birthYear(a) || 0) - (birthYear(b) || 0));
    const names = ks.slice(0, 6).map(k => `${esc(P[k].n)} <small>${esc(yearsOf(k))}</small>`).join("<br>") + (ks.length > 6 ? `<br><small>and ${ks.length - 6} more</small>` : "");
    L.circleMarker(coords(pk), {radius: 4 + 2.2 * Math.sqrt(ks.length), color: css("--surface"), weight: 1.5, fillColor: colorFor(ks[0]), fillOpacity: .85})
      .bindTooltip(`<b>${esc(PL[pk].name)}</b>${PL[pk].approx ? " (approximate)" : ""}<br>${names}`, {direction: "top"})
      .bindPopup(`<b>${esc(PL[pk].name)}</b><br>${ks.map(k => `<a href="#/map/${k}">${esc(P[k].n)}</a> <small>${esc(yearsOf(k))}</small>`).join("<br>")}`, {maxHeight: 260})
      .addTo(J.all);
  });
  const n = Object.keys(by).length;
  const whoCap = J.allMode === "me" ? (s => s[0].toUpperCase() + s.slice(1))(esc(sideWhosePlain())) : esc(P[J.sel].n) + "'s";
  note.hidden = false;
  note.innerHTML = `${whoCap} ${anc.length} known ancestors, at ${n} place${n === 1 ? "" : "s"}, each pinned where they were born or first recorded${unmapped ? `; ${unmapped} have no place on the map yet` : ""}. Larger pins hold more people; colors show the country of birth.`;
  if (fly && n) J.map.flyToBounds(L.latLngBounds(Object.keys(by).map(coords)), {padding: [30, 30], maxZoom: 9, duration: 1});
}
function select(k, fromUser) {
  if (fromUser) { J.pinned = true; stop(); }
  J.sel = k;
  if (J.allMode === "sel") drawAll(false);
  document.querySelectorAll(".life").forEach(g => g.classList.toggle("sel", g.dataset.id === k));
  Object.values(J.markers).forEach(m => m.setRadius(5));
  J.hl.clearLayers();
  const pks = [...new Set((P[k].ev || []).map(e => e.pk).filter(pk => coords(pk)))];
  if (J.map) {
    pks.forEach(pk => {
      if (J.markers[pk]) J.markers[pk].setRadius(8);
      else L.circleMarker(coords(pk), {radius: 7, color: css("--accent"), weight: 2, fillColor: css("--surface"), fillOpacity: 1}).bindTooltip(esc(PL[pk].name), {direction: "top"}).addTo(J.hl);
    });
  }
  if (fromUser) {
    if (J.chain.includes(k) && birthYear(k)) setYear(Math.min(endYear(k) || birthYear(k) + 30, birthYear(k) + 30), true);
    if (J.map && pks.length) J.map.flyToBounds(L.latLngBounds(pks.map(coords)), {padding: [60, 60], maxZoom: 10, duration: 1.2});
  }
  renderPanel(k);
}

// ---------- a person's life and times, shared by the map panel and the person page ----------
function worldOf(k) {
  const p = P[k], by = birthYear(k), end = endYear(k);
  const life = (p.ev || []).filter(e => e.y).map(e => ({...e, kind: "e"}));
  // Where the person was at a given year: the regions of their last placed event before it (or their first).
  const stops = (p.ev || []).filter(e => e.y && e.pk).map(e => ({y: e.y, r: regionsOf(e.pk), pk: e.pk})).filter(s => s.r.length).sort((a, b) => a.y - b.y);
  const whereAt = y => { let s0 = stops[0] || {r: [], pk: ""}; for (const s of stops) if (s.y <= y + 0.5) s0 = s; return s0; };
  const relevant = h => {
    if (h.regions.includes("world") || (h.people || []).includes(k)) return true;
    const from = Math.max(h.y, by), to = Math.min(h.y2 || h.y, end);
    const years = [from, ...stops.map(s => s.y).filter(y => y > from && y <= to)];
    // "near" narrows a local event to people recorded at a matching place at the time.
    const near = h.near ? new RegExp(h.near) : null;
    return years.some(y => { const w = whereAt(y); return near ? near.test(w.pk) : w.r.some(r => h.regions.includes(r)); });
  };
  const hist = by ? H.filter(h => (h.y2 || h.y) >= by && h.y <= end && relevant(h)).map(h => ({y: h.y + .001, kind: "h", h})) : [];
  const items = [...life, ...hist].sort((a, b) => a.y - b.y);
  const undated = (p.ev || []).filter(e => !e.y && (e.tx || e.pl)).map(e => ({...e, kind: "e"}));
  const age = y => (by && y - by >= 1 && (!end || y <= end)) ? ` · age ${Math.floor(y - by)}` : "";
  const li = it => it.kind === "h"
    ? `<li class="h"><div class="when">${it.h.y}${it.h.y2 ? "–" + it.h.y2 : ""}${age(it.h.y)} · in the wider world</div><div class="what">${esc(it.h.title)}</div>${it.h.text ? `<div>${esc(it.h.text)}</div>` : ""}</li>`
    : `<li class="${coords(it.pk) ? "placed" : ""}" data-pk="${esc(it.pk || "")}"><div class="when">${esc(it.d)}${it.age != null ? " · age " + it.age : ""}</div><div class="what">${esc(it.t)}${it.tx ? ": " + esc(it.tx) : ""}</div>${it.pl ? `<div class="where">${esc(it.pl)}</div>` : ""}</li>`;
  return {items, undated, li};
}
const firstName = k => P[k].n.split(" ")[0];
const linkBadgeOf = p => p.link === "probable" ? '<span class="badge" title="The link to the parents rests on a probable identification">probable parents</span>'
  : /hypothesis/.test(p.link || "") ? '<span class="badge" title="The parents shown are a working theory">parents uncertain</span>' : "";

// ---------- person panel beside the map ----------
function renderPanel(k) {
  const p = P[k], panel = $("#panel");
  if (!known(k)) { panel.innerHTML = `<h2>Living relative</h2><p class="intro">This person is living. Their details are shown only to close family.</p>`; return; }
  const i = J.chain.indexOf(k), w = worldOf(k), rel = relLabel(k), first = esc(firstName(k));
  panel.innerHTML = `
    ${i >= 0 ? `<div class="pnav"><button type="button" data-go="${J.chain[i - 1] || ""}" ${i > 0 ? "" : "disabled"}>&lsaquo; Earlier generation</button><button type="button" data-go="${J.chain[i + 1] || ""}" ${i < J.chain.length - 1 ? "" : "disabled"}>Next generation &rsaquo;</button></div>` : ""}
    ${rel ? `<div class="rel">${esc(rel)}</div>` : ""}
    <h2>${esc(p.n)}</h2>
    <div class="dates">${esc(yearsOf(k))}${linkBadgeOf(p)}</div>
    ${p.intro ? `<p class="intro">${esc(p.intro)}</p>` : ""}
    <p><a class="btn" href="#/p/${k}">Open ${first}'s page &rsaquo;</a></p>
    ${w.items.length ? `<h3>${first}'s life and times</h3><p class="hint">Tap an event to see its place on the map.</p><ol class="world">${w.items.map(w.li).join("")}</ol>` : ""}
    <p class="foot">${D.site?.history_footer ? esc(D.site.history_footer) + " " : ""}Places marked approximate are shown at the nearest town or commune.</p>`;
  panel.scrollTop = 0;
}

// ---------- person page: the story first, then family, life, records and the research notes ----------
const recCard = k => {
  const r = IMG[k], who = [...new Set(r.people.filter(known).map(nameOf))];
  const names = who.slice(0, 3).join(", ") + (who.length > 3 ? ` and ${who.length - 3} more` : "");
  const lensTag = r.lens ? `<em class="reclens">Deciphered · ${esc(r.lens.lang || "Manuscript")}</em>` : "";
  return `<button class="rec" type="button" data-img="${k}"><img loading="lazy" src="${esc(r.th)}" alt=""><div>${lensTag}<b>${esc(r.title || r.cite.split(",").slice(0, 2).join(","))}</b><span>${esc(names)}</span></div></button>`;
};
// A citation as HTML: saved files the site may show become links to the image, @I...@ IDs link to relatives, and web addresses become links.
function citeHtml(t) {
  const cleaned = String(t ?? "")
    .replace(/\s*\((?:claude-sub-\d+|gemini-[a-z0-9-]+)\)/gi, "")
    .replace(/\b(?:claude-sub-\d+|gemini-[a-z0-9-]+)\b/gi, "")
    .replace(/`?@F\d+@`?/g, "family record");
  const tokenRe = /(https?:\/\/[^\s)<>"']+|sources\/[^ ;),<>"']+|`?@I(\d+)@`?)/g;
  let out = "", pos = 0, m;
  while ((m = tokenRe.exec(cleaned)) !== null) {
    const before = cleaned.slice(pos, m.index);
    out += esc(before);
    const tok = m[1];
    if (m[2]) {
      const pid = "I" + m[2];
      if (P && known(pid)) {
        const nm = P[pid].n;
        const after = cleaned.slice(m.index + tok.length);
        // If the ancestor's name immediately precedes or follows (@I54@), avoid repeating the full name twice.
        const nameBefore = before.trimEnd().endsWith(nm) || (before.trimEnd().endsWith("(") && before.trimEnd().slice(0, -1).trimEnd().endsWith(nm));
        const nameAfter = after.trimStart().startsWith(nm);
        out += `<a href="#/p/${pid}">${esc(nameBefore || nameAfter ? "profile" : nm)}</a>`;
      } else if (P?.[pid]?.lv) {
        out += "living relative";
      }
    } else if (/^https?:\/\//i.test(tok)) {
      const v = tok.replace(/[.,;:]+$/, "");
      out += `<a href="${esc(safeHref(v))}" target="_blank" rel="noopener">${esc(v)}</a>${esc(tok.slice(v.length))}`;
    } else {
      const base = tok.replace(/[.,;]+$/, "");
      const trail = tok.slice(base.length);
      const key = FILEKEY[base] || FILEKEY[base.split("/").pop()];
      out += (key ? `<button type="button" class="linkbtn" data-img="${esc(key)}">${esc(base)}</button>` : esc(base)) + esc(trail);
    }
    pos = m.index + tok.length;
  }
  out += esc(cleaned.slice(pos));
  return out;
}
function researchNotes(k) {
  const p = P[k];
  const notes = (p.ev || []).filter(e => e.ev || (e.src || []).length || (e.nt || []).length).map(e => {
    const lab = evLabel(e.ev);
    return `<div class="note"><b>${esc(e.t)}${e.d ? ", " + esc(e.d) : ""}</b> ${lab ? evBadge(lab) : ""}${e.ev ? `<div class="nt">${esc(e.ev)}</div>` : ""}${(e.nt || []).map(n => `<div class="nt">${citeHtml(n)}</div>`).join("")}${(e.src || []).map(c => `<div class="src">${citeHtml(c)}</div>`).join("")}</div>`;
  }).join("") + (p.notes || []).filter(n => !/^Parents:/.test(n)).map(n => `<div class="note nt">${citeHtml(n)}</div>`).join("");
  const pnote = (p.notes || []).find(n => /^Parents:/.test(n));
  const pgrade = pnote ? `<div class="parentgrade">${evBadge(pnote.match(/^Parents: (established)/) ? ["Parents shown by the records", "green", 1] : /^Parents: probable/.test(pnote) ? ["Parents probably right", "amber", 1] : ["Parents a theory", "amber", 0])}<div class="nt">${citeHtml(pnote)}</div></div>` : "";
  return `<details class="notes"><summary>Research notes: how we know</summary>
      <p class="hint">Each fact with its sources, and how sure the research is of it.</p>
      <details class="evhelp"><summary>What the colored dots mean</summary><div class="evkey">${EV_LABELS.map(l => evBadge(l)).join("")}</div></details>${pgrade}
      ${notes || '<p class="note">No research notes are shown for this person.</p>'}</details>`;
}
function portraitInfoOf(k) {
  const po = P?.[k]?.portrait;
  if (po && po.key && IMG?.[po.key]) return {key: po.key, im: IMG[po.key], pos: po.pos || "center 20%"};
  const pk = (P?.[k]?.img || []).find(ik => IMG?.[ik]?.group === "Family photographs");
  return pk ? {key: pk, im: IMG[pk], pos: "center 20%"} : null;
}
function personCardHtml(x, kind) {
  if (!known(x)) return `<div class="card lv"><div class="k">${esc(kind)}</div><div class="nm">Living relative</div></div>`;
  const po = portraitInfoOf(x);
  if (!po) return `<a class="card" href="#/p/${x}"><div class="k">${esc(kind)}</div><div class="nm">${esc(P[x].n)}</div><div class="yr">${esc(yearsOf(x))}</div></a>`;
  return `<a class="card with-pic" href="#/p/${x}"><img class="cardpic" loading="lazy" src="${esc(po.im.th)}" alt="" style="object-position:${esc(po.pos)}"><div><div class="k">${esc(kind)}</div><div class="nm">${esc(P[x].n)}</div><div class="yr">${esc(yearsOf(x))}</div></div></a>`;
}
function personMemoriesHtml(k, first) {
  const list = D?.memories?.[k] || [];
  if (!list.length) return "";
  return `<section aria-label="What the family remembers about ${first}"><h2>What the family remembers</h2>
    <div class="pmemories">${list.map(m => `<article class="pmemcard">
      <div class="pmemhead"><span class="pmemwho">Shared by ${esc(m.who)}</span><span class="pmemdate">${esc(m.date || "")}</span></div>
      ${m.prompt ? `<p class="pmemprompt">${esc(m.prompt)}</p>` : ""}
      ${m.message ? `<p class="pmembody">${esc(m.message)}</p>` : ""}
      ${(m.img || m.doc || m.audio) ? `<div class="pmemmedia">
        ${m.img ? `<a href="${esc(safeHref(m.img))}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(safeHref(m.img))}" alt="Shared family photograph"></a>` : ""}
        ${m.doc ? `<a class="btn ghost" href="${esc(safeHref(m.doc))}" target="_blank" rel="noopener">Open shared document</a>` : ""}
        ${m.audio ? `<div class="pmemaudio"><audio controls preload="metadata" src="${esc(safeHref(m.audio))}">${m.audio_type ? `<source src="${esc(safeHref(m.audio))}" type="${esc(m.audio_type)}">` : ""}</audio><a class="hint" href="${esc(safeHref(m.audio))}" download style="font-size:.82rem">Download audio</a></div>` : ""}
      </div>` : ""}
    </article>`).join("")}</div></section>`;
}
function showPerson(k) {
  current = "person"; stop();
  stopActiveVoice();
  const p = P[k], view = $("#view"), back = `<button class="back" type="button" data-back>&lsaquo; Back</button>`;
  if (!known(k)) { view.innerHTML = `<article class="person">${back}<header class="phead"><h1>Living relative</h1><p class="intro">This person is living. Their details are shown only to close family.</p></header></article>`; return; }
  const w = worldOf(k), rel = relLabel(k), first = esc(firstName(k));
  const imgs = [...new Set(p.img || [])].filter(x => IMG[x]).sort((a, b) => (IMG[a].yr || 9999) - (IMG[b].yr || 9999));
  const po = portraitInfoOf(k);
  const pars = parentsOf(k).map(x => personCardHtml(x, word(P[x]?.sx, "Father", "Mother", "Parent")));
  const sps = spousesOf(k).map(x => personCardHtml(x, word(P[x]?.sx, "Husband", "Wife", "Spouse")));
  const sibs = siblingsOf(k).map(x => personCardHtml(x, word(P[x]?.sx, "Brother", "Sister", "Sibling")));
  const kids = childrenOf(k).map(x => personCardHtml(x, word(P[x]?.sx, "Son", "Daughter", "Child")));
  const famGroups = [
    [pars.length && sps.length ? "Parents and spouse" : pars.length ? "Parents" : "Spouse", [...pars, ...sps]],
    ["Brothers and sisters", sibs],
    ["Children", kids],
  ].filter(([, arr]) => arr.length).map(([hd, arr]) => `<div class="famgroup"><h3>${hd}</h3><div class="cards">${arr.join("")}</div></div>`);
  const onMap = (p.ev || []).some(e => coords(e.pk));
  const tangled = personTangledInfo(k);
  const relBtnLabel = tangled && tangled.dm && tangled.dm.desc === ME.anchor
    ? (viewYou() ? `See all ${tangled.dm.total} lines to you` : `See all ${tangled.dm.total} lines to ${esc(viewName())}`)
    : (viewYou() ? "How you are related" : `How ${esc(viewName())} is related`);
  const relBtn = rel && k !== ME.anchor && known(ME.anchor) ? `<a class="btn ghost" href="#/related/${ME.anchor}/${k}">${relBtnLabel}</a>` : "";
  const shareText = `${p.n}${yearsOf(k) ? " (" + yearsOf(k) + ")" : ""}${p.intro ? ": " + p.intro : ""}`;
  const shareBtn = `<button class="btn ghost" type="button" data-share="#/p/${k}" data-sharetitle="${esc(p.n)}" data-sharetext="${esc(shareText)}">Share</button>`;

  const featLinks = [
    ...personStories(k).slice(0, 3).map(st => ({href: `#/story/${encodeURIComponent(st.slug)}`, kind: "Story chapter", title: st.title})),
    ...personVoyages(k).slice(0, 2).map(v => ({href: `#/voyages/${encodeURIComponent(v.slug)}`, kind: "Across the Atlantic", title: v.ship ? `Voyage of the ${v.ship}` : (v.title || "Ocean crossing")})),
    ...personNeighborhoods(k).slice(0, 3).map(h => ({href: `#/neighborhoods/${encodeURIComponent(h.slug)}/${h.stopIdx}`, kind: "Old neighborhood walk", title: h.short})),
    ...personCuriosities(k).slice(0, 2).map(c => ({href: `#/curiosities/${encodeURIComponent(c.slug)}`, kind: "1-minute archive scene", title: c.short || c.title})),
    ...personVillages(k).slice(0, 2).map(v => ({href: `#/villages/${encodeURIComponent(v.slug)}`, kind: "Ancestral villages", title: `${v.short} cluster`})),
    ...personPlats(k).slice(0, 2).map(pl => ({href: `#/plats/${encodeURIComponent(pl.slug)}`, kind: "Frontier survey plat", title: pl.short || pl.title})),
    ...(buildAllService().some(x => x.person === k) ? [{href: `#/service/${k}`, kind: "Military service", title: `${firstName(k)}'s wartime record`}] : []),
  ];

  view.innerHTML = `<article class="person">${back}
    <header class="phead">
      <div class="pheadtop">
        ${po ? `<button type="button" class="pportrait" data-img="${esc(po.key)}" aria-label="View portrait of ${esc(p.n)}"><img src="${esc(po.im.th)}" alt="${esc(p.n)}" style="object-position:${esc(po.pos)}"></button>` : ""}
        <div class="pheadmain">
          ${rel ? `<div class="rel">${esc(rel)}</div>` : ""}
          <h1>${esc(p.n)}</h1>
          <div class="dates">${esc(yearsOf(k))}${linkBadgeOf(p)}</div>
          ${p.intro ? `<p class="intro">${esc(p.intro)}</p>` : ""}
        </div>
      </div>
      <div class="actions">
        ${ME.email ? `<button class="btn" type="button" data-add>Add a memory or photo</button>` : ""}
        <a class="btn ghost" href="#/kin/${k}">${first}'s family tree</a>
        ${onMap ? `<a class="btn ghost" href="#/map/${k}">See on map</a>` : ""}
        ${relBtn}
        ${shareBtn}
        <button class="btn ghost" type="button" data-print>Print</button>
      </div>
      ${personTangledHtml(k, tangled)}
      ${personSignaturesHtml(k, first)}
    </header>
    ${personMemoriesHtml(k, first)}
    ${(p.story || []).length ? `<section><h2>${first}'s story</h2><div class="bio">${p.story.map(x => `<h4>${esc(x.head)}</h4>${x.html}`).join("")}</div></section>` : ""}
    ${featLinks.length ? `<section class="pfeatsec"><h2>Featured in</h2><div class="pfeatured">${featLinks.map(f => `<a class="pfeatcard" href="${esc(f.href)}"><small>${esc(f.kind)}</small><b>${esc(f.title)}</b></a>`).join("")}</div></section>` : ""}
    ${famGroups.length ? `<section><h2>Family</h2>${famGroups.join("")}</section>` : ""}
    ${w.items.length ? `<section><h2>Life and times</h2><p class="hint">What the records show of ${first}'s life, with what was happening around ${p.sx === "F" ? "her" : p.sx === "M" ? "him" : "them"}.</p><ol class="world">${w.items.map(w.li).join("")}</ol></section>` : ""}
    ${w.undated.length ? `<section><h2>Also recorded</h2><ol class="world">${w.undated.map(w.li).join("")}</ol></section>` : ""}
    ${imgs.length ? `<section><h2>Records you can see</h2><p class="hint">Tap a record to look at it closely.</p><div class="grid">${imgs.map(recCard).join("")}</div></section>` : ""}
    ${contribForm(k)}
    ${researchNotes(k)}
    ${D.site?.history_footer ? `<p class="foot">${esc(D.site.history_footer)}</p>` : ""}
  </article>`;
  viewRel(view);
  wireContribForms(view);
}
// ---------- evidence labels (site-src/README.md, "Evidence labels") ----------
const EV_LABELS = [["Seen in the original record", "green", 1], ["Stated in a later record", "green", 0], ["From an index", "blue", 0],
  ["From a published history", "grey", 0], ["Worked out from a record", "grey", 1], ["Probably right", "amber", 1],
  ["A lead, not yet checked", "amber", 0], ["Family memory", "purple", 1], ["Records disagree", "red", 0],
  ["From family research tree", "purple", 0]];
function evLabel(ev) {
  const m = /^Evidence:\s*([^.]+)/.exec(ev || ""); if (!m) return null;
  const v = m[1].toLowerCase();
  const i = v.startsWith("direct, original") ? 0 : v.startsWith("direct, informant") || v.startsWith("direct") ? 1 : v.startsWith("index") ? 2
    : v.startsWith("secondary") ? 3 : v.startsWith("derived") ? 4 : v.startsWith("inferred, probable") ? 5
    : v.startsWith("attributed") ? 9
    : v.startsWith("inferred") || v.startsWith("lead") || v.startsWith("source not recorded") ? 6 : v.startsWith("family") ? 7 : v.startsWith("conflict") ? 8 : -1;
  return i < 0 ? null : EV_LABELS[i];
}
const evBadge = ([t, c, solid]) => `<span class="ev ${c}${solid ? " solid" : ""}"><i></i>${esc(t)}</span>`;

// ---------- contributions & 1-tap voice memory recording ----------
let ACTIVE_REC = null;
function revokeVoiceUrl(f) {
  if (f && f._voiceUrl) {
    try { URL.revokeObjectURL(f._voiceUrl); } catch (e) {}
    f._voiceUrl = null;
  }
}
function stopActiveVoice() {
  if (!ACTIVE_REC) return Promise.resolve();
  const cur = ACTIVE_REC;
  ACTIVE_REC = null;
  clearInterval(cur.timer);
  try {
    if (cur.rec && cur.rec.state !== "inactive") {
      cur.rec.stop();
      return cur.donePromise || Promise.resolve();
    }
  } catch (e) {}
  try { (cur.stream?.getTracks() || []).forEach(tr => tr.stop()); } catch (e) {}
  cur.resolveDone?.();
  return Promise.resolve();
}
function hasUnsentContrib(root = document) {
  for (const f of root.querySelectorAll("form.contrib")) {
    if (f._voiceBlob && f._voiceBlob.size > 0) return true;
    if (ACTIVE_REC && ACTIVE_REC.form === f) return true;
    const msg = ($("textarea[name=message]", f)?.value || "").trim();
    if (msg.length > 0) return true;
  }
  return false;
}
function voiceRecorderHtml(uid) {
  const canRec = typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
  return `<div class="voicebox" data-voicebox>
    <div class="voicerow">
      ${canRec ? `<button type="button" class="voicebtn" data-vtoggle><i class="voicedot"></i><span>Record a voice memory</span></button><span class="voicetime" data-vtime hidden>0:00</span>` : ""}
      <label class="hint" style="margin:0;cursor:pointer">${canRec ? "Or attach an audio file: " : "Attach a voice memo: "}<input type="file" name="audio" accept="audio/*" style="max-width:220px"></label>
    </div>
    <div class="voiceprev" data-vprev hidden>
      <audio controls data-vaudio></audio>
      <button type="button" class="btn ghost" data-vclear style="min-height:36px;padding:4px 12px;font-size:.86rem">Clear recording</button>
    </div>
    <p class="hint" style="margin:6px 0 0">Easier than typing: press record and talk for a minute or two about what you remember.</p>
  </div>`;
}
function contribForm(k, promptText = "", compact = false) {
  if (!ME.email || !known(k)) return "";
  const first = esc(firstName(k));
  const uid = `c-${k}-${Math.random().toString(36).slice(2, 7)}`;
  return `<form class="contrib" id="${compact ? uid : "add"}" data-person="${k}" data-prompt="${esc(promptText)}">
    ${compact ? "" : `<h2>Do you know something about ${first}?</h2>
    <p class="msg">A memory, a voice story, a correction, or a photo: it goes to ${esc(OWNER)}, who can share it on ${first}'s page with your name.</p>`}
    ${voiceRecorderHtml(uid)}
    <label for="msg-${uid}">${promptText ? "Write your memory (optional if you recorded voice above)" : "What you remember or know (optional if you recorded voice above)"}</label>
    <textarea id="msg-${uid}" name="message" rows="${compact ? 3 : 4}" maxlength="5000"></textarea>
    <label for="file-${uid}">A photo or document, if you have one</label>
    <input id="file-${uid}" type="file" name="photo" accept="image/*,application/pdf">
    <div><button class="btn" type="submit">Send to ${esc(OWNER)}</button> <span class="msg" data-out role="status"></span></div></form>`;
}
function wireContribForms(root = document) {
  root.querySelectorAll("form.contrib").forEach(f => {
    if (f._wired) return;
    f._wired = true;
    const box = f.querySelector("[data-voicebox]");
    if (!box) return;
    const btn = box.querySelector("[data-vtoggle]"), tmEl = box.querySelector("[data-vtime]");
    const prev = box.querySelector("[data-vprev]"), aud = box.querySelector("[data-vaudio]"), clr = box.querySelector("[data-vclear]");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      if (ACTIVE_REC && ACTIVE_REC.form === f) {
        await stopActiveVoice();
        return;
      }
      await stopActiveVoice();
      try {
        const stream = await navigator.mediaDevices.getUserMedia({audio: true});
        if (!f.isConnected) {
          (stream.getTracks() || []).forEach(tr => tr.stop());
          return;
        }
        const mime = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm", "audio/ogg"].find(m => MediaRecorder.isTypeSupported?.(m)) || "";
        const rec = mime ? new MediaRecorder(stream, {mimeType: mime}) : new MediaRecorder(stream);
        const chunks = [];
        let secs = 0;
        let resolveDone;
        const donePromise = new Promise(res => { resolveDone = res; });
        btn.classList.add("rec");
        btn.querySelector("span").textContent = "Stop recording";
        tmEl.hidden = false;
        tmEl.textContent = "0:00";
        const timer = setInterval(() => {
          secs++;
          tmEl.textContent = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
          if (secs >= 300) stopActiveVoice();
        }, 1000);
        ACTIVE_REC = {form: f, rec, stream, timer, donePromise, resolveDone};
        rec.ondataavailable = e => { if (e.data && e.data.size > 0) chunks.push(e.data); };
        rec.onerror = () => {
          try { (stream.getTracks() || []).forEach(tr => tr.stop()); } catch (e) {}
          clearInterval(timer);
          resolveDone();
        };
        rec.onstop = () => {
          btn.classList.remove("rec");
          btn.querySelector("span").textContent = "Record again";
          tmEl.hidden = true;
          try { (stream.getTracks() || []).forEach(tr => tr.stop()); } catch (e) {}
          clearInterval(timer);
          if (chunks.length) {
            const actualType = (rec.mimeType || mime || "audio/webm").split(";")[0];
            const ext = actualType.includes("mp4") || actualType.includes("aac") ? "m4a" : actualType.includes("ogg") ? "ogg" : "webm";
            const blob = new Blob(chunks, {type: actualType});
            revokeVoiceUrl(f);
            f._voiceBlob = blob;
            f._voiceName = `voice-memory.${ext}`;
            f._voiceUrl = URL.createObjectURL(blob);
            if (aud) aud.src = f._voiceUrl;
            if (prev) prev.hidden = false;
          }
          resolveDone();
        };
        rec.start(1000);
      } catch (err) {
        const out = $("[data-out]", f);
        if (out) out.textContent = "Microphone access was not granted; you can type below or attach an audio file.";
      }
    });
    clr?.addEventListener("click", () => {
      revokeVoiceUrl(f);
      f._voiceBlob = null;
      f._voiceName = null;
      if (aud) aud.removeAttribute("src");
      if (prev) prev.hidden = true;
      btn.querySelector("span").textContent = "Record a voice memory";
    });
  });
}
document.addEventListener("submit", async ev => {
  const f = ev.target.closest("form.contrib"); if (!f) return;
  ev.preventDefault();
  if (ACTIVE_REC && ACTIVE_REC.form === f) await stopActiveVoice();
  const out = $("[data-out]", f), btn = $("button[type=submit]", f), fd = new FormData(f);
  fd.append("person", f.dataset.person);
  if (f.dataset.prompt) fd.append("prompt", f.dataset.prompt);
  if (f._voiceBlob) fd.set("audio", f._voiceBlob, f._voiceName || "voice-memory.webm");
  const msg = (fd.get("message") || "").toString().trim();
  const audFile = fd.get("audio");
  const hasAudio = (f._voiceBlob && f._voiceBlob.size > 0) || (audFile && audFile.size > 0);
  if (!msg && !hasAudio) { out.textContent = "Please write a note or record a voice memory first."; return; }
  const file = fd.get("photo");
  if ((file && file.size > 15 * 1024 * 1024) || (audFile && audFile.size > 15 * 1024 * 1024)) {
    out.textContent = "That file or recording is over 15 MB; please send a shorter or smaller one.";
    return;
  }
  btn.disabled = true; out.textContent = "Sending…";
  try {
    const r = await fetch("api/contribute", {method: "POST", body: fd});
    if (!r.ok) throw new Error((await r.text()) || r.status);
    f.reset();
    revokeVoiceUrl(f);
    f._voiceBlob = null;
    const prev = f.querySelector("[data-vprev]");
    if (prev) prev.hidden = true;
    const vbtnSpan = f.querySelector("[data-vtoggle] span");
    if (vbtnSpan) vbtnSpan.textContent = "Record a voice memory";
    out.textContent = `Thank you! ${OWNER} now has your memory.`;
    f.dispatchEvent(new CustomEvent("memory-sent", {bubbles: true}));
  } catch (e) { out.textContent = "That did not go through: " + e.message; }
  btn.disabled = false;
});

function tip(ev, html) {
  const t = $("#tip");
  if (!html) { t.style.display = "none"; return; }
  t.innerHTML = html; t.style.display = "block";
  t.style.left = Math.min(ev.clientX + 12, innerWidth - 290) + "px"; t.style.top = Math.max(8, ev.clientY - 70) + "px";
}

// ---------- family tree (fan chart) ----------
let treeLegend = "";
// The fan's centre, and the trail of centres from the reader (or the site's root) to it, shown as breadcrumbs.
// The centre is in the address (#/tree/<id>); the trail is rebuilt from the tree when the page is reloaded.
const FAN = {centre: null, trail: [], pick: null, paths: {}, ctl: null};
function endTree() {
  FAN.paths = {};
  FAN.ctl?.destroy?.();
  FAN.ctl = null;
}
const crumbName = k => sideInfo()?.both === k && SIDE === "both" ? "Both sides" : k === ME.anchor ? youName() : nameOf(k);
function fanTrail(k) {
  const t = FAN.trail, n = FAN.pick;
  FAN.pick = null;
  // Centred from a slice of the chart: the trail goes on through the people between the old centre and that slice,
  // so a person reached by two lines (pedigree collapse) keeps the line the reader followed.
  if (n && n.k === k && t[t.length - 1] === FAN.centre) { const up = []; for (let x = n; x.up; x = x.up) up.unshift(x.k); return (FAN.trail = [...t, ...up]); }
  const i = t.indexOf(k);
  if (i >= 0) return (FAN.trail = t.slice(0, i + 1));
  if (t.length && parentsOf(t[t.length - 1]).includes(k)) return (FAN.trail = [...t, k]);
  const si = sideInfo(), bases = [ME.anchor, ...spousesOf(ME.anchor), ...(si?.both ? [si.both] : []), D.root].filter(Boolean);
  for (const base of bases) {
    if (k === base) return (FAN.trail = [k]);
    const {prev} = upPrev(base);
    if (k in prev) { const out = [k]; while (out[0] !== base) out.unshift(prev[out[0]]); return (FAN.trail = out); }
  }
  return (FAN.trail = [k]);
}
function fanCrumbs() {
  let t = FAN.trail;
  const si = sideInfo(), bases = new Set([ME.anchor, ...spousesOf(ME.anchor), ...(si?.both ? [si.both] : []), D.root].filter(Boolean));
  if (!bases.has(t[0])) t = [ME.anchor, ...t];
  if (t.length < 2) return "";
  const long = t.length > 6;
  const items = t.map((k, i) => `<li${long && i > 0 && i < t.length - 4 ? ' class="far"' : ""}>${i === t.length - 1
    ? `<span aria-current="page">${esc(crumbName(k))}</span>` : `<a href="#/tree/${k}">${esc(crumbName(k))}</a>`}</li>`);
  if (long) items.splice(1, 0, `<li class="gap"><button type="button" data-crumbs aria-label="Show all ${t.length} people on the way">&hellip;</button></li>`);
  return `<nav class="crumbs" aria-label="The line from ${esc(crumbName(t[0]))} to the center of the chart"><ol>${items.join("")}</ol></nav>`;
}
function showTree(root) {
  current = "tree"; stop();
  syncSideFromPerson(root);
  fanTrail(root); FAN.centre = root;
  const touch = typeof matchMedia === "function" && (matchMedia("(pointer: coarse)").matches || innerWidth <= 900);
  const centerHow = touch ? 'Choose "Center the fan here" to put that person in the middle.' : 'Double-click a name, or choose "Center the fan here", to put that person in the middle.';
  const atBase = [ME.anchor, ...spousesOf(ME.anchor), sideInfo()?.both].includes(root);
  treeLegend = `<div class="fanlegend"><b>Color: where each person was born</b>${countryKey()}<span><i style="border:1.5px dashed var(--ink);background:none"></i>Probable parents</span><span><i style="border:1.5px dotted var(--ink);background:none"></i>Parents a theory</span></div>`;
  $("#view").innerHTML = `<div class="treeview"><div class="treebar">${sideSwitchHtml(true)}${treeSwitch("fan", root)}<span class="hint">Tap a name for details. ${centerHow}${FAN.trail.length > 1 || !atBase ? " Tap the center to step back one generation." : ""} Use + and − to zoom, and drag to move.</span>${fanCrumbs()}</div><div class="fanwrap" id="fan"><div class="selcard" id="selcard" hidden></div></div><aside class="panel" id="panel"></aside></div>`;
  J.chain = []; J.map = null; J.line = null;
  drawFan(root);
  renderPanelLite(root);
}
// A person's two parents in fan order: the father first (clockwise), then the mother; a parent of unknown sex takes the free side.
function fanParents(k) {
  const ps = [...new Set(parentsOf(k))], sx = x => P[x]?.sx;
  let fa = ps.find(x => sx(x) === "M") || null, mo = ps.find(x => sx(x) === "F") || null;
  for (const x of ps) if (x !== fa && x !== mo) { if (!fa) fa = x; else if (!mo) mo = x; }
  return [fa, mo];
}
// The longest form of a name that fits a slice: `len` along the text, `ht` across it, the font at most `cap`.
// Two lines (first name over surname) in the inner rings; elsewhere one line, shortened to an initial and surname,
// the surname or the initials; null when nothing would ever be readable.
function fanLabel(nm, first, last, len, ht, cap, stack) {
  const cw = 0.55, fs = Math.min(cap, ht * 0.8);
  if (first === last) {
    if (nm.length * cw * fs <= len) return {fs, lines: [nm]};
    const abbr = first.length > 4 ? first.slice(0, 4) + "." : "";
    return abbr && abbr.length * cw * fs <= len && fs >= 7.5 ? {fs, lines: [abbr]} : null;
  }
  const two = Math.min(cap, ht / 2.3, len / (cw * Math.max(first.length, last.length, 1)));
  const twoOk = two >= Math.min(cap, 8);
  if (stack && twoOk) return {fs: two, lines: [first, last]};
  const fit = [nm, `${first[0]}. ${last}`].find(x => x.length * cw * fs <= len);
  if (fit) return {fs, lines: [fit]};
  if (twoOk) return {fs: two, lines: [first, last]};
  if (last.length * cw * fs <= len) return {fs, lines: [last]};
  const ini = (first[0] || "") + (last[0] || "");
  const f2 = Math.min(fs, len / (cw * Math.max(ini.length, 1)));
  return f2 >= 0.4 ? {fs: f2, lines: [ini]} : null;
}
function drawFan(root) {
  // Every generation the tree has. Each person's slice is shared between their parents by how much is known above
  // each (the number of ends of line, where a person with no known parents counts as one), so the angle goes where
  // the ancestry is known and an unknown parent takes none. In the first four rings each known parent keeps at least
  // a quarter of the slice, so close family stays readable. A person reached by two lines (pedigree collapse) is drawn
  // in each place. The first view frames three to five generations; the reader zooms out for the rest.
  const NS = "http://www.w3.org/2000/svg", wrap = $("#fan");
  const W = {}, busy = new Set();
  const weight = k => {
    if (k in W) return W[k];
    if (busy.has(k)) return 1;   // a loop in the data (someone their own ancestor): count once and stop
    busy.add(k);
    const ps = fanParents(k).filter(Boolean), w = ps.length ? ps.reduce((a, x) => a + weight(x), 0) : 1;
    busy.delete(k);
    return (W[k] = w);
  };
  const onPath = (n, k) => { for (let x = n; x; x = x.up) if (x.k === k) return true; return false; };
  const a0 = Math.PI * 0.75, a1 = Math.PI * 2.25; // 270 degrees, clockwise from lower left to lower right, open at the bottom
  const gens = [[{k: root, s: a0, e: a1, up: null}]];
  const MAX = 12000;   // slices; past this (heavy pedigree collapse) the outer generations are left off
  let total = 0, cut = false;
  for (;;) {
    const g = gens.length, next = [];
    for (const n of gens[g - 1]) {
      const ps = fanParents(n.k).filter(x => x && !onPath(n, x));
      if (!ps.length) continue;
      let f = ps.length === 1 ? 1 : weight(ps[0]) / (weight(ps[0]) + weight(ps[1]));
      if (ps.length === 2) { const m = g <= 4 ? 0.25 : 0.04; f = Math.max(m, Math.min(1 - m, f)); }
      const mid = n.s + (n.e - n.s) * f;
      next.push({k: ps[0], s: n.s, e: ps.length === 1 ? n.e : mid, up: n});
      if (ps.length === 2) next.push({k: ps[1], s: mid, e: n.e, up: n});
    }
    if (!next.length) break;
    if (total + next.length > MAX) { cut = true; break; }
    total += next.length;
    gens.push(next);
  }
  const G = gens.length;   // rings, the centre included
  const ringW = g => g <= 12 ? [0, 70, 75, 75, 70, 65, 60, 55, 52, 50, 48, 46, 44][g] : Math.max(34, 44 - (g - 12) * 1.5);
  const rad = [70]; for (let g = 1; g < G; g++) rad.push(rad[g - 1] + ringW(g));
  const r0 = rad[0], least = r0 + 70 + 75 + 75;
  const side = Math.min(wrap.clientWidth, wrap.clientHeight * 1.16), frame = side < 520 ? 3 : side < 750 ? 4 : 5;
  const R = Math.max(least, rad[G - 1]), R6 = Math.min(R, Math.max(least, rad[Math.min(frame, G - 1)]));
  const cx = 0, cy = 0;
  const svg = document.createElementNS(NS, "svg");
  const full = {x: -R - 20, y: -R - 20, w: 2 * R + 40, h: R * 1.72 + 40}, first = {x: -R6 - 20, y: -R6 - 20, w: 2 * R6 + 40, h: R6 * 1.72 + 40};
  const el = (t, a, p = svg) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); p.appendChild(e); return e; };
  const pt = (r, a) => [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  const times = {};
  gens.forEach(row => row.forEach(n => { times[n.k] = (times[n.k] || 0) + 1; }));
  FAN.paths = {};
  for (let g = 1; g < G; g++) {
    const rIn = rad[g - 1], rOut = rad[g];
    for (const n of gens[g]) {
      const {k, s, e} = n, span = e - s;
      if (span * rOut < 0.02) continue;   // thinner than a hair even at the closest zoom
      const big = span > Math.PI ? 1 : 0;
      const [x1, y1] = pt(rIn, s), [x2, y2] = pt(rOut, s), [x3, y3] = pt(rOut, e), [x4, y4] = pt(rIn, e);
      const d = `M${x1},${y1} L${x2},${y2} A${rOut},${rOut} 0 ${big} 1 ${x3},${y3} L${x4},${y4} A${rIn},${rIn} 0 ${big} 0 ${x1},${y1}Z`;
      const fill = known(k) ? colorFor(k) : css("--c-un");
      const link = P[n.up.k]?.link || "", sw = Math.min(1.5, rOut * span * 0.12);
      const path = el("path", {d, fill, "data-k": k, stroke: css("--surface"), style: `stroke-width:${sw.toFixed(3)}`});
      if (/probable|hypothesis/.test(link)) { path.setAttribute("stroke", css("--ink")); path.setAttribute("stroke-opacity", ".7"); path.setAttribute("stroke-dasharray", /probable/.test(link) ? `${sw * 3.3} ${sw * 2}` : `${sw} ${sw * 2}`); }
      (FAN.paths[k] ||= []).push(path);
      path.addEventListener("click", () => { if (FZ.dragged) return; tip(); fanSelect(k, n); });
      path.addEventListener("dblclick", () => { if (FZ.dragged || !known(k)) return; FAN.pick = n; location.hash = "#/tree/" + k; });
      path.addEventListener("pointerenter", ev => tip(ev, `<b>${esc(nameOf(k))}</b><br>${esc(yearsOf(k))}<br>${esc(relLabel(k))}${/probable/.test(link) ? "<br><i>Probable parent of " + esc(nameOf(n.up.k)) + "</i>" : /hypothesis/.test(link) ? "<br><i>A theory, not yet shown by a record</i>" : ""}${times[k] > 1 ? `<br><i>In ${times[k]} places on this chart: descended from by more than one line</i>` : ""}`));
      path.addEventListener("pointerleave", () => tip());
      if (!known(k)) continue;
      // Labels: along the arc where the slice is wider than it is deep, else along the radius; the font fits the slice.
      const mid = (s + e) / 2, rm = (rIn + rOut) / 2, [tx, ty] = pt(rm, mid);
      const nm = nameOf(k), fn = nm.split(" ")[0], last = P[k]?.sn || nm.split(" ").slice(-1)[0];
      const arcW = rm * Math.min(span, Math.PI) * 0.9, depth = (rOut - rIn) * 0.9, along = arcW >= depth * 1.15;
      const cap0 = g <= 2 ? 22 : g === 3 ? 17 : g === 4 ? 13.5 : g === 5 ? 10.5 : 9.5, cap = along ? Math.max(cap0, Math.min(17, depth / 2.6)) : cap0;
      const lab = fanLabel(nm, fn, last, along ? arcW : depth, along ? depth : arcW, cap, g <= 4);
      if (!lab) continue;
      let deg = mid * 180 / Math.PI;
      if (along) { deg += 90; if (Math.sin(mid) > 0) deg += 180; } else if (Math.cos(mid) < 0) deg += 180;
      const t = el("text", {x: tx, y: ty, "text-anchor": "middle", "dominant-baseline": "middle", "font-size": lab.fs.toFixed(3), "data-fs": lab.fs, transform: `rotate(${deg.toFixed(2)} ${tx} ${ty})`, style: `fill:${inkOn(fill)}`});
      if (lab.lines.length === 2) {
        el("tspan", {x: tx, dy: "-0.5em"}, t).textContent = lab.lines[0];
        el("tspan", {x: tx, dy: "1.15em"}, t).textContent = lab.lines[1];
      } else t.textContent = lab.lines[0];
    }
  }
  const c = el("circle", {cx, cy, r: r0 - 4, fill: known(root) ? colorFor(root) : css("--c-un"), cursor: "pointer"});
  // Step back toward the reader: the previous centre on the trail, or the child of the centre person on the reader's line.
  const tr = FAN.trail, si = sideInfo(), bases = [ME.anchor, ...spousesOf(ME.anchor)];
  const bothCenter = si && si.both === root && SIDE === "both";
  const toward = tr.length > 1 && tr[tr.length - 1] === root ? tr[tr.length - 2]
    : bases.includes(root) || bothCenter ? null
    : childrenOf(root).find(x => bases.some(b => x === b || (root in upMapC(b) && x in upMapC(b)))) || null;
  if (toward) { c.style.cursor = "pointer"; c.addEventListener("click", () => { location.hash = "#/tree/" + toward; }); }
  else c.style.cursor = "default";
  c.addEventListener("pointerenter", ev => tip(ev, toward ? `Back to ${esc(crumbName(toward))}` : `<b>${esc(crumbName(root))}</b>`));
  c.addEventListener("pointerleave", () => tip());
  const t = el("text", {x: cx, y: cy, "text-anchor": "middle", "font-size": 20, "data-fs": 20, "pointer-events": "none", style: `fill:${inkOn(known(root) ? colorFor(root) : css("--c-un"))}`});
  const cn = bothCenter ? ["Both", "sides"] : known(root) ? [firstName(root), P[root].sn || ""] : root === ME.anchor ? [youName(), ""] : ["Living", "relative"];
  el("tspan", {x: cx, dy: cn[1] ? "-0.4em" : "0.35em"}, t).textContent = cn[0];
  el("tspan", {x: cx, dy: "1.2em"}, t).textContent = cn[1];
  wrap.appendChild(svg);
  FAN.ctl?.destroy?.();
  FAN.ctl = fanZoom(svg, wrap, full, first, G - 1, cut ? `The first ${G - 1} generations` : null);
}
// A tapped slice: outlined everywhere the person appears, with their details in the panel (and, on a phone, in a card on the chart).
function fanSelect(k, n) {
  if (!known(k)) return;
  FAN.pick = n;
  document.querySelectorAll("#fan .selo").forEach(o => o.remove());
  (FAN.paths[k] || []).forEach(p => {
    const o = p.cloneNode(false);
    o.removeAttribute("stroke-dasharray"); o.removeAttribute("stroke-opacity");
    o.setAttribute("class", "selo"); o.setAttribute("fill", "none"); o.setAttribute("stroke", css("--ink")); o.removeAttribute("style");
    p.ownerSVGElement.appendChild(o);
  });
  renderPanelLite(k);
  showSelCard(k);
}
function showSelCard(k) {
  const c = $("#selcard"); if (!c) return;
  if (!k || !known(k)) { c.hidden = true; return; }
  const rel = relLabel(k), first = esc(firstName(k));
  c.hidden = false;
  c.innerHTML = `<button type="button" class="x" data-closesel aria-label="Close">&times;</button>${rel ? `<div class="rel">${esc(rel)}</div>` : ""}<b>${esc(P[k].n)}</b> <span class="dates">${esc(yearsOf(k))}</span>
    <div class="row"><a class="btn" href="#/p/${k}">Open ${first}'s page</a>${current === "tree" && k !== FAN.centre ? `<a class="btn ghost" href="#/tree/${k}">Center the fan here</a>` : ""}</div>`;
}
// Zoom and pan for the fan chart and the family tree: wheel, pinch, drag, and buttons. Labels too small to read are
// hidden. It returns a handle that can fly the view to a place (zooming out a little on the way, as a map does),
// and calls onView, if given, whenever the view moves.
const FZ = {dragged: false};
function fanZoom(svg, wrap, full, start, gens, label, onView) {
  let vb = {...start}, anim = 0;
  const texts = [...svg.querySelectorAll("text[data-fs]")];
  const ppu = () => Math.min(svg.clientWidth / vb.w, svg.clientHeight / vb.h) || 1;
  const apply = () => {
    svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    const s = ppu();
    texts.forEach(t => { t.style.display = t.dataset.fs * s >= 8.5 ? "" : "none"; });
    if (onView) onView(vb, s);
  };
  const halt = () => { cancelAnimationFrame(anim); anim = 0; };
  // Zooming out stops once the whole chart is in view, whichever way the chart is longer.
  const zoomAt = (f, ux, uy) => {
    halt();
    const wmax = Math.max(full.w, full.h * vb.w / vb.h) * 1.05;
    const w = Math.max(full.w / 60, Math.min(wmax, vb.w / f)), k = w / vb.w;
    vb = {x: ux - (ux - vb.x) * k, y: uy - (uy - vb.y) * k, w, h: vb.h * k};
    apply();
  };
  const fly = (to, ms = 700) => {
    halt();
    const a = {...vb}, b = {...to};
    if (!ms || matchMedia("(prefers-reduced-motion: reduce)").matches) { vb = b; apply(); return; }
    const ca = [a.x + a.w / 2, a.y + a.h / 2], cb = [b.x + b.w / 2, b.y + b.h / 2];
    const far = Math.hypot(cb[0] - ca[0], cb[1] - ca[1]) / Math.max(a.w, b.w);   // in screen widths
    const bump = Math.min(3, Math.max(0, far - 0.4)) * 0.6, t0 = performance.now();
    const step = now => {
      const t = Math.min(1, (now - t0) / ms), e = t < .5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2, z = 1 + bump * Math.sin(Math.PI * t);
      const w = a.w ** (1 - e) * b.w ** e * z, h = a.h ** (1 - e) * b.h ** e * z;
      const cx = ca[0] + (cb[0] - ca[0]) * e, cy = ca[1] + (cb[1] - ca[1]) * e;
      vb = {x: cx - w / 2, y: cy - h / 2, w, h}; apply();
      anim = t < 1 ? requestAnimationFrame(step) : 0;
    };
    anim = requestAnimationFrame(step);
  };
  const toUser = (cx, cy) => { const r = svg.getBoundingClientRect(), s = ppu(); return [vb.x + (cx - r.left - (r.width - vb.w * s) / 2) / s, vb.y + (cy - r.top - (r.height - vb.h * s) / 2) / s]; };
  svg.addEventListener("wheel", ev => { ev.preventDefault(); tip(); const [ux, uy] = toUser(ev.clientX, ev.clientY); zoomAt(Math.exp(-ev.deltaY * 0.0015), ux, uy); }, {passive: false});
  const pts = new Map(); let last = null, moved = 0;
  svg.addEventListener("pointerdown", ev => { halt(); pts.set(ev.pointerId, [ev.clientX, ev.clientY]); FZ.dragged = false; moved = 0; last = null; });
  svg.addEventListener("pointermove", ev => {
    if (!pts.has(ev.pointerId)) return;
    const prev = pts.get(ev.pointerId); pts.set(ev.pointerId, [ev.clientX, ev.clientY]);
    if (pts.size === 1) {
      moved += Math.abs(ev.clientX - prev[0]) + Math.abs(ev.clientY - prev[1]);
      if (moved > 6) { if (!FZ.dragged) { FZ.dragged = true; svg.setPointerCapture(ev.pointerId); tip(); } const s = ppu(); vb.x -= (ev.clientX - prev[0]) / s; vb.y -= (ev.clientY - prev[1]) / s; apply(); }
    } else if (pts.size === 2) {
      FZ.dragged = true;
      const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (last) { const [ux, uy] = toUser((a[0] + b[0]) / 2, (a[1] + b[1]) / 2); zoomAt(d / last, ux, uy); }
      last = d;
    }
  });
  const up = ev => { pts.delete(ev.pointerId); if (pts.size < 2) last = null; };
  svg.addEventListener("pointerup", up); svg.addEventListener("pointercancel", up);
  const bar = document.createElement("div"); bar.className = "fanzoom";
  bar.innerHTML = `<button type="button" data-z="out" aria-label="Zoom out">&minus;</button><button type="button" data-z="in" aria-label="Zoom in">+</button><button type="button" data-z="fit">${label || `All ${gens} generations`}</button>`;
  bar.addEventListener("click", ev => {
    const z = ev.target.dataset.z; if (!z) return;
    if (z === "fit") return fly({...full}, onView ? 600 : 0);
    zoomAt(z === "in" ? 1.6 : 1 / 1.6, vb.x + vb.w / 2, vb.y + vb.h / 2);
  });
  wrap.appendChild(bar);
  apply();
  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(apply) : null;
  if (ro) ro.observe(svg);
  return {
    fly, get vb() { return {...vb}; },
    set: v => { halt(); vb = {...v}; apply(); },
    centre: (x, y) => { halt(); vb = {...vb, x: x - vb.w / 2, y: y - vb.h / 2}; apply(); },
    destroy: () => { halt(); ro?.disconnect(); },
  };
}
function fanKeyboardListHtml(base) {
  if (current !== "tree" || !base || !P?.[base]) return "";
  const gen = upMap(base);
  const byGen = {};
  for (const [k, g] of Object.entries(gen)) {
    if (g >= 1 && g <= 6 && known(k)) (byGen[g] ||= []).push(k);
  }
  const gs = Object.keys(byGen).map(Number).sort((a, b) => a - b);
  if (!gs.length) return "";
  return `<details class="fankblist"><summary>Browse ancestors in a keyboard list</summary>${gs.map(g =>
    `<div class="fankbgen"><b>${esc(backLabel(g)[0].toUpperCase() + backLabel(g).slice(1))}</b><ul>${byGen[g].map(k =>
      `<li><a href="#/p/${k}">${esc(P[k].n)}</a> <small>${esc(yearsOf(k))}</small> · <a href="#/tree/${k}">center chart</a></li>`
    ).join("")}</ul></div>`
  ).join("")}</details>`;
}
function renderPanelLite(k) {
  const p = P[k], panel = $("#panel");
  const touch = typeof matchMedia === "function" && (matchMedia("(pointer: coarse)").matches || innerWidth <= 900);
  if (!known(k)) {
    const guestHint = !viewYou() && D?.joined?.length ? " Living relatives in the nearest generations are hidden for privacy; tap any named ancestor to the outer rings (or use the side buttons above) to explore their line." : "";
    panel.innerHTML = `<h2>${k === ME.anchor ? esc(yourWord(true)) : "The"} family tree</h2><p class="intro">${current === "kin"
      ? "The ancestors run to the left in couples, father above mother, the earliest generations furthest left as on the timeline. The line under a name opens that person's brothers and sisters, with any of their children the research has found. The arrows beside each person walk along the line; tap anyone for details." + guestHint
      : current === "lives" ? LIVES_HELP
      : `The chart shows every generation of ancestors the research has found; zoom out to see the outer rings. A branch where more is known gets more of the circle. Colors show where each person was born. Tap a name for details${touch ? "." : ", and double-click it to put that person in the center."}` + guestHint}</p>${fanKeyboardListHtml(FAN.centre || k)}${treeLegend}`;
    return;
  }
  const first = esc(firstName(k));
  const treeBtns = [
    current !== "tree" ? `<a class="btn ghost" href="#/tree/${k}">${first}'s ancestors</a>` : k !== FAN.centre ? `<a class="btn ghost" href="#/tree/${k}">Center the fan here</a>` : "",
    current === "kin" && k === KIN.base ? "" : `<a class="btn ghost" href="#/kin/${k}">${first}'s family tree</a>`,
  ].filter(Boolean).join(" ");
  panel.innerHTML = `<div class="rel">${esc(relLabel(k))}</div><h2>${esc(p.n)}</h2><div class="dates">${esc(yearsOf(k))}</div>
    ${p.intro ? `<p class="intro">${esc(p.intro)}</p>` : ""}
    <p><a class="btn" href="#/p/${k}">Open ${first}'s page &rsaquo;</a></p>
    ${treeBtns ? `<p class="treebtns">${treeBtns}</p>` : ""}
    ${current === "kin" ? kinSibsHTML(k) : ""}
    <p class="hint">${current === "kin" ? `The arrow to the left of a person goes to their parents and the one to the right back to their child; the arrow keys do the same when the chart is focused, with up and down moving between father and mother. Relationships are to ${viewYou() ? "you" : esc(viewName())}.`
      : current === "lives" ? LIVES_HELP
      : k === FAN.centre ? `The chart shows ${first}'s ancestors, every generation the research has found. Zoom out to see the outer rings.` : `Choose "Center the fan here"${touch ? "" : `, or double-click ${first}'s name in the chart,`} to see ${first}'s ancestors in the middle.`}</p>
    ${fanKeyboardListHtml(FAN.centre)}
    ${treeLegend}`;
}
const countryKey = () => COUNTRIES.map(([v, t]) => `<span><i style="background:var(${v})"></i>${esc(t)}</span>`).join("");
const treeSwitch = (mode, k) => `<span class="treeswitch"><a href="#/tree/${k}" class="${mode === "fan" ? "on" : ""}">Fan of ancestors</a><a href="#/kin/${k}" class="${mode === "kin" ? "on" : ""}">Family tree with siblings</a><a href="#/timeline/${k}" class="${mode === "lives" ? "on" : ""}">Timeline</a></span>`;

// ---------- family tree with siblings: generations as columns, the earliest at the left as on the timeline ----------
// Each person's brothers and sisters are folded into one line under their name, which opens the list in place.
// The arrows beside each box walk the line: the left arrow goes to that person's parents, the right one back to their
// child, and the view flies there. Zoomed out, the names give way to surnames placed as a map places its labels.
// The address is #/kin/<base>/<focus>, so the browser's back button retraces the walk. Claude, 22 November 2026.
const KIN = {depth: 0, base: null, focus: null, open: new Set(), ctl: null, L: null, sel: null, node: null};
function endKin() {
  KIN.ctl?.destroy?.();
  KIN.ctl = null;
  KIN.L = null;
  KIN.node = null;
}
const KIN_ROWS = ["parents", "grandparents", "great-grandparents"];
const backLabel = n => n <= 3 ? KIN_ROWS[n - 1] : `${ord(n - 2)} great-grandparents`;
const KG = {BW: 232, GAP: 88, PAIR: 8, SEP: 18, LINE: 19, BH: 52, TAG: 20};
KG.CW = KG.BW + KG.GAP;
const kinDeep = base => Math.max(1, Math.min(30, Math.max(0, ...Object.values(upMap(base)))));
function showKin(base, focus) {
  base = base || sideTreeRoot();
  syncSideFromPerson(base);
  if (current === "kin" && KIN.base === base && KIN.ctl && $("#kin svg")) {
    document.querySelectorAll(".treeview [data-side]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.side === SIDE)));
    return kinGo(focus || base);
  }
  current = "kin"; stop();
  const deep = kinDeep(base);
  if (KIN.base !== base) { KIN.open.clear(); KIN.depth = deep > 10 ? 8 : deep; KIN.sel = null; }
  KIN.base = base; KIN.depth = Math.min(KIN.depth || (deep > 10 ? 8 : deep), deep);
  const opts = Array.from({length: deep}, (_, i) => `<option value="${i + 1}"${i + 1 === KIN.depth ? " selected" : ""}>${backLabel(i + 1)}</option>`).join("");
  treeLegend = `<div class="fanlegend"><b>Color stripe: where each person was born</b>${countryKey()}<span><i style="border:2px solid var(--accent);background:none"></i>${esc(yourWord(true))} direct line</span><span><i style="border:1.5px dashed var(--ink);background:none"></i>Probable parents</span><span><i style="border:1.5px dotted var(--ink);background:none"></i>Parents a theory</span></div>`;
  $("#view").innerHTML = `<div class="treeview"><div class="treebar">${sideSwitchHtml(true)}${treeSwitch("kin", base)}
    <label class="kindepth">Go back to the <select id="kindepth">${opts}</select></label><span class="hint">Tap anyone for details. The arrows beside each person walk along the line (the arrow keys do the same); zoom out to see the family names.</span><nav class="crumbs" id="kincrumbs" aria-label="The line followed"></nav></div>
    <div class="fanwrap kinwrap" id="kin" tabindex="0" aria-label="Family tree: earlier generations to the left"><div class="kincols" id="kincols" aria-hidden="true"></div><div class="kinmap" id="kinmap" aria-hidden="true"></div><div class="selcard" id="selcard" hidden></div></div><aside class="panel" id="panel"></aside></div>`;
  $("#kindepth").addEventListener("change", e => { KIN.depth = +e.target.value; drawKin(); kinGo(KIN.focus, {instant: true}); });
  J.chain = []; J.map = null; J.line = null;
  drawKin();
  kinGo(focus || base, {instant: true});
  if (!kinKeys.on) { kinKeys.on = true; document.addEventListener("keydown", kinKeys); }
}
// Lay the tree out. Every appearance of a person is a node: someone reached by two lines (cousins who married) is drawn
// in full the first time, and the second time as a box whose arrow goes to the first.
function kinLayout() {
  const {BW, CW, PAIR, SEP, LINE, BH, TAG} = KG, base = KIN.base, N = KIN.depth;
  const byBirth = (a, b) => (birthYear(a) || 9999) - (birthYear(b) || 9999);
  const listOf = k => {
    const out = [];
    const walk = (x, d) => childrenOf(x).slice().sort(byBirth).forEach(c => { if (out.length < 40) { out.push([c, d]); walk(c, d + 1); } });
    siblingsOf(k).sort(byBirth).forEach(s => { out.push([s, 0]); walk(s, 1); });
    return out;
  };
  const nodes = [], first = {};
  const mk = (k, g, child) => {
    const n = {k, g, child, dup: k in first, fa: null, mo: null, i: nodes.length, rel: 0, y: 0};
    nodes.push(n);
    if (!n.dup) first[k] = n;
    if (!n.dup && g < N) { const [fa, mo] = fanParents(k); if (fa) n.fa = mk(fa, g + 1, n); if (mo) n.mo = mk(mo, g + 1, n); }
    n.more = !n.dup && g >= N && parentsOf(k).length > 0;
    n.list = n.dup ? [] : listOf(k);
    n.hm = BH + (n.list.length ? TAG : 0);
    n.hd = 6 + (g && base === ME.anchor ? LINE : 0);   // room for the open list's heading
    n.h = n.hm + (KIN.open.has(k) && n.list.length ? n.hd + 4 + n.list.length * LINE + 6 : 0);
    return n;
  };
  const root = mk(base, 0, null);
  // Each subtree returns its outline, the top and bottom it reaches in each generation, so the mother's side can slide
  // up under the father's wherever their ancestors leave room. The father then sits at the foot of his own block of
  // ancestors and the mother at the head of hers, so a couple stays together; their child sits halfway between them.
  const lay = n => {
    let cont = null;
    if (n.fa) {
      const c = lay(n.fa);
      if (c.length > 1) { n.fa.y = Math.max(n.fa.y, Math.max(...c.slice(1).map(r => r[1])) - n.fa.hm); c[0] = [n.fa.y, n.fa.y + n.fa.h]; }
      cont = c;
    }
    if (n.mo) {
      const c = lay(n.mo);
      if (c.length > 1) { n.mo.y = Math.min(n.mo.y, Math.min(...c.slice(1).map(r => r[0]))); c[0] = [n.mo.y, n.mo.y + n.mo.h]; }
      let sh = 0;
      if (cont) { sh = -Infinity; for (let d = 0; d < Math.min(cont.length, c.length); d++) sh = Math.max(sh, cont[d][1] + (d ? SEP : PAIR) - c[d][0]); }
      n.mo.rel = sh;
      const m = [];
      for (let d = 0; d < Math.max(cont ? cont.length : 0, c.length); d++) {
        const A = cont && cont[d], B = c[d] && [c[d][0] + sh, c[d][1] + sh];
        m.push(A && B ? [Math.min(A[0], B[0]), Math.max(A[1], B[1])] : A || B);
      }
      cont = m;
    }
    const tops = [n.fa && [n.fa.y, n.fa.hm], n.mo && [n.mo.rel + n.mo.y, n.mo.hm]].filter(Boolean);
    if (tops.length) n.y = (tops[0][0] + tops[tops.length - 1][0] + tops[tops.length - 1][1]) / 2 - n.hm / 2;
    return [[n.y, n.y + n.h], ...(cont || [])];
  };
  lay(root);
  const place = (n, fy) => { n.Y = fy + n.y; n.X = (N - n.g) * CW; if (n.fa) place(n.fa, fy + n.fa.rel); if (n.mo) place(n.mo, fy + n.mo.rel); };
  place(root, 0);
  const minY = Math.min(...nodes.map(n => n.Y));
  nodes.forEach(n => { n.Y -= minY; n.cy = n.Y + n.hm / 2; });
  const maxY = Math.max(...nodes.map(n => n.Y + n.h));
  // A column's usual birth years, for its heading.
  const cols = Array.from({length: N + 1}, (_, g) => {
    const ys = nodes.filter(n => n.g === g && !n.dup).map(n => birthYear(n.k)).filter(Boolean).sort((a, b) => a - b);
    return {g, x: (N - g) * CW, born: ys.length ? Math.round(ys[ys.length >> 1] / 10) * 10 : null};
  });
  return {nodes, first, root, cols, W: (N + 1) * CW - KG.GAP, H: maxY, N};
}
const kinSurname = k => known(k) ? (P[k].sn || P[k].n.split(" ").slice(-1)[0]) : "";
function drawKin() {
  const NS = "http://www.w3.org/2000/svg", wrap = $("#kin");
  wrap.querySelector("svg.kinsvg")?.remove(); wrap.querySelector(".fanzoom")?.remove();
  const svg = document.createElementNS(NS, "svg"); svg.setAttribute("class", "kinsvg");
  const el = (t, a, p = svg) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); p.appendChild(e); return e; };
  const {BW, CW, GAP, LINE, BH} = KG;
  const L = KIN.L = kinLayout(), {nodes, N} = L, base = KIN.base;
  const mine = upMap(ME.anchor), forReader = base === ME.anchor;
  const relWord = (r, n, sx) => {
    const one = n === 1;
    if (r === 0) return one ? word(sx, "brother", "sister", "brother or sister") : "brothers and sisters";
    const w = one ? word(sx, "uncle", "aunt", "aunt or uncle") : "aunts and uncles";
    return r === 1 ? w : greats(r - 1, w);
  };
  const tagText = n => {
    const sibs = n.list.filter(([, d]) => !d), sx = sibs.length === 1 ? P[sibs[0][0]]?.sx : null;
    return `${KIN.open.has(n.k) ? "▾" : "▸"} ${sibs.length} ${relWord(0, sibs.length, sx)}`;
  };
  const headText = n => {
    const w = forReader && n.g ? relWord(n.g, 2) : "";
    return w && w[0].toUpperCase() + w.slice(1);
  };
  const fit = (t, m) => t.length > m ? t.slice(0, m - 1) + "…" : t;
  const lines = el("g", {class: "kinlines"}), boxes = el("g", {}), arrows = el("g", {class: "kinarrows"}), names = el("g", {class: "kinnames"});
  // Connectors: from each person's left edge to a bracket that joins their father and mother.
  nodes.forEach(n => {
    const pa = [n.fa, n.mo].filter(Boolean);
    if (!pa.length) return;
    const xm = n.X - GAP / 2, pr = n.X - GAP, ys = [n.cy, ...pa.map(p => p.cy)];
    const lnk = P[n.k]?.link || "";
    const lCls = [n.k in mine ? "on" : "", /hypothesis/.test(lnk) ? "hyp" : lnk === "probable" ? "prob" : ""].filter(Boolean).join(" ");
    const attrs = {d: `M${n.X},${n.cy} H${xm} M${xm},${Math.min(...ys)} V${Math.max(...ys)}` + pa.map(p => ` M${xm},${p.cy} H${pr}`).join(""), class: lCls};
    if (/hypothesis/.test(lnk)) attrs["stroke-dasharray"] = "2.2 4";
    else if (lnk === "probable") attrs["stroke-dasharray"] = "6 4";
    el("path", attrs, lines);
  });
  nodes.forEach(n => {
    const k = n.k, x = n.X, y = n.Y, kn = known(k), list = n.list, open = KIN.open.has(k) && list.length;
    const b = el("g", {class: "kin" + (k === ME.anchor ? " me" : "") + (k in mine ? " line" : "") + (n.dup ? " dup" : ""), "data-id": k, "data-n": n.i}, boxes);
    if (open) {
      el("rect", {x: x + 4, y: y + n.hm - 4, width: BW - 8, height: n.h - n.hm + 4, rx: 5, class: "sibs"}, b);
      const hd = headText(n);
      if (hd) el("text", {x: x + 12, y: y + n.hm + 14, "font-size": 12.5, class: "sibhead"}, b).textContent = fit(hd, 36);
      list.forEach(([c, d], i) => {
        const yrs = known(c) ? (P[c].by || P[c].est ? `${P[c].by ? "" : "c. "}${P[c].by || P[c].est}${P[c].dy ? "–" + P[c].dy : ""}` : "") : "";
        el("text", {x: x + 12 + d * 10, y: y + n.hm + n.hd + (i + 1) * LINE - 4, "font-size": 12.5, class: "sub kid" + (d ? " deep" : ""), "data-id": c}, b).textContent = fit((d ? "↳ " : "") + nameOf(c) + (yrs ? "  " + yrs : ""), 34 - d * 2);
      });
    }
    el("rect", {x, y, width: BW, height: n.hm, rx: 6, class: "main"}, b);
    const bPk = (P[k].ev || []).find(e => /Born|Christened|Baptized/.test(e.t) && e.pk)?.pk || P[k].bpk || "";
    el("rect", {x, y, width: 5, height: n.hm, rx: 2, class: "stripe", style: `fill:var(${kn ? (regionKey(bPk) || "--c-un") : "--c-un"})`}, b);
    const rel = relLabel(k), relS = rel && rel.startsWith(yourWord(true) + " ") ? rel.slice(yourWord(true).length + 1) : rel;
    const lnkTag = /hypothesis/.test(P[k]?.link || "") ? "theory" : P[k]?.link === "probable" ? "prob." : "";
    el("text", {x: x + 13, y: y + 22, "font-size": 15.5, class: "nm"}, b).textContent = fit(nameOf(k), 27);
    el("text", {x: x + 13, y: y + 41, "font-size": 12.5, class: "sub"}, b).textContent = n.dup ? "Also on another line: see the arrow" : fit([kn ? yearsOf(k) : "", lnkTag, relS].filter(Boolean).join(" · "), 34);
    if (list.length) el("text", {x: x + 13, y: y + 61, "font-size": 12.5, class: "tag", "data-tag": k}, b).textContent = fit(tagText(n), 36);
    // Arrows: to this person's parents (or, past the chosen depth, a dashed one that adds generations; on a second
    // appearance, one that goes to the first), and back to the child on the line.
    const up = n.fa || n.mo ? "up" : n.more ? "more" : n.dup ? "dup" : null;
    const arrow = (cx, dir, cls, label) => {
      const a = el("g", {class: "karrow " + cls, "data-walk": dir, "data-n": n.i, role: "button", "aria-label": label}, arrows);
      el("circle", {cx, cy: n.cy, r: 20, class: "hit"}, a);
      el("circle", {cx, cy: n.cy, r: 11, class: "dot"}, a);
      el("path", {d: dir === "down" ? `M${cx - 3},${n.cy - 5} l6,5 l-6,5` : `M${cx + 3},${n.cy - 5} l-6,5 l6,5`, class: "chev"}, a);
    };
    if (up) arrow(x - 15, up, up, up === "dup" ? `Go to ${nameOf(k)} on the other line` : up === "more" ? `Show ${nameOf(k)}'s parents` : `Go to ${nameOf(k)}'s parents`);
    if (n.child) arrow(x + BW + 15, "down", "down", `Back to ${nameOf(n.child.k)}`);
    // The surname label for the zoomed-out view. Where a surname joins the line (a mother's family, or the start)
    // it is placed first; a father's father of the same name is placed only where there is room.
    const sn = kinSurname(k);
    if (sn && !n.dup) {
      n.lab = el("text", {x: x + BW / 2, y: n.cy, class: "snlab", "text-anchor": "middle", "dominant-baseline": "central"}, names);
      n.lab.textContent = sn; n.labW = sn.length * 0.6 + 0.8;
      n.entry = !n.child || kinSurname(n.child.k) !== sn;
    }
  });
  // How much of the chart each person heads, for the label order.
  const ext = n => { if (n.ex) return n.ex; let a = n.Y, b = n.Y + n.h; for (const p of [n.fa, n.mo]) if (p) { const e = ext(p); a = Math.min(a, e[0]); b = Math.max(b, e[1]); } return (n.ex = [a, b]); };
  nodes.forEach(n => { n.ext = ext(n)[1] - ext(n)[0]; });
  L.labs = nodes.filter(n => n.lab).sort((a, b) => (b.entry - a.entry) || (b.ext - a.ext) || (a.g - b.g));
  wrap.insertBefore(svg, wrap.firstChild);
  // Events: a box selects its person; an arrow walks; the sibling line opens its list.
  svg.addEventListener("click", ev => {
    if (FZ.dragged) return;
    tip();
    const a = ev.target.closest("[data-walk]");
    if (a) { const n = L.nodes[+a.dataset.n]; return kinStep(n, a.dataset.walk); }
    const t = ev.target.closest("[data-tag]");
    if (t) return kinToggle(t.dataset.tag);
    const b = ev.target.closest("g.kin");
    if (b) kinPick(ev.target.closest("[data-id]")?.dataset.id || b.dataset.id, L.nodes[+b.dataset.n]);
  });
  svg.addEventListener("pointermove", ev => {
    const b = ev.target.closest("g.kin");
    if (!b || FZ.dragged) return tip();
    const who = ev.target.closest("[data-id]")?.dataset.id || b.dataset.id, r = relLabel(who), sp = spousesOf(who).filter(known).map(x => P[x].n);
    tip(ev, `<b>${esc(nameOf(who))}</b>${known(who) ? "<br>" + esc(yearsOf(who)) : ""}${r ? "<br>" + esc(r) : ""}${sp.length ? "<br>Married " + sp.map(esc).join(", ") : ""}`);
  });
  svg.addEventListener("pointerleave", () => tip());
  const pad = 40, full = {x: -pad, y: -pad - 30, w: L.W + 2 * pad, h: L.H + 2 * pad + 30};
  const count = nodes.length + nodes.reduce((a, n) => a + n.list.length, 0);
  const prevVb = KIN.ctl ? KIN.ctl.vb : full;
  KIN.ctl?.destroy?.();
  KIN.ctl = fanZoom(svg, wrap, full, prevVb, N, `Show all ${count} people`, kinView);
  kinMinimap();
  if (KIN.node) kinCrumbs(KIN.L.first[KIN.node.k] || KIN.L.root);
  if (KIN.sel) svg.querySelectorAll(`g.kin[data-id="${KIN.sel}"]`).forEach(e => e.classList.add("sel"));
}
// Called whenever the view moves: the level of detail, the surname labels, the column headings and the overview map.
function kinView(vb, s) {
  const svg = $("#kin svg.kinsvg"), L = KIN.L; if (!svg || !L) return;
  const tier = s * 15.5 >= 8.5 ? "near" : "far";
  if (svg.dataset.tier !== tier) { svg.dataset.tier = tier; svg.classList.toggle("far", tier === "far"); }
  svg.classList.toggle("noarrows", s < 0.4);
  // Surnames at a steady 14 px on the screen, placed greedily in order so that none overlaps another.
  if (tier === "far" && (!L.labS || Math.abs(Math.log(s / L.labS)) > 0.04)) {
    L.labS = s;
    const fs = 14 / s, hh = fs * 1.25, cell = 160 / s, grid = new Map(), placed = [];
    const keyOf = (i, j) => i + "," + j;
    L.labs.forEach(n => {
      const w = n.labW * fs, x0 = n.X + KG.BW / 2 - w / 2, y0 = n.cy - hh / 2, r = [x0, y0, x0 + w, y0 + hh];
      const i0 = Math.floor(r[0] / cell), i1 = Math.floor(r[2] / cell), j0 = Math.floor(r[1] / cell), j1 = Math.floor(r[3] / cell);
      let hit = false;
      for (let i = i0; i <= i1 && !hit; i++) for (let j = j0; j <= j1 && !hit; j++) for (const q of grid.get(keyOf(i, j)) || []) if (q[0] < r[2] && r[0] < q[2] && q[1] < r[3] && r[1] < q[3]) { hit = true; break; }
      if (hit) { n.lab.style.display = "none"; return; }
      for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) { const kk = keyOf(i, j); if (!grid.has(kk)) grid.set(kk, []); grid.get(kk).push(r); }
      n.lab.style.display = ""; n.lab.setAttribute("font-size", fs.toFixed(2)); n.lab.classList.toggle("entry", n.entry);
      placed.push(n);
    });
  }
  // Column headings stay at the top of the chart while it moves.
  const cw = svg.clientWidth, ox = (cw - vb.w * s) / 2, heads = $("#kincols");
  if (heads) {
    if (!heads.childElementCount || heads.dataset.n !== String(L.N)) {
      heads.dataset.n = L.N;
      const colSub = c => !c.born || !c.g ? "" : c.g === 1 ? `born about ${c.born}` : `mostly born about ${c.born}`;
      heads.innerHTML = L.cols.map(c => `<div data-g="${c.g}"><b>${c.g ? backLabel(c.g)[0].toUpperCase() + backLabel(c.g).slice(1) : esc(crumbName(KIN.base))}</b>${colSub(c) ? `<span>${colSub(c)}</span>` : ""}<i>${c.born ? c.born + "s" : ""}</i></div>`).join("");
    }
    // Zoomed out, a heading shrinks to the decade most of the column were born in, as on a timeline.
    heads.classList.toggle("short", s < 0.5);
    [...heads.children].forEach((d, i) => {
      const c = L.cols[i], x = ox + (c.x - vb.x) * s, w = KG.BW * s;
      const show = s >= 0.12 && x + w > 0 && x < cw && (s >= 0.5 || c.born);
      d.style.display = show ? "" : "none";
      if (show) { d.style.left = x + "px"; d.style.width = w + "px"; }
    });
  }
  const m = $("#kinmap .vp");
  if (m) { m.setAttribute("x", vb.x); m.setAttribute("y", vb.y); m.setAttribute("width", vb.w); m.setAttribute("height", vb.h); }
}
// The overview map: every box as a coloured stroke, with the part on the screen outlined. Tap or drag it to move.
function kinMinimap() {
  const box = $("#kinmap"), L = KIN.L; if (!box) return;
  const NS = "http://www.w3.org/2000/svg", pad = 40, vbw = L.W + 2 * pad, vbh = L.H + 2 * pad;
  const W = 150, H = Math.min(240, Math.max(60, W * vbh / vbw));
  box.style.width = W + "px"; box.style.height = H + "px";
  const mine = upMap(ME.anchor);
  const rects = L.nodes.map(n => `<rect x="${n.X}" y="${n.Y}" width="${KG.BW}" height="${Math.max(n.h, 30)}" data-n="${n.i}"${n.k in mine ? ' class="line"' : ""}/>`).join("");
  box.innerHTML = `<svg viewBox="${-pad} ${-pad} ${vbw} ${vbh}" preserveAspectRatio="xMidYMid meet">${rects}<rect class="vp" x="0" y="0" width="0" height="0"/></svg>`;
  const sv = box.firstChild;
  const at = ev => { const p = sv.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY; return p.matrixTransform(sv.getScreenCTM().inverse()); };
  let down = false;
  sv.addEventListener("pointerdown", ev => { down = true; sv.setPointerCapture(ev.pointerId); const p = at(ev); KIN.ctl.centre(p.x, p.y); });
  sv.addEventListener("pointermove", ev => { if (down) { const p = at(ev); KIN.ctl.centre(p.x, p.y); } });
  sv.addEventListener("pointerup", () => { down = false; });
  const vb = KIN.ctl.vb, m = sv.querySelector(".vp");
  m.setAttribute("x", vb.x); m.setAttribute("y", vb.y); m.setAttribute("width", vb.w); m.setAttribute("height", vb.h);
}
// Walk one step: "up" to a person's parents (the father, or the only parent), "down" to the child on the line,
// "more" to add generations past the chosen depth, "dup" to the first appearance of someone drawn twice.
function kinStep(n, dir) {
  if (!n) return;
  if (dir === "up") return kinGo((n.fa || n.mo).k, {push: true, node: n.fa || n.mo});
  if (dir === "down") return n.child && kinGo(n.child.k, {push: true, node: n.child});
  if (dir === "dup") return kinGo(n.k, {push: true});
  if (dir === "more") {
    const deep = kinDeep(KIN.base);
    KIN.depth = Math.min(deep, n.g + 3);
    const o = $("#kindepth"); if (o) o.value = KIN.depth;
    drawKin();
    const m = KIN.L.first[n.k];
    return m && (m.fa || m.mo) ? kinGo((m.fa || m.mo).k, {push: true, node: m.fa || m.mo}) : kinGo(n.k, {push: true});
  }
}
// Go to a person: mark them, rebuild the trail, and fly so that they, their partner and their parents are in view.
function kinGo(k, o = {}) {
  let n = o.node || KIN.L.first[k];
  if (!n && P[k]) {   // past the chosen depth: add the generations needed
    const g = upMap(KIN.base)[k];
    if (g != null) { KIN.depth = Math.min(kinDeep(KIN.base), g + 2); const s = $("#kindepth"); if (s) s.value = KIN.depth; drawKin(); n = KIN.L.first[k]; }
  }
  n = n || KIN.L.root;
  KIN.focus = n.k; KIN.node = n;
  if (o.push) history.pushState(null, "", `#/kin/${KIN.base}/${n.k}`);
  document.querySelectorAll("#kin g.kin.focus").forEach(e => e.classList.remove("focus"));
  document.querySelector(`#kin g.kin[data-n="${n.i}"]`)?.classList.add("focus");
  kinCrumbs(n);
  KIN.sel = n.k; kinMarkSel(); renderPanelLite(n.k);
  const svg = $("#kin svg.kinsvg"), W = svg.clientWidth || 900, H = svg.clientHeight || 600;
  // About two and a half columns where the screen allows; on a phone, full size with the person's box kept in view.
  const s = Math.min(1.15, Math.max(W / (2.6 * KG.CW), Math.min(1, W / (1.25 * KG.CW))));
  const c = n.child, cy = c && c.fa && c.mo ? (c.fa.Y + c.mo.Y + c.mo.hm) / 2 : n.cy;   // the couple together
  const lean = Math.max(0, Math.min((n.fa || n.mo || n.more ? 0.45 : n.child ? 0.1 : 0) * KG.CW, (W / s - KG.BW) / 2 - 34));
  const cx = n.X + KG.BW / 2 - lean;
  const to = {x: cx - W / s / 2, y: cy - H / s / 2, w: W / s, h: H / s};
  KIN.ctl.fly(to, o.instant ? 0 : 750);
}
function kinCrumbs(n) {
  const nav = $("#kincrumbs"); if (!nav) return;
  const t = []; for (let x = n; x; x = x.child) t.unshift(x);
  document.querySelectorAll("#kinmap rect.on").forEach(r => r.classList.remove("on"));
  t.forEach(x => document.querySelector(`#kinmap rect[data-n="${x.i}"]`)?.classList.add("on"));
  if (t.length < 2) { nav.innerHTML = ""; return; }
  const long = t.length > 6;
  const items = t.map((x, i) => `<li${long && i > 0 && i < t.length - 4 ? ' class="far"' : ""}>${i === t.length - 1
    ? `<span aria-current="page">${esc(crumbName(x.k))}</span>` : `<a href="#/kin/${KIN.base}/${x.k}">${esc(crumbName(x.k))}</a>`}</li>`);
  if (long) items.splice(1, 0, `<li class="gap"><button type="button" data-crumbs aria-label="Show all ${t.length} people on the way">&hellip;</button></li>`);
  nav.innerHTML = `<ol>${items.join("")}</ol>`;
}
function kinMarkSel() {
  document.querySelectorAll("#kin g.kin.sel").forEach(e => e.classList.remove("sel"));
  if (KIN.sel) document.querySelectorAll(`#kin g.kin[data-id="${KIN.sel}"]`).forEach(e => e.classList.add("sel"));
}
function kinPick(who, n) {
  KIN.sel = who; kinMarkSel(); renderPanelLite(who); showSelCard(who);
  if (n && n.k === who) { KIN.focus = who; KIN.node = n; history.replaceState(null, "", `#/kin/${KIN.base}/${who}`); kinCrumbs(n);
    document.querySelectorAll("#kin g.kin.focus").forEach(e => e.classList.remove("focus")); document.querySelector(`#kin g.kin[data-n="${n.i}"]`)?.classList.add("focus"); }
}
// Open or close a person's list of brothers and sisters, keeping their box where it is on the screen.
function kinToggle(k) {
  const before = KIN.L.first[k], bx = before.X, by = before.Y, vb = KIN.ctl.vb, fn = KIN.node && KIN.node.k;
  if (KIN.open.has(k)) KIN.open.delete(k); else KIN.open.add(k);
  drawKin();
  const after = KIN.L.first[k];
  KIN.ctl.set({...vb, x: vb.x + after.X - bx, y: vb.y + after.Y - by});
  if (fn) { KIN.node = KIN.L.first[fn] || KIN.L.root; document.querySelector(`#kin g.kin[data-n="${KIN.node.i}"]`)?.classList.add("focus"); }
}
// Arrow keys: left to the parents, right back to the child, up and down between father and mother.
function kinKeys(ev) {
  if (current !== "kin" || ev.altKey || ev.ctrlKey || ev.metaKey || /INPUT|SELECT|TEXTAREA/.test(ev.target.tagName) || !KIN.node) return;
  const kinEl = $("#kin");
  if (ev.target && ev.target !== document.body && kinEl && !kinEl.contains(ev.target)) return;
  const n = KIN.node, c = n.child;
  let to = null;
  if (ev.key === "ArrowLeft") to = n.fa || n.mo || (n.more || n.dup ? "x" : null);
  else if (ev.key === "ArrowRight") to = c;
  else if (ev.key === "ArrowUp") to = c && c.fa && c.fa !== n ? c.fa : null;
  else if (ev.key === "ArrowDown") to = c && c.mo && c.mo !== n ? c.mo : null;
  if (!to) return;
  ev.preventDefault();
  if (to === "x") return kinStep(n, n.more ? "more" : "dup");
  kinGo(to.k, {push: true, node: to});
}
// The panel's list of a person's brothers and sisters, in the family tree with siblings.
function kinSibsHTML(k) {
  const sib = siblingsOf(k).sort((a, b) => (birthYear(a) || 9999) - (birthYear(b) || 9999));
  if (!sib.length) return "";
  return `<h3 class="sibh">Brothers and sisters</h3><ul class="sibl">${sib.map(s => `<li><a href="#/p/${s}">${esc(nameOf(s))}</a>${known(s) ? ` <span class="dates">${esc(yearsOf(s))}</span>` : ""}</li>`).join("")}</ul>`;
}

// ---------- ancestors on a timeline: each life a bar from birth to death, in bands by father's line ----------
// A band is one father-to-son line: everyone whose father, father's father and so on lead to the same earliest man,
// so a woman sits in her own father's band. The band's earliest known person is marked as where the line ends.
// Years come only from what the reader may see; a missing birth year is estimated and drawn hollow.
const LV = {base: null, ppy: 0, which: "all", hist: true, sel: null, data: null};
const LIVES_HELP = "Each bar is one ancestor's life, from birth to death, in bands by family line: a father, his father and so on. The mark at the left of a band is the earliest person found on that line. A dot means only the birth year is known; a hollow or dashed shape means the year is estimated. Tap anyone for details.";
function livesData(base) {
  const gen = upMap(base), ks = Object.keys(gen).filter(known), yr = {};
  // Years: the recorded birth; else the site's estimate from a close relative; else a child's birth less 30, a parent's
  // plus 30, or the death less 60. Only years in the data this reader has are used, so nothing hidden is worked out.
  ks.forEach(k => { const p = P[k]; yr[k] = p.by ? {b: p.by} : p.est ? {b: p.est, est: "from a close relative's dates"} : null; });
  const near = [...ks].sort((a, b) => gen[a] - gen[b]);
  const yearOf = x => yr[x] ? yr[x].b : known(x) && P[x].by ? P[x].by : null;
  near.forEach(k => { if (yr[k]) return; const ys = childrenOf(k).map(yearOf).filter(Boolean); if (ys.length) yr[k] = {b: Math.min(...ys) - 30, est: "about 30 years before a child's birth"}; });
  [...near].reverse().forEach(k => { if (yr[k]) return; const ys = parentsOf(k).map(yearOf).filter(Boolean); if (ys.length) yr[k] = {b: Math.max(...ys) + 30, est: "about 30 years after a parent's birth"}; });
  ks.forEach(k => { if (!yr[k] && P[k].dy) yr[k] = {b: P[k].dy - 60, est: "from the year of death"}; });
  ks.forEach(k => { const v = yr[k]; if (!v) return; v.d = P[k].dy || null; if (v.d && v.d < v.b) v.b = v.d; });
  const drawn = ks.filter(k => yr[k]);
  // Bands: the topmost known father of each person; ordered as the fan chart goes round, the reader's father's line first.
  const fatherOf = k => { const f = parentsOf(k).find(x => P[x]?.sx === "M"); return f && known(f) ? f : null; };
  const topOf = {};
  const top = k => { if (topOf[k]) return topOf[k]; let x = k; const seen = new Set([x]); for (let f; (f = fatherOf(x)) && !seen.has(f);) { seen.add(f); x = f; } return (topOf[k] = x); };
  const order = [], seen = new Set(), ordered = new Set();
  const stack = [base];
  while (stack.length) {   // depth first, father before mother, without recursion
    const k = stack.pop();
    if (seen.has(k)) continue;
    seen.add(k);
    if (yr[k] && !ordered.has(top(k))) { ordered.add(top(k)); order.push(top(k)); }
    const [fa, mo] = fanParents(k);
    if (mo) stack.push(mo);
    if (fa) stack.push(fa);
  }
  const byTop = {};
  drawn.forEach(k => (byTop[top(k)] ||= []).push(k));
  const bands = order.map(t => {
    const ks2 = byTop[t].sort((a, b) => yr[a].b - yr[b].b || gen[b] - gen[a]);
    return {top: t, sn: P[t].sn || P[t].n.split(" ").slice(-1)[0], ks: ks2, first: ks2[0]};
  });
  const ys = drawn.flatMap(k => [yr[k].b, yr[k].d || yr[k].b]);
  const y0 = Math.floor((Math.min(...ys) - 5) / 10) * 10;
  const y1 = Math.min(new Date().getFullYear() + 1, Math.max(...ys, known(base) && P[base].by ? P[base].by : 0) + 10);
  // Historical events as on the map's timeline: those of a region where an ancestor lived, those naming an ancestor,
  // and local ones ("near") only where an ancestor was recorded at a matching place within 30 years of them.
  const regs = new Set(["world"]); drawn.forEach(k => (P[k].regions || []).forEach(r => regs.add(r)));
  const hist = (H || []).filter(h => {
    if (h.y > y1 || (h.y2 || h.y) < y0) return false;
    if ((h.people || []).some(x => x in yr)) return true;
    if (!h.near) return (h.regions || []).some(r => regs.has(r));
    const re = new RegExp(h.near);
    return drawn.some(k => (P[k].ev || []).some(e => e.pk && e.y && re.test(e.pk) && e.y >= h.y - 30 && e.y <= (h.y2 || h.y) + 30));
  });
  return {base, yr, bands, y0, y1, hist, missing: ks.length - drawn.length};
}
function showLives(base) {
  current = "lives"; stop();
  base = base || sideTreeRoot();
  syncSideFromPerson(base);
  if (LV.base !== base) { LV.base = base; LV.ppy = 0; LV.sel = null; }
  treeLegend = `<div class="fanlegend"><b>Color: where each person was born</b>${countryKey()}
    <span><i style="background:var(--muted)"></i>Birth to death</span><span><i style="background:var(--muted);border-radius:50%"></i>Only the birth year known</span>
    <span><i style="border:1.5px dashed var(--ink);background:none"></i>Birth year estimated</span><span><i style="background:var(--accent);width:5px"></i>Earliest known on the line</span>
    <span><i style="background:var(--history);opacity:.45;width:5px"></i>Historical event</span></div>`;
  const si = sideInfo();
  const who = esc(si && si.both === base && SIDE === "both" ? sideWhosePlain("both") : base === ME.anchor ? yourWord(false) : known(base) ? firstName(base) + "'s" : yourWord(false));
  $("#view").innerHTML = `<div class="treeview"><div class="treebar">${sideSwitchHtml(true)}${treeSwitch("lives", base)}
    <span class="lvzoom"><button type="button" data-lz="out" aria-label="Zoom out: more years at once">&minus;</button><button type="button" data-lz="in" aria-label="Zoom in">+</button><button type="button" data-lz="fit">Fit all the years</button></span>
    <label class="kindepth">Show <select id="lvwhich"><option value="all">Every family line</option><option value="long"${LV.which === "long" ? " selected" : ""}>Lines of two or more people</option></select></label>
    <label class="lvhist"><input type="checkbox" id="lvhist"${LV.hist ? " checked" : ""}> History</label>
    <span class="hint">Each bar is one of ${who} ancestors. Tap a bar for details; scroll or drag sideways through the years.</span></div>
    <div class="lvwrap" id="lvwrap"><div class="lvscroll" id="lvscroll" tabindex="0" aria-label="Ancestors by year of birth"></div><div class="selcard" id="selcard" hidden></div></div><aside class="panel" id="panel"></aside></div>`;
  J.chain = []; J.map = null; J.line = null;
  LV.data = livesData(base);
  const box = $("#lvscroll");
  $("#lvwhich").addEventListener("change", e => { LV.which = e.target.value; drawLives(); });
  $("#lvhist").addEventListener("change", e => { LV.hist = e.target.checked; drawLives(); });
  $(".lvzoom").addEventListener("click", e => { const z = e.target.closest("[data-lz]")?.dataset.lz; if (z) livesZoom(z === "in" ? 1.6 : z === "out" ? 1 / 1.6 : 0); });
  // Pinch (two fingers on a phone, or a trackpad, which sends ctrl and the wheel) zooms the years; one finger scrolls.
  box.addEventListener("wheel", ev => { if (!ev.ctrlKey) return; ev.preventDefault(); livesZoom(Math.exp(-ev.deltaY * 0.01), ev.clientX); }, {passive: false});
  let pinch = null, drag = null, lvDragged = false;
  box.addEventListener("pointerdown", ev => {
    if (ev.pointerType !== "mouse" || ev.button !== 0) return;
    drag = [ev.clientX, ev.clientY, box.scrollLeft, box.scrollTop];
    lvDragged = false;
  });
  box.addEventListener("pointermove", ev => {
    if (!drag) return;
    const dx = ev.clientX - drag[0], dy = ev.clientY - drag[1];
    if (Math.abs(dx) + Math.abs(dy) > 6) {
      if (!lvDragged) { lvDragged = true; box.classList.add("dragging"); box.setPointerCapture(ev.pointerId); tip(); }
      box.scrollLeft = drag[2] - dx; box.scrollTop = drag[3] - dy;
    }
  });
  const endLvDrag = () => { if (drag) { drag = null; box.classList.remove("dragging"); } };
  box.addEventListener("pointerup", endLvDrag);
  box.addEventListener("pointercancel", endLvDrag);
  box.addEventListener("touchstart", ev => { if (ev.touches.length === 2) pinch = Math.abs(ev.touches[0].clientX - ev.touches[1].clientX) || 1; }, {passive: true});
  box.addEventListener("touchmove", ev => {
    if (ev.touches.length !== 2 || !pinch) return;
    ev.preventDefault();
    const d = Math.abs(ev.touches[0].clientX - ev.touches[1].clientX) || 1;
    if (Math.abs(d / pinch - 1) > 0.08) { livesZoom(d / pinch, (ev.touches[0].clientX + ev.touches[1].clientX) / 2); pinch = d; }
  }, {passive: false});
  box.addEventListener("touchend", ev => { if (ev.touches.length < 2) pinch = null; });
  box.addEventListener("click", ev => {
    if (lvDragged) { lvDragged = false; return; }
    const g = ev.target.closest("[data-k]");
    if (g) { tip(); livesSelect(g.dataset.k); return; }
    const hEl = ev.target.closest("[data-h]");
    if (hEl) { const h = LV.data.hist[+hEl.dataset.h]; tip(ev, `<b>${esc(h.title)}</b> ${h.y}${h.y2 ? "–" + h.y2 : ""}${h.text ? "<br>" + esc(h.text) : ""}`); }
  });
  box.addEventListener("pointerover", ev => {
    const g = ev.target.closest("[data-k],[data-h]"); if (!g) return;
    if (g.dataset.h) { const h = LV.data.hist[+g.dataset.h]; return tip(ev, `<b>${esc(h.title)}</b> ${h.y}${h.y2 ? "–" + h.y2 : ""}${h.text ? "<br>" + esc(h.text) : ""}`); }
    tip(ev, livesTip(g.dataset.k));
  });
  box.addEventListener("pointerout", ev => { if (ev.target.closest("[data-k],[data-h]")) tip(); });
  box.addEventListener("scroll", () => tip(), {passive: true});
  drawLives(true);
  renderPanelLite(LV.sel || base);
}
function livesTip(k) {
  const v = LV.data.yr[k], b = LV.data.bands.find(x => x.ks.includes(k)), rel = relLabel(k);
  const yrs = v.est ? `born about ${v.b} (estimated ${v.est})${v.d ? `, died ${v.d}` : ""}` : yearsOf(k);
  return `<b>${esc(P[k].n)}</b><br>${esc(yrs)}${rel ? "<br>" + esc(rel) : ""}${b && b.first === k ? `<br><i>The earliest person found on the ${esc(b.sn)} line</i>` : ""}`;
}
function livesSelect(k) {
  LV.sel = k;
  document.querySelectorAll("#lvscroll .lv").forEach(g => g.classList.toggle("sel", g.dataset.k === k));
  renderPanelLite(k);
  showSelCard(k);
}
// Zoom by a factor (0: fit every year on the screen), keeping the year under the pointer, or in the middle, where it is.
function livesZoom(f, clientX) {
  const box = $("#lvscroll"), d = LV.data; if (!box || !d) return;
  const r = box.getBoundingClientRect(), LW = LV.LW, view = box.clientWidth - LW;
  const px = clientX != null ? Math.max(0, Math.min(view, clientX - r.left - LW)) : view / 2;
  const year = d.y0 + (box.scrollLeft + px - 12) / LV.ppy;
  LV.ppy = f ? LV.ppy * f : -1;
  drawLives();
  box.scrollLeft = 12 + (year - d.y0) * LV.ppy - px;
}
function drawLives(first) {
  const box = $("#lvscroll"), d = LV.data; if (!box || !d) return;
  if (!d.bands.length) { box.innerHTML = `<p class="lvnone">No years are known yet for these ancestors.</p>`; return; }
  const narrow = box.clientWidth < 600, LW = LV.LW = narrow ? 96 : 160, AX = 34, LANE = 24, PAD = 8;
  const span = d.y1 - d.y0, fit = Math.max(0.05, (box.clientWidth - LW - 24) / span);
  if (LV.ppy < 0) LV.ppy = fit;
  if (!LV.ppy) LV.ppy = Math.max(fit, narrow ? 1.5 : 0);
  LV.ppy = Math.max(fit, Math.min(30, LV.ppy));
  const ppy = LV.ppy, W = Math.ceil(span * ppy) + 24, X = y => 12 + (y - d.y0) * ppy;
  const bands = d.bands.filter(b => LV.which !== "long" || b.ks.length > 1);
  let y = 0;
  const lay = bands.map(b => {
    // Each band packs its lives into as few rows as will not overlap.
    const ends = [];
    const items = b.ks.map(k => {
      const v = d.yr[k], x = X(v.b), x2 = v.d ? Math.max(x + 6, X(v.d)) : x;
      let lane = ends.findIndex(e => e < x - 4);
      if (lane < 0) { lane = ends.length; ends.push(0); }
      ends[lane] = v.d ? x2 : x + 7;
      return {k, v, x, x2, lane};
    });
    items.forEach(it => { it.next = Math.min(Infinity, ...items.filter(o => o.lane === it.lane && o.x > it.x).map(o => o.x)); });
    const h = Math.max(46, ends.length * LANE + 2 * PAD), out = {b, y, h, items};
    y += h;
    return out;
  });
  const HT = y, tw = s => s.length * 7.2;
  const step = [5, 10, 20, 25, 50, 100, 200].find(s => s * ppy >= 70) || 200;
  let grid = "", axis = "", labels = "", body = "";
  lay.forEach((L, i) => {
    grid += `<rect class="band${i % 2 ? " alt" : ""}" x="0" y="${L.y}" width="${W}" height="${L.h}"></rect>`;
    const fy = d.yr[L.b.first];
    labels += `<rect class="band${i % 2 ? " alt" : ""}" x="0" y="${L.y}" width="${LW}" height="${L.h}"></rect><text class="bname" x="10" y="${L.y + 21}">${esc(L.b.sn.length > (narrow ? 10 : 17) ? L.b.sn.slice(0, narrow ? 9 : 16) + "…" : L.b.sn)}</text>
      <text class="bsub" x="10" y="${L.y + 38}">${narrow ? "" : `${L.b.ks.length} ${L.b.ks.length === 1 ? "person" : "people"}, `}from ${fy.est ? "c. " : ""}${fy.b}</text>`;
  });
  for (let t = Math.ceil(d.y0 / step) * step; t <= d.y1; t += step) {
    grid += `<line class="grid" x1="${X(t)}" x2="${X(t)}" y1="0" y2="${HT}"></line>`;
    if (X(t) > 18) axis += `<text x="${X(t)}" y="20" text-anchor="middle">${t}</text>`;
  }
  if (LV.hist) d.hist.forEach((h, i) => {
    const x = X(h.y), w = h.y2 ? Math.max(3, X(h.y2) - x) : 1.5;
    const kind = h.y2 ? "hist rg" : "hist pt";  // a period is drawn fainter than a single year, so overlapping periods do not darken the chart
    grid += `<rect class="${kind}" data-h="${i}" x="${x}" y="0" width="${w}" height="${HT}"></rect>`;
    axis += `<rect class="${kind}" data-h="${i}" x="${x}" y="26" width="${Math.max(w, 3)}" height="8"></rect>`;
  });
  lay.forEach(L => L.items.forEach(({k, v, x, x2, lane, next}) => {
    const top = L.y + PAD + lane * LANE, cyy = top + LANE / 2, c = colorFor(k), est = !!v.est;
    let g = `<g class="lv${LV.sel === k ? " sel" : ""}" data-k="${k}">`;
    if (L.b.first === k) g += `<rect class="end" x="${x - 6}" y="${top + 1}" width="4" height="${LANE - 2}" rx="1"></rect>`;
    g += v.d
      ? `<rect x="${x}" y="${top + 3}" width="${x2 - x}" height="${LANE - 6}" rx="4" fill="${c}"${est ? ` fill-opacity=".25" stroke="${c}" stroke-width="1.5" stroke-dasharray="4 3"` : ""}></rect>`
      : `<circle cx="${x}" cy="${cyy}" r="6" fill="${est ? css("--surface") : c}"${est ? ` stroke="${c}" stroke-width="2" stroke-dasharray="3 2"` : ""}></circle>`;
    // The name inside the bar when it fits, else after it when there is room before the next life in the row.
    const nm = P[k].n, fn = firstName(k), inside = v.d ? x2 - x - 10 : 0, after = next - (v.d ? x2 : x + 7) - 12;
    const txt = [nm, fn].find(s => tw(s) <= inside);
    if (txt) g += `<text x="${x + 5}" y="${cyy + 1}" style="fill:${est ? css("--ink") : inkOn(c)}">${esc(txt)}</text>`;
    else { const t2 = [nm, fn].find(s => tw(s) <= after); if (t2) g += `<text class="out" x="${(v.d ? x2 : x + 7) + 5}" y="${cyy + 1}">${esc(t2)}</text>`; }
    body += g + `<rect class="hit" x="${x - 7}" y="${top}" width="${Math.max(14, (v.d ? x2 - x : 0) + 14)}" height="${LANE}"></rect></g>`;
  }));
  const keepX = box.scrollLeft, keepY = box.scrollTop;
  box.innerHTML = `<div class="lvgrid" style="grid-template-columns:${LW}px ${W}px">
    <div class="lvcorner" style="height:${AX}px">${d.missing ? `<span title="${d.missing} ancestors have no year to place them by">${d.missing} not shown</span>` : ""}</div>
    <svg class="lvaxis" width="${W}" height="${AX}" aria-hidden="true">${axis}</svg>
    <svg class="lvlabels" width="${LW}" height="${HT}" aria-hidden="true">${labels}</svg>
    <svg class="lvchart" width="${W}" height="${HT}" role="img" aria-label="Lives of ${lay.reduce((a, L) => a + L.items.length, 0)} ancestors, ${d.y0} to ${d.y1}">${grid}${body}</svg></div>`;
  if (first) box.scrollLeft = box.scrollWidth;   // start at the recent end, nearest the reader
  else { box.scrollLeft = keepX; box.scrollTop = keepY; }
}

// ---------- stories (stage 4): text scrolls, the map follows ----------
const ST = {allSides: false};
const CU = {kind: "", order: "chrono", q: "", imgOnly: false, allSides: false, spot: ""};
const CU_KINDS = {
  lawsuits: {id: "lawsuits", label: "Lawsuits & feuds", color: "var(--w-crafts)"},
  weather: {id: "weather", label: "Weather & daily life", color: "var(--ev-blue)"},
  wills: {id: "wills", label: "Wills & family drama", color: "var(--w-labor)"},
  survival: {id: "survival", label: "Work & survival", color: "var(--ev-green)"},
};
function expandToBothSides(stateObj, prop, forSideFn) {
  if (sideInfo()) {
    SIDE = "both";
    stateObj[prop] = !!(forSideFn && forSideFn("both").filtered);
  } else {
    stateObj[prop] = true;
  }
}
function syncSideForSlug(inOwn, inSp, stateObj, prop) {
  if (!sideInfo()) {
    if (!inOwn && stateObj && prop) stateObj[prop] = true;
    return;
  }
  if (!inOwn && inSp && SIDE === "own") SIDE = "spouse";
  else if (inOwn && !inSp && SIDE === "spouse") SIDE = "own";
  else if (!inOwn && !inSp && stateObj && prop) stateObj[prop] = true;
}
function storiesForSide(mode = SIDE, forceAll = false) {
  const all = D?.stories || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  if (forceAll) return {list: all, total: all.length, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const lineNames = new Set([...(myLines(mode) || []).map(l => l.sn), ...[...tset].map(k => P?.[k]?.sn).filter(Boolean)]);
  const matched = all.filter(st => {
    const pids = [...(st.people || []).map(x => String(x).replace(/^@|@$/g, "")), ...(st.steps || []).map(s => String(s.person || "").replace(/^@|@$/g, ""))].filter(Boolean);
    if (pids.length) return pids.some(p => tset.has(p));
    if (st.line) return lineNames.has(st.line);
    return true;
  });
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched, total: all.length, filtered: matched.length < all.length};
}
function personStories(k) {
  return (D?.stories || []).filter(st =>
    (st.people || []).some(x => String(x).replace(/^@|@$/g, "") === k) ||
    (st.steps || []).some(s => String(s.person || "").replace(/^@|@$/g, "") === k)
  ).map(st => ({slug: st.slug, title: st.title, line: st.line || ""}));
}
let ALL_SERVICE_CACHE = null, ALL_SERVICE_P = null;
function inferWarFromYear(y, tx = "") {
  const t = String(tx || "");
  if (/world war ii|\bwwii\b|15th air force|army air/i.test(t) || (y >= 1941 && y <= 1946)) return "World War II";
  if (/world war i|\bwwi\b|a\.e\.f\./i.test(t) || (y >= 1917 && y <= 1919)) return "World War I";
  if (/civil war|union|confed|c\.s\.a\./i.test(t) || (y >= 1861 && y <= 1865)) return "American Civil War";
  if (/black hawk/i.test(t) || (y >= 1831 && y <= 1833)) return "Black Hawk War";
  if (/1812/i.test(t) || (y >= 1812 && y <= 1815)) return "War of 1812";
  if (/revolution|continental|militia/i.test(t) && (!y || (y >= 1774 && y <= 1785))) return "American Revolutionary War";
  if (y >= 1774 && y <= 1784) return "American Revolutionary War";
  if (y >= 1754 && y <= 1763) return "Seven Years' War";
  return "Military service";
}
let ALL_SERVICE_D = null;
function buildAllService() {
  if (ALL_SERVICE_CACHE && ALL_SERVICE_P === P && ALL_SERVICE_D === D?.service) return ALL_SERVICE_CACHE;
  ALL_SERVICE_P = P; ALL_SERVICE_D = D?.service;
  const curated = [...(D?.service || [])];
  const have = new Set(curated.map(s => s.person));
  const auto = [];
  for (const [k, p] of Object.entries(P || {})) {
    if (!p || !p.n || p.lv || have.has(k)) continue;
    const milEvs = (p.ev || []).filter(e => /^Military/i.test(e.t || ""));
    if (!milEvs.length) continue;
    const ys = milEvs.map(e => e.y).filter(Boolean);
    const y0 = ys.length ? Math.min(...ys) : (p.by ? p.by + 22 : null);
    const txAll = milEvs.map(e => e.tx || "").filter(Boolean).join("; ");
    const war = inferWarFromYear(y0 || 0, txAll);
    const stops = milEvs.map(e => {
      const c = coords(e.pk);
      const evLow = (e.ev || "").toLowerCase();
      const sure = evLow.includes("direct") ? "record" : evLow.includes("index") ? "index" : evLow.includes("secondary") ? "secondary" : "lead";
      return {
        y: e.y || y0 || 0,
        date: e.d || (y0 ? `about ${Math.floor(y0)}` : "Recorded"),
        place: e.pl || "Recorded service",
        lat: c ? c[0] : null,
        lon: c ? c[1] : null,
        text: e.tx || e.t || "Military service recorded in the family tree.",
        src: (e.src && e.src[0]) ? e.src[0].split(",")[0] : "Family tree record",
        sure,
      };
    });
    if (!stops.some(s => s.lat != null)) {
      const homePk = homeOf(k), hc = homePk ? coords(homePk) : null;
      if (hc) {
        stops.unshift({
          y: p.by || y0 || 0,
          date: p.by ? String(p.by) : "Home place",
          place: PL[homePk]?.name || homePk,
          lat: hc[0],
          lon: hc[1],
          text: `${p.n}'s recorded home region.`,
          src: "Family tree vital / residence record",
          sure: "index",
        });
      }
    }
    auto.push({
      person: k,
      war,
      branch: /navy|mariner|sea/i.test(txAll) ? "Naval service" : /air force|aviation/i.test(txAll) ? "Air Forces" : "Military service",
      unit: txAll || war,
      summary: txAll ? `${p.n}: ${txAll}.` : `${p.n} has military service recorded during the ${war}.`,
      stops,
      auto: true,
    });
  }
  return (ALL_SERVICE_CACHE = [...curated, ...auto]);
}
function serviceForSide(mode = SIDE, forceAll = false) {
  const all = buildAllService();
  if (!all.length) return {list: [], total: 0, filtered: false};
  if (forceAll) return {list: all, total: all.length, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const matched = all.filter(s => s.person && tset.has(s.person));
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched, total: all.length, filtered: matched.length < all.length};
}
function curiositiesForSide(mode = SIDE, forceAll = false) {
  const all = D?.curiosities || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const scored = all.map((c, idx) => ({c, idx, hits: (c.people || []).filter(p => tset.has(p)).length}));
  if (forceAll) return {list: scored.sort((a, b) => (a.c.y || 9999) - (b.c.y || 9999) || a.idx - b.idx).map(x => x.c), total: all.length, filtered: false};
  const matched = scored.filter(x => x.hits > 0).sort((a, b) => (a.c.y || 9999) - (b.c.y || 9999) || a.idx - b.idx);
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched.map(x => x.c), total: all.length, filtered: matched.length < all.length};
}
function personCuriosities(k) {
  return (D?.curiosities || []).filter(c => (c.people || []).includes(k)).map(c => ({slug: c.slug, short: c.short || c.title, title: c.title}));
}
function storyReadMins(st) {
  if (st._mins) return st._mins;
  if (!st.steps && st.stepCount) return Math.max(2, Math.round(st.stepCount * 1.4));
  const txt = (st.steps || []).map(s => String(s.html || "").replace(/<[^>]+>/g, " ")).join(" ");
  const words = txt.trim().split(/\s+/).filter(Boolean).length;
  return (st._mins = Math.max(1, Math.round(words / 205)));
}
function storySwitchHtml(mode) {
  const stCnt = storiesForSide(SIDE, ST.allSides).list.length;
  const cuCnt = curiositiesForSide(SIDE, CU.allSides).list.length;
  const svCnt = serviceForSide(SIDE, SV.allSides).list.length;
  const hasCu = mode === "curiosities" || cuCnt > 0 || (!hasOwnBranchFilter() && (D?.curiosities || []).length > 0);
  const hasSv = mode === "service" || svCnt > 0 || (!hasOwnBranchFilter() && buildAllService().length > 0);
  if (!hasCu && !hasSv) return "";
  return `<div class="treeswitch storyswitch" role="group" aria-label="Stories view"><a href="#/stories" class="${mode === "stories" ? "on" : ""}">Branch chapters (${stCnt})</a>${hasCu ? `<a href="#/curiosities" class="${mode === "curiosities" ? "on" : ""}">Cabinet of curiosities (${cuCnt})</a>` : ""}${hasSv ? `<a href="#/service" class="${mode === "service" ? "on" : ""}">Military service (${svCnt})</a>` : ""}</div>`;
}
function cuKindIconSvg(kind) {
  if (kind === "lawsuits") return `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M8 2v12M4 14h8M3 5h10M3 5l-2 4h4L3 5zm10 0l-2 4h4l-2-4z"/></svg>`;
  if (kind === "weather") return `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="3.2"/><path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4"/></svg>`;
  if (kind === "wills") return `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M4 2.5h7.5a1.5 1.5 0 0 1 1.5 1.5v9.5H5.5A1.5 1.5 0 0 1 4 12V2.5z"/><path d="M6.5 5.5h4M6.5 8h4"/><circle cx="10" cy="11.2" r="1.4" fill="currentColor"/></svg>`;
  return `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="5.8"/><polygon points="8,4.2 9.4,8 8,11.8 6.6,8" fill="currentColor" stroke="none"/></svg>`;
}
function cuEmblemSvg(emblem) {
  if (emblem !== "cauldron") return "";
  return `<svg class="cuemblem" viewBox="0 0 52 60" width="48" height="56" role="img" aria-label="Blazon: on a silver shield, a black three-legged iron cauldron">
    <path d="M4 5h44v23c0 15.5-10.5 25-22 29C14.5 53 4 43.5 4 28V5z" fill="#f7f5f0" stroke="#5b5349" stroke-width="2"/>
    <path d="M7.5 8.5h37v19.5c0 13.2-8.8 21.5-18.5 25-9.7-3.5-18.5-11.8-18.5-25V8.5z" fill="none" stroke="#b5ada0" stroke-width="1"/>
    <path d="M18 22c0-6.5 16-6.5 16 0" fill="none" stroke="#1d1b18" stroke-width="2.1"/>
    <path d="M15.5 23h21l-1.5 2.5c1.8 3.2 1.5 8.5-2 11.2H19c-3.5-2.7-3.8-8-2-11.2L15.5 23z" fill="#1d1b18"/>
    <path d="M15.5 25.5c-2.6 0-2.6 4.2 0 4.2M36.5 25.5c2.6 0 2.6 4.2 0 4.2" fill="none" stroke="#1d1b18" stroke-width="1.9"/>
    <path d="M20.5 36l-2 7.5M26 36.5v7.2M31.5 36l2 7.5" stroke="#1d1b18" stroke-width="2.2" stroke-linecap="round"/>
  </svg>`;
}
function showStories() {
  current = "stories"; stop();
  const {list, total, filtered} = storiesForSide(SIDE, ST.allSides);
  const hasCu = curiositiesForSide(SIDE, CU.allSides).list.length > 0;
  const bsw = branchSwitchHtml(ST.allSides, storiesForSide);
  const sw = storySwitchHtml("stories");
  const topBar = (sw || bsw) ? `<div class="nbtopbar">${sw}${bsw}</div>` : "";
  let savedProg = {};
  try { savedProg = JSON.parse(localStorage.getItem("fh_story_prog") || "{}") || {}; } catch (e) {}
  $("#view").innerHTML = `<div class="records">${topBar}<h1>Stories</h1><p class="sub">Chapters of the family's history, one for each branch. As you read down a chapter, the map follows along.${hasCu ? ` Or flip through <a href="#/curiosities">Cabinet of curiosities</a> for short one-minute scenes from the archives.` : ""}</p>
    ${list.length ? `<div class="storylist">${list.map(st => {
      const mins = storyReadMins(st);
      const stepTotal = (st.steps || []).length || st.stepCount || 0;
      const atStep = savedProg[st.slug];
      const progNote = atStep > 0 && atStep < stepTotal - 1 ? ` · In progress` : "";
      const pids = [...(st.people || []), ...((st.steps || []).map(s => s.person).filter(Boolean))];
      const jTag = ST.allSides ? pids.map(p => joinedEntryFor(String(p).replace(/^@|@$/g, ""))?.label).find(Boolean) : "";
      return `<a class="storycard" href="#/story/${esc(st.slug)}"><div class="storymeta"><span class="k">${esc(st.line ? "The " + st.line + " line" : "Family chapter")}${jTag ? " · " + esc(jTag) : ""}</span><span class="readtime">${mins} min read${progNote}</span></div>
      <h2>${esc(st.title)}</h2><p>${esc(st.subtitle)}</p></a>`;
    }).join("")}</div>`
      : total ? `<div class="cuempty"><p>No narrative branch chapters have been written for ${esc(sideWhosePlain())} side yet.</p></div>` : "<p>No chapters yet.</p>"}
    ${filtered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="stallsides">${esc(scopeExpandLabel(total, "branch chapters"))}</button></p>` : ""}</div>`;
  $("#stallsides")?.addEventListener("click", () => { expandToBothSides(ST, "allSides", storiesForSide); showStories(); });
}
function showCuriosities(slug) {
  current = "curiosities"; stop();
  if (slug) {
    const target = (D?.curiosities || []).find(x => x.slug === slug);
    if (target) {
      const ownHits = curiositiesForSide("own").list.some(x => x.slug === slug);
      const spHits = curiositiesForSide("spouse").list.some(x => x.slug === slug);
      syncSideForSlug(ownHits, spHits, CU, "allSides");
      CU.kind = ""; CU.q = ""; CU.imgOnly = false; CU.spot = slug;
    }
  }
  const {list: sideList, total: totalAll, filtered: sideFiltered} = curiositiesForSide(SIDE, CU.allSides);
  const imgsOf = c => [...new Set((c.files || []).map(fn => FILEKEY[fn]).filter(k => k && IMG[k]))];
  const withImgCount = sideList.filter(c => imgsOf(c).length > 0).length;
  const usedKinds = Object.values(CU_KINDS).filter(kd => sideList.some(c => c.kind === kd.id));
  if (CU.kind && !usedKinds.some(kd => kd.id === CU.kind)) CU.kind = "";
  if (CU.imgOnly && !withImgCount) CU.imgOnly = false;
  const yrs = sideList.map(c => c.y).filter(Boolean);
  const spanTxt = yrs.length >= 2 ? `${Math.min(...yrs)}–${Math.max(...yrs)}` : "";

  $("#view").innerHTML = `<div class="records cuview">
    <div class="nbtopbar">${storySwitchHtml("curiosities")}${branchSwitchHtml(CU.allSides, curiositiesForSide)}</div>
    <div class="cuhero">
      <div>
        <h1>Cabinet of curiosities</h1>
        <p class="sub">Short, true one-minute scenes from court rolls, wills, tax books, and parish margins${spanTxt ? ` (${spanTxt})` : ""}, grounded in the original words of the record. Tap any ancestor's name to visit their page, or open a saved manuscript scan to inspect it closely.</p>
      </div>
      ${sideList.length ? `<button type="button" class="btn cudeal" id="cudeal">Deal a random scene</button>` : ""}
    </div>

    ${sideList.length ? `<div class="cucontrols">
      <div class="chips cuchips" role="group" aria-label="Filter by kind of episode">
        <button type="button" data-cukind="" aria-pressed="${String(!CU.kind && !CU.imgOnly)}">All scenes (${sideList.length})</button>
        ${usedKinds.map(kd => {
          const n = sideList.filter(c => c.kind === kd.id).length;
          return `<button type="button" data-cukind="${kd.id}" aria-pressed="${String(CU.kind === kd.id)}"><i class="nbdot" style="background:${kd.color}"></i>${esc(kd.label)} (${n})</button>`;
        }).join("")}
        ${withImgCount ? `<button type="button" data-cuimg="1" aria-pressed="${String(CU.imgOnly)}">With record scan (${withImgCount})</button>` : ""}
      </div>
      <div class="curow2">
        <input id="cuq" class="cusearch" type="search" placeholder="Search surname, place, or keyword..." aria-label="Search curiosity scenes" value="${esc(CU.q)}">
        <div class="treeswitch cuorder" role="group" aria-label="Sort order">
          <button type="button" data-cuord="chrono" class="${CU.order === "chrono" ? "on" : ""}" aria-pressed="${String(CU.order === "chrono")}">Oldest first</button>
          <button type="button" data-cuord="recent" class="${CU.order === "recent" ? "on" : ""}" aria-pressed="${String(CU.order === "recent")}">Newest first</button>
        </div>
      </div>
    </div>

    <p class="hint cucount" id="cucount" aria-live="polite"></p>
    <div class="cugrid" id="cugrid"></div>`
      : `<div class="cuempty"><p>No curiosity scenes have been curated for ${esc(sideWhosePlain())} side yet.</p></div>`}
    ${sideFiltered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="cuallsides">${esc(scopeExpandLabel(totalAll, "scenes"))}</button></p>` : ""}
  </div>`;

  const renderDeck = () => {
    const words = fold(CU.q).split(/\s+/).filter(Boolean);
    let vis = sideList.filter(c => {
      if (CU.kind && c.kind !== CU.kind) return false;
      if (CU.imgOnly && !imgsOf(c).length) return false;
      if (words.length) {
        const pNames = (c.people || []).filter(known).map(k => P[k].n).join(" ");
        const hay = fold(`${c.title} ${c.short || ""} ${c.region || ""} ${c.date || ""} ${c.quote || ""} ${c.quote_trans || ""} ${c.text || ""} ${pNames}`);
        if (!words.every(w => hay.includes(w))) return false;
      }
      return true;
    });
    vis = [...vis].sort((a, b) => CU.order === "recent" ? (b.y || 0) - (a.y || 0) : (a.y || 9999) - (b.y || 9999));

    const cntEl = $("#cucount"), gridEl = $("#cugrid");
    if (cntEl) {
      cntEl.textContent = vis.length === sideList.length
        ? `Showing all ${vis.length} archival scenes.`
        : `Showing ${vis.length} of ${sideList.length} scenes.`;
    }
    if (!gridEl) return;
    if (!vis.length) {
      gridEl.innerHTML = `<div class="cuempty"><p>No archival scenes match that filter.</p><button type="button" class="btn ghost" id="cureset">Show all scenes</button></div>`;
      $("#cureset")?.addEventListener("click", () => { CU.kind = ""; CU.q = ""; CU.imgOnly = false; const qEl = $("#cuq"); if (qEl) qEl.value = ""; renderDeck(); });
      return;
    }
    gridEl.innerHTML = vis.map(c => {
      const kd = CU_KINDS[c.kind] || CU_KINDS.survival;
      const who = (c.people || []).filter(known);
      const imgs = imgsOf(c);
      const isSpot = CU.spot === c.slug;
      const emb = cuEmblemSvg(c.emblem);
      return `<article class="cucard${isSpot ? " spotlight" : ""}" data-slug="${esc(c.slug)}">
        <div class="vycardtop cucardtop">
          <span class="cudate">${esc(c.date || c.y || "")}${c.region ? ` · ${esc(c.region)}` : ""}</span>
          <span class="vltiebadge cubadge" style="--tc:${kd.color}">${cuKindIconSvg(c.kind)}${esc(kd.label)}</span>
        </div>
        <h2>${esc(c.title)}</h2>
        ${c.quote ? `<blockquote class="cuquote${emb ? " with-emblem" : ""}">
          ${emb}
          <div>
            <p class="cuqorig">&ldquo;${esc(c.quote)}&rdquo;</p>
            ${c.quote_trans ? `<p class="cuqtrans">${esc(c.quote_trans)}</p>` : ""}
          </div>
        </blockquote>` : ""}
        ${who.length ? `<div class="nbwho">${who.map(k => {
          const rl = relLabel(k);
          const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
          return `<a class="nbperson" href="#/p/${k}"><b>${esc(P[k].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
        }).join("")}</div>` : ""}
        <p class="cubody">${esc(c.text || "")}</p>
        ${c.context_note ? `<p class="cuctx">${esc(c.context_note)}</p>` : ""}
        ${imgs.length ? `<div class="grid nbimgs cuimgs">${imgs.map(recCard).join("")}</div>` : ""}
        <div class="nblinks culinks">
          ${(c.links || []).map(lk => {
            const href = safeHref(lk.href);
            const ext = /^https?:/i.test(href);
            return ext
              ? `<a class="btn ghost nbsv" href="${esc(href)}" target="_blank" rel="noopener">${esc(lk.label)} &#8599;</a>`
              : `<a class="btn ghost nbsv" href="${esc(href)}">${esc(lk.label)} &rsaquo;</a>`;
          }).join("")}
          <button type="button" class="btn ghost nbsv" data-share="#/curiosities/${encodeURIComponent(c.slug)}" data-sharetitle="${esc(c.title)}" data-sharetext="${esc(c.title + (c.date ? " (" + c.date + ")" : ""))}">Share scene</button>
        </div>
        ${c.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(c.src)}</p></details>` : ""}
      </article>`;
    }).join("");
  };

  renderDeck();

  document.querySelectorAll(".cuchips [data-cukind]").forEach(b => b.addEventListener("click", () => {
    if (!b.dataset.cukind) { CU.kind = ""; CU.imgOnly = false; }
    else CU.kind = CU.kind === b.dataset.cukind ? "" : b.dataset.cukind;
    CU.spot = "";
    showCuriosities(null);
  }));
  document.querySelector(".cuchips [data-cuimg]")?.addEventListener("click", () => {
    CU.imgOnly = !CU.imgOnly;
    CU.spot = "";
    showCuriosities(null);
  });
  document.querySelectorAll(".cuorder [data-cuord]").forEach(b => b.addEventListener("click", () => {
    CU.order = b.dataset.cuord;
    document.querySelectorAll(".cuorder [data-cuord]").forEach(x => {
      const on = x.dataset.cuord === CU.order;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    });
    renderDeck();
  }));
  $("#cuq")?.addEventListener("input", e => { CU.q = e.target.value; CU.spot = ""; renderDeck(); });
  $("#cuallsides")?.addEventListener("click", () => { expandToBothSides(CU, "allSides", curiositiesForSide); showCuriosities(null); });
  $("#cudeal")?.addEventListener("click", () => {
    if (!sideList.length) return;
    const pool = sideList.length > 1 ? sideList.filter(c => c.slug !== CU.spot) : sideList;
    const pick = pool[Math.floor(Math.random() * pool.length)];
    CU.kind = ""; CU.q = ""; CU.imgOnly = false; CU.spot = pick.slug;
    showCuriosities(null);
    setTimeout(() => document.querySelector(`.cucard[data-slug="${CSS.escape(pick.slug)}"]`)?.scrollIntoView({behavior: "smooth", block: "center"}), 40);
  });

  if (slug && CU.spot === slug) {
    setTimeout(() => document.querySelector(`.cucard[data-slug="${CSS.escape(slug)}"]`)?.scrollIntoView({behavior: "smooth", block: "center"}), 60);
  }
}
const S = {map: null, obs: null, layers: null, i: -1, slug: null};
function showStory(st) {
  endStory(); current = "story"; stop();
  S.slug = st.slug;
  syncSideForSlug(
    storiesForSide("own").list.some(x => x.slug === st.slug),
    storiesForSide("spouse").list.some(x => x.slug === st.slug),
    ST, "allSides"
  );
  const steps = st.steps, chapters = storiesForSide(SIDE, ST.allSides).list.length ? storiesForSide(SIDE, ST.allSides).list : (D.stories || []);
  const at = chapters.indexOf(st), prevSt = at > 0 ? chapters[at - 1] : null, nextSt = at >= 0 ? chapters[at + 1] : null;
  const mins = storyReadMins(st);
  let resumeIdx = 0;
  try {
    const sp = JSON.parse(localStorage.getItem("fh_story_prog") || "{}") || {};
    if (sp[st.slug] > 0 && sp[st.slug] < steps.length - 1) resumeIdx = sp[st.slug];
  } catch (e) {}
  const resumeStep = resumeIdx ? steps[resumeIdx] : null;
  const resumeLabel = resumeStep ? [resumeStep.year ? Math.floor(resumeStep.year) : "", resumeStep.name || ""].filter(Boolean).join(" · ") || `Section ${resumeIdx + 1}` : "";
  $("#view").innerHTML = `<div class="story">
    <div class="storytext">
      <header class="storyhead"><a href="#/stories" class="back">&lsaquo; All stories</a>
        <div class="storymeta" style="margin-top:8px">${st.line ? `<span class="k">The ${esc(st.line)} line</span>` : ""}<span class="readtime">${mins} min read</span></div>
        <h1>${esc(st.title)}</h1><p>${esc(st.subtitle)}</p>
        ${resumeIdx ? `<div class="resumebar"><span>Saved place: <b>${esc(resumeLabel)}</b></span><button type="button" class="btn ghost" id="stresume" style="min-height:36px;padding:4px 14px;font-size:.88rem">Continue where you left off &rsaquo;</button></div>` : ""}
      </header>
      ${steps.map((x, i) => `<section class="step${x.kind === "note" ? " note" : ""}" data-i="${i}">
        ${x.kind === "step" ? `<div class="stepmeta">${x.year ? Math.floor(x.year) : ""}${x.name ? " · " + esc(x.name) : ""}</div>` : ""}
        ${x.html}
        ${x.person && known(x.person) ? `<p class="steplink"><a href="#/p/${x.person}">${esc(P[x.person].n)}: life, family and records &rsaquo;</a></p>` : ""}
        ${x.src ? `<details class="srcnote"><summary>About the sources</summary>${x.src}</details>` : ""}
      </section>`).join("")}
      <div class="storynav">${prevSt ? `<a class="btn ghost" href="#/story/${esc(prevSt.slug)}">&lsaquo; ${esc(prevSt.title)}</a>` : `<a class="btn ghost" href="#/stories">&lsaquo; All stories</a>`}
        ${nextSt ? `<a class="btn" href="#/story/${esc(nextSt.slug)}">Next chapter: ${esc(nextSt.title)} &rsaquo;</a>` : `<a class="btn" href="#/stories">All stories</a>`}
        <button class="btn ghost" type="button" data-print>Print this chapter</button></div>
      ${D.site?.story_footer ? `<p class="foot">${esc(D.site.story_footer)}</p>` : ""}
    </div>
    <div class="storymap"><button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button><div class="map" id="smap"></div><div class="yearbig" id="syear"></div></div>
  </div>`;
  viewRel($("#view"));
  window.scrollTo(0, 0);
  $("#stresume")?.addEventListener("click", () => {
    document.querySelector(`.step[data-i="${resumeIdx}"]`)?.scrollIntoView({behavior: "smooth", block: "start"});
  });
  S.map = initLeafletMap("smap", {zoomControl: true, scrollWheelZoom: false});
  S.pts = steps.filter(x => x.lat != null);
  if (S.map) {
    baseTiles(S.map, isDarkTheme());
    S.layers = L.layerGroup().addTo(S.map);
    S.pts.forEach(x => L.circleMarker([x.lat, x.lon], {radius: 5, color: css(x.lon > -30 ? "--map-europe" : "--map-america"), weight: 2, fillColor: css("--surface"), fillOpacity: 1})
      .bindTooltip(esc(x.name), {direction: "top"}).addTo(S.layers));
    for (let i = 1; i < S.pts.length; i++) {
      const a = [S.pts[i - 1].lat, S.pts[i - 1].lon], b = [S.pts[i].lat, S.pts[i].lon];
      const pts = isEurope(a) !== isEurope(b) ? arc(a, b) : [a, b];
      L.polyline(pts, {color: css("--muted"), weight: 1.5, opacity: .45, dashArray: "4 6"}).addTo(S.layers);
      S.pts[i].seg = L.polyline(pts, {color: css("--accent"), weight: 3, opacity: 0}).addTo(S.layers);
    }
    S.here = L.marker([0, 0], {icon: L.divIcon({className: "", html: '<div class="pulse"></div>', iconSize: [18, 18], iconAnchor: [9, 9]}), interactive: false, keyboard: false});
    if (S.pts.length) S.map.fitBounds(L.latLngBounds(S.pts.map(x => [x.lat, x.lon])), {padding: [30, 30]});
  }
  S.i = -1;
  S.obs = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) storyStep(steps, +e.target.dataset.i); }), {rootMargin: "-45% 0px -50% 0px"});
  document.querySelectorAll(".step").forEach(el => S.obs.observe(el));
  storyStep(steps, 0);
}
function storyStep(steps, i) {
  if (i === S.i) return;
  S.i = i;
  if (S.slug) {
    try {
      const sp = JSON.parse(localStorage.getItem("fh_story_prog") || "{}") || {};
      if (i >= steps.length - 1) delete sp[S.slug];
      else if (i > 0) sp[S.slug] = i;
      localStorage.setItem("fh_story_prog", JSON.stringify(sp));
    } catch (e) {}
  }
  document.querySelectorAll(".step").forEach(el => el.classList.toggle("on", +el.dataset.i === i));
  const x = steps[i];
  if (!S.map) return;
  if (x.kind === "note" || x.lat == null) {
    if (S.pts.length) S.map.flyToBounds(L.latLngBounds(S.pts.map(p => [p.lat, p.lon])), {padding: [30, 30], duration: 1.2});
    S.pts.forEach(p => p.seg && p.seg.setStyle({opacity: .9}));
    $("#syear").textContent = "";
    return;
  }
  const k = S.pts.indexOf(x);
  S.pts.forEach((p, j) => p.seg && p.seg.setStyle({opacity: j <= k ? .9 : 0}));
  S.here.setLatLng([x.lat, x.lon]).addTo(S.map);
  const prev = S.pts[k - 1];
  if (prev && Math.abs(prev.lon - x.lon) > 20) S.map.flyToBounds(L.latLngBounds([[prev.lat, prev.lon], [x.lat, x.lon]]), {padding: [40, 40], duration: 1.8});
  else S.map.flyTo([x.lat, x.lon], x.zoom || 8, {duration: 1.6});
  $("#syear").textContent = x.year ? Math.floor(x.year) : "";
}
function endStory() {
  if (S.obs) S.obs.disconnect();
  if (S.map) S.map.remove();
  S.obs = null; S.map = null;
}

// ---------- military service: a small map of each person's route, stop by stop ----------
const SV = {map: null, obs: null, layers: null, marks: [], i: -1, allSides: false};
const SURE = {record: ["His own record", "solid"], index: ["From an index", "solid"], unit: ["His unit's record, not his own", "hollow"], guess: ["A guess, no record", "guess"],
  secondary: ["A family or county history only, no record seen", "guess"], lead: ["An online memorial only, no record seen", "guess"]};
function sureLabel(s, sx) {
  const lab = (SURE[s] || [""])[0];
  if (sx === "F") return lab.replace(/\bHis\b/g, "Her").replace(/\bhis\b/g, "her");
  if (sx && sx !== "M") return lab.replace(/\bHis\b/g, "Their").replace(/\bhis\b/g, "their");
  return lab;
}
function showService(k) {
  endService(); current = "service"; stop();
  const all = buildAllService();
  const rec = k && all.find(x => x.person === k);
  if (!rec) {
    const {list: sideList, total, filtered} = serviceForSide(SIDE, SV.allSides);
    const wars = [...new Set(sideList.map(x => x.war))];
    const first = x => x.stops.find(s => s.y)?.y || 0;
    wars.sort((a, b) => Math.min(...sideList.filter(x => x.war === a).map(first)) - Math.min(...sideList.filter(x => x.war === b).map(first)));
    const bsw = branchSwitchHtml(SV.allSides, serviceForSide);
    const msw = mapSwitchHtml("service");
    const topBar = (storySwitchHtml("service") || msw || bsw) ? `<div class="nbtopbar">${storySwitchHtml("service")}${msw}${bsw}</div>` : "";
    $("#view").innerHTML = `<div class="records">${topBar}<h1>Military service</h1><p class="sub">Family members whose service is traced in the records, stop by stop. Open one to follow the route on a map.</p>
      ${wars.length ? wars.map(w => `<h2 class="svwar">${esc(w)}</h2><div class="storylist">${sideList.filter(x => x.war === w).map(x => {
        const rel = relLabel(x.person), yrs = yearsOf(x.person);
        return `<a class="storycard" href="#/service/${x.person}">
        <div class="k">${esc(x.branch)}${rel ? " · " + esc(rel) : ""}</div><h2>${esc(nameOf(x.person))}</h2>${yrs ? `<div class="dates" style="font-size:.9rem;margin:-2px 0 4px">${esc(yrs)}</div>` : ""}<p>${esc(x.unit)}</p></a>`;
      }).join("")}</div>`).join("")
        : total ? `<div class="cuempty"><p>No mapped military service routes have been curated for ${esc(sideWhosePlain())} side yet.</p></div>` : "<p>None yet.</p>"}
      ${filtered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="svallsides">${esc(scopeExpandLabel(total, "service routes"))}</button></p>` : ""}
      <p class="foot">Others in the tree have some record of service, or only a draft registration, and will be added as their records are checked.</p></div>`;
    $("#svallsides")?.addEventListener("click", () => { expandToBothSides(SV, "allSides", serviceForSide); showService(null); });
    return;
  }
  const stops = rec.stops, sx = P[k]?.sx, rel = relLabel(k);
  const proPoss = word(sx, "his", "her", "their"), proSubj = word(sx, "he", "she", "they");
  $("#view").innerHTML = `<div class="story service">
    <div class="storytext">
      <header class="storyhead"><a href="#/service" class="back">&lsaquo; All military service</a>${rel ? `<div class="rel" style="margin-top:6px">${esc(rel)}</div>` : ""}<h1>${esc(nameOf(k))}</h1>
        <p>${esc(rec.war)} · ${esc(rec.branch)}</p></header>
      <p class="svunit">${esc(rec.unit)}</p>
      <p class="svsum">${esc(rec.summary)}</p>
      <div class="svkey">${Object.entries(SURE).filter(([s]) => stops.some(x => x.sure === s)).map(([s, [, cls]]) => `<span><i class="dot ${cls}"></i>${esc(sureLabel(s, sx))}</span>`).join("")}</div>
      <ol class="svstops">${stops.map((x, i) => `<li class="${x.lat != null ? "placed" : ""} ${SURE[x.sure]?.[1] || ""}" data-i="${i}">
        <div class="when">${esc(x.date)}</div><div class="what">${esc(x.place)}</div><div>${esc(x.text)}</div>
        <div class="src">${esc(sureLabel(x.sure, sx))}. ${esc(x.src)}</div></li>`).join("")}</ol>
      <p class="steplink"><a href="#/p/${k}">${esc(nameOf(k))}: life, family and records &rsaquo;</a></p>
      <p class="foot">Places are approximate. Where only ${proPoss} unit's records survive, the map shows where the unit was, not where ${proSubj} stood.</p>
    </div>
    <div class="storymap"><button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button><div class="map" id="svmap"></div><div class="yearbig" id="svyear"></div></div>
  </div>`;
  window.scrollTo(0, 0);
  SV.map = initLeafletMap("svmap", {zoomControl: true, scrollWheelZoom: false, worldCopyJump: false});
  if (!SV.map) return;
  baseTiles(SV.map, isDarkTheme());
  SV.layers = L.layerGroup().addTo(SV.map);
  // Unwrap longitudes so a Pacific crossing runs west across the ocean, not east across the world.
  const pts = [];
  let prevLon = null;
  stops.forEach((x, i) => {
    if (x.lat == null) return;
    let lon = x.lon;
    if (prevLon != null) { while (lon - prevLon > 180) lon -= 360; while (prevLon - lon > 180) lon += 360; }
    prevLon = lon;
    pts.push({i, ll: [x.lat, lon], x});
  });
  for (let j = 1; j < pts.length; j++) {
    const a = pts[j - 1], b = pts[j], weak = [a.x.sure, b.x.sure].some(s => s !== "record" && s !== "index");
    const far = Math.abs(a.ll[1] - b.ll[1]) > 25 && isEurope(a.ll) !== isEurope(b.ll);
    L.polyline(far ? arc(a.ll, b.ll) : [a.ll, b.ll], {color: css("--accent"), weight: 2.5, opacity: .8, dashArray: weak ? "5 7" : null}).addTo(SV.layers);
  }
  SV.marks = [];
  pts.forEach((p, j) => {
    const cls = SURE[p.x.sure]?.[1] || "solid";
    const m = L.circleMarker(p.ll, {radius: 7, color: css("--accent"), weight: 2, dashArray: cls === "guess" ? "2 3" : null,
      fillColor: cls === "solid" ? css("--accent") : css("--surface"), fillOpacity: 1})
      .bindTooltip(`${j + 1}. ${esc(p.x.place)}`, {direction: "top"}).addTo(SV.layers);
    m.on("click", () => svFocus(p.i, true));
    SV.marks[p.i] = {m, ll: p.ll};
  });
  if (rec.center && pts.length < 2) SV.map.setView(rec.center.slice(0, 2), rec.center[2] || 6);
  else if (pts.length) SV.map.fitBounds(L.latLngBounds(pts.map(p => p.ll)), {padding: [30, 30], maxZoom: 12});
  else SV.map.setView([39, -77], 4);
  document.querySelectorAll(".svstops li").forEach(li => li.addEventListener("click", () => svFocus(+li.dataset.i, false)));
  SV.i = -1;
  SV.obs = new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting) { const idx = +e.target.dataset.i; if (idx !== SV.i) svFocus(idx, false); }
  }), {rootMargin: "-35% 0px -50% 0px"});
  document.querySelectorAll(".svstops li.placed").forEach(li => SV.obs.observe(li));
}
function svFocus(i, scroll) {
  SV.i = i;
  const rec = buildAllService().find(x => x.person === location.hash.split("/")[2]);
  document.querySelectorAll(".svstops li").forEach(li => li.classList.toggle("on", +li.dataset.i === i));
  const mk = SV.marks[i];
  if (mk) { SV.map.flyTo(mk.ll, Math.max(SV.map.getZoom(), 6), {duration: 1.2}); mk.m.openTooltip(); }
  const y = rec?.stops[i]?.y;
  $("#svyear").textContent = y ? Math.floor(y) : "";
  if (scroll) document.querySelector(`.svstops li[data-i="${i}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
}
function endService() { if (SV.obs) SV.obs.disconnect(); if (SV.map) SV.map.remove(); SV.obs = null; SV.map = null; SV.marks = []; SV.i = -1; }

// ---------- old neighborhoods: street-level walks through historical family cities ----------
const NB = {slug: null, map: null, obs: null, layers: null, marks: [], tileGroup: null, tileMode: "street", kind: "", allCities: false, i: -1, lockUntil: 0};
const NB_KINDS = [
  {id: "home", label: "Home", plural: "Homes", cls: "nb-home"},
  {id: "church", label: "Church", plural: "Churches", cls: "nb-church"},
  {id: "work", label: "Workplace or school", plural: "Work & schools", cls: "nb-work"},
  {id: "cemetery", label: "Cemetery", plural: "Cemeteries", cls: "nb-cemetery"},
  {id: "landmark", label: "Landmark", plural: "Landmarks", cls: "nb-landmark"},
];
const NB_KIND_BY_ID = Object.fromEntries(NB_KINDS.map(k => [k.id, k]));

function treeSetForRoots(roots) {
  const rootSet = new Set(roots), anc = {};
  for (const r of roots) Object.assign(anc, upMapC(r));
  const fams = Object.keys(F || {}).filter(f => F[f].h in anc || F[f].w in anc || rootSet.has(F[f].h) || rootSet.has(F[f].w));
  return new Set([...roots, ...Object.keys(anc), ...fams.flatMap(f => [F[f].h, F[f].w, ...(F[f].c || [])]).filter(Boolean)]);
}
function neighborhoodsForSide(mode = SIDE, forceAll = false) {
  const all = D?.neighborhoods || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const scored = all.map((nb, idx) => {
    let hits = 0;
    for (const st of (nb.stops || [])) if ((st.people || []).some(p => tset.has(p))) hits++;
    return {nb, idx, hits};
  });
  if (forceAll) return {list: scored.sort((a, b) => b.hits - a.hits || a.idx - b.idx).map(x => x.nb), total: all.length, filtered: false};
  const matched = scored.filter(x => x.hits > 0).sort((a, b) => b.hits - a.hits || a.idx - b.idx);
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched.map(x => x.nb), total: all.length, filtered: matched.length < all.length};
}
function personNeighborhoods(k) {
  const out = [];
  for (const nb of (D?.neighborhoods || [])) {
    let firstIdx = -1, count = 0, minY = 9999;
    (nb.stops || []).forEach((st, idx) => {
      if ((st.people || []).includes(k)) {
        if (firstIdx < 0) firstIdx = idx;
        count++;
        if (st.y != null && st.y < minY) minY = st.y;
      }
    });
    if (firstIdx >= 0) out.push({slug: nb.slug, short: nb.short || nb.city || nb.title, title: nb.title, stopIdx: firstIdx, count, minY});
  }
  out.sort((a, b) => b.count - a.count || a.minY - b.minY);
  return out.map(({slug, short, title, stopIdx}) => ({slug, short, title, stopIdx}));
}
function closestPeopleInNb(nb) {
  const uniq = [...new Set((nb.stops || []).flatMap(s => s.people || []))].filter(known);
  const own = upMapC(ME.anchor), spMap = {};
  for (const sp of spousesOf(ME.anchor)) Object.assign(spMap, upMapC(sp));
  const rank = k => (k in own ? own[k] : k in spMap ? 50 + spMap[k] : relLabel(k) ? 120 : 999);
  uniq.sort((a, b) => rank(a) - rank(b) || (P[b].by || 0) - (P[a].by || 0));
  return uniq.slice(0, 2);
}
function setNbTiles() {
  if (!NB.map) return;
  $("#nbmap")?.parentElement?.classList.toggle("aerial", NB.tileMode === "aerial");
  if (NB.tileGroup) NB.map.removeLayer(NB.tileGroup);
  NB.tileGroup = L.layerGroup().addTo(NB.map);
  if (NB.tileMode === "aerial") {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"
    }).addTo(NB.tileGroup);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}", {maxZoom: 19}).addTo(NB.tileGroup);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {maxZoom: 19}).addTo(NB.tileGroup);
  } else {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Tiles &copy; Esri, HERE, Garmin, USGS, &copy; OpenStreetMap contributors"
    }).addTo(NB.tileGroup);
  }
  NB.tileGroup.eachLayer(l => l.bringToBack && l.bringToBack());
}
function showNeighborhoods(slug, stopIdx) {
  endNeighborhoods(); current = "neighborhoods"; stop();
  const all = D.neighborhoods || [];
  const rec = slug && all.find(x => x.slug === slug);
  if (!rec) {
    NB.slug = null;
    const {list, total, filtered} = neighborhoodsForSide(SIDE, NB.allCities);
    $("#view").innerHTML = `<div class="records nbindex">
      <div class="nbtopbar">${mapSwitchHtml("neighborhoods")}${branchSwitchHtml(NB.allCities, neighborhoodsForSide)}</div>
      <h1>Walking the old neighborhoods</h1>
      <p class="sub">Follow the family block by block through the houses, churches, factories, schools, and cemeteries where they lived. Open a city to walk the street map, switch to an aerial view, or step onto the block in Google Street View today.</p>
      <div class="storylist nblist">${list.map(nb => {
        const counts = {};
        (nb.stops || []).forEach(s => { counts[s.kind || "landmark"] = (counts[s.kind || "landmark"] || 0) + 1; });
        const pills = NB_KINDS.filter(k => counts[k.id]).map(k => `<span class="nbpill"><i class="nbdot ${k.cls}"></i>${counts[k.id]} ${counts[k.id] === 1 ? k.label.toLowerCase() : k.plural.toLowerCase()}</span>`).join("");
        const close = closestPeopleInNb(nb).map(k => {
          const rl = relLabel(k);
          return `${esc(P[k].n)}${rl ? ` (${esc(rl.toLowerCase().replace(/^your /, "your "))})` : ""}`;
        });
        return `<a class="storycard nbcard" href="#/neighborhoods/${encodeURIComponent(nb.slug)}">
          <div class="k">${esc(nb.city || "")}${nb.span ? " · " + esc(nb.span) : ""} · ${(nb.stops || []).length} stops</div>
          <h2>${esc(nb.title)}</h2>
          <p>${esc(nb.subtitle || nb.summary || "")}</p>
          <div class="nbpills">${pills}</div>
          ${close.length ? `<div class="nbclose">Includes ${close.join(" and ")}</div>` : ""}
        </a>`;
      }).join("") || (total ? `<div class="cuempty"><p>No street-level neighborhood tours have been curated for ${esc(sideWhosePlain())} side yet.</p></div>` : "<p>No neighborhood tours yet.</p>")}</div>
      ${filtered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="nballcities">${esc(scopeExpandLabel(total, "family cities"))}</button></p>` : ""}
    </div>`;
    $("#nballcities")?.addEventListener("click", () => { expandToBothSides(NB, "allCities", neighborhoodsForSide); showNeighborhoods(null, null); });
    return;
  }

  syncSideForSlug(
    neighborhoodsForSide("own").list.some(x => x.slug === rec.slug),
    neighborhoodsForSide("spouse").list.some(x => x.slug === rec.slug),
    NB, "allCities"
  );
  NB.slug = rec.slug;
  NB.kind = "";
  const stops = rec.stops || [];
  const countKind = id => stops.filter(s => (s.kind || "landmark") === id).length;
  const tabPool = neighborhoodsForSide(SIDE, NB.allCities).list;
  const otherTabs = (tabPool.length ? tabPool : all).map(nb => `<a href="#/neighborhoods/${encodeURIComponent(nb.slug)}" class="nbcitypill${nb.slug === rec.slug ? " on" : ""}">${esc(nb.short || nb.title)}</a>`).join("");

  $("#view").innerHTML = `<div class="story nbhood">
    <div class="storytext nbtext">
      <header class="storyhead nbhead">
        <a href="#/neighborhoods" class="back">&lsaquo; All neighborhoods</a>
        ${all.length > 1 ? `<nav class="nbcities" aria-label="Other neighborhoods">${otherTabs}</nav>` : ""}
        <div class="stepmeta" style="margin-top:12px">${esc(rec.city || "")}${rec.span ? " · " + esc(rec.span) : ""}</div>
        <h1>${esc(rec.title)}</h1>
        <p>${esc(rec.summary || rec.subtitle || "")}</p>
      </header>
      <div class="chips nbchips" role="group" aria-label="Filter stops by kind">
        <button type="button" data-nbkind="" aria-pressed="true">All (${stops.length})</button>
        ${NB_KINDS.filter(k => countKind(k.id)).map(k => `<button type="button" data-nbkind="${k.id}" aria-pressed="false"><i class="nbdot ${k.cls}"></i>${esc(k.plural)} (${countKind(k.id)})</button>`).join("")}
      </div>
      <ol class="nbstops">${stops.map((st, i) => {
        const kd = NB_KIND_BY_ID[st.kind] || NB_KIND_BY_ID.landmark;
        const placed = st.lat != null && st.lon != null;
        const who = (st.people || []).filter(known);
        const imgs = [...new Set((st.files || []).map(fn => FILEKEY[fn]).filter(k => k && IMG[k]))];
        const mapQ = encodeURIComponent(st.address || `${st.lat},${st.lon}`);
        const hasSv = placed && st.streetview !== false && !st.approx;
        return `<li class="nbstop${placed ? " placed" : ""}" data-i="${i}" data-kind="${esc(kd.id)}">
          <div class="nbstophead">
            <span class="nbnum ${kd.cls}">${i + 1}</span>
            <span class="nbkind">${esc(kd.label)}</span>
            ${st.years ? `<span class="when">· ${esc(st.years)}</span>` : ""}
          </div>
          <h2>${esc(st.title)}</h2>
          ${st.address ? `<div class="nbaddr">${esc(st.address)}${st.approx ? ' <span class="badge">Approximate spot</span>' : ""}</div>` : ""}
          ${who.length ? `<div class="nbwho">${who.map(p => {
            const rl = relLabel(p);
            const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
            return `<a class="nbperson" href="#/p/${p}"><b>${esc(P[p].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
          }).join("")}</div>` : ""}
          <p class="nbbody">${esc(st.text || "")}</p>
          ${st.today ? `<p class="nbtoday"><strong>Today:</strong> ${esc(st.today)}</p>` : ""}
          ${imgs.length ? `<div class="grid nbimgs">${imgs.map(recCard).join("")}</div>` : ""}
          ${placed ? `<div class="nblinks">
            ${hasSv ? `<a class="btn ghost nbsv" href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${st.lat},${st.lon}" target="_blank" rel="noopener">Street View today &#8599;</a>` : ""}
            <a class="btn ghost nbsv" href="https://www.google.com/maps/search/?api=1&query=${mapQ}" target="_blank" rel="noopener">${hasSv ? "Google Maps &#8599;" : "Open on Google Maps &#8599;"}</a>
          </div>` : ""}
          ${st.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(st.src)}</p></details>` : ""}
        </li>`;
      }).join("")}</ol>
      <p class="foot">Tap any stop or numbered pin to zoom to that block. Street View and Google Maps open in a new tab.</p>
    </div>
    <div class="storymap nbmap">
      <button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button>
      <div class="nbmapbar">
        <div class="treeswitch nblayers" role="group" aria-label="Map style">
          <button type="button" data-nblayer="street" class="${NB.tileMode === "street" ? "on" : ""}" aria-pressed="${String(NB.tileMode === "street")}">Street map</button>
          <button type="button" data-nblayer="aerial" class="${NB.tileMode === "aerial" ? "on" : ""}" aria-pressed="${String(NB.tileMode === "aerial")}">Aerial photo</button>
        </div>
        <button type="button" class="btn ghost nbfit" id="nbfit">All stops</button>
      </div>
      <div class="map" id="nbmap"></div>
      <div class="yearbig" id="nbyear"></div>
    </div>
  </div>`;

  window.scrollTo(0, 0);
  NB.map = initLeafletMap("nbmap", {zoomControl: true, scrollWheelZoom: false});
  if (!NB.map) return;
  setNbTiles();
  NB.layers = L.layerGroup().addTo(NB.map);

  const drawPins = fit => {
    NB.layers.clearLayers();
    NB.marks = [];
    const vis = [];
    stops.forEach((st, i) => {
      if (st.lat == null || st.lon == null) return;
      const kd = NB_KIND_BY_ID[st.kind] || NB_KIND_BY_ID.landmark;
      if (NB.kind && kd.id !== NB.kind) return;
      vis.push({i, ll: [st.lat, st.lon], st, kd});
    });
    if (!NB.kind && vis.length >= 2) {
      L.polyline(vis.map(v => v.ll), {color: css("--accent"), weight: 2, opacity: .45, dashArray: "5 7"}).addTo(NB.layers);
    }
    vis.forEach(v => {
      const icon = L.divIcon({
        className: "nbpinwrap",
        html: `<div class="nbpin ${v.kd.cls}${NB.i === v.i ? " on" : ""}" data-pini="${v.i}">${v.i + 1}</div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      });
      const m = L.marker(v.ll, {icon, zIndexOffset: NB.i === v.i ? 1000 : 0})
        .bindTooltip(`${v.i + 1}. ${esc(v.st.title)}${v.st.years ? " (" + esc(v.st.years) + ")" : ""}`, {direction: "top", offset: [0, -14]})
        .addTo(NB.layers);
      m.on("click", () => nbFocus(v.i, true, true));
      NB.marks[v.i] = {m, ll: v.ll, st: v.st, kd: v.kd};
    });
    if (fit) {
      if (vis.length >= 2) NB.map.fitBounds(L.latLngBounds(vis.map(v => v.ll)), {padding: [42, 42], maxZoom: 15});
      else if (vis.length === 1) NB.map.setView(vis[0].ll, 16);
      else if (rec.center) NB.map.setView(rec.center.slice(0, 2), rec.center[2] || 13);
    }
  };
  drawPins(true);

  document.querySelectorAll(".nbmapbar [data-nblayer]").forEach(b => b.addEventListener("click", () => {
    NB.tileMode = b.dataset.nblayer;
    document.querySelectorAll(".nbmapbar [data-nblayer]").forEach(x => {
      const on = x.dataset.nblayer === NB.tileMode;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    });
    setNbTiles();
  }));
  $("#nbfit")?.addEventListener("click", () => {
    const pts = NB.marks.filter(Boolean).map(x => x.ll);
    if (pts.length >= 2) NB.map.flyToBounds(L.latLngBounds(pts), {padding: [42, 42], maxZoom: 15, duration: .9});
    else if (pts.length === 1) NB.map.flyTo(pts[0], 15, {duration: .9});
  });
  document.querySelectorAll(".nbchips [data-nbkind]").forEach(b => b.addEventListener("click", () => {
    NB.kind = NB.kind === b.dataset.nbkind ? "" : b.dataset.nbkind;
    document.querySelectorAll(".nbchips [data-nbkind]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.nbkind === NB.kind)));
    document.querySelectorAll(".nbstops .nbstop").forEach(li => { li.hidden = !!(NB.kind && li.dataset.kind !== NB.kind); });
    NB.i = -1;
    drawPins(true);
  }));
  document.querySelectorAll(".nbstops .nbstop").forEach(li => li.addEventListener("click", ev => {
    if (ev.target.closest("a, button, summary, details")) return;
    nbFocus(+li.dataset.i, false, true);
  }));

  NB.obs = new IntersectionObserver(es => es.forEach(e => {
    if (Date.now() < NB.lockUntil) return;
    if (e.isIntersecting) {
      const idx = +e.target.dataset.i;
      if (idx !== NB.i) nbFocus(idx, false, false);
    }
  }), {rootMargin: "-32% 0px -52% 0px"});
  document.querySelectorAll(".nbstops .nbstop.placed").forEach(li => NB.obs.observe(li));

  if (stopIdx != null && Number.isFinite(stopIdx) && stops[stopIdx]) {
    NB.lockUntil = Date.now() + 1100;
    clearTimeout(NB.tmr);
    NB.tmr = setTimeout(() => { if (current === "neighborhoods" && NB.map) nbFocus(stopIdx, true, true); }, 60);
  }
}
function nbFocus(i, scroll, fromClick) {
  if (fromClick) NB.lockUntil = Date.now() + 950;
  NB.i = i;
  document.querySelectorAll(".nbstops .nbstop").forEach(li => li.classList.toggle("on", +li.dataset.i === i));
  NB.marks.forEach((mk, idx) => {
    if (!mk) return;
    mk.m.setZIndexOffset(idx === i ? 1000 : 0);
    const el = mk.m.getElement()?.querySelector(".nbpin");
    if (el) el.classList.toggle("on", idx === i);
  });
  const mk = NB.marks[i];
  if (mk && NB.map) {
    const z = fromClick ? (mk.st.approx ? 15 : 17) : Math.max(NB.map.getZoom(), mk.st.approx ? 14 : 16);
    NB.map.flyTo(mk.ll, z, {duration: 1.0});
    mk.m.openTooltip();
  }
  const y = mk?.st?.y;
  const yEl = $("#nbyear");
  if (yEl) yEl.textContent = y ? Math.floor(y) : "";
  if (scroll) document.querySelector(`.nbstops .nbstop[data-i="${i}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
}
function endNeighborhoods() {
  clearTimeout(NB.tmr);
  if (NB.obs) NB.obs.disconnect();
  if (NB.map) NB.map.remove();
  NB.obs = null; NB.map = null; NB.layers = null; NB.tileGroup = null; NB.marks = []; NB.i = -1;
}

// ---------- across the atlantic: immigrant ships, ports, and crossings ----------
const VY = {map: null, obs: null, layers: null, focusLayer: null, items: [], filter: "documented", port: "", order: "chrono", allSides: false, slug: null, i: -1, lockUntil: 0, cache: null, tmr: null};
const VY_SURE = {
  manifest: {label: "Passenger list saved", badge: ["Original passenger list", "green", 1], solid: true},
  ship_record: {label: "Named ship in record", badge: ["Named ship in record", "green", 0], solid: true},
  probable_ship: {label: "Probable ship match", badge: ["Probable ship match", "amber", 1], solid: true},
  emigration: {label: "Emigration or citizenship record", badge: ["Emigration or citizenship record", "blue", 0], solid: false},
  sought: {label: "Ship still sought", badge: ["Ship manifest still sought", "amber", 0], solid: false},
};
const NA_PLACE_RE = /\b(USA|United States|British America|New Netherlands|New Amsterdam|New England|Canada|Pennsylvania|Virginia|Massachusetts|Connecticut|Maryland|North Carolina|South Carolina|Rhode Island|New Hampshire|Maine|Vermont|New York|New Jersey|Delaware|Kentucky|Ohio|Indiana|Missouri|Wisconsin|Louisiana|Illinois|Nebraska|Iowa|Michigan|Minnesota|Texas|California|Washington|Oregon|Kansas|Colorado|Florida|Georgia|Tennessee|West Virginia|New Orleans|Baltimore|Philadelphia|Boston)\b/i;
const EU_PLACE_RE = /\b(Germany|Deutschland|France|Ireland|Scotland|England|Wales|Britain|United Kingdom|Poland|Polska|Prussia|Switzerland|Netherlands|Holland|Belgium|Sweden|Norway|Denmark|Italy|Austria|Bohemia|Heiliges|Westphalen|Westfalen|Kurhessen|Kurpfalz|Hannover|Hanover|Baden|Oldenburg|Sachsen|Mecklenburg|Hessen|Bayern|Pfalz|Palatinate|Alsace|Normandie|Europe)\b/i;
const isNaPlace = pk => !!(pk && NA_PLACE_RE.test(pk));
const isEuPlace = pk => !!(pk && !isNaPlace(pk) && EU_PLACE_RE.test(pk));

function parseShipFromEvent(ev) {
  const blob = [ev.tx || "", ...(ev.nt || []), ...(ev.src || [])].join(" ; ");
  const m1 = /Ship name:\s*["']([^"']+)["']/i.exec(blob);
  if (m1) return m1[1].trim();
  const re = /\b(?:ship|bark|barque|brig|steamer|s\.s\.)\s+(?:the\s+)?([A-Z][A-Za-z0-9 &'’-]{1,26}?)(?=[,;.)"']|\s+(?:from|under|master|capt|arrived|qualif|bound|at\b|in\s+\d{4}|with\b|\d{4}))/gi;
  for (let m; (m = re.exec(blob));) {
    const cand = m[1].trim().replace(/\s+/g, " ");
    if (!/^(?:list|lists|passenger|passengers|manifest|index|from|to|of|unknown|record|rolls?)\b/i.test(cand)) return cand;
  }
  return "";
}
function parseDepPortFromEvent(ev) {
  const blob = [ev.pk || "", ev.tx || "", ...(ev.nt || []), ...(ev.src || [])].join(" ; ");
  const mTo = /^(.+?,\s*(?:England|Scotland|Ireland|Wales|France|Germany|Netherlands))\s+to\s+/i.exec(ev.pk || "");
  if (mTo) return mTo[1].trim();
  const mFrom = /\b(?:from|departed|sailed from)\s+(Le Havre|Havre-de-Gr[aâ]ce|Havre|Bremen|Bremerhaven|Hamburg|Liverpool|Rotterdam|London|Ipswich|Plymouth|Bristol|Southampton)\b/i.exec(blob);
  if (!mFrom) return "";
  const raw = mFrom[1];
  if (/havre/i.test(raw)) return "Le Havre, France";
  if (/bremen/i.test(raw)) return "Bremen, Germany";
  if (/hamburg/i.test(raw)) return "Hamburg, Germany";
  if (/liverpool/i.test(raw)) return "Liverpool, England";
  if (/rotterdam/i.test(raw)) return "Rotterdam, Netherlands";
  if (/london/i.test(raw)) return "London, England";
  if (/ipswich/i.test(raw)) return "Ipswich, Suffolk, England";
  if (/plymouth/i.test(raw)) return "Plymouth, Devon, England";
  if (/bristol/i.test(raw)) return "Bristol, Gloucestershire, England";
  return raw;
}
function portLabelShort(s) {
  if (!s) return "";
  if (/New York/i.test(s)) return "New York";
  if (/New Orleans/i.test(s)) return "New Orleans";
  if (/Baltimore/i.test(s)) return "Baltimore";
  if (/Philadelphia|Delaware River/i.test(s)) return "Philadelphia";
  if (/Boston|Massachusetts Bay|Salem|Sandwich|Plymouth/i.test(s)) return "New England";
  if (/Norfolk|Fort Germanna|Virginia/i.test(s)) return "Virginia";
  if (/Maryland|St\. Mary/i.test(s)) return "Maryland";
  return s.split(",")[0].trim();
}
function buildAllVoyages() {
  if (VY.cache && VY.cacheD === D) return VY.cache;
  VY.cacheD = D;
  const curated = (D?.voyages || []).map(v => ({...v, auto: false}));
  const covered = new Set(curated.flatMap(v => v.people || []));
  // Synthesize crossings for any non-living transatlantic immigrant not already in curated voyages.json.
  const rawAuto = [];
  for (const k of Object.keys(P || {})) {
    const p = P[k];
    if (!p || p.lv || !p.n || covered.has(k)) continue;
    const evs = p.ev || [];
    const bEv = evs.find(e => /Born|Christened|Baptized/.test(e.t) && e.pk);
    if (bEv && isNaPlace(bEv.pk)) continue;
    const euEv = bEv && isEuPlace(bEv.pk) ? bEv : evs.find(e => !/^Military/i.test(e.t) && isEuPlace(e.pk));
    const imEv = evs.find(e => /Immigrated|Arrival/.test(e.t) && (isNaPlace(e.pk) || !e.pk));
    const emEv = evs.find(e => e.t === "Emigrated" && isEuPlace(e.pk));
    const naEv = imEv && isNaPlace(imEv.pk) ? imEv : evs.find(e => !/^Military/i.test(e.t) && isNaPlace(e.pk));
    if (!((euEv && naEv) || (imEv && isNaPlace(imEv.pk)))) continue;
    const ship = (imEv && parseShipFromEvent(imEv)) || (emEv && parseShipFromEvent(emEv)) || "";
    const depPort = (imEv && parseDepPortFromEvent(imEv)) || (emEv && parseDepPortFromEvent(emEv)) || "";
    const toPk = imEv && isNaPlace(imEv.pk) && !/\sto\s/i.test(imEv.pk) ? imEv.pk : "";
    const settleEv = evs.find(e => !/Immigrated|Arrival|Military/.test(e.t) && isNaPlace(e.pk)) || naEv;
    const settlePk = settleEv ? settleEv.pk : toPk;
    const origPk = euEv ? euEv.pk : "";
    const isLateOnly = !imEv && !emEv && naEv && (/Died|Buried|Will|Probate/.test(naEv.t) || (p.by && naEv.y && naEv.y - p.by > 42));
    const y = (imEv && imEv.y) || (emEv && emEv.y) || (isLateOnly ? Math.min(naEv.y, (p.by || naEv.y - 35) + 28) : naEv?.y) || (p.by ? p.by + 25 : 1700);
    const dateStr = (imEv && imEv.d) || (emEv && emEv.d) || (naEv && naEv.y ? `before ${Math.floor(naEv.y)}` : "");
    const imgs = [...new Set((imEv?.src || []).flatMap(s => {
      const m = s.match(/sources\/([^ ;),]+\.(?:jpe?g|png))/gi) || [];
      return m.map(x => FILEKEY[x.replace(/^sources\//i, "")]).filter(Boolean);
    }))];
    const sure = imgs.length ? "manifest" : ship ? "ship_record" : (imEv || emEv) ? "emigration" : "sought";
    const srcList = [...(imEv?.src || []), ...(emEv?.src || [])];
    rawAuto.push({k, ship, depPort, toPk, settlePk, origPk, y, dateStr, sure, src: srcList[0] || "", files: imgs});
  }
  // Group auto-detected immigrants who crossed on the same named ship in the same year, or married couples / parent-child in the same family.
  const groups = [], byShipKey = {};
  const famKeyOf = r => {
    if (r.ship) return `ship:${r.ship.toLowerCase()}:${Math.round(r.y)}`;
    const fids = [...(P[r.k]?.fams || []), ...(P[r.k]?.famc || [])].sort();
    const reg = portLabelShort(r.toPk || r.settlePk);
    return fids.length ? `fam:${fids[0]}:${reg}:${Math.floor(r.y / 25)}` : `solo:${r.k}`;
  };
  for (const r of rawAuto) {
    const gk = famKeyOf(r);
    if (byShipKey[gk]) byShipKey[gk].members.push(r);
    else { const g = {gk, members: [r]}; byShipKey[gk] = g; groups.push(g); }
  }
  const autoCards = groups.map(g => {
    const ms = g.members.sort((a, b) => (P[a.k]?.by || 9999) - (P[b.k]?.by || 9999));
    const lead = ms.find(m => m.ship) || ms.find(m => m.toPk) || ms[0];
    const pids = ms.map(m => m.k);
    const ship = lead.ship;
    const origPk = lead.origPk || ms.find(m => m.origPk)?.origPk || "";
    const dep = lead.depPort || ms.find(m => m.depPort)?.depPort || "";
    const toPk = lead.toPk || ms.find(m => m.toPk)?.toPk || "";
    const settlePk = lead.settlePk || ms.find(m => m.settlePk)?.settlePk || "";
    const origLL = coords(origPk);
    const fromLL = coords(dep) || (dep ? coords(dep + ", USA") : null);
    const toLL = coords(toPk);
    const settleLL = coords(settlePk);
    const namesShort = pids.length === 1 ? P[pids[0]].n : pids.length === 2 ? `${P[pids[0]].n} & ${P[pids[1]].n}` : `${P[pids[0]].n} & family (${pids.length})`;
    const title = ship ? `Ship ${ship}` : namesShort;
    const origLabel = PL[origPk]?.name || (origPk ? origPk.replace(/, (USA|British America)$/, "") : "Europe");
    const settleLabel = PL[settlePk]?.name || (settlePk ? settlePk.replace(/, (USA|British America)$/, "") : "North America");
    const toLabel = PL[toPk]?.name || (toPk ? toPk.replace(/, (USA|British America)$/, "") : "");
    const passengers = {};
    ms.forEach(m => {
      const by = P[m.k]?.by;
      if (by && lead.y && lead.y - by >= 0 && lead.y - by < 95 && ship) passengers[m.k] = `age about ${Math.max(0, Math.floor(lead.y - by))}`;
    });
    const text = ship
      ? `${namesShort} crossed from ${dep || origLabel} aboard the ${ship}${lead.dateStr ? " (" + lead.dateStr + ")" : ""}${toLabel ? ", arriving at " + toLabel : ""}${settleLabel && settleLabel !== toLabel ? " and settling in " + settleLabel : ""}.`
      : `Records place ${namesShort} first in ${origLabel} and later in ${settleLabel}${lead.dateStr ? " (" + lead.dateStr + ")" : ""}; no passenger manifest has yet been matched.`;
    return {
      slug: `auto-${pids[0].toLowerCase()}`,
      title,
      ship,
      date: lead.dateStr || (lead.y ? `about ${Math.floor(lead.y)}` : ""),
      y: lead.y || 1750,
      sure: lead.sure,
      origin: origLabel !== "Europe" ? origLabel : "",
      origin_ll: origLL,
      from: dep ? dep.split(",")[0] + (dep.includes(",") ? "," + dep.split(",").slice(-1)[0] : "") : "",
      from_ll: fromLL,
      to: toLabel,
      to_ll: toLL,
      settle: settleLabel !== toLabel ? settleLabel : "",
      settle_ll: settleLL,
      people: pids,
      passengers,
      text,
      src: lead.src,
      files: [],
      auto: true,
    };
  });
  return (VY.cache = [...curated, ...autoCards].sort((a, b) => (a.y || 9999) - (b.y || 9999)));
}
function hasVoyages() {
  return (D?.voyages || []).length > 0 || buildAllVoyages().length > 0;
}
function voyagesForSide(mode = SIDE, forceAll = false) {
  const all = buildAllVoyages();
  if (!all.length) return {list: [], total: 0, filtered: false};
  if (forceAll) return {list: all, total: all.length, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const matched = all.filter(v => (v.people || []).some(p => tset.has(p)));
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched, total: all.length, filtered: matched.length < all.length};
}
function personVoyages(k) {
  return buildAllVoyages().filter(v => (v.people || []).includes(k));
}
function voyageArc(a, b, offsetDeg = 0) {
  const pts = [], n = 36, lift = Math.abs(b[1] - a[1]) * 0.16 + offsetDeg;
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    pts.push([a[0] + (b[0] - a[0]) * t + Math.sin(Math.PI * t) * lift, a[1] + (b[1] - a[1]) * t]);
  }
  return pts;
}
function showVoyages(slug) {
  endVoyages(); current = "voyages"; stop();
  if (slug) {
    const target = buildAllVoyages().find(v => v.slug === slug);
    if (target && target.people?.length) {
      const si = sideInfo();
      if (si) {
        const ownSet = treeSetForRoots([si.me]), spSet = treeSetForRoots([si.sp]);
        const inOwn = target.people.some(p => ownSet.has(p)), inSp = target.people.some(p => spSet.has(p));
        if (!inOwn && inSp && SIDE === "own") SIDE = "spouse";
        else if (inOwn && !inSp && SIDE === "spouse") SIDE = "own";
        else if (!inOwn && !inSp) VY.allSides = true;
      } else if (hasOwnBranchFilter()) {
        const ownSet = treeSetForRoots(activeRoots("own"));
        if (!target.people.some(p => ownSet.has(p))) VY.allSides = true;
      }
    }
    VY.filter = ""; VY.port = "";
  }
  const {list: baseList, total, filtered} = voyagesForSide(SIDE, VY.allSides);
  const isDocVy = v => !v.auto || !!v.ship || v.sure !== "sought";
  const docCount = baseList.filter(isDocVy).length;
  if (VY.filter === "documented" && (!docCount || docCount === baseList.length)) VY.filter = "";
  const ordered = VY.order === "recent" ? [...baseList].sort((a, b) => (b.y || 0) - (a.y || 0)) : [...baseList].sort((a, b) => (a.y || 9999) - (b.y || 9999));

  const matchFilter = v => {
    if (VY.filter === "documented" && !isDocVy(v)) return false;
    if (VY.filter === "ship" && !v.ship) return false;
    if (VY.filter === "manifest" && !(v.files || []).some(fn => FILEKEY[fn] && IMG[FILEKEY[fn]])) return false;
    if (VY.filter === "sought" && v.ship) return false;
    if (VY.filter === "colonial" && (v.y || 9999) >= 1800) return false;
    if (VY.filter === "1800s" && (v.y || 0) < 1800) return false;
    if (VY.port && portLabelShort(v.to) !== VY.port) return false;
    return true;
  };
  const vis = ordered.filter(matchFilter);
  VY.items = vis;

  // Stats across baseList for this side
  const shipCount = baseList.filter(v => v.ship).length;
  const relIds = new Set(baseList.flatMap(v => v.people || []).filter(known));
  const ports = {};
  baseList.forEach(v => {
    const pt = portLabelShort(v.to);
    if (pt && pt !== "North America") ports[pt] = (ports[pt] || 0) + 1;
  });
  const topPorts = Object.entries(ports).sort((a, b) => b[1] - a[1]).slice(0, 5);
  const ys = baseList.map(v => Math.floor(v.y || 0)).filter(Boolean);
  const spanText = ys.length ? `${Math.min(...ys)} – ${Math.max(...ys)}` : "";

  const countF = f => {
    if (f === "documented") return docCount;
    if (f === "ship") return baseList.filter(v => v.ship).length;
    if (f === "manifest") return baseList.filter(v => (v.files || []).some(fn => FILEKEY[fn] && IMG[FILEKEY[fn]])).length;
    if (f === "sought") return baseList.filter(v => !v.ship).length;
    if (f === "colonial") return baseList.filter(v => (v.y || 9999) < 1800).length;
    if (f === "1800s") return baseList.filter(v => (v.y || 0) >= 1800).length;
    return baseList.length;
  };
  const filterDefs = [
    ...(docCount > 0 && docCount < baseList.length ? [["documented", `Documented (${docCount})`]] : []),
    ["", docCount > 0 && docCount < baseList.length ? `All incl. inferred (${baseList.length})` : `All (${baseList.length})`],
    ["ship", `Named ship (${countF("ship")})`],
    ["manifest", `Manifest image (${countF("manifest")})`],
    ["1800s", `1800s (${countF("1800s")})`],
    ["colonial", `1600s–1700s (${countF("colonial")})`],
    ["sought", `Ship sought (${countF("sought")})`],
  ].filter(([id]) => !id || countF(id) > 0);

  $("#view").innerHTML = `<div class="story voyages">
    <div class="storytext vytext">
      <div class="nbtopbar vytopbar">${mapSwitchHtml("voyages")}${branchSwitchHtml(VY.allSides, voyagesForSide)}</div>
      <header class="storyhead vyhead">
        <h1>Across the Atlantic</h1>
        <p>Every known ocean crossing on ${esc(VY.allSides ? "all branches of the family" : sideWhosePlain() + " side")}: the home parishes left behind, the European and American ports, the ships and captains where records survive, and the crossings still being searched.</p>
        <div class="vystats">
          <div class="vystat"><b>${shipCount}</b><span>named vessels</span></div>
          <div class="vystat"><b>${relIds.size}</b><span>immigrant relatives</span></div>
          <div class="vystat"><b>${Object.keys(ports).length}</b><span>arrival ports</span></div>
          ${spanText ? `<div class="vystat"><b>${esc(spanText)}</b><span>years of migration</span></div>` : ""}
        </div>
      </header>
      <div class="vycontrols">
        <div class="chips vychips" role="group" aria-label="Filter crossings">
          ${filterDefs.map(([id, lab]) => `<button type="button" data-vyf="${id}" aria-pressed="${String(VY.filter === id)}">${esc(lab)}</button>`).join("")}
        </div>
        <div class="vyrow2">
          ${topPorts.length > 1 ? `<div class="chips vyports" role="group" aria-label="Filter by arrival port">
            <button type="button" data-vyport="" aria-pressed="${String(!VY.port)}">All ports</button>
            ${topPorts.map(([pt, n]) => `<button type="button" data-vyport="${esc(pt)}" aria-pressed="${String(VY.port === pt)}">${esc(pt)} (${n})</button>`).join("")}
          </div>` : ""}
          <div class="treeswitch vyorder" role="group" aria-label="Sort order">
            <button type="button" data-vyord="chrono" class="${VY.order === "chrono" ? "on" : ""}" aria-pressed="${String(VY.order === "chrono")}">Oldest first</button>
            <button type="button" data-vyord="recent" class="${VY.order === "recent" ? "on" : ""}" aria-pressed="${String(VY.order === "recent")}">Newest first</button>
          </div>
        </div>
      </div>
      <ol class="nbstops vylane">${vis.map((vy, i) => {
        const meta = VY_SURE[vy.sure] || VY_SURE.sought;
        const who = (vy.people || []).filter(known);
        const imgs = [...new Set((vy.files || []).map(fn => FILEKEY[fn]).filter(k => k && IMG[k]))];
        const stops = [];
        if (vy.origin) stops.push(`<span class="vystop"><small>Left</small> ${esc(vy.origin)}</span>`);
        if (vy.from) stops.push(`<span class="vystop"><small>Sailed</small> ${esc(vy.from)}${vy.via ? ` <em class="vyvia">(via ${esc(vy.via)})</em>` : ""}</span>`);
        if (vy.to) stops.push(`<span class="vystop"><small>Landed</small> ${esc(vy.to)}${vy.days ? ` <em class="vyvia">(${vy.days} days at sea)</em>` : ""}</span>`);
        if (vy.settle) stops.push(`<span class="vystop"><small>Settled</small> ${esc(vy.settle)}</span>`);
        const hasRoute = (vy.from_ll || vy.origin_ll) && (vy.to_ll || vy.settle_ll);
        return `<li class="nbstop vycard${hasRoute ? " placed" : ""}" id="vy-${esc(vy.slug)}" data-i="${i}" data-slug="${esc(vy.slug)}">
          <div class="vycardtop">
            <span class="vydate">${esc(vy.date || Math.floor(vy.y || 0))}</span>
            ${evBadge(meta.badge)}
          </div>
          <h2>${vy.ship ? `${esc(vy.vessel_kind ? vy.vessel_kind[0].toUpperCase() + vy.vessel_kind.slice(1) : "Ship")} <i>${esc(vy.ship)}</i>` : esc(vy.title)}</h2>
          ${vy.master ? `<div class="nbaddr">Master: ${esc(vy.master)}</div>` : ""}
          ${stops.length ? `<div class="vyroute">${stops.join('<span class="vyarr" aria-hidden="true">&rarr;</span>')}</div>` : ""}
          ${who.length ? `<div class="nbwho vywho">${who.map(p => {
            const rl = relLabel(p);
            const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
            const paxNote = vy.passengers && vy.passengers[p] ? vy.passengers[p] : "";
            return `<a class="nbperson vyperson" href="#/p/${p}"><b>${esc(P[p].n)}</b>${paxNote ? `<em class="vypax">${esc(paxNote)}</em>` : ""}${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
          }).join("")}</div>` : ""}
          ${vy.companions ? `<p class="vycomp">${esc(vy.companions)}</p>` : ""}
          <p class="nbbody">${esc(vy.text || "")}</p>
          ${imgs.length ? `<div class="grid nbimgs">${imgs.map(recCard).join("")}</div>` : ""}
          ${vy.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(vy.src)}</p></details>` : ""}
        </li>`;
      }).join("") || (baseList.length ? `<li class="nbstop"><p class="nbbody">No crossings match that filter. <button type="button" class="btn ghost" id="vyreset">Show all crossings</button></p></li>` : `<li class="cuempty"><p>No immigrant crossings are recorded on ${esc(sideWhosePlain())} side yet.</p></li>`)}</ol>
      ${filtered ? `<p style="margin-top:16px"><button type="button" class="btn ghost" id="vyallsides">${esc(scopeExpandLabel(total, "crossings"))}</button></p>` : ""}
      <p class="foot">Solid ocean arcs connect documented or probable ports; dashed lines show crossings whose exact vessel or port is still sought, or overland routes from home parish to port and from port to settlement.</p>
    </div>
    <div class="storymap vymap">
      <button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button>
      <div class="nbmapbar vymapbar">
        <button type="button" class="btn ghost nbfit" id="vyfit">All crossings</button>
      </div>
      <div class="map" id="vymap"></div>
      <div class="yearbig" id="vyyear"></div>
    </div>
  </div>`;

  VY.map = initLeafletMap("vymap", {zoomControl: true, scrollWheelZoom: false});
  if (!VY.map) return;
  baseTiles(VY.map, isDarkTheme());
  VY.layers = L.layerGroup().addTo(VY.map);
  VY.focusLayer = L.layerGroup().addTo(VY.map);

  // Fan out parallel arcs sharing the same rounded start/end coordinates so every ship is visible and clickable.
  const pairBuckets = {};
  vis.forEach((vy, i) => {
    const a = vy.from_ll || vy.origin_ll, b = vy.to_ll || vy.settle_ll;
    if (!a || !b) return;
    const key = `${Math.round(a[0])},${Math.round(a[1])}->${Math.round(b[0])},${Math.round(b[1])}`;
    (pairBuckets[key] ||= []).push(i);
  });
  const offsetFor = (i, a, b) => {
    const key = `${Math.round(a[0])},${Math.round(a[1])}->${Math.round(b[0])},${Math.round(b[1])}`;
    const arr = pairBuckets[key] || [i];
    if (arr.length <= 1) return 0;
    const pos = arr.indexOf(i);
    return (pos - (arr.length - 1) / 2) * 1.3;
  };

  VY.arcs = [];
  const allBoundsPts = [];
  const portPins = {};
  const addPortPin = (ll, name, isEu) => {
    if (!ll || !name) return;
    const k = `${ll[0].toFixed(2)},${ll[1].toFixed(2)}`;
    if (portPins[k]) return;
    portPins[k] = L.circleMarker(ll, {
      radius: 5,
      color: css(isEu ? "--map-europe" : "--map-america"),
      weight: 2,
      fillColor: css("--surface"),
      fillOpacity: 1,
    }).bindTooltip(esc(name), {direction: "top"}).addTo(VY.layers);
  };

  vis.forEach((vy, i) => {
    const a = vy.from_ll || vy.origin_ll, b = vy.to_ll || vy.settle_ll;
    if (!a || !b) return;
    allBoundsPts.push(a, b);
    if (vy.origin_ll) allBoundsPts.push(vy.origin_ll);
    if (vy.settle_ll) allBoundsPts.push(vy.settle_ll);
    const meta = VY_SURE[vy.sure] || VY_SURE.sought;
    const pts = voyageArc(a, b, offsetFor(i, a, b));
    const col = css(meta.solid ? "--accent" : "--map-europe");
    const line = L.polyline(pts, {
      color: col,
      weight: meta.solid ? 2.4 : 1.8,
      opacity: meta.solid ? 0.68 : 0.45,
      dashArray: meta.solid ? null : "5 7",
    }).bindTooltip(`${vy.ship ? "Ship " + esc(vy.ship) : esc(vy.title)} (${esc(vy.date || Math.floor(vy.y || 0))})`, {sticky: true}).addTo(VY.layers);
    line.on("click", () => vyFocus(i, true, true));
    VY.arcs[i] = {line, a, b, pts, col, meta, vy};
    if (vy.from_ll) addPortPin(vy.from_ll, vy.from || "Departure port", true);
    else if (vy.origin_ll) addPortPin(vy.origin_ll, vy.origin || "Origin", true);
    if (vy.to_ll) addPortPin(vy.to_ll, vy.to || "Arrival port", false);
    else if (vy.settle_ll) addPortPin(vy.settle_ll, vy.settle || "Settlement", false);
  });

  const fitAll = animate => {
    const b = allBoundsPts.length >= 2 ? L.latLngBounds(allBoundsPts) : L.latLngBounds([[28, -95], [56, 18]]);
    if (animate) VY.map.flyToBounds(b, {padding: [34, 34], maxZoom: 6, duration: 0.9});
    else VY.map.fitBounds(b, {padding: [34, 34], maxZoom: 6});
  };
  fitAll(false);

  $("#vyfit")?.addEventListener("click", () => {
    VY.i = -1;
    VY.focusLayer.clearLayers();
    document.querySelectorAll(".vylane .vycard").forEach(li => li.classList.remove("on"));
    VY.arcs.forEach(ar => { if (ar) ar.line.setStyle({opacity: ar.meta.solid ? 0.68 : 0.45, weight: ar.meta.solid ? 2.4 : 1.8}); });
    const yEl = $("#vyyear"); if (yEl) yEl.textContent = "";
    fitAll(true);
  });
  document.querySelectorAll(".vychips [data-vyf]").forEach(b => b.addEventListener("click", () => {
    VY.filter = VY.filter === b.dataset.vyf ? "" : b.dataset.vyf;
    VY.i = -1;
    showVoyages(null);
  }));
  document.querySelectorAll(".vyports [data-vyport]").forEach(b => b.addEventListener("click", () => {
    VY.port = VY.port === b.dataset.vyport ? "" : b.dataset.vyport;
    VY.i = -1;
    showVoyages(null);
  }));
  document.querySelectorAll(".vyorder [data-vyord]").forEach(b => b.addEventListener("click", () => {
    VY.order = b.dataset.vyord;
    VY.i = -1;
    showVoyages(null);
  }));
  $("#vyreset")?.addEventListener("click", () => { VY.filter = ""; VY.port = ""; showVoyages(null); });
  $("#vyallsides")?.addEventListener("click", () => { expandToBothSides(VY, "allSides", voyagesForSide); showVoyages(null); });

  document.querySelectorAll(".vylane .vycard").forEach(li => li.addEventListener("click", ev => {
    if (ev.target.closest("a, button, summary, details, [data-img]")) return;
    vyFocus(+li.dataset.i, false, true);
  }));

  VY.obs = new IntersectionObserver(es => es.forEach(e => {
    if (Date.now() < VY.lockUntil) return;
    if (e.isIntersecting) {
      const idx = +e.target.dataset.i;
      if (idx !== VY.i) vyFocus(idx, false, false);
    }
  }), {rootMargin: "-32% 0px -52% 0px"});
  document.querySelectorAll(".vylane .vycard.placed").forEach(li => VY.obs.observe(li));

  if (slug) {
    const targetIdx = vis.findIndex(v => v.slug === slug);
    if (targetIdx >= 0) {
      VY.lockUntil = Date.now() + 1200;
      clearTimeout(VY.tmr);
      VY.tmr = setTimeout(() => { if (current === "voyages" && VY.map) vyFocus(targetIdx, true, true); }, 60);
    }
  }
}
function vyFocus(i, scroll, zoomTo) {
  if (zoomTo) VY.lockUntil = Date.now() + 1000;
  VY.i = i;
  document.querySelectorAll(".vylane .vycard").forEach(li => li.classList.toggle("on", +li.dataset.i === i));
  VY.focusLayer?.clearLayers();
  VY.arcs.forEach((ar, idx) => {
    if (!ar) return;
    if (idx === i) {
      ar.line.setStyle({opacity: 0.98, weight: 3.8});
      ar.line.bringToFront();
    } else {
      ar.line.setStyle({opacity: 0.16, weight: 1.5});
    }
  });
  const ar = VY.arcs[i];
  if (ar && VY.map && VY.focusLayer) {
    const vy = ar.vy, pts = [ar.a, ar.b];
    if (vy.origin_ll && vy.from_ll) {
      pts.push(vy.origin_ll);
      L.polyline([vy.origin_ll, vy.from_ll], {color: css("--map-europe"), weight: 2.5, dashArray: "4 6", opacity: 0.9}).addTo(VY.focusLayer);
    }
    if (vy.to_ll && vy.settle_ll) {
      pts.push(vy.settle_ll);
      L.polyline([vy.to_ll, vy.settle_ll], {color: css("--map-america"), weight: 2.5, dashArray: "4 6", opacity: 0.9}).addTo(VY.focusLayer);
    }
    const addFocusPin = (ll, tag, place, colVar) => {
      if (!ll || !place) return;
      L.circleMarker(ll, {radius: 7, color: css(colVar), weight: 2.5, fillColor: css(colVar), fillOpacity: 1})
        .bindTooltip(`<b>${esc(tag)}:</b> ${esc(place)}`, {direction: "top", offset: [0, -6]}).addTo(VY.focusLayer);
    };
    addFocusPin(vy.origin_ll, "Home", vy.origin, "--map-europe");
    addFocusPin(vy.from_ll, "Sailed", vy.from, "--map-europe");
    addFocusPin(vy.to_ll, "Landed", vy.to, "--map-america");
    addFocusPin(vy.settle_ll, "Settled", vy.settle, "--map-america");
    if (zoomTo && pts.length >= 2) {
      VY.map.flyToBounds(L.latLngBounds(pts), {padding: [44, 44], maxZoom: 6, duration: 1.0});
    }
  }
  const y = VY.items[i]?.y;
  const yEl = $("#vyyear");
  if (yEl) yEl.textContent = y ? Math.floor(y) : "";
  if (scroll) document.querySelector(`.vylane .vycard[data-i="${i}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
}
function endVoyages() {
  clearTimeout(VY.tmr);
  if (VY.obs) VY.obs.disconnect();
  if (VY.map) VY.map.remove();
  VY.obs = null; VY.map = null; VY.layers = null; VY.focusLayer = null; VY.arcs = []; VY.i = -1;
}

// ---------- ancestral villages: parish clusters & godparent / witness / neighbor ties ----------
const VL = {slug: null, map: null, layers: null, tileGroup: null, tileMode: "topo", marks: [], surname: "", tieKind: "", allClusters: false, i: -1};
const VL_TIE_KINDS = {
  godparent: {id: "godparent", label: "Godparent / sponsor", plural: "Godparents & sponsors", color: "var(--w-crafts)", cls: "vl-godparent"},
  witness: {id: "witness", label: "Witness / surety", plural: "Witnesses & bondsmen", color: "var(--ev-blue)", cls: "vl-witness"},
  neighbor: {id: "neighbor", label: "Neighbors / survey", plural: "Neighbors & chain-carriers", color: "var(--w-labor)", cls: "vl-neighbor"},
  marriage: {id: "marriage", label: "Intermarriage", plural: "Intermarriages", color: "var(--ev-green)", cls: "vl-marriage"},
};
const VL_PLACE_CLS = {parish: "nb-church", village: "nb-home", creek: "nb-landmark", farm: "nb-work"};

function haversineMiles(a, b) {
  if (!a || !b) return null;
  const R = 3958.8, toRad = d => d * Math.PI / 180;
  const dLat = toRad(b[0] - a[0]), dLon = toRad(b[1] - a[1]);
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
}
function fmtMiles(mi) {
  if (mi == null || !Number.isFinite(mi)) return "";
  const km = mi * 1.60934;
  return mi < 10 ? `${mi.toFixed(1)} mi (${km.toFixed(1)} km)` : `${Math.round(mi)} mi (${Math.round(km)} km)`;
}
function clusterPeopleIds(vl) {
  return [...new Set([
    ...(vl.places || []).flatMap(p => p.people || []),
    ...(vl.ties || []).flatMap(t => t.people || []),
    ...(vl.disambiguations || []).flatMap(d => d.people || []),
  ])];
}
function villagesForSide(mode = SIDE, forceAll = false) {
  const all = D?.villages || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const scored = all.map((vl, idx) => {
    const hits = clusterPeopleIds(vl).filter(p => tset.has(p)).length;
    return {vl, idx, hits};
  });
  if (forceAll) return {list: scored.sort((a, b) => b.hits - a.hits || a.idx - b.idx).map(x => x.vl), total: all.length, filtered: false};
  const matched = scored.filter(x => x.hits > 0).sort((a, b) => b.hits - a.hits || a.idx - b.idx);
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched.map(x => x.vl), total: all.length, filtered: matched.length < all.length};
}
function personVillages(k) {
  const out = [];
  for (const vl of (D?.villages || [])) {
    if (clusterPeopleIds(vl).includes(k)) out.push({slug: vl.slug, short: vl.short || vl.title, title: vl.title});
  }
  return out;
}
function closestPeopleInVl(vl) {
  const uniq = clusterPeopleIds(vl).filter(known);
  const own = upMapC(ME.anchor), spMap = {};
  for (const sp of spousesOf(ME.anchor)) Object.assign(spMap, upMapC(sp));
  const rank = k => (k in own ? own[k] : k in spMap ? 50 + spMap[k] : relLabel(k) ? 120 : 999);
  uniq.sort((a, b) => rank(a) - rank(b) || (P[b].by || 0) - (P[a].by || 0));
  return uniq.slice(0, 2);
}
function setVlTiles() {
  if (!VL.map) return;
  $("#vlmap")?.parentElement?.classList.toggle("aerial", VL.tileMode === "aerial");
  if (VL.tileGroup) VL.map.removeLayer(VL.tileGroup);
  VL.tileGroup = L.layerGroup().addTo(VL.map);
  if (VL.tileMode === "aerial") {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"
    }).addTo(VL.tileGroup);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {maxZoom: 19}).addTo(VL.tileGroup);
  } else {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Tiles &copy; Esri, HERE, Garmin, USGS, &copy; OpenStreetMap contributors"
    }).addTo(VL.tileGroup);
  }
  VL.tileGroup.eachLayer(l => l.bringToBack && l.bringToBack());
}
function familyCircleSvg(vl, activeSn) {
  const sns = vl.surnames || [];
  if (sns.length < 2) return "";
  const W = 540, H = 390, cx = W / 2, cy = H / 2, R = 128;
  const idxOf = Object.fromEntries(sns.map((s, i) => [s, i]));
  const ptOf = i => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / sns.length;
    return [cx + R * Math.cos(a), cy + R * Math.sin(a), a];
  };
  // Collect unique family-pair edges from documented ties, preferring godparent > witness > neighbor > marriage for chord color when multiple ties exist.
  const rankKind = {godparent: 4, witness: 3, neighbor: 2, marriage: 1};
  const pairs = {};
  for (const t of (vl.ties || [])) {
    const fs = (t.families || []).filter(f => f in idxOf);
    for (let i = 0; i < fs.length; i++) {
      for (let j = i + 1; j < fs.length; j++) {
        const [u, v] = idxOf[fs[i]] < idxOf[fs[j]] ? [fs[i], fs[j]] : [fs[j], fs[i]];
        const key = `${u}|${v}`;
        if (!pairs[key]) pairs[key] = {u, v, kinds: new Set(), count: 0};
        pairs[key].kinds.add(t.kind || "neighbor");
        pairs[key].count++;
      }
    }
  }
  const connected = new Set();
  if (activeSn) {
    connected.add(activeSn);
    Object.values(pairs).forEach(e => {
      if (e.u === activeSn) connected.add(e.v);
      if (e.v === activeSn) connected.add(e.u);
    });
  }
  const chords = Object.values(pairs).map(e => {
    const [x1, y1] = ptOf(idxOf[e.u]), [x2, y2] = ptOf(idxOf[e.v]);
    const bestKind = [...e.kinds].sort((a, b) => (rankKind[b] || 0) - (rankKind[a] || 0))[0] || "neighbor";
    const col = (VL_TIE_KINDS[bestKind] || VL_TIE_KINDS.neighbor).color;
    const isHit = !activeSn || e.u === activeSn || e.v === activeSn;
    const op = !activeSn ? 0.52 : isHit ? 0.92 : 0.08;
    const sw = (isHit && activeSn ? 3.2 : 2.1) + Math.min(1.5, (e.count - 1) * 0.5);
    const tipText = `${e.u} & ${e.v}: ${e.count} documented ${e.count === 1 ? "tie" : "ties"}`;
    return `<path d="M${x1.toFixed(1)},${y1.toFixed(1)} Q${cx},${cy} ${x2.toFixed(1)},${y2.toFixed(1)}" fill="none" stroke="${col}" stroke-width="${sw.toFixed(1)}" stroke-opacity="${op}" stroke-linecap="round"><title>${esc(tipText)}</title></path>`;
  }).join("");

  const nodes = sns.map((s, i) => {
    const [x, y, a] = ptOf(i);
    const lx = cx + (R + 20) * Math.cos(a), ly = cy + (R + 20) * Math.sin(a);
    const cos = Math.cos(a);
    const anchor = Math.abs(cos) < 0.22 ? "middle" : cos > 0 ? "start" : "end";
    const dy = Math.sin(a) > 0.82 ? 12 : Math.sin(a) < -0.82 ? -4 : 5;
    const on = activeSn === s, dim = activeSn && !connected.has(s);
    return `<g class="vlsnnode${on ? " on" : ""}${dim ? " dim" : ""}" data-vlsn="${esc(s)}" tabindex="0" role="button" aria-pressed="${String(on)}" aria-label="Filter by the ${esc(s)} family">
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${on ? 9 : 6.5}"></circle>
      <text x="${lx.toFixed(1)}" y="${(ly + dy).toFixed(1)}" text-anchor="${anchor}">${esc(s)}</text>
    </g>`;
  }).join("");

  return `<svg class="vlcircle${sns.length >= 14 ? " dense" : ""}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Network of family connections in ${esc(vl.title)}">
    <circle cx="${cx}" cy="${cy}" r="${R}" fill="none" stroke="var(--line)" stroke-width="1" stroke-dasharray="3 4"></circle>
    ${chords}${nodes}
  </svg>`;
}
function showVillages(slug) {
  endVillages(); current = "villages"; stop();
  const all = D.villages || [];
  const rec = slug && all.find(x => x.slug === slug);
  if (!rec) {
    VL.slug = null;
    const {list, total, filtered} = villagesForSide(SIDE, VL.allClusters);
    $("#view").innerHTML = `<div class="records nbindex vlindex">
      <div class="nbtopbar">${mapSwitchHtml("villages")}${branchSwitchHtml(VL.allClusters, villagesForSide)}</div>
      <h1>Ancestral villages &amp; parish circles</h1>
      <p class="sub">Before modern cities, most marriages happened within a few miles' walk. Families in neighboring parishes stood at the baptismal font as godparents, witnessed weddings, carried the surveyor's chain on adjoining creeks, or worked adjacent farms for a generation or more before their children married. Open a region to explore its local map and family ties.</p>
      <div class="storylist nblist">${list.map(vl => {
        const sns = vl.surnames || [];
        const pills = sns.slice(0, 9).map(s => `<span class="nbpill">${esc(s)}</span>`).join("") + (sns.length > 9 ? `<span class="nbpill">+${sns.length - 9} more</span>` : "");
        const close = closestPeopleInVl(vl).map(k => {
          const rl = relLabel(k);
          return `${esc(P[k].n)}${rl ? ` (${esc(rl.toLowerCase())})` : ""}`;
        });
        return `<a class="storycard nbcard vlcard" href="#/villages/${encodeURIComponent(vl.slug)}">
          <div class="k">${esc(vl.region || "")}${vl.span ? " · " + esc(vl.span) : ""} · ${(vl.places || []).length} places · ${(vl.ties || []).length} documented ties</div>
          <h2>${esc(vl.title)}</h2>
          <p>${esc(vl.subtitle || vl.summary || "")}</p>
          <div class="nbpills">${pills}</div>
          ${close.length ? `<div class="nbclose">Includes ${close.join(" and ")}</div>` : ""}
        </a>`;
      }).join("") || (total ? `<div class="cuempty"><p>No ancestral village clusters have been curated for ${esc(sideWhosePlain())} side yet.</p></div>` : "<p>No ancestral village clusters yet.</p>")}</div>
      ${filtered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="vlall">${esc(scopeExpandLabel(total, "ancestral regions"))}</button></p>` : ""}
    </div>`;
    $("#vlall")?.addEventListener("click", () => { expandToBothSides(VL, "allClusters", villagesForSide); showVillages(null); });
    return;
  }

  syncSideForSlug(
    villagesForSide("own").list.some(x => x.slug === rec.slug),
    villagesForSide("spouse").list.some(x => x.slug === rec.slug),
    VL, "allClusters"
  );
  if (VL.slug !== rec.slug) {
    VL.slug = rec.slug;
    VL.surname = "";
    VL.tieKind = "";
    VL.i = -1;
  }
  const places = rec.places || [];
  const ties = rec.ties || [];
  const anchorLL = places[0]?.lat != null ? [places[0].lat, places[0].lon] : null;
  const anchorName = places[0]?.name || "the central parish";
  const sideTabs = villagesForSide(SIDE, VL.allClusters).list;
  const orderedTabs = sideTabs.length ? sideTabs : villagesForSide(SIDE, true).list;
  const otherTabs = orderedTabs.map(vl => `<a href="#/villages/${encodeURIComponent(vl.slug)}" class="nbcitypill${vl.slug === rec.slug ? " on" : ""}">${esc(vl.short || vl.title)}</a>`).join("");

  const usedKinds = Object.values(VL_TIE_KINDS).filter(kd => ties.some(t => t.kind === kd.id));
  const visTies = ties.filter(t => (!VL.surname || (t.families || []).includes(VL.surname)) && (!VL.tieKind || t.kind === VL.tieKind));

  $("#view").innerHTML = `<div class="story nbhood villages">
    <div class="storytext nbtext vltext">
      <header class="storyhead nbhead vlhead">
        <a href="#/villages" class="back">&lsaquo; All ancestral villages</a>
        ${all.length > 1 ? `<nav class="nbcities" aria-label="Other ancestral regions">${otherTabs}</nav>` : ""}
        <div class="stepmeta" style="margin-top:12px">${esc(rec.region || "")}${rec.span ? " · " + esc(rec.span) : ""}</div>
        <h1>${esc(rec.title)}</h1>
        <p>${esc(rec.summary || rec.subtitle || "")}</p>
      </header>

      <section class="vlbox" aria-label="Family connection circle">
        <div class="vlboxhead">
          <h2>How the families connected</h2>
          ${VL.surname ? `<button type="button" class="btn ghost vlreset" id="vlsnclear">All families (clear ${esc(VL.surname)})</button>` : `<span class="hint">Tap any surname on the circle to filter</span>`}
        </div>
        <div class="vlcirclewrap">${familyCircleSvg(rec, VL.surname)}</div>
        <div class="vlkey">${usedKinds.map(kd => `<span><i style="background:${kd.color}"></i>${esc(kd.plural)}</span>`).join("")}</div>
      </section>

      <h2 class="vlsech">Villages, parishes &amp; creeks (${places.length})</h2>
      <ol class="nbstops vlplaces">${places.map((pl, i) => {
        const placed = pl.lat != null && pl.lon != null;
        const hiddenBySn = !!(VL.surname && !(pl.surnames || []).includes(VL.surname));
        const dist = i > 0 && anchorLL && placed ? fmtMiles(haversineMiles(anchorLL, [pl.lat, pl.lon])) : "";
        const who = (pl.people || []).filter(known);
        const cls = VL_PLACE_CLS[pl.kind] || "nb-landmark";
        const mapQ = encodeURIComponent(`${pl.lat},${pl.lon}`);
        return `<li class="nbstop vlplace${placed ? " placed" : ""}" data-i="${i}"${hiddenBySn ? " hidden" : ""}>
          <div class="nbstophead">
            <span class="nbnum ${cls}">${i + 1}</span>
            <span class="nbkind">${esc(pl.kind === "parish" ? "Parish" : pl.kind === "creek" ? "Creek & land" : pl.kind === "farm" ? "Farmstead" : "Village")}</span>
            ${pl.years ? `<span class="when">· ${esc(pl.years)}</span>` : ""}
            ${dist ? `<span class="vldist">· ${esc(dist)} from ${esc(anchorName.split(" ")[0])}</span>` : ""}
          </div>
          <h3>${esc(pl.name)}</h3>
          ${(pl.surnames || []).length ? `<div class="nbpills vlsnpills">${pl.surnames.map(s => `<button type="button" class="nbpill vlsnbtn${VL.surname === s ? " on" : ""}" data-vlsn="${esc(s)}">${esc(s)}</button>`).join("")}</div>` : ""}
          ${who.length ? `<div class="nbwho">${who.map(p => {
            const rl = relLabel(p);
            const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
            return `<a class="nbperson" href="#/p/${p}"><b>${esc(P[p].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
          }).join("")}</div>` : ""}
          <p class="nbbody">${esc(pl.text || "")}</p>
          ${placed ? `<div class="nblinks"><a class="btn ghost nbsv" href="https://www.google.com/maps/search/?api=1&query=${mapQ}" target="_blank" rel="noopener">Open on Google Maps &#8599;</a></div>` : ""}
        </li>`;
      }).join("")}</ol>

      <h2 class="vlsech" id="vltieshead">Godparents, witnesses &amp; neighbors in the records (${visTies.length})</h2>
      <div class="chips vlchips" role="group" aria-label="Filter community ties">
        <button type="button" data-vltie="" aria-pressed="${String(!VL.tieKind)}">All ties (${ties.filter(t => !VL.surname || (t.families || []).includes(VL.surname)).length})</button>
        ${usedKinds.map(kd => {
          const cnt = ties.filter(t => t.kind === kd.id && (!VL.surname || (t.families || []).includes(VL.surname))).length;
          return cnt ? `<button type="button" data-vltie="${kd.id}" aria-pressed="${String(VL.tieKind === kd.id)}"><i class="nbdot" style="background:${kd.color}"></i>${esc(kd.plural)} (${cnt})</button>` : "";
        }).join("")}
      </div>
      <ol class="nbstops vlties">${visTies.map((t, ti) => {
        const kd = VL_TIE_KINDS[t.kind] || VL_TIE_KINDS.neighbor;
        const who = (t.people || []).filter(known);
        const imgs = [...new Set((t.files || []).map(fn => FILEKEY[fn]).filter(k => k && IMG[k]))];
        const plName = t.place_idx != null && places[t.place_idx] ? places[t.place_idx].name : "";
        return `<li class="nbstop vltie" data-ti="${ti}" data-pidx="${t.place_idx != null ? t.place_idx : ""}">
          <div class="vycardtop">
            <span class="vydate">${esc(t.date || t.y || "")}${plName ? ` · ${esc(plName)}` : ""}</span>
            <span class="vltiebadge" style="--tc:${kd.color}"><i></i>${esc(kd.label)}</span>
          </div>
          <h3>${esc(t.title)}</h3>
          <div class="nbpills vlfampills">${(t.families || []).map(s => `<button type="button" class="nbpill vlsnbtn${VL.surname === s ? " on" : ""}" data-vlsn="${esc(s)}">${esc(s)}</button>`).join('<span class="vyarr" aria-hidden="true">&harr;</span>')}</div>
          ${who.length ? `<div class="nbwho">${who.map(p => {
            const rl = relLabel(p);
            const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
            return `<a class="nbperson" href="#/p/${p}"><b>${esc(P[p].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
          }).join("")}</div>` : ""}
          <p class="nbbody">${esc(t.text || "")}</p>
          ${imgs.length ? `<div class="grid nbimgs">${imgs.map(recCard).join("")}</div>` : ""}
          ${t.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(t.src)}</p></details>` : ""}
        </li>`;
      }).join("") || `<li class="nbstop"><p class="nbbody">No documented ties match that filter.</p></li>`}</ol>

      ${(rec.disambiguations || []).length ? `<details class="notes vldisamb"><summary>How same-name neighbors were sorted out (${rec.disambiguations.length})</summary>
        <p class="hint">In rural parishes where cousins shared the same given names, signatures, house marks, godparents, and land boundaries keep same-name neighbors apart.</p>
        ${rec.disambiguations.map(d => {
          const who = (d.people || []).filter(known);
          return `<div class="note"><b>${esc(d.title)}</b><div class="nt" style="margin-top:4px">${esc(d.text)}</div>
            ${who.length ? `<div class="nbwho" style="margin-top:6px">${who.map(p => `<a class="nbperson" href="#/p/${p}"><b>${esc(P[p].n)}</b><span>${esc(yearsOf(p))}</span></a>`).join("")}</div>` : ""}</div>`;
        }).join("")}</details>` : ""}
      <p class="foot">Tap any surname on the circle, village card, or numbered pin on the map to trace that family across the parish cluster.</p>
    </div>
    <div class="storymap nbmap vlmap">
      <button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button>
      <div class="nbmapbar">
        <div class="treeswitch nblayers" role="group" aria-label="Map style">
          <button type="button" data-vllayer="topo" class="${VL.tileMode === "topo" ? "on" : ""}" aria-pressed="${String(VL.tileMode === "topo")}">Topo &amp; roads</button>
          <button type="button" data-vllayer="aerial" class="${VL.tileMode === "aerial" ? "on" : ""}" aria-pressed="${String(VL.tileMode === "aerial")}">Aerial photo</button>
        </div>
        <button type="button" class="btn ghost nbfit" id="vlfit">All villages</button>
      </div>
      <div class="map" id="vlmap"></div>
      <div class="yearbig" id="vlyear"></div>
    </div>
  </div>`;

  VL.map = initLeafletMap("vlmap", {zoomControl: true, scrollWheelZoom: false});
  if (!VL.map) return;
  setVlTiles();
  VL.layers = L.layerGroup().addTo(VL.map);

  // Draw walking/parish links and numbered village pins
  (rec.links || []).forEach(([aIdx, bIdx, note]) => {
    const pa = places[aIdx], pb = places[bIdx];
    if (!pa || !pb || pa.lat == null || pb.lat == null) return;
    const mi = haversineMiles([pa.lat, pa.lon], [pb.lat, pb.lon]);
    const tipTxt = `${esc(note || (pa.name + " to " + pb.name))}${mi != null ? " · " + esc(fmtMiles(mi)) : ""}`;
    L.polyline([[pa.lat, pa.lon], [pb.lat, pb.lon]], {
      color: css("--accent"), weight: 2.4, opacity: 0.65, dashArray: "5 7"
    }).bindTooltip(tipTxt, {sticky: true}).addTo(VL.layers);
  });

  VL.marks = [];
  const visLLs = [];
  places.forEach((pl, i) => {
    if (pl.lat == null || pl.lon == null) return;
    const matchSn = !VL.surname || (pl.surnames || []).includes(VL.surname);
    const ll = [pl.lat, pl.lon];
    if (matchSn) visLLs.push(ll);
    const cls = VL_PLACE_CLS[pl.kind] || "nb-landmark";
    const icon = L.divIcon({
      className: "nbpinwrap",
      html: `<div class="nbpin ${cls}${VL.i === i ? " on" : ""}" style="${matchSn ? "" : "opacity:.32"}" data-pini="${i}">${i + 1}</div>`,
      iconSize: [30, 30],
      iconAnchor: [15, 15],
    });
    const m = L.marker(ll, {icon, zIndexOffset: VL.i === i ? 1000 : (matchSn ? 100 : 0)})
      .bindTooltip(`${i + 1}. ${esc(pl.name)}${pl.surnames?.length ? "<br><small>" + esc(pl.surnames.join(", ")) + "</small>" : ""}`, {direction: "top", offset: [0, -14]})
      .addTo(VL.layers);
    m.on("click", () => vlFocus(i, true));
    VL.marks[i] = {m, ll, pl};
  });

  const allLLs = VL.marks.filter(Boolean).map(x => x.ll);
  const fitPts = visLLs.length ? visLLs : allLLs;
  if (fitPts.length >= 2) VL.map.fitBounds(L.latLngBounds(fitPts), {padding: [44, 44], maxZoom: 13});
  else if (fitPts.length === 1) VL.map.setView(fitPts[0], 13);

  document.querySelectorAll(".nbmapbar [data-vllayer]").forEach(b => b.addEventListener("click", () => {
    VL.tileMode = b.dataset.vllayer;
    document.querySelectorAll(".nbmapbar [data-vllayer]").forEach(x => {
      const on = x.dataset.vllayer === VL.tileMode;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    });
    setVlTiles();
  }));
  $("#vlfit")?.addEventListener("click", () => {
    VL.i = -1;
    document.querySelectorAll(".vlplaces .vlplace").forEach(li => li.classList.remove("on"));
    VL.marks.forEach(mk => mk?.m.getElement()?.querySelector(".nbpin")?.classList.remove("on"));
    if (allLLs.length >= 2) VL.map.flyToBounds(L.latLngBounds(allLLs), {padding: [44, 44], maxZoom: 13, duration: 0.9});
  });

  const toggleSurname = sn => {
    VL.surname = VL.surname === sn ? "" : sn;
    VL.i = -1;
    const sc = window.scrollY;
    showVillages(rec.slug);
    window.scrollTo(0, sc);
  };
  document.querySelectorAll("[data-vlsn]").forEach(el => {
    el.addEventListener("click", ev => { ev.stopPropagation(); toggleSurname(el.dataset.vlsn); });
    if (el.tagName === "g") el.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSurname(el.dataset.vlsn); } });
  });
  $("#vlsnclear")?.addEventListener("click", () => toggleSurname(VL.surname));

  document.querySelectorAll(".vlchips [data-vltie]").forEach(b => b.addEventListener("click", () => {
    VL.tieKind = VL.tieKind === b.dataset.vltie ? "" : b.dataset.vltie;
    const sc = window.scrollY;
    showVillages(rec.slug);
    window.scrollTo(0, sc);
  }));
  document.querySelectorAll(".vlplaces .vlplace").forEach(li => li.addEventListener("click", ev => {
    if (ev.target.closest("a, button")) return;
    vlFocus(+li.dataset.i, false);
  }));
  document.querySelectorAll(".vlties .vltie").forEach(li => li.addEventListener("click", ev => {
    if (ev.target.closest("a, button, summary, details, [data-img]")) return;
    const pidx = li.dataset.pidx;
    if (pidx !== "" && VL.marks[+pidx]) vlFocus(+pidx, false);
  }));
}
function vlFocus(i, scroll) {
  VL.i = i;
  document.querySelectorAll(".vlplaces .vlplace").forEach(li => li.classList.toggle("on", +li.dataset.i === i));
  VL.marks.forEach((mk, idx) => {
    if (!mk) return;
    mk.m.setZIndexOffset(idx === i ? 1000 : 100);
    mk.m.getElement()?.querySelector(".nbpin")?.classList.toggle("on", idx === i);
  });
  const mk = VL.marks[i];
  if (mk && VL.map) {
    VL.map.flyTo(mk.ll, Math.max(VL.map.getZoom(), 12), {duration: 0.9});
    mk.m.openTooltip();
  }
  if (scroll) document.querySelector(`.vlplaces .vlplace[data-i="${i}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
}
function endVillages() {
  if (VL.map) VL.map.remove();
  VL.map = null; VL.layers = null; VL.tileGroup = null; VL.marks = []; VL.i = -1;
}

// ---------- frontier land grants, metes-and-bounds survey plats & chains of title ----------
const LP = {map: null, obs: null, layers: null, tileGroup: null, tileMode: "topo", marks: [], items: [], reg: "", order: "chrono", allSides: false, i: -1, lockUntil: 0};

function parseBearingRad(raw) {
  if (!raw) return 0;
  const s = String(raw).trim().toUpperCase().replace(/°/g, " ").replace(/\s+/g, " ");
  if (s === "N" || s === "NORTH") return 0;
  if (s === "E" || s === "EAST") return Math.PI / 2;
  if (s === "S" || s === "SOUTH") return Math.PI;
  if (s === "W" || s === "WEST") return 3 * Math.PI / 2;
  if (s === "NE") return Math.PI / 4;
  if (s === "SE") return 3 * Math.PI / 4;
  if (s === "SW") return 5 * Math.PI / 4;
  if (s === "NW") return 7 * Math.PI / 4;
  const m = /^([NS])\s*([0-9]+(?:\.[0-9]+)?)\s*([EW])$/.exec(s);
  if (!m) return 0;
  const rad = parseFloat(m[2]) * Math.PI / 180;
  if (m[1] === "N" && m[3] === "E") return rad;
  if (m[1] === "S" && m[3] === "E") return Math.PI - rad;
  if (m[1] === "S" && m[3] === "W") return Math.PI + rad;
  return 2 * Math.PI - rad;
}
function platPeopleIds(pl) {
  return [...new Set([
    ...(pl.people || []),
    ...(pl.transfers || []).flatMap(t => t.people || []),
  ])];
}
function platsForSide(mode = SIDE, forceAll = false) {
  const all = D?.plats || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const scored = all.map((pl, idx) => ({pl, idx, hits: platPeopleIds(pl).filter(p => tset.has(p)).length}));
  if (forceAll) return {list: scored.sort((a, b) => (a.pl.y || 9999) - (b.pl.y || 9999) || a.idx - b.idx).map(x => x.pl), total: all.length, filtered: false};
  const matched = scored.filter(x => x.hits > 0).sort((a, b) => (a.pl.y || 9999) - (b.pl.y || 9999) || a.idx - b.idx);
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched.map(x => x.pl), total: all.length, filtered: matched.length < all.length};
}
function personPlats(k) {
  const out = [];
  for (const pl of (D?.plats || [])) {
    if (platPeopleIds(pl).includes(k)) out.push({slug: pl.slug, short: pl.short || pl.tract_name || pl.title, title: pl.title});
  }
  return out;
}
function platRegionTag(pl) {
  const r = pl.region || "";
  if (/Pennsylvania/i.test(r)) return "Pennsylvania";
  if (/North Carolina/i.test(r)) return "North Carolina";
  if (/Germany|Sachsen/i.test(r)) return "Germany";
  return r.split(",").pop().trim() || "Other";
}
function unitFeet(len, unit) {
  if (!Number.isFinite(len)) return null;
  if (unit === "chains") return Math.round(len * 66);
  if (unit === "poles" || unit === "perches") return Math.round(len * 16.5);
  if (unit === "ruthen") return Math.round(len * 15);
  return null;
}
function platGeometry(pl) {
  const cs = pl.courses || [];
  if (cs.length < 3) return null;
  const verts = [{x: 0, y: 0, corner: cs[0].corner || "Beginning"}];
  const edges = [];
  let x = 0, y = 0;
  for (let i = 0; i < cs.length; i++) {
    const c = cs[i];
    const p0 = {x, y};
    if (i === cs.length - 1 && c.close) {
      x = 0; y = 0;
    } else {
      const az = parseBearingRad(c.dir), ln = +c.len || 0;
      x += ln * Math.sin(az);
      y += ln * Math.cos(az);
      verts.push({x, y, corner: cs[i + 1]?.corner || ""});
    }
    edges.push({x1: p0.x, y1: p0.y, x2: x, y2: y, c, idx: i});
  }
  if (Math.hypot(x, y) > 0.05) {
    edges.push({x1: x, y1: y, x2: 0, y2: 0, c: {dir: "Closing line", len: Math.round(Math.hypot(x, y) * 10) / 10}, idx: edges.length});
  }
  const xs = verts.map(v => v.x), ys = verts.map(v => v.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  return {verts, edges, minX, maxX, minY, maxY, spanX: Math.max(1, maxX - minX), spanY: Math.max(1, maxY - minY), cx, cy};
}
function shortCornerLabel(s) {
  if (!s) return "";
  return String(s).replace(/\s*\([^)]*\)/g, "").replace(/\b(?:in|on|at|by|next)\s+.*$/i, "").trim().slice(0, 24);
}
function surveyPlatSvg(pl, mini = false) {
  const g = platGeometry(pl);
  if (!g) return "";
  if (mini) {
    const W = 112, H = 88, pad = 10;
    const sc = Math.min((W - 2 * pad) / g.spanX, (H - 2 * pad) / g.spanY);
    const sx = x => W / 2 + (x - g.cx) * sc, sy = y => H / 2 - (y - g.cy) * sc;
    const polyPts = g.verts.map(v => `${sx(v.x).toFixed(1)},${sy(v.y).toFixed(1)}`).join(" ");
    const segs = g.edges.map(e => `<line x1="${sx(e.x1).toFixed(1)}" y1="${sy(e.y1).toFixed(1)}" x2="${sx(e.x2).toFixed(1)}" y2="${sy(e.y2).toFixed(1)}" stroke="${e.c.water ? "#2f6f9f" : "var(--accent)"}" stroke-width="${e.c.water ? 2.4 : 1.8}" stroke-linecap="round"></line>`).join("");
    return `<svg class="plmini" viewBox="0 0 ${W} ${H}" aria-hidden="true"><polygon points="${polyPts}" fill="rgba(181,86,47,0.12)" stroke="none"></polygon>${segs}<circle cx="${sx(0).toFixed(1)}" cy="${sy(0).toFixed(1)}" r="2.8" fill="var(--accent)"></circle></svg>`;
  }
  const W = 540, H = 330, padX = 86, padY = 42;
  const sc = Math.min((W - 2 * padX) / g.spanX, (H - 2 * padY) / g.spanY);
  const sx = x => W / 2 + (x - g.cx) * sc, sy = y => H / 2 - (y - g.cy) * sc;
  const polyPts = g.verts.map(v => `${sx(v.x).toFixed(1)},${sy(v.y).toFixed(1)}`).join(" ");
  const segs = g.edges.map(e => {
    const ft = unitFeet(+e.c.len, pl.unit);
    const tipTxt = `Course ${e.idx + 1}: ${e.c.dir || ""} · ${e.c.len || ""} ${pl.unit || ""}${ft ? ` (${ft.toLocaleString()} ft)` : ""}${e.c.by ? " · " + e.c.by : ""}`;
    return `<line x1="${sx(e.x1).toFixed(1)}" y1="${sy(e.y1).toFixed(1)}" x2="${sx(e.x2).toFixed(1)}" y2="${sy(e.y2).toFixed(1)}" stroke="${e.c.water ? "#2f6f9f" : "var(--accent)"}" stroke-width="${e.c.water ? 3.2 : 2.3}" ${e.c.water ? "" : ""} stroke-linecap="round"><title>${esc(tipTxt)}</title></line>`;
  }).join("");

  // Find widest open spot inside polygon (pole of inaccessibility) for interior tract title
  const scrVerts = g.verts.map(v => [sx(v.x), sy(v.y)]);
  const scrEdges = g.edges.map(e => [sx(e.x1), sy(e.y1), sx(e.x2), sy(e.y2)]);
  const ptInPoly = (px, py) => {
    let ins = false;
    for (let i = 0, j = scrVerts.length - 1; i < scrVerts.length; j = i++) {
      const [xi, yi] = scrVerts[i], [xj, yj] = scrVerts[j];
      if (((yi > py) !== (yj > py)) && (px < (xj - xi) * (py - yi) / ((yj - yi) || 1e-9) + xi)) ins = !ins;
    }
    return ins;
  };
  const segClear = (px, py) => {
    let m = Infinity;
    for (const [x1, y1, x2, y2] of scrEdges) {
      const dx = x2 - x1, dy = y2 - y1, l2 = dx * dx + dy * dy;
      const t = l2 > 0 ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / l2)) : 0;
      const qx = x1 + t * dx, qy = y1 + t * dy;
      const d = Math.hypot((px - qx) * 0.52, py - qy);
      if (d < m) m = d;
    }
    return m;
  };
  let bestX = W / 2, bestY = H / 2, bestClear = ptInPoly(W / 2, H / 2) ? segClear(W / 2, H / 2) : -1;
  for (let gx = padX - 10; gx <= W - padX + 10; gx += 16) {
    for (let gy = padY; gy <= H - padY; gy += 14) {
      if (!ptInPoly(gx, gy)) continue;
      const c = segClear(gx, gy);
      if (c > bestClear) { bestClear = c; bestX = gx; bestY = gy; }
    }
  }
  const intName = pl.tract_name || pl.short || "";
  const intAcres = pl.acres ? pl.acres + (pl.unit === "ruthen" ? " Acker" : " acres") : "";
  const intHalfW = Math.max(54, intName.length * 4.4 + 10);
  const topLeftTitle = bestClear < 20;

  // Place non-overlapping corner witness-tree labels radially outward from the tract center
  const hasWater = g.edges.some(e => e.c.water);
  const placedBoxes = [
    {x1: W - 56, y1: 6, x2: W - 6, y2: 64},                // reserve compass rose box
    {x1: W - 150, y1: H - 34, x2: W - 6, y2: H},           // reserve scale bar box
    topLeftTitle
      ? {x1: 10, y1: 6, x2: Math.min(W - 64, 18 + intHalfW * 2), y2: 44}
      : {x1: bestX - intHalfW, y1: bestY - 19, x2: bestX + intHalfW, y2: bestY + 20},
  ];
  if (hasWater) placedBoxes.push({x1: 8, y1: H - 28, x2: 148, y2: H});
  for (const [vx, vy] of scrVerts) placedBoxes.push({x1: vx - 6, y1: vy - 6, x2: vx + 6, y2: vy + 6});

  const cornerMarks = g.verts.map((v, idx) => {
    const px = sx(v.x), py = sy(v.y);
    const dx = px - W / 2, dy = py - H / 2, d = Math.hypot(dx, dy) || 1;
    const ux = dx / d, uy = dy / d;
    const lab = shortCornerLabel(v.corner);
    let labelSvg = "";
    if (lab) {
      const lx = px + ux * 13, ly = py + uy * 12 + 4;
      const anchor = Math.abs(ux) < 0.28 ? "middle" : ux > 0 ? "start" : "end";
      const estW = lab.length * 6.5 + 6, estH = 15;
      const bx1 = anchor === "start" ? lx : anchor === "end" ? lx - estW : lx - estW / 2;
      const bx2 = bx1 + estW, by1 = ly - 12, by2 = by1 + estH;
      const inBounds = bx1 >= 6 && bx2 <= W - 6 && by1 >= 6 && by2 <= H - 8;
      const collides = placedBoxes.some(b => bx1 < b.x2 && bx2 > b.x1 && by1 < b.y2 && by2 > b.y1);
      if (inBounds && !collides) {
        placedBoxes.push({x1: bx1 - 3, y1: by1 - 2, x2: bx2 + 3, y2: by2 + 2});
        labelSvg = `<text class="plcornerlab" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${anchor}">${esc(lab)}</text>`;
      }
    }
    const dot = idx === 0
      ? `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="6.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"></circle><circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3" fill="var(--accent)"><title>Beginning corner: ${esc(v.corner || "Start")}</title></circle>`
      : `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3.6" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.8"><title>Corner ${idx + 1}: ${esc(v.corner || "")}</title></circle>`;
    return `<g>${dot}${labelSvg}</g>`;
  }).join("");

  // Scale bar
  const niceSteps = [10, 20, 25, 40, 50, 80, 100];
  const targetUnits = 84 / sc;
  const barU = niceSteps.reduce((a, b) => Math.abs(b - targetUnits) < Math.abs(a - targetUnits) ? b : a, 20);
  const barPx = Math.min(130, Math.max(32, barU * sc));
  const barFt = unitFeet(barU, pl.unit);
  const unitShort = pl.unit === "chains" ? "ch" : pl.unit === "ruthen" ? "R." : "ps";
  const barLabel = `${barU} ${unitShort}${barFt ? ` (${barFt.toLocaleString()} ft)` : ""}`;

  return `<svg class="plsvg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Survey plat of ${esc(pl.tract_name || pl.title)}">
    <polygon points="${polyPts}" fill="rgba(181,86,47,0.09)" stroke="none"></polygon>
    ${segs}
    <g class="plintlabel" pointer-events="none">
      ${topLeftTitle
        ? `<text x="14" y="21" text-anchor="start" class="plintname">${esc(intName)}</text><text x="14" y="37" text-anchor="start" class="plintacres">${esc(intAcres)}</text>`
        : `<text x="${bestX.toFixed(0)}" y="${(bestY - 4).toFixed(0)}" text-anchor="middle" class="plintname">${esc(intName)}</text><text x="${bestX.toFixed(0)}" y="${(bestY + 13).toFixed(0)}" text-anchor="middle" class="plintacres">${esc(intAcres)}</text>`}
    </g>
    ${cornerMarks}
    <g class="plcompass" transform="translate(${W - 28}, 34)" aria-hidden="true">
      <line x1="0" y1="14" x2="0" y2="-12" stroke="var(--muted)" stroke-width="1.5"></line>
      <polygon points="0,-16 -4,-6 0,-9 4,-6" fill="var(--ink)"></polygon>
      <text x="0" y="-19" text-anchor="middle">N</text>
    </g>
    <g class="plscale" transform="translate(${W - 16 - barPx}, ${H - 14})" aria-hidden="true">
      <line x1="0" y1="0" x2="${barPx.toFixed(1)}" y2="0" stroke="var(--muted)" stroke-width="2"></line>
      <line x1="0" y1="-4" x2="0" y2="4" stroke="var(--muted)" stroke-width="1.5"></line>
      <line x1="${barPx.toFixed(1)}" y1="-4" x2="${barPx.toFixed(1)}" y2="4" stroke="var(--muted)" stroke-width="1.5"></line>
      <text x="${(barPx / 2).toFixed(1)}" y="-6" text-anchor="middle">${esc(barLabel)}</text>
    </g>
    ${hasWater ? `<g class="plwaterkey" transform="translate(14, ${H - 14})" aria-hidden="true"><line x1="0" y1="-4" x2="18" y2="-4" stroke="#2f6f9f" stroke-width="3" stroke-linecap="round"></line><text x="23" y="0">Creek / river line</text></g>` : ""}
  </svg>`;
}
function platGeoLatLngs(pl) {
  if (pl.lat == null || pl.lon == null) return null;
  const g = platGeometry(pl);
  if (!g) return null;
  const uMeters = pl.unit === "chains" ? 20.1168 : pl.unit === "ruthen" ? 4.53 : 5.0292;
  const cosLat = Math.cos(pl.lat * Math.PI / 180) || 0.8;
  return g.verts.map(v => {
    const dxM = (v.x - g.cx) * uMeters, dyM = (v.y - g.cy) * uMeters;
    return [pl.lat + dyM / 111320, pl.lon + dxM / (111320 * cosLat)];
  });
}
function setLpTiles() {
  if (!LP.map) return;
  $("#plmap")?.parentElement?.classList.toggle("aerial", LP.tileMode === "aerial");
  if (LP.tileGroup) LP.map.removeLayer(LP.tileGroup);
  LP.tileGroup = L.layerGroup().addTo(LP.map);
  if (LP.tileMode === "aerial") {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"
    }).addTo(LP.tileGroup);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {maxZoom: 19}).addTo(LP.tileGroup);
  } else {
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Tiles &copy; Esri, HERE, Garmin, USGS, &copy; OpenStreetMap contributors"
    }).addTo(LP.tileGroup);
  }
  LP.tileGroup.eachLayer(l => l.bringToBack && l.bringToBack());
  const pCol = LP.tileMode === "aerial" ? "#f6b756" : css("--accent");
  (LP.marks || []).forEach((mk, idx) => {
    if (!mk?.poly) return;
    const on = LP.i === idx;
    mk.poly.setStyle({color: pCol, fillColor: pCol, weight: on ? 3.2 : (LP.i < 0 ? 2.2 : 1.8), opacity: on ? 0.98 : (LP.i < 0 ? 0.85 : 0.55), fillOpacity: on ? 0.24 : (LP.i < 0 ? 0.16 : 0.10)});
  });
}
function showPlats(slug) {
  endPlats(); current = "plats"; stop();
  if (slug) {
    const target = (D?.plats || []).find(x => x.slug === slug);
    if (target) {
      const ownHits = platsForSide("own").list.some(x => x.slug === slug);
      const spHits = platsForSide("spouse").list.some(x => x.slug === slug);
      syncSideForSlug(ownHits, spHits, LP, "allSides");
      LP.reg = "";
    }
  }
  const {list: sideList, total: totalAll, filtered: sideFiltered} = platsForSide(SIDE, LP.allSides);
  const regCounts = {};
  sideList.forEach(pl => { const r = platRegionTag(pl); regCounts[r] = (regCounts[r] || 0) + 1; });
  if (LP.reg && !regCounts[LP.reg]) LP.reg = "";
  let vis = sideList.filter(pl => !LP.reg || platRegionTag(pl) === LP.reg);
  if (LP.order === "acres") vis = [...vis].sort((a, b) => (b.acres || 0) - (a.acres || 0));
  else vis = [...vis].sort((a, b) => (a.y || 9999) - (b.y || 9999));
  LP.items = vis;

  const totalAcres = Math.round(sideList.reduce((s, p) => s + (p.unit === "ruthen" ? 0 : (p.acres || 0)), 0));
  const totalTransfers = sideList.reduce((s, p) => s + (p.transfers || []).length, 0);
  const unitNote = u => u === "chains" ? "1 Gunter's chain = 66 ft (4 poles); 10 sq. chains = 1 acre" : u === "ruthen" ? "Thuringian Acker & Ruthen (ducal meadow measure)" : "1 pole (perch) = 16.5 ft; 160 sq. perches = 1 acre";

  $("#view").innerHTML = `<div class="story nbhood voyages plats">
    <div class="storytext nbtext vytext pltext">
      <header class="storyhead nbhead vyhead plhead">
        <div class="nbtopbar vytopbar">${mapSwitchHtml("plats")}${branchSwitchHtml(LP.allSides, platsForSide)}</div>
        <h1>Frontier land grants &amp; survey plats</h1>
        <p>Before rectangular grids, frontier surveyors walked boundaries with a magnetic compass and a 66-foot iron chain, blazing witness trees (White Oak, Hickory, Black Jack, Sugar Tree) at each corner. Each diagram below is drawn to scale from the courses in our saved warrants, patents, and deeds, and projected at true acreage scale onto the modern map.</p>
        <div class="vystats">
          <div class="vystat"><b>${sideList.length}</b><span>surveyed homesteads</span></div>
          <div class="vystat"><b>${totalAcres.toLocaleString()}</b><span>frontier acres mapped</span></div>
          <div class="vystat"><b>${totalTransfers}</b><span>recorded title steps</span></div>
        </div>
      </header>

      <div class="vycontrols plcontrols">
        <div class="chips plregs" role="group" aria-label="Filter by region">
          <button type="button" data-plreg="" aria-pressed="${String(!LP.reg)}">All regions (${sideList.length})</button>
          ${Object.entries(regCounts).map(([r, n]) => `<button type="button" data-plreg="${esc(r)}" aria-pressed="${String(LP.reg === r)}">${esc(r)} (${n})</button>`).join("")}
        </div>
        <div class="vyrow2">
          <div class="treeswitch vyorder plorder" role="group" aria-label="Sort order">
            <button type="button" data-plord="chrono" class="${LP.order === "chrono" ? "on" : ""}" aria-pressed="${String(LP.order === "chrono")}">Earliest survey</button>
            <button type="button" data-plord="acres" class="${LP.order === "acres" ? "on" : ""}" aria-pressed="${String(LP.order === "acres")}">Largest acreage</button>
          </div>
        </div>
      </div>

      <ol class="nbstops vylane pllane">${vis.map((pl, i) => {
        const placed = pl.lat != null && pl.lon != null;
        const who = (pl.people || []).filter(known);
        const football = pl.acres && pl.unit !== "ruthen" ? Math.round(pl.acres * 0.757) : 0;
        const sqMi = pl.acres && pl.unit !== "ruthen" ? (pl.acres / 640).toFixed(2) : "";
        const mapQ = placed ? encodeURIComponent(`${pl.lat},${pl.lon}`) : "";
        return `<li class="nbstop vycard plcard${placed ? " placed" : ""}" data-i="${i}" data-slug="${esc(pl.slug)}">
          <div class="vycardtop">
            <span class="vydate">${esc(pl.span || pl.y || "")} · ${esc(pl.creek || "")}</span>
            <span class="vltiebadge" style="--tc:var(--accent)"><i></i>${esc(pl.acres_label || (pl.acres + " acres"))}</span>
          </div>
          <h2>${esc(pl.title)}</h2>
          <div class="nbaddr">${esc(pl.region || "")}</div>
          ${who.length ? `<div class="nbwho">${who.map(k => {
            const rl = relLabel(k);
            const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
            return `<a class="nbperson" href="#/p/${k}"><b>${esc(P[k].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
          }).join("")}</div>` : ""}

          <div class="plplatbox">
            ${surveyPlatSvg(pl, false)}
            <div class="plmeta">
              <span>${esc(unitNote(pl.unit))}</span>
              ${football >= 5 ? `<span>· ~${football.toLocaleString()} football fields (${sqMi} sq. mi.)</span>` : ""}
            </div>
            ${pl.schematic_note ? `<p class="hint" style="margin:6px 0 0">${esc(pl.schematic_note)}</p>` : ""}
            ${pl.split_note ? `<p class="plsplit">${esc(pl.split_note)}</p>` : ""}
            ${(pl.courses || []).length ? `<details class="srcnote plcourses"><summary>Read all ${pl.courses.length} surveyor's calls &amp; witness trees</summary>
              <ol class="plcalls">${pl.courses.map(c => {
                const ft = unitFeet(+c.len, pl.unit);
                return `<li><b>${esc(c.dir)} · ${esc(c.len)} ${esc(pl.unit)}</b>${ft ? ` <span class="hint">(${ft.toLocaleString()} ft)</span>` : ""}${c.corner ? ` · corner: <em>${esc(c.corner)}</em>` : ""}${c.by ? ` · along ${esc(c.by)}` : ""}</li>`;
              }).join("")}</ol></details>` : ""}
          </div>

          <p class="nbbody">${esc(pl.summary || "")}</p>
          ${pl.surveyor || (pl.chain_carriers || []).length ? `<p class="vycomp">${pl.surveyor ? `<b>Surveyor:</b> ${esc(pl.surveyor)}` : ""}${pl.surveyor && (pl.chain_carriers || []).length ? " · " : ""}${(pl.chain_carriers || []).length ? `<b>Sworn chain-carriers:</b> ${esc(pl.chain_carriers.join(", "))}` : ""}</p>` : ""}
          ${(pl.neighbors || []).length ? `<p class="vycomp"><b>Adjoining neighbors:</b> ${esc(pl.neighbors.join(" · "))}</p>` : ""}

          ${(pl.transfers || []).length ? `<div class="plchainwrap">
            <h3 class="plchainh">Chain of title across generations (${pl.transfers.length})</h3>
            <ol class="plchain">${pl.transfers.map(tr => {
              const tWho = (tr.people || []).filter(known);
              return `<li>
                <div class="plchaintop"><b>${esc(tr.date)}</b><span class="wtag">${esc(tr.kind)}</span>${tr.acres ? `<span class="wtag">${esc(tr.acres)}</span>` : ""}</div>
                <div class="plchainsum">${esc(tr.summary)}</div>
                ${tWho.length ? `<div class="plchainwho">${tWho.map(k => `<a href="#/p/${k}">${esc(P[k].n)}</a>`).join(" · ")}</div>` : ""}
              </li>`;
            }).join("")}</ol>
          </div>` : ""}

          <div class="nblinks">
            ${(pl.ext_links || []).map(lk => `<a class="btn ghost nbsv" href="${esc(safeHref(lk.url))}" target="_blank" rel="noopener">${esc(lk.label)} &#8599;</a>`).join("")}
            ${placed ? `<a class="btn ghost nbsv" href="https://www.google.com/maps/search/?api=1&query=${mapQ}" target="_blank" rel="noopener">Open creek on Google Maps &#8599;</a>` : ""}
          </div>
          ${pl.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(pl.src)}</p></details>` : ""}
        </li>`;
      }).join("") || `<li class="cuempty"><p>No frontier land plats have been curated for ${esc(sideWhosePlain())} side yet.</p></li>`}</ol>

      ${sideFiltered ? `<p style="margin-top:16px"><button type="button" class="btn ghost" id="plallsides">${esc(scopeExpandLabel(totalAll, "tracts"))}</button></p>` : ""}
      <p class="foot">Tap any tract card or polygon on the map to zoom to its true-scale footprint along the creek, then switch to Aerial photo to compare its acreage with today's landscape.</p>
    </div>
    <div class="storymap nbmap vymap plmap">
      <button class="maptoggle" type="button" data-maptoggle aria-expanded="true">Hide map</button>
      <div class="nbmapbar vymapbar">
        <div class="treeswitch nblayers" role="group" aria-label="Map style">
          <button type="button" data-pllayer="topo" class="${LP.tileMode === "topo" ? "on" : ""}" aria-pressed="${String(LP.tileMode === "topo")}">Topo &amp; roads</button>
          <button type="button" data-pllayer="aerial" class="${LP.tileMode === "aerial" ? "on" : ""}" aria-pressed="${String(LP.tileMode === "aerial")}">Aerial photo</button>
        </div>
        <button type="button" class="btn ghost nbfit" id="plfit">All tracts</button>
      </div>
      <div class="map" id="plmap"></div>
      <div class="plscalebadge" id="plscalebadge" hidden>Approximate creek position · true survey scale &amp; shape</div>
      <div class="yearbig" id="plyear"></div>
    </div>
  </div>`;

  LP.map = initLeafletMap("plmap", {zoomControl: true, scrollWheelZoom: false});
  if (!LP.map) return;
  setLpTiles();
  LP.layers = L.layerGroup().addTo(LP.map);
  LP.marks = [];

  const allPts = [];
  vis.forEach((pl, i) => {
    if (pl.lat == null || pl.lon == null) return;
    const ll = [pl.lat, pl.lon];
    allPts.push(ll);
    const polyLLs = platGeoLatLngs(pl);
    let poly = null;
    if (polyLLs && polyLLs.length >= 3) {
      const pCol = LP.tileMode === "aerial" ? "#f6b756" : css("--accent");
      poly = L.polygon(polyLLs, {
        color: pCol, weight: 2.2, opacity: 0.85, fillColor: pCol, fillOpacity: 0.16
      }).bindTooltip(`<b>${esc(pl.tract_name || pl.short || pl.title)}</b> (${esc(pl.acres)} ${pl.unit === "ruthen" ? "Acker" : "acres"})`, {sticky: true}).addTo(LP.layers);
      poly.on("click", () => plFocus(i, true, true));
    }
    const icon = L.divIcon({
      className: "nbpinwrap",
      html: `<div class="nbpin pl-pin${LP.i === i ? " on" : ""}" data-pini="${i}">${i + 1}</div>`,
      iconSize: [30, 30], iconAnchor: [15, 15],
    });
    const m = L.marker(ll, {icon, zIndexOffset: LP.i === i ? 1000 : 100})
      .bindTooltip(`${i + 1}. ${esc(pl.short || pl.title)} · ${esc(pl.acres_label || (pl.acres + "a"))}`, {direction: "top", offset: [0, -14]})
      .addTo(LP.layers);
    m.on("click", () => plFocus(i, true, true));
    LP.marks[i] = {m, poly, polyLLs, ll, pl};
  });

  const fitAll = animate => {
    const b = allPts.length >= 2 ? L.latLngBounds(allPts) : allPts.length === 1 ? L.latLngBounds([allPts[0], allPts[0]]) : L.latLngBounds([[34, -84], [43, -75]]);
    if (animate) LP.map.flyToBounds(b, {padding: [42, 42], maxZoom: 11, duration: 0.9});
    else LP.map.fitBounds(b, {padding: [42, 42], maxZoom: 11});
  };
  fitAll(false);

  document.querySelectorAll(".nbmapbar [data-pllayer]").forEach(b => b.addEventListener("click", () => {
    LP.tileMode = b.dataset.pllayer;
    document.querySelectorAll(".nbmapbar [data-pllayer]").forEach(x => {
      const on = x.dataset.pllayer === LP.tileMode;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    });
    setLpTiles();
  }));
  $("#plfit")?.addEventListener("click", () => {
    LP.i = -1;
    document.querySelectorAll(".pllane .plcard").forEach(li => li.classList.remove("on"));
    LP.marks.forEach(mk => {
      mk?.m.getElement()?.querySelector(".nbpin")?.classList.remove("on");
      mk?.poly?.setStyle({weight: 2.2, fillOpacity: 0.16});
    });
    const bEl = $("#plscalebadge"); if (bEl) bEl.hidden = true;
    const yEl = $("#plyear"); if (yEl) yEl.textContent = "";
    fitAll(true);
  });
  document.querySelectorAll(".plregs [data-plreg]").forEach(b => b.addEventListener("click", () => {
    LP.reg = LP.reg === b.dataset.plreg ? "" : b.dataset.plreg;
    LP.i = -1;
    showPlats(null);
  }));
  document.querySelectorAll(".plorder [data-plord]").forEach(b => b.addEventListener("click", () => {
    LP.order = b.dataset.plord;
    LP.i = -1;
    showPlats(null);
  }));
  $("#plallsides")?.addEventListener("click", () => { expandToBothSides(LP, "allSides", platsForSide); showPlats(null); });

  document.querySelectorAll(".pllane .plcard").forEach(li => li.addEventListener("click", ev => {
    if (ev.target.closest("a, button, summary, details, [data-img]")) return;
    plFocus(+li.dataset.i, false, true);
  }));

  LP.obs = new IntersectionObserver(es => es.forEach(e => {
    if (Date.now() < LP.lockUntil) return;
    if (e.isIntersecting) {
      const idx = +e.target.dataset.i;
      if (idx !== LP.i) plFocus(idx, false, false);
    }
  }), {rootMargin: "-32% 0px -52% 0px"});
  document.querySelectorAll(".pllane .plcard.placed").forEach(li => LP.obs.observe(li));

  if (slug) {
    const targetIdx = vis.findIndex(p => p.slug === slug);
    if (targetIdx >= 0) {
      LP.lockUntil = Date.now() + 1200;
      clearTimeout(LP.tmr);
      LP.tmr = setTimeout(() => { if (current === "plats" && LP.map) plFocus(targetIdx, true, true); }, 60);
    }
  }
}
function plFocus(i, scroll, zoomTo) {
  if (zoomTo) LP.lockUntil = Date.now() + 1000;
  LP.i = i;
  document.querySelectorAll(".pllane .plcard").forEach(li => li.classList.toggle("on", +li.dataset.i === i));
  const pCol = LP.tileMode === "aerial" ? "#f6b756" : css("--accent");
  LP.marks.forEach((mk, idx) => {
    if (!mk) return;
    const on = idx === i;
    mk.m.setZIndexOffset(on ? 1000 : 100);
    mk.m.getElement()?.querySelector(".nbpin")?.classList.toggle("on", on);
    if (mk.poly) {
      mk.poly.setStyle({color: pCol, fillColor: pCol, weight: on ? 3.2 : 1.8, opacity: on ? 0.98 : 0.55, fillOpacity: on ? 0.24 : 0.10});
      if (on) mk.poly.bringToFront();
    }
  });
  const mk = LP.marks[i];
  if (mk && LP.map) {
    if (zoomTo) {
      if (mk.polyLLs && mk.polyLLs.length >= 3) {
        LP.map.flyToBounds(L.latLngBounds(mk.polyLLs), {padding: [64, 64], maxZoom: 15, duration: 1.0});
      } else {
        LP.map.flyTo(mk.ll, 14, {duration: 1.0});
      }
    }
    mk.m.openTooltip();
    const bEl = $("#plscalebadge"); if (bEl) bEl.hidden = false;
  }
  const y = LP.items[i]?.y;
  const yEl = $("#plyear");
  if (yEl) yEl.textContent = y ? Math.floor(y) : "";
  if (scroll) document.querySelector(`.pllane .plcard[data-i="${i}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
}
function endPlats() {
  clearTimeout(LP.tmr);
  if (LP.obs) LP.obs.disconnect();
  if (LP.map) LP.map.remove();
  LP.obs = null; LP.map = null; LP.layers = null; LP.tileGroup = null; LP.marks = []; LP.i = -1;
}

// ---------- numbers (stage 5): statistics and repeated names ----------
const NAME_FORMS = {
  louis: "Louis", lewis: "Louis", ludwig: "Louis", ludovicus: "Louis", john: "John", johann: "John", johannes: "John", jean: "John", jan: "John",
  joannes: "John", hans: "John", jacob: "Jacob", jakob: "Jacob", jacobus: "Jacob", james: "James", jacques: "James", philip: "Philip", philipp: "Philip",
  phillip: "Philip", philippe: "Philip", philippus: "Philip", george: "George", georg: "George", georgius: "George", henry: "Henry", heinrich: "Henry",
  henri: "Henry", henricus: "Henry", william: "William", wilhelm: "William", guillaume: "William", wilhelmus: "William", charles: "Charles",
  karl: "Charles", carl: "Charles", carolus: "Charles", peter: "Peter", pierre: "Peter", petrus: "Peter", piotr: "Peter", mary: "Mary", maria: "Mary",
  marie: "Mary", ann: "Anne", anna: "Anne", anne: "Anne", catherine: "Catherine", katharina: "Catherine", catharina: "Catherine",
  katherine: "Catherine", catherina: "Catherine", elizabeth: "Elizabeth", elisabeth: "Elizabeth", elisabetha: "Elizabeth", margaret: "Margaret",
  margaretha: "Margaret", margarethe: "Margaret", marguerite: "Margaret", francis: "Francis", frances: "Frances", franz: "Francis",
  francois: "Francis", franciscus: "Francis", joseph: "Joseph", josef: "Joseph", josephus: "Joseph", michael: "Michael", michel: "Michael",
  thomas: "Thomas", tomasz: "Thomas", andrew: "Andrew", andreas: "Andrew", andre: "Andrew", andrzej: "Andrew", nicholas: "Nicholas",
  nicolas: "Nicholas", nikolaus: "Nicholas", nicolaus: "Nicholas", matthias: "Matthias", mathias: "Matthias", dorothea: "Dorothy",
  dorothee: "Dorothy", dorothy: "Dorothy", magdalena: "Magdalene", madeleine: "Magdalene", magdalene: "Magdalene", jeanne: "Jane",
  johanna: "Jane", jane: "Jane", joan: "Jane", anthony: "Anthony", anton: "Anthony", antoine: "Anthony", antonius: "Anthony",
  bernard: "Bernard", bernhard: "Bernard", bernardus: "Bernard", gertrude: "Gertrude", gertrud: "Gertrude", gertrudis: "Gertrude",
  caspar: "Caspar", kaspar: "Caspar", casparus: "Caspar", valentine: "Valentine", valentin: "Valentine", valentinus: "Valentine",
  lawrence: "Lawrence", lorenz: "Lawrence", laurent: "Lawrence", laurentius: "Lawrence",
  christopher: "Christopher", christoph: "Christopher", christophe: "Christopher", christophorus: "Christopher",
  sebastian: "Sebastian", sebastianus: "Sebastian", stephen: "Stephen", steven: "Stephen", stephan: "Stephen", stephanus: "Stephen", etienne: "Stephen",
  martin: "Martin", martinus: "Martin", bartholomew: "Bartholomew", bartholomaus: "Bartholomew", bartholomaeus: "Bartholomew",
  conrad: "Conrad", konrad: "Conrad",
  christian: "Christian", adam: "Adam", eva: "Eve", eve: "Eve", susanna: "Susanna", susan: "Susanna", barbara: "Barbara", salome: "Salome"};
const SKIP_WORDS = new Set(["me", "abbe", "deacon", "colonel", "col", "sr", "jr", "rev", "dr", "capt", "i", "ii", "iii", "the", "de", "du", "la", "le", "von", "van"]);
function givenNames(k) {
  const p = P[k]; if (!p || !p.n) return [];
  const sn = fold(p.sn || "").split(/\s+/);
  return fold(p.n).replace(/"[^"]*"/g, " ").replace(/[^a-z\s]/g, " ").split(/\s+/)
    .filter(w => w && !sn.includes(w) && !SKIP_WORDS.has(w) && w.length > 1)
    .map(w => NAME_FORMS[w] || w[0].toUpperCase() + w.slice(1));
}
function median(a) { const b = [...a].sort((x, y) => x - y), n = b.length; return n ? (n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2) : null; }
const centuryOf = y => Math.floor(y / 100) * 100;
const centuryName = c => `${c}s`;
function birthCountry(k) {
  const b = (P[k]?.ev || []).find(e => /Born|Christened|Baptized/.test(e.t) && e.pk);
  const pk = b ? b.pk : (P[k]?.bpk || "");
  return pk ? (regionKey(pk) || "--c-un") : "--c-un";
}
// Horizontal bars: rows [{label, value, text, tip}]. On a narrow screen each label sits above its bar.
function hbars(rows, {max, labelW = 170, fmt = v => v, W = 640} = {}) {
  const stack = W < labelW + 220, bh = stack ? 48 : 28, gap = 2, H = rows.length * (bh + gap);
  const mx = max || Math.max(...rows.map(r => r.value), 1), x0 = stack ? 0 : labelW, w = W - x0 - 100;
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${rows.map((r, i) => {
    const y = i * (bh + gap), bw = Math.max(2, r.value / mx * w), by = stack ? y + 24 : y + 5, bhh = stack ? 18 : bh - 10;
    return `<g class="hov" data-tip="${esc(r.tip || "")}"><rect x="0" y="${y}" width="${W}" height="${bh}" fill="transparent"></rect>
      ${stack ? `<text x="0" y="${y + 16}">${esc(r.label)}</text>` : `<text x="${x0 - 8}" y="${y + bh / 2 + 5}" text-anchor="end">${esc(r.label)}</text>`}
      <rect x="${x0}" y="${by}" width="${bw}" height="${bhh}" rx="3" fill="${r.color || "var(--accent)"}"></rect>
      <text class="val" x="${x0 + bw + 6}" y="${by + bhh / 2 + 5}">${esc(r.text ?? fmt(r.value))}</text></g>`;
  }).join("")}</svg>`;
}
// Vertical bars: rows [{label, value, text, tip}]
function vbars(rows, {unit = "", W = 400} = {}) {
  const H = 230, top = 22, bot = 30, n = rows.length, slot = (W - 40) / Math.max(n, 1), bw = Math.min(46, slot - 8);
  const mx = Math.max(...rows.map(r => r.value), 1), sc = v => (H - top - bot) * v / mx;
  const ticks = [0, mx / 2, mx].map(v => `<line class="grid" x1="30" x2="${W}" y1="${H - bot - sc(v)}" y2="${H - bot - sc(v)}"></line><text x="26" y="${H - bot - sc(v) + 4}" text-anchor="end">${Math.round(v)}</text>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${ticks}${rows.map((r, i) => {
    const cx = 40 + slot * i + slot / 2, h = Math.max(2, sc(r.value));
    return `<g class="hov" data-tip="${esc(r.tip || "")}"><rect x="${cx - slot / 2}" y="${top}" width="${slot}" height="${H - top - bot}" fill="transparent"></rect>
      <rect x="${cx - bw / 2}" y="${H - bot - h}" width="${bw}" height="${h}" rx="3" fill="var(--accent)"></rect>
      <text class="val" x="${cx}" y="${H - bot - h - 5}" text-anchor="middle">${esc(r.text ?? Math.round(r.value) + unit)}</text>
      <text x="${cx}" y="${H - 8}" text-anchor="middle">${esc(r.label)}</text></g>`;
  }).join("")}</svg>`;
}
const table = (head, rows) => `<details><summary>Show as a table</summary><div class="tablewrap"><table><tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr>${rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</table></div></details>`;

// ---------- seasonal rhythms & 12-month family almanac (#/almanac & #/numbers) ----------
const MONTHS_SHORT = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const MONTHS_FULL = "January February March April May June July August September October November December".split(" ");
const ALM_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
const ALM_CATS = [
  {id: "all", label: "All events", short: "All"},
  {id: "birth", label: "Births & baptisms", short: "Birth", color: "var(--ev-green)"},
  {id: "marriage", label: "Weddings", short: "Wedding", color: "var(--accent)"},
  {id: "death", label: "Deaths & burials", short: "Death", color: "var(--ev-purple)"},
  {id: "other", label: "Voyages & milestones", short: "Milestone", color: "var(--ev-blue)"},
];
const ALM = {mon: null, day: null, cat: "all", leads: false};

function resolveDualYr(yStr, slStr) {
  const y = +yStr;
  if (!slStr) return y;
  if (slStr.length === 4) return +slStr;
  const tail = +slStr, cand = Math.floor(y / 100) * 100 + tail;
  return cand < y ? cand + 100 : cand;
}

function parseAlmDate(raw) {
  const s = String(raw || "").trim();
  const m1 = /^(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{3,4})(?:\/(\d{2,4}))?$/i.exec(s);
  if (m1) {
    const mStr = m1[2][0].toUpperCase() + m1[2].slice(1).toLowerCase();
    const mon = MONTHS_SHORT.indexOf(mStr), day = +m1[1], y = resolveDualYr(m1[3], m1[4]);
    if (mon >= 0 && day >= 1 && day <= ALM_DAYS[mon]) return {mon, day, y, exact: true};
  }
  const m2 = /^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{3,4})(?:\/(\d{2,4}))?$/i.exec(s);
  if (m2) {
    const mStr = m2[1][0].toUpperCase() + m2[1].slice(1).toLowerCase();
    return {mon: MONTHS_SHORT.indexOf(mStr), day: null, y: resolveDualYr(m2[2], m2[3]), exact: false};
  }
  return null;
}

function isWeakAlmEv(e) {
  return /lead|possible|not recorded|conflict/i.test((e?.ev || "").slice(0, 70));
}

function almClassifyPersonEv(e) {
  const t = String(e?.t || "").trim();
  if (!t || t === "Lived" || t === "Occupation" || /after (?:his|her) death/i.test(t)) return null;
  if (t === "Born") return {cat: "birth", badge: "Birth", verb: "was born"};
  if (t === "Christened" || t === "Baptized") return {cat: "birth", badge: "Baptism", verb: "was baptized"};
  if (t === "Died") return {cat: "death", badge: "Death", verb: "died"};
  if (t === "Buried") return {cat: "death", badge: "Burial", verb: "was buried"};
  if (t === "Funeral") return {cat: "death", badge: "Funeral", verb: "had a funeral recorded"};
  if (t === "Immigrated") return {cat: "other", badge: "Voyage", verb: "immigrated"};
  if (t === "Emigrated") return {cat: "other", badge: "Voyage", verb: "emigrated"};
  if (t === "Naturalized") return {cat: "other", badge: "Citizenship", verb: "became a naturalized citizen"};
  if (t === "Declaration of intention") return {cat: "other", badge: "Citizenship", verb: "filed a declaration of intention"};
  if (t === "Oath of allegiance") return {cat: "other", badge: "Oath", verb: "took an oath of allegiance"};
  if (t === "Will") return {cat: "other", badge: "Will", verb: "signed a will"};
  if (t === "Probate") return {cat: "other", badge: "Probate", verb: "had an estate enter probate"};
  if (/^(?:Marriage contract|Marriage)$/i.test(t)) return {cat: "marriage", badge: "Wedding", verb: t.toLowerCase() === "marriage" ? "was married" : "entered a marriage contract"};
  if (/^(?:Land|State land|Deed)/i.test(t)) return {cat: "other", badge: "Land", verb: `recorded a land instrument (${t.toLowerCase()})`};
  if (/Military|Draft|War|Confederate pension/i.test(t)) return {cat: "other", badge: "Service", verb: `recorded ${t.toLowerCase()}`};
  if (/^(?:Ordained|Confirmation|First communion|Pardon)$/i.test(t)) return {cat: "other", badge: t, verb: t === "Ordained" ? "was ordained" : t === "Pardon" ? "received a pardon" : `recorded ${t.toLowerCase()}`};
  return null;
}

function almBestScanFor(people, y) {
  for (const k of people) {
    const imgs = (P[k]?.img || []).filter(i => IMG?.[i]);
    if (!imgs.length) continue;
    const exact = imgs.find(i => IMG[i].yr && Math.abs(IMG[i].yr - y) <= 2);
    if (exact) return exact;
  }
  return null;
}

function buildAlmanacData(mode = SIDE, includeLeads = false) {
  const roots = activeRoots(mode), rootSet = new Set(roots);
  const gen = {};
  for (const r of roots) {
    const m = upMap(r);
    for (const [k, d] of Object.entries(m)) if (!rootSet.has(k) && (!(k in gen) || d < gen[k])) gen[k] = d;
  }
  let fams = Object.keys(F || {}).filter(f => F[f].h in gen || F[f].w in gen || rootSet.has(F[f].h) || rootSet.has(F[f].w));
  const tree = new Set([...roots, ...Object.keys(gen), ...fams.flatMap(f => [F[f].h, F[f].w, ...(F[f].c || [])]).filter(Boolean)]);
  if (!tree.size) {
    for (const k of Object.keys(P || {})) tree.add(k);
    fams = Object.keys(F || {});
  }
  const exact = [], monthOnly = [];
  let weakExactSkipped = 0;

  // Seasonal counters (deduplicated per person for birth/baptism, per marriage event for weddings)
  const birthChecked = Array(12).fill(0), birthAll = Array(12).fill(0);
  let birthBapFallbackChecked = 0, birthBapFallbackAll = 0;
  const wedPreChecked = Array(12).fill(0), wedPostChecked = Array(12).fill(0);
  const wedPreAll = Array(12).fill(0), wedPostAll = Array(12).fill(0);

  const closeExtra = new Set();
  if (ME.self) {
    const si = sideInfo();
    const addCloseRel = r => {
      if (!r || !P?.[r]) return;
      closeExtra.add(r);
      if (!si || mode === "both") for (const sp of spousesOf(r)) closeExtra.add(sp);
      for (const par of parentsOf(r)) {
        closeExtra.add(par);
        for (const sib of childrenOf(par)) {
          if (sib === r) continue;
          closeExtra.add(sib);
          for (const sp of spousesOf(sib)) closeExtra.add(sp);
          for (const nk of childrenOf(sib)) closeExtra.add(nk);
        }
      }
      for (const ch of childrenOf(r)) {
        closeExtra.add(ch);
        if (!si || mode === "both") for (const sp of spousesOf(ch)) closeExtra.add(sp);
        for (const gc of childrenOf(ch)) closeExtra.add(gc);
      }
    };
    for (const r of roots) addCloseRel(r);
    if (mode === "both") for (const k of familyScope()) if (P?.[k]?.lv && known(k)) closeExtra.add(k);
    for (const k of closeExtra) tree.add(k);
  }
  const famSet = new Set(fams);
  for (const fid of Object.keys(F || {})) {
    const fh = F[fid].h, fw = F[fid].w;
    if ((fh && closeExtra.has(fh)) || (fw && closeExtra.has(fw))) famSet.add(fid);
  }
  fams = [...famSet];

  for (const k of tree) {
    const p = P?.[k];
    if (!p || !p.n) continue;
    if (p.lv) {
      if (!ME.self || !closeExtra.has(k)) continue;
      for (const e of (p.ev || [])) {
        if (e.t !== "Born") continue;
        const dt = parseAlmDate(e.d);
        if (!dt) continue;
        const item = {
          mon: dt.mon, day: dt.day, y: dt.y, exact: dt.exact,
          cat: "birth", badge: "Family birthday", verb: "was born",
          people: [k], pl: e.pl || "", ev: "", weak: false, age: null,
          img: null, closeLiving: true,
        };
        if (dt.exact) exact.push(item);
        else monthOnly.push(item);
        break;
      }
      continue;
    }
    const evs = p.ev || [];
    let bStrong = null, bAny = null, chrStrong = null, chrAny = null;
    for (const e of evs) {
      const dt = parseAlmDate(e.d);
      if (!dt) continue;
      const weak = isWeakAlmEv(e);
      if (e.t === "Born") {
        if (!bAny) bAny = dt;
        if (!weak && !bStrong) bStrong = dt;
      } else if (e.t === "Christened" || e.t === "Baptized") {
        if (!chrAny) chrAny = dt;
        if (!weak && !chrStrong) chrStrong = dt;
      }
      const cls = almClassifyPersonEv(e);
      if (!cls) continue;
      if (weak && !includeLeads) {
        if (dt.exact) weakExactSkipped++;
        continue;
      }
      const age = p.by && (p.bq || "") !== "before " && cls.cat !== "birth" && dt.y >= p.by && dt.y - p.by <= 110 ? dt.y - p.by : null;
      const item = {
        mon: dt.mon, day: dt.day, y: dt.y, exact: dt.exact,
        cat: cls.cat, badge: cls.badge, verb: cls.verb,
        people: [k], pl: e.pl || "", ev: e.ev || "", weak, age,
        img: almBestScanFor([k], dt.y),
      };
      if (dt.exact) exact.push(item);
      else monthOnly.push(item);
    }
    if (bStrong) birthChecked[bStrong.mon]++;
    else if (chrStrong) { birthChecked[chrStrong.mon]++; birthBapFallbackChecked++; }
    if (bAny) birthAll[bAny.mon]++;
    else if (chrAny) { birthAll[chrAny.mon]++; birthBapFallbackAll++; }
  }

  for (const fid of fams) {
    const fam = F?.[fid];
    if (!fam) continue;
    const h = fam.h, w = fam.w;
    if ((h && !known(h)) || (w && !known(w))) continue;
    const anyLiving = (h && P[h]?.lv) || (w && P[w]?.lv);
    if (anyLiving) {
      if (!ME.self) continue;
      const pair = [h, w].filter(x => x && known(x));
      if (pair.length < 2 || !pair.every(x => closeExtra.has(x) || !P[x]?.lv)) continue;
      for (const e of (fam.ev || [])) {
        if (e.t !== "Married") continue;
        const dt = parseAlmDate(e.d);
        if (!dt) continue;
        const item = {
          mon: dt.mon, day: dt.day, y: dt.y, exact: dt.exact,
          cat: "marriage", badge: "Anniversary", verb: "were married",
          people: pair, pl: e.pl || "", ev: "", weak: false, age: null,
          img: null, closeLiving: true,
        };
        if (dt.exact) exact.push(item);
        else monthOnly.push(item);
      }
      continue;
    }
    const pair = [h, w].filter(x => x && known(x) && !P[x].lv);
    if (!pair.length) continue;
    for (const e of (fam.ev || [])) {
      if (e.t !== "Married" && !/^Marriage contract$/i.test(e.t || "")) continue;
      const dt = parseAlmDate(e.d);
      if (!dt) continue;
      const weak = isWeakAlmEv(e);
      if (e.t === "Married") {
        if (dt.y < 1850) { wedPreAll[dt.mon]++; if (!weak) wedPreChecked[dt.mon]++; }
        else { wedPostAll[dt.mon]++; if (!weak) wedPostChecked[dt.mon]++; }
      }
      if (weak && !includeLeads) {
        if (dt.exact) weakExactSkipped++;
        continue;
      }
      const isContract = /^Marriage contract$/i.test(e.t || "");
      const item = {
        mon: dt.mon, day: dt.day, y: dt.y, exact: dt.exact,
        cat: "marriage", badge: isContract ? "Contract" : "Wedding",
        verb: pair.length === 2 ? (isContract ? "signed a marriage contract" : "were married") : (isContract ? "signed a marriage contract" : "was married"),
        people: pair, pl: e.pl || "", ev: e.ev || "", weak, age: null,
        img: almBestScanFor(pair, dt.y),
      };
      if (dt.exact) exact.push(item);
      else monthOnly.push(item);
    }
  }

  exact.sort((a, b) => (a.mon - b.mon) || (a.day - b.day) || ((b.closeLiving ? 1 : 0) - (a.closeLiving ? 1 : 0)) || (a.y - b.y));
  monthOnly.sort((a, b) => (a.mon - b.mon) || ((b.closeLiving ? 1 : 0) - (a.closeLiving ? 1 : 0)) || (a.y - b.y));

  const sumArr = arr => arr.reduce((x, y) => x + y, 0);
  const useAllWed = sumArr(wedPreChecked) + sumArr(wedPostChecked) < 12 && sumArr(wedPreAll) + sumArr(wedPostAll) >= sumArr(wedPreChecked) + sumArr(wedPostChecked);
  const wedPre = useAllWed ? wedPreAll : wedPreChecked;
  const wedPost = useAllWed ? wedPostAll : wedPostChecked;
  const wedTotal = wedPre.map((v, i) => v + wedPost[i]);

  const useAllBirth = sumArr(birthChecked) < 12 && sumArr(birthAll) >= sumArr(birthChecked);
  const births = useAllBirth ? birthAll : birthChecked;
  const birthBapFallback = useAllBirth ? birthBapFallbackAll : birthBapFallbackChecked;

  return {
    exact, monthOnly, weakExactSkipped,
    seasonal: {
      wedPre, wedPost, wedTotal, wedSum: sumArr(wedTotal), wedPreSum: sumArr(wedPre), wedPostSum: sumArr(wedPost),
      births, birthSum: sumArr(births), birthBapFallback,
    },
  };
}

function seasonalWeddingsSvg(s, W = 400) {
  const H = 205, top = 22, bot = 28, left = 32, slot = (W - left - 6) / 12, bw = Math.max(10, Math.min(24, slot - 7));
  const mx = Math.max(...s.wedTotal, 1), sc = v => (H - top - bot) * v / mx;
  const ticks = [0, Math.round(mx / 2), mx].filter((v, i, a) => a.indexOf(v) === i).map(v =>
    `<line class="grid" x1="${left - 4}" x2="${W}" y1="${H - bot - sc(v)}" y2="${H - bot - sc(v)}"></line><text x="${left - 8}" y="${H - bot - sc(v) + 4}" text-anchor="end">${v}</text>`
  ).join("");
  const bars = MONTHS_SHORT.map((lab, i) => {
    const pre = s.wedPre[i], post = s.wedPost[i], tot = s.wedTotal[i];
    const cx = left + slot * i + slot / 2;
    const hPre = pre ? Math.max(2, sc(pre)) : 0;
    const hTot = tot ? Math.max(hPre, sc(tot)) : 0;
    const hPost = Math.max(0, hTot - hPre);
    const tipText = `${MONTHS_FULL[i]}: ${tot} ${tot === 1 ? "wedding" : "weddings"} (${pre} before 1850, ${post} from 1850 on). Tap to open in Almanac.`;
    return `<a href="#/almanac/${i + 1}" class="almchartlink"><g class="hov" data-tip="${esc(tipText)}">
      <rect x="${cx - slot / 2}" y="${top}" width="${slot}" height="${H - top - bot}" fill="transparent"></rect>
      ${hPre > 0 ? `<rect x="${cx - bw / 2}" y="${H - bot - hPre}" width="${bw}" height="${hPre}" rx="${hPost > 0 ? 0 : 3}" fill="var(--accent)"></rect>` : ""}
      ${hPost > 0 ? `<rect x="${cx - bw / 2}" y="${H - bot - hTot}" width="${bw}" height="${hPost}" rx="3" fill="var(--c-2)"></rect>` : ""}
      ${tot === 0 ? `<rect x="${cx - bw / 2}" y="${H - bot - 2}" width="${bw}" height="2" fill="var(--line)"></rect>` : `<text class="val" x="${cx}" y="${H - bot - hTot - 5}" text-anchor="middle">${tot}</text>`}
      <text x="${cx}" y="${H - 8}" text-anchor="middle">${lab}</text>
    </g></a>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Weddings by month">${ticks}${bars}</svg>`;
}

function seasonalBirthsSvg(s, W = 400) {
  const H = 205, top = 22, bot = 28, left = 32, slot = (W - left - 6) / 12, bw = Math.max(10, Math.min(24, slot - 7));
  const mx = Math.max(...s.births, 1), sc = v => (H - top - bot) * v / mx;
  const ticks = [0, Math.round(mx / 2), mx].filter((v, i, a) => a.indexOf(v) === i).map(v =>
    `<line class="grid" x1="${left - 4}" x2="${W}" y1="${H - bot - sc(v)}" y2="${H - bot - sc(v)}"></line><text x="${left - 8}" y="${H - bot - sc(v) + 4}" text-anchor="end">${v}</text>`
  ).join("");
  const bars = MONTHS_SHORT.map((lab, i) => {
    const v = s.births[i], cx = left + slot * i + slot / 2, h = v ? Math.max(2, sc(v)) : 0;
    const pct = s.birthSum ? ((v / s.birthSum) * 100).toFixed(1) : "0.0";
    const tipText = `${MONTHS_FULL[i]}: ${v} ${v === 1 ? "birth or baptism" : "births & baptisms"} (${pct}% of year). Tap to open in Almanac.`;
    return `<a href="#/almanac/${i + 1}" class="almchartlink"><g class="hov" data-tip="${esc(tipText)}">
      <rect x="${cx - slot / 2}" y="${top}" width="${slot}" height="${H - top - bot}" fill="transparent"></rect>
      ${h > 0 ? `<rect x="${cx - bw / 2}" y="${H - bot - h}" width="${bw}" height="${h}" rx="3" fill="var(--ev-green)"></rect><text class="val" x="${cx}" y="${H - bot - h - 5}" text-anchor="middle">${v}</text>`
        : `<rect x="${cx - bw / 2}" y="${H - bot - 2}" width="${bw}" height="2" fill="var(--line)"></rect>`}
      <text x="${cx}" y="${H - 8}" text-anchor="middle">${lab}</text>
    </g></a>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Births and baptisms by month">${ticks}${bars}</svg>`;
}

function almParseMonthToken(tok) {
  if (!tok) return null;
  const t = String(tok).trim().toLowerCase();
  if (/^\d{1,2}$/.test(t)) { const n = +t; return n >= 1 && n <= 12 ? n - 1 : null; }
  const idx = MONTHS_FULL.findIndex(m => m.toLowerCase() === t || m.slice(0, 3).toLowerCase() === t);
  return idx >= 0 ? idx : null;
}

function almPersonalPresets() {
  if (!viewYou() || !ME.anchor || !P?.[ME.anchor]) return [];
  const out = [];
  const findBorn = k => {
    for (const e of (P[k]?.ev || [])) if (e.t === "Born") { const dt = parseAlmDate(e.d); if (dt?.exact) return dt; }
    return null;
  };
  const meB = findBorn(ME.anchor);
  if (meB) out.push({id: "me-bday", label: `Your birthday (${meB.day} ${MONTHS_SHORT[meB.mon]})`, mon: meB.mon, day: meB.day});
  const si = sideInfo();
  if (si?.sp && known(si.sp)) {
    const spB = findBorn(si.sp);
    if (spB && (!meB || spB.mon !== meB.mon || spB.day !== meB.day)) {
      out.push({id: "sp-bday", label: `${si.spName}'s birthday (${spB.day} ${MONTHS_SHORT[spB.mon]})`, mon: spB.mon, day: spB.day});
    }
  }
  for (const f of (P[ME.anchor]?.fams || [])) {
    const fam = F?.[f];
    if (!fam) continue;
    for (const e of (fam.ev || [])) {
      if (e.t === "Married") {
        const dt = parseAlmDate(e.d);
        if (dt?.exact) { out.push({id: "anniv", label: `Your anniversary (${dt.day} ${MONTHS_SHORT[dt.mon]})`, mon: dt.mon, day: dt.day}); break; }
      }
    }
    if (out.some(x => x.id === "anniv")) break;
  }
  return out;
}

function showAlmanac(opts = {}) {
  current = "almanac"; stop();
  const now = new Date();
  if (!opts.keepState) {
    const parsedM = almParseMonthToken(opts.monArg);
    if (parsedM !== null) {
      ALM.mon = parsedM;
      const dNum = opts.dayArg && /^\d{1,2}$/.test(opts.dayArg) ? +opts.dayArg : null;
      ALM.day = dNum && dNum >= 1 && dNum <= ALM_DAYS[parsedM] ? dNum : (ALM.day && ALM.day <= ALM_DAYS[parsedM] ? ALM.day : 1);
    } else if (ALM.mon === null || ALM.day === null) {
      ALM.mon = now.getMonth();
      ALM.day = now.getDate();
    }
  }
  if (ALM.mon === null) ALM.mon = now.getMonth();
  ALM.day = Math.max(1, Math.min(ALM_DAYS[ALM.mon], ALM.day || now.getDate()));

  const data = buildAlmanacData(SIDE, ALM.leads);
  const whose = esc(sideWhosePlain());
  const si = sideInfo();
  const catCounts = {all: data.exact.length, birth: 0, marriage: 0, death: 0, other: 0};
  for (const x of data.exact) catCounts[x.cat] = (catCounts[x.cat] || 0) + 1;
  if (ALM.cat !== "all" && !catCounts[ALM.cat]) ALM.cat = "all";

  const filtered = ALM.cat === "all" ? data.exact : data.exact.filter(x => x.cat === ALM.cat);
  const byDayKey = new Map();
  const monTotals = Array(12).fill(0);
  for (const x of filtered) {
    monTotals[x.mon]++;
    const key = `${x.mon}-${x.day}`;
    if (!byDayKey.has(key)) byDayKey.set(key, []);
    byDayKey.get(key).push(x);
  }
  const daysCovered = byDayKey.size;

  // Busiest calendar date under active filter
  let busyMon = now.getMonth(), busyDay = now.getDate(), busyCount = 0;
  for (let m = 0; m < 12; m++) {
    for (let d = 1; d <= ALM_DAYS[m]; d++) {
      const n = (byDayKey.get(`${m}-${d}`) || []).length;
      if (n > busyCount) { busyCount = n; busyMon = m; busyDay = d; }
    }
  }

  // Empty branch handling when spouse side has 0 dated events
  if (data.exact.length === 0 && si && SIDE !== "both") {
    const bothData = buildAlmanacData("both", ALM.leads);
    $("#view").innerHTML = `<div class="numbers almanac">
      <div class="lwbar">${lifeWorkSwitchHtml("almanac")}${sideSwitchHtml()}</div>
      <h1>Family almanac</h1>
      <div class="cuempty"><p>No exact calendar dates are recorded on ${whose} side of the tree yet${bothData.exact.length ? ` (${bothData.exact.length} dated events appear across both sides)` : ""}.</p>
        ${bothData.exact.length ? `<p><button class="btn" type="button" data-side="both">Show both sides</button></p>` : ""}</div>
    </div>`;
    return;
  }

  const maxMon = Math.max(...monTotals, 1);
  const monthsRibbon = MONTHS_SHORT.map((sh, mi) => {
    const pct = Math.round((monTotals[mi] / maxMon) * 100);
    return `<button type="button" class="almmonbtn${mi === ALM.mon ? " on" : ""}" data-almmon="${mi}" aria-pressed="${mi === ALM.mon}">
      <b>${sh}</b><span>${monTotals[mi]}</span><i style="width:${Math.max(8, pct)}%"></i>
    </button>`;
  }).join("");

  const maxDayInMon = Math.max(1, ...Array.from({length: ALM_DAYS[ALM.mon]}, (_, idx) => (byDayKey.get(`${ALM.mon}-${idx + 1}`) || []).length));
  const dayCells = Array.from({length: ALM_DAYS[ALM.mon]}, (_, idx) => {
    const d = idx + 1;
    const list = byDayKey.get(`${ALM.mon}-${d}`) || [];
    const n = list.length;
    const isSel = d === ALM.day;
    const isToday = ALM.mon === now.getMonth() && d === now.getDate();
    const heat = n === 0 ? 0 : n >= Math.max(5, Math.ceil(maxDayInMon * 0.7)) ? 3 : n >= 2 ? 2 : 1;
    const catsHere = ["birth", "marriage", "death", "other"].filter(cid => list.some(x => x.cat === cid));
    const dots = catsHere.map(cid => `<i class="dot-${cid}"></i>`).join("");
    return `<button type="button" class="almcell heat-${heat}${isSel ? " on" : ""}${isToday ? " today" : ""}" data-almday="${d}" aria-pressed="${isSel}" aria-label="${d} ${MONTHS_FULL[ALM.mon]}: ${n} ${n === 1 ? "event" : "events"}">
      <span class="dnum">${d}</span>
      ${n ? `<span class="dcnt">${n}</span><span class="ddots">${dots}</span>` : `<span class="dcnt empty">&middot;</span>`}
    </button>`;
  }).join("");

  const todayMon = now.getMonth(), todayDay = now.getDate();
  const presets = [
    {label: `Today (${todayDay} ${MONTHS_SHORT[todayMon]})`, mon: todayMon, day: todayDay},
    ...almPersonalPresets(),
    ...(busyCount > 0 ? [{label: `Busiest day (${busyDay} ${MONTHS_SHORT[busyMon]} · ${busyCount})`, mon: busyMon, day: busyDay}] : []),
  ];
  const presetBtns = presets.map(pr => {
    const active = ALM.mon === pr.mon && ALM.day === pr.day;
    return `<button type="button" data-almgo="${pr.mon}-${pr.day}" aria-pressed="${active}">${esc(pr.label)}</button>`;
  }).join("") + (daysCovered > 1 ? `<button type="button" data-almsurprise="1" aria-pressed="false">Surprise date</button>` : "");

  const catChips = ALM_CATS.filter(c => c.id === "all" || catCounts[c.id] > 0).map(c =>
    `<button type="button" data-almcat="${c.id}" aria-pressed="${ALM.cat === c.id}">${c.color ? `<i class="almcatdot" style="background:${c.color}"></i>` : ""}${esc(c.label)} (${catCounts[c.id]})</button>`
  ).join("");

  const dayList = byDayKey.get(`${ALM.mon}-${ALM.day}`) || [];
  const curYear = now.getFullYear();

  // Nearest previous and next calendar days with >= 1 event when selected day is empty
  const stepDay = (m, d, dir) => {
    let nm = m, nd = d + dir;
    if (nd < 1) { nm = (nm + 11) % 12; nd = ALM_DAYS[nm]; }
    else if (nd > ALM_DAYS[nm]) { nm = (nm + 1) % 12; nd = 1; }
    return [nm, nd];
  };
  const findNearest = dir => {
    let m = ALM.mon, d = ALM.day;
    for (let step = 0; step < 366; step++) {
      [m, d] = stepDay(m, d, dir);
      const hits = byDayKey.get(`${m}-${d}`);
      if (hits && hits.length) return {mon: m, day: d, count: hits.length};
    }
    return null;
  };

  const renderEventRow = x => {
    const whoHtml = x.people.length === 2
      ? `<a href="#/p/${x.people[0]}">${esc(P[x.people[0]].n)}</a> and <a href="#/p/${x.people[1]}">${esc(P[x.people[1]].n)}</a>`
      : `<a href="#/p/${x.people[0]}">${esc(P[x.people[0]].n)}</a>`;
    const rel = x.people.length === 1 ? relLabel(x.people[0]) : (relLabel(x.people[0]) || relLabel(x.people[1]));
    const hedge = x.weak ? "reportedly " : "";
    const ageNote = x.age !== null && x.age > 0 ? ` (aged about ${x.age})` : "";
    const ago = curYear > x.y ? `${curYear - x.y} ${curYear - x.y === 1 ? "year" : "years"} ago` : curYear === x.y ? "this year" : "";
    const evLab = evLabel(x.ev);
    const thumb = x.img && IMG[x.img] ? `<button type="button" class="tmrecbtn almthumb" data-img="${esc(x.img)}"><img loading="lazy" src="${esc(IMG[x.img].th)}" alt=""><span>View scan</span></button>` : "";
    return `<li class="almrow cat-${x.cat}">
      <div class="almyrcol"><span class="almyr">${x.y}</span>${ago ? `<span class="almago">${esc(ago)}</span>` : ""}</div>
      <div class="almbody">
        <div class="almhead"><span class="almbadge cat-${x.cat}${x.closeLiving ? " almclose" : ""}">${esc(x.badge)}</span>${rel ? `<span class="almrel">${esc(rel)}</span>` : ""}${evLab ? evBadge(evLab) : ""}</div>
        <div class="almwhat">${whoHtml} ${hedge}${esc(x.verb)}${esc(ageNote)}.</div>
        ${x.pl ? `<div class="almwhere">${esc(x.pl)}</div>` : ""}
        ${thumb}
      </div>
    </li>`;
  };

  let dayBodyHtml = "";
  if (dayList.length) {
    dayBodyHtml = `<ul class="almlist">${dayList.map(renderEventRow).join("")}</ul>`;
  } else {
    const prevHit = findNearest(-1), nextHit = findNearest(1);
    const catName = (ALM_CATS.find(c => c.id === ALM.cat) || ALM_CATS[0]).label.toLowerCase();
    dayBodyHtml = `<div class="almempty">
      <p>No recorded ${ALM.cat === "all" ? "events" : esc(catName)} fall on <b>${ALM.day} ${MONTHS_FULL[ALM.mon]}</b> on ${whose} side yet.</p>
      ${prevHit || nextHit ? `<div class="almnear">
        ${prevHit ? `<button type="button" class="btn ghost" data-almgo="${prevHit.mon}-${prevHit.day}">&lsaquo; ${prevHit.day} ${MONTHS_SHORT[prevHit.mon]} (${prevHit.count})</button>` : ""}
        ${nextHit && (!prevHit || nextHit.mon !== prevHit.mon || nextHit.day !== prevHit.day) ? `<button type="button" class="btn ghost" data-almgo="${nextHit.mon}-${nextHit.day}">${nextHit.day} ${MONTHS_SHORT[nextHit.mon]} (${nextHit.count}) &rsaquo;</button>` : ""}
      </div>` : ""}
    </div>`;
  }

  const monOnlyHere = (ALM.cat === "all" ? data.monthOnly : data.monthOnly.filter(x => x.cat === ALM.cat)).filter(x => x.mon === ALM.mon);
  const monOnlyHtml = monOnlyHere.length ? `<details class="almmononly">
    <summary>Also recorded in ${MONTHS_FULL[ALM.mon]} without an exact day (${monOnlyHere.length})</summary>
    <ul class="almlist">${monOnlyHere.map(renderEventRow).join("")}</ul>
  </details>` : "";

  const monOpts = MONTHS_FULL.map((nm, mi) => `<option value="${mi}" ${mi === ALM.mon ? "selected" : ""}>${nm} (${monTotals[mi]})</option>`).join("");
  const dayOpts = Array.from({length: ALM_DAYS[ALM.mon]}, (_, idx) => {
    const d = idx + 1, cnt = (byDayKey.get(`${ALM.mon}-${d}`) || []).length;
    return `<option value="${d}" ${d === ALM.day ? "selected" : ""}>${d} ${MONTHS_SHORT[ALM.mon]}${cnt ? ` (${cnt})` : ""}</option>`;
  }).join("");

  const leadsToggle = data.weakExactSkipped > 0 || ALM.leads
    ? `<label class="almleads"><input type="checkbox" id="almleadschk" ${ALM.leads ? "checked" : ""}> Include unchecked leads${!ALM.leads && data.weakExactSkipped ? ` (${data.weakExactSkipped})` : ""}</label>`
    : "";

  $("#view").innerHTML = `<div class="numbers almanac">
    <div class="lwbar">${lifeWorkSwitchHtml("almanac")}${sideSwitchHtml()}</div>
    <h1>Family almanac</h1>
    <p class="sub">All 12 months of ${whose} family history (${filtered.length.toLocaleString()} dated ${filtered.length === 1 ? "event" : "events"} across ${daysCovered} of 366 calendar days). Check your own birthday or anniversary, or tap any day below. ${ME.self ? "Includes close-family birthdays and anniversaries visible to you." : "Living relatives are shown only to signed-in close family."}</p>
    <section class="chart almpicker">
      <div class="almdialrow">
        <div class="almdial">
          <button type="button" class="btn ghost almstep" data-almstep="-1" aria-label="Previous day">&lsaquo; Prev</button>
          <select id="almmon" aria-label="Month">${monOpts}</select>
          <select id="almday" aria-label="Day">${dayOpts}</select>
          <button type="button" class="btn ghost almstep" data-almstep="1" aria-label="Next day">Next &rsaquo;</button>
        </div>
        ${leadsToggle}
      </div>
      <div class="chips almpresets">${presetBtns}</div>
      <div class="chips almcats">${catChips}</div>
    </section>
    <section class="chart almcal">
      <div class="almmonths" role="group" aria-label="Months of the year">${monthsRibbon}</div>
      <div class="almcalhead">
        <h2>${MONTHS_FULL[ALM.mon]}</h2>
        <span>${monTotals[ALM.mon]} recorded ${monTotals[ALM.mon] === 1 ? "event" : "events"} in ${MONTHS_FULL[ALM.mon]} &middot; tap a date (1 to ${ALM_DAYS[ALM.mon]})</span>
      </div>
      <div class="almgrid" role="group" aria-label="Days in ${MONTHS_FULL[ALM.mon]}">${dayCells}</div>
    </section>
    <section class="chart almdaypanel" id="almdaypanel">
      <div class="almdayhead">
        <h2>${ALM.day} ${MONTHS_FULL[ALM.mon]} in the family</h2>
        <span>${dayList.length} ${dayList.length === 1 ? "record" : "records"}${ALM.mon === todayMon && ALM.day === todayDay ? " &middot; Today" : ""}</span>
      </div>
      ${dayBodyHtml}
      ${monOnlyHtml}
      <p class="almfootlink"><a href="#/numbers">See seasonal wedding &amp; birth patterns across the centuries in Numbers &amp; patterns &rsaquo;</a></p>
    </section>
  </div>`;

  const syncAlmUrl = () => {
    const nh = `#/almanac/${ALM.mon + 1}/${ALM.day}`;
    if (location.hash !== nh) history.replaceState(null, "", nh);
  };
  const box = $("#view .almanac");
  $("#almmon", box)?.addEventListener("change", e => {
    ALM.mon = +e.target.value;
    ALM.day = Math.min(ALM.day, ALM_DAYS[ALM.mon]);
    syncAlmUrl();
    showAlmanac({keepState: true});
  });
  $("#almday", box)?.addEventListener("change", e => {
    ALM.day = +e.target.value;
    syncAlmUrl();
    showAlmanac({keepState: true});
  });
  $("#almleadschk", box)?.addEventListener("change", e => {
    ALM.leads = !!e.target.checked;
    showAlmanac({keepState: true});
  });
  box?.addEventListener("click", e => {
    const mb = e.target.closest("[data-almmon]");
    if (mb) {
      ALM.mon = +mb.dataset.almmon;
      ALM.day = Math.min(ALM.day, ALM_DAYS[ALM.mon]);
      syncAlmUrl();
      showAlmanac({keepState: true});
      return;
    }
    const db = e.target.closest("[data-almday]");
    if (db) {
      ALM.day = +db.dataset.almday;
      syncAlmUrl();
      showAlmanac({keepState: true});
      return;
    }
    const st = e.target.closest("[data-almstep]");
    if (st) {
      const [nm, nd] = stepDay(ALM.mon, ALM.day, +st.dataset.almstep);
      ALM.mon = nm; ALM.day = nd;
      syncAlmUrl();
      showAlmanac({keepState: true});
      return;
    }
    const goBtn = e.target.closest("[data-almgo]");
    if (goBtn) {
      const [gm, gd] = goBtn.dataset.almgo.split("-").map(Number);
      ALM.mon = gm; ALM.day = gd;
      syncAlmUrl();
      showAlmanac({keepState: true});
      return;
    }
    const cb = e.target.closest("[data-almcat]");
    if (cb) {
      ALM.cat = cb.dataset.almcat;
      showAlmanac({keepState: true});
      return;
    }
    if (e.target.closest("[data-almsurprise]")) {
      const pool = [...byDayKey.entries()].filter(([key, arr]) => arr.length >= 2 && key !== `${ALM.mon}-${ALM.day}`);
      const fallback = [...byDayKey.entries()].filter(([key]) => key !== `${ALM.mon}-${ALM.day}`);
      const pickList = pool.length ? pool : fallback;
      if (pickList.length) {
        const [pm, pd] = pickList[Math.floor(Math.random() * pickList.length)][0].split("-").map(Number);
        ALM.mon = pm; ALM.day = pd;
        syncAlmUrl();
        showAlmanac({keepState: true});
      }
    }
  });
}

// ---------- mortality, medicine & survival (#/numbers & #/medicine) ----------
const MED_CATS = [
  {id: "lung", label: "Lung, pleurisy & consumption", short: "Lung & TB", color: "var(--c-2)"},
  {id: "vascular", label: "Heart, stroke & vascular", short: "Heart & stroke", color: "var(--accent)"},
  {id: "infectious", label: "Epidemics & acute fevers", short: "Epidemics & fevers", color: "var(--ev-red)"},
  {id: "age", label: "Old age & frailty", short: "Old age", color: "var(--ev-purple)"},
  {id: "organ", label: "Kidney, abdominal & systemic", short: "Kidney & internal", color: "var(--c-6)"},
  {id: "maternal", label: "Childbirth & maternal", short: "Childbirth", color: "var(--c-5)"},
  {id: "external", label: "Accidents, war & external", short: "Accidents & war", color: "var(--ev-amber)"},
];
const MED_GLOSSARY = [
  {term: "Seitenstechen", origin: "German parish registers ('side-stabbing')", match: /seitenstechen|pleurisy|pleuritic/i,
   meaning: "Acute pleurisy or lobar pneumonia causing sharp chest pain with each breath, frequently recorded in 18th- and early 19th-century German church books."},
  {term: "Blattern / Variolis tacta", origin: "German & Latin registers", match: /blattern|variol|smallpox/i,
   meaning: "Smallpox, one of the deadliest childhood and epidemic illnesses before cowpox vaccination spread in the early 1800s."},
  {term: "Phthisis pulmonalis / Schwindsucht", origin: " Greco-Latin & German ('wasting' / consumption)", match: /phthisis|schwindsucht|consumption|tubercul/i,
   meaning: "Pulmonary tuberculosis, a slow wasting lung infection that was a leading cause of young- and middle-adult death in 18th- and 19th-century towns."},
  {term: "Wassersucht / Dropsy", origin: "German & English registers", match: /wassersucht|dropsy/i,
   meaning: "Edema (fluid retention and swelling of the limbs or abdomen), typically an end-stage sign of congestive heart, kidney, or liver failure."},
  {term: "Apoplexy / Schlagfluss", origin: "Greek & German ('struck down')", match: /apoplexy|schlagfluss|paralytic stroke|cerebral thrombosis/i,
   meaning: "Sudden cerebral stroke or brain hemorrhage, often recorded alongside paralysis on 19th-century death registers."},
  {term: "Febris nervosa", origin: "Latin parish registers ('nervous fever')", match: /febris nervosa|typhoid|dysentery/i,
   meaning: "Prolonged high fever with stupor or delirium, most often corresponding to typhoid fever, typhus, or severe enteric infection."},
  {term: "Albumen Uretis / Nephritis", origin: "19th-century medical certificates", match: /albumen uretis|nephritis|uremia/i,
   meaning: "Proteinuria and chronic kidney failure (historically called Bright's disease), newly diagnosed as chemical urinalysis entered 19th-century medicine."},
  {term: "Altersschwäche", origin: "German burial registers ('weakness of old age')", match: /altersschw|old age|senility/i,
   meaning: "Natural physical decline in advanced age when parish pastors or county clerks recorded no single acute disease."},
];
const MED = {cat: "all", allCases: false, allNona: false};

function medTrueLifespan(k) {
  const p = P?.[k];
  if (!p || !p.n || p.lv) return null;
  const by = p.by, dy = p.dy, bq = p.bq || "", dq = p.dq || "";
  if (!by || !dy) return null;
  const evs = p.ev || [];
  const hasChr = evs.some(e => (e.t === "Christened" || e.t === "Baptized") && e.y && Math.abs(Math.floor(e.y) - by) <= 2);
  const hasBuri = evs.some(e => e.t === "Buried" && e.y && Math.abs(Math.floor(e.y) - dy) <= 1 && !/^(?:before|after)\b/i.test(e.d || ""));
  if (bq === "after " || (bq === "before " && !hasChr)) return null;
  if (dq === "after " || (dq === "before " && !hasBuri)) return null;
  let bDt = null, dDt = null;
  for (const e of evs) {
    if (e.t === "Born" && !bDt) { const dt = parseAlmDate(e.d); if (dt?.exact) bDt = dt; }
    if (e.t === "Died" && !dDt) { const dt = parseAlmDate(e.d); if (dt?.exact) dDt = dt; }
  }
  if (bDt && dDt && bq === "" && dq === "") {
    const age = dDt.y - bDt.y - ((dDt.mon < bDt.mon || (dDt.mon === bDt.mon && dDt.day < bDt.day)) ? 1 : 0);
    return age >= 0 && age <= 108 ? {by, dy, age, exact: true} : null;
  }
  const age = dy - by;
  return age >= 0 && age <= 108 ? {by, dy, age, exact: false} : null;
}

function medClassifyCause(raw) {
  const s = String(raw || "").toLowerCase();
  if (/childbirth|childbed|confinement|puerperal|^the birth$/.test(s)) return "maternal";
  if (/accidental|burns|asphyxiat|drowned|killed|railroad|self-inflicted|suicide|wound/.test(s)) return "external";
  if (/smallpox|blattern|variol|plague|pestilence|febris nervosa|typhoid|typhus|cholera|dysentery|scarlet|diphtheria|croup|inflammation of the throat/.test(s)) return "infectious";
  if (/pneumonia|lungenentz|pleurisy|pleuritic|seitenstechen|phthisis|consumption|schwindsucht|tubercul|brustkrankheit|chest illness/.test(s)) return "lung";
  if (/coronary|myocarditis|heart|arteriosclerosis|apoplexy|schlagfluss|stroke|cerebral thrombosis|paralysis|embolism|wassersucht|dropsy/.test(s)) return "vascular";
  if (/nephritis|uremia|albumen uretis|peritonitis|cirrhosis|acromegaly|splenic|tumor|cancer/.test(s)) return "organ";
  if (/altersschw|old age|senility/.test(s)) return "age";
  return "organ";
}

function medCleanCauseDisplay(raw) {
  let s = String(raw || "").trim().replace(/[.,;]+$/, "");
  if (/^suicide\b/i.test(s)) return "Self-inflicted wound";
  if (/^the birth$/i.test(s)) return "Childbirth";
  if (/^a cough and pleurisy$/i.test(s)) return "Cough and pleurisy (Seitenstechen)";
  if (/^an der schwindsucht/i.test(s)) return "Schwindsucht (consumption)";
  if (/^variolis tacta/i.test(s)) return "Variolis tacta (smallpox)";
  s = s.replace(/^an?\s+/i, "");
  return s[0] ? s[0].toUpperCase() + s.slice(1) : s;
}

function medExtractCause(k) {
  const p = P?.[k];
  if (!p || !p.n || p.lv) return null;
  const evs = p.ev || [];
  for (const e of evs) {
    if (e.t !== "Died" && e.t !== "Buried") continue;
    for (const n of (e.nt || [])) {
      const m = /^Cause:\s*(.+)$/i.exec(String(n || "").trim());
      if (m) {
        const clean = m[1].split(/\.\s+(?:Born|Father|Mother|Informant|Buried)\b/i)[0].trim();
        if (clean) return {raw: medCleanCauseDisplay(clean), cat: medClassifyCause(clean), explicit: true, y: (e.y ? Math.floor(e.y) : p.dy) || null, pl: e.pl || ""};
      }
    }
  }
  for (const e of evs) {
    if (e.t !== "Died" && e.t !== "Buried") continue;
    const texts = [...(e.nt || []), e.ev || ""];
    for (const full of texts) {
      const t = String(full || "").split(/\b(?:Identity|Disambiguation|Earlier\s+(?:note|grade|date|range|basis|lower))\b/)[0];
      if (!t) continue;
      let hit = null;
      const mq = /\bcause\s+['"]([^'"]{3,65})['"]/i.exec(t);
      if (mq && !/no doctor|unknown|not stated/i.test(mq[1])) hit = mq[1];
      if (!hit) {
        const mc = /\bcause\s+(?:read\s+as\s+|reported\s+as\s+|given\s+as\s+|stated\s+as\s+|is\s+a\s+|probable\s+|read\s+)?((?:inflammation of the throat|pleuritic fever|apoplexy|senility|embolism[^.;()\n]{0,48}|acromegaly[^.;()\n]{0,35}|schlagfluss|peritonitis|pneumonia|tubercul\w+|consumption|dropsy|wassersucht|smallpox|blattern|plague|typhoid|cholera|dysentery)[^.;()\n]{0,45})/i.exec(t);
        if (mc) hit = mc[1].replace(/\[\?\]/g, "");
      }
      if (!hit) {
        const md = /\b(?:died\b[^\n]{0,130}?\bof|succumbed\s+to|illness\b[^\n]{0,45}?\bwith|death\b[^\n]{0,50}?\bfrom)\s+((?:a\s+)?(?:lobar pneumonia|double pneumonia|pneumonia|pulmonary tuberculosis|tuberculosis|phthisis(?:\s+pulmonalis)?|consumption|cough and pleurisy|pleurisy|seitenstechen|apoplexy(?:\s+and\s+pneumonia)?|paralytic stroke|paralysis|peritonitis|smallpox|blattern|plague|pestilence|cholera|typhoid(?:\s+fever)?|dysentery|dropsy|wassersucht|scarlet fever|diphtheria|croup|childbirth|the birth))\b/i.exec(t);
        if (md) hit = md[1];
      }
      if (!hit) {
        const mb = /\b(dying in childbirth|died in childbirth|in the plague year|during the smallpox epidemic|an der Schwindsucht|Seitenstechen|Wassersucht|Altersschwäche|Brustkrankheit|Lungenentzündung|Febris\s+nervosa|killed by Indians)\b|\b(variolis tacta(?:\s*\[smallpox\])?)/i.exec(t);
        if (mb) {
          const v = mb[1] || mb[2];
          hit = /plague year/i.test(v) ? "Plague year epidemic" : /smallpox epidemic/i.test(v) ? "Smallpox epidemic" : /dying in childbirth|died in childbirth/i.test(v) ? "Childbirth" : v;
        }
      }
      if (!hit) {
        const ma = /(?:^|[;.]\s*)(apoplexy|pneumonia|consumption|pulmonary tuberculosis|peritonitis|dysentery|smallpox)(?:[;.,)]|$)/i.exec(t);
        if (ma) hit = ma[1];
      }
      if (hit) {
        const disp = medCleanCauseDisplay(hit);
        return {raw: disp, cat: medClassifyCause(hit), explicit: false, y: (e.y ? Math.floor(e.y) : p.dy) || null, pl: e.pl || ""};
      }
    }
  }
  return null;
}

function medSpanNote(by, dy) {
  if (!by || !dy) return "";
  if (by <= 1645 && dy >= 1700) return "Spanned the 17th-century religious wars into the 1700s";
  if (by <= 1740 && dy >= 1800) return "Spanned the colonial & ancien-regime world into the 19th century";
  if (by <= 1776 && dy >= 1850) return "From the Revolutionary era to the eve of the Civil War";
  if (by <= 1820 && dy >= 1905) return "From the horse-and-sail era of 1812-1820 to the dawn of aviation";
  if (by <= 1865 && dy >= 1940) return "From the mid-19th century into the Second World War";
  if (by <= 1905 && dy >= 1980) return "From the horse-drawn turn of the century into the computer age";
  if (by <= 1935 && dy >= 2005) return "From the early 20th century into the 21st century";
  return `Lived across ${dy - by} years of changing daily life`;
}

function buildMedicineData(tree, fams) {
  const causes = [], nonagenarians = [], parity = [], paritySeen = new Set();
  const catCounts = Object.fromEntries(MED_CATS.map(c => [c.id, 0]));
  const byCent = {};
  let parishEra = 0, certEra = 0;

  const wordNum = s => {
    const map = {none: 0, zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14};
    const low = String(s || "").toLowerCase();
    return low in map ? map[low] : (/^\d+$/.test(low) ? +low : null);
  };

  for (const k of tree) {
    const p = P?.[k];
    if (!p || !p.n || p.lv) continue;
    const ls = medTrueLifespan(k);
    if (ls) {
      const c = centuryOf(ls.by);
      const bucket = (byCent[c] ||= {c, total: 0, u15: 0, a60: 0, a80: 0, a90: 0});
      bucket.total++;
      if (ls.age < 15) bucket.u15++;
      if (ls.age >= 60) bucket.a60++;
      if (ls.age >= 80) bucket.a80++;
      if (ls.age >= 90) {
        bucket.a90++;
        nonagenarians.push({k, age: ls.age, exact: ls.exact, by: ls.by, dy: ls.dy, span: medSpanNote(ls.by, ls.dy)});
      }
    }
    const cs = medExtractCause(k);
    if (cs) {
      const age = ls ? ls.age : (p.by && cs.y && cs.y >= p.by && cs.y - p.by <= 108 ? cs.y - p.by : null);
      causes.push({k, y: cs.y, age, pl: cs.pl, cause: cs.raw, cat: cs.cat, explicit: cs.explicit});
      catCounts[cs.cat] = (catCounts[cs.cat] || 0) + 1;
      if (cs.y && cs.y < 1890) parishEra++; else if (cs.y) certEra++;
    }
    // 1900 & 1910 census "N children, M living" statements
    if (!paritySeen.has(k) && p.sx === "F") {
      const blob = [...(p.notes || []), ...(p.ev || []).flatMap(e => [e.ev || "", ...(e.nt || [])])].join(" ");
      const matches = [...blob.matchAll(/\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen)\s+children[,;:\s]+(?:of whom\s+)?(\d+|none|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?:still\s+|were\s+|are\s+)?living\b/gi)];
      if (matches.length) {
        let best = null;
        for (const m of matches) {
          const bN = wordNum(m[1]), lN = wordNum(m[2]);
          if (bN !== null && lN !== null && bN >= 1 && bN <= 22 && lN <= bN && (!best || bN > best.born)) best = {k, born: bN, living: lN};
        }
        if (best) { paritySeen.add(k); parity.push(best); }
      }
    }
  }

  // Maternal deaths in childbirth or within the calendar year a child was born
  const maternalMap = new Map();
  for (const c of causes) {
    if (c.cat === "maternal") maternalMap.set(c.k, {k: c.k, y: c.y, child: null, cause: c.cause});
  }
  for (const fid of fams) {
    const fam = F?.[fid];
    const w = fam?.w;
    if (!w || !tree.has(w) || !known(w) || P[w].lv) continue;
    const wp = P[w];
    const wLs = medTrueLifespan(w);
    const wDy = wLs ? wLs.dy : (wp.dy && (wp.dq || "") === "" ? wp.dy : null);
    if (!wDy) continue;
    for (const cid of (fam.c || [])) {
      const cp = P?.[cid];
      if (!cp || !cp.n || cp.lv || !cp.by || (cp.bq || "") === "after ") continue;
      if (cp.by === wDy) {
        const existing = maternalMap.get(w);
        maternalMap.set(w, {k: w, y: wDy, child: cid, cause: existing ? existing.cause : "Died in the year of childbirth"});
      }
    }
  }
  const maternal = [...maternalMap.values()].sort((a, b) => (a.y || 9999) - (b.y || 9999));

  causes.sort((a, b) => (a.y || 9999) - (b.y || 9999) || P[a.k].n.localeCompare(P[b.k].n));
  nonagenarians.sort((a, b) => (b.age - a.age) || ((a.exact === b.exact) ? (a.by - b.by) : (a.exact ? -1 : 1)));
  parity.sort((a, b) => (P[a.k].by || 9999) - (P[b.k].by || 9999));

  const centuryRows = Object.keys(byCent).map(Number).sort((a, b) => a - b).filter(c => byCent[c].total >= 5).map(c => {
    const b = byCent[c];
    return {
      c, label: centuryName(c), total: b.total, u15: b.u15, a60: b.a60, a80: b.a80, a90: b.a90,
      pct60: Math.round((b.a60 / b.total) * 100),
      pct80: Math.round((b.a80 / b.total) * 100),
      pctU15: Math.round((b.u15 / b.total) * 100),
    };
  });

  const medCuriosities = (curiositiesForSide(SIDE).list || []).filter(c =>
    /plague|hospital|mortuus|carried-home|salt-pork|ninety-four|locked-door/i.test(c.slug || "")
  );

  return {causes, catCounts, parishEra, certEra, centuryRows, maternal, parity, nonagenarians, medCuriosities};
}

function renderMedicineSectionHtml(med, whose, CW) {
  if (!med.causes.length && !med.nonagenarians.length && !med.centuryRows.length) return "";
  const activeCats = MED_CATS.filter(c => med.catCounts[c.id] > 0).sort((a, b) => med.catCounts[b.id] - med.catCounts[a.id]);
  if (MED.cat !== "all" && !med.catCounts[MED.cat]) MED.cat = "all";

  // 1. Cause-of-death horizontal bar chart + filterable chronological ledger
  let causeBlock = "";
  if (med.causes.length) {
    const maxCat = Math.max(...activeCats.map(c => med.catCounts[c.id]), 1);
    const catBars = activeCats.map(c => {
      const cnt = med.catCounts[c.id], pct = Math.round((cnt / med.causes.length) * 100);
      const wPct = Math.max(4, Math.round((cnt / maxCat) * 100));
      const isSel = MED.cat === c.id;
      return `<button type="button" class="medcatrow${isSel ? " on" : ""}" data-medcat="${c.id}" aria-pressed="${isSel}">
        <span class="medcatlab"><i style="background:${c.color}"></i>${esc(c.label)}</span>
        <span class="medcatbar"><span style="width:${wPct}%;background:${c.color}"></span></span>
        <span class="medcatval"><b>${cnt}</b> <small>(${pct}%)</small></span>
      </button>`;
    }).join("");

    const chipBar = `<div class="chips medchips">
      <button type="button" data-medcat="all" aria-pressed="${MED.cat === "all"}">All recorded causes (${med.causes.length})</button>
      ${activeCats.map(c => `<button type="button" data-medcat="${c.id}" aria-pressed="${MED.cat === c.id}"><i class="almcatdot" style="background:${c.color}"></i>${esc(c.short)} (${med.catCounts[c.id]})</button>`).join("")}
    </div>`;

    const shownCauses = MED.cat === "all" ? med.causes : med.causes.filter(x => x.cat === MED.cat);
    const limit = MED.allCases ? shownCauses.length : 12;
    const catById = Object.fromEntries(MED_CATS.map(c => [c.id, c]));
    const caseRows = shownCauses.slice(0, limit).map(x => {
      const catMeta = catById[x.cat] || MED_CATS[0];
      const ageTxt = x.age !== null ? (x.age === 0 ? "under 1 yr" : `aged ${x.age}`) : "";
      return `<div class="medcase">
        <div class="medcaseyr">${x.y || "?"}</div>
        <div class="medcasebody">
          <div class="medcasetop"><a href="#/p/${x.k}">${esc(P[x.k].n)}</a>${ageTxt ? `<span class="medage">${esc(ageTxt)}</span>` : ""}<span class="medtag" style="--mc:${catMeta.color}">${esc(catMeta.short)}</span></div>
          <div class="medcause">${esc(x.cause)}</div>
          ${x.pl ? `<div class="medplace">${esc(x.pl)}</div>` : ""}
        </div>
      </div>`;
    }).join("");
    const moreBtn = shownCauses.length > limit
      ? `<p class="morerow" style="margin-top:12px"><button type="button" class="btn ghost" data-medmore="cases">Show all ${shownCauses.length} recorded causes</button></p>`
      : (MED.allCases && shownCauses.length > 12 ? `<p class="morerow" style="margin-top:12px"><button type="button" class="btn ghost" data-medmore="cases">Show fewer</button></p>` : "");

    const eraNote = med.parishEra && med.certEra
      ? ` (${med.parishEra} from pre-1890 parish and county registers; ${med.certEra} from modern medical death certificates)`
      : "";
    causeBlock = `<div class="medsubsec">
      <h3>Recorded causes of death across the eras</h3>
      <p class="cap">Drawn from ${med.causes.length} death and burial records on ${whose} side that state a specific illness or circumstance${eraNote}. Tap any category bar or chip to filter the historical ledger.</p>
      <div class="medcatchart" role="group" aria-label="Causes of death by category">${catBars}</div>
      ${chipBar}
      <div class="medcases">${caseRows}</div>
      ${moreBtn}
    </div>`;
  }

  // 2. Survival milestones by century + Maternal & Childhood Household Survival
  let survivalBlock = "";
  if (med.centuryRows.length) {
    const survRows = med.centuryRows.map(r => `<div class="medsurvrow">
      <div class="medsurvcent"><b>${esc(r.label)}</b><span>${r.total} people</span></div>
      <div class="medsurvbars">
        <div class="medsurvtrack" title="Born in the ${esc(r.label)}: ${r.a60} of ${r.total} (${r.pct60}%) reached age 60; ${r.a80} (${r.pct80}%) reached age 80.">
          <span class="ms60" style="width:${r.pct60}%"></span>
          <span class="ms80" style="width:${r.pct80}%"></span>
        </div>
        <div class="medsurvnums"><span><b>${r.pct60}%</b> reached 60+</span><span><b>${r.pct80}%</b> reached 80+</span>${r.u15 ? `<span class="msyoung">${r.u15} recorded under age 15</span>` : ""}</div>
      </div>
    </div>`).join("");
    const survTbl = table(
      ["Born in", "Known lifespans", "Recorded under 15", "Reached 60+", "Reached 80+", "Reached 90+"],
      med.centuryRows.map(r => [r.label, r.total, r.u15, `${r.a60} (${r.pct60}%)`, `${r.a80} (${r.pct80}%)`, r.a90])
    );

    const parityTotalBorn = med.parity.reduce((s, x) => s + x.born, 0);
    const parityTotalLiv = med.parity.reduce((s, x) => s + x.living, 0);
    const parityLost = parityTotalBorn - parityTotalLiv;
    const parityHtml = med.parity.length ? `<div class="medcallout">
      <b>What mothers told the 1900 &amp; 1910 census</b>
      <p>Direct-line trees naturally favor survivors, because every direct ancestor lived long enough to have children. In 1900 and 1910, US census takers asked mothers how many children they had borne and how many were still living: across ${med.parity.length} recorded ${med.parity.length === 1 ? "mother" : "mothers"} on ${whose} side, <b>${parityTotalBorn} children had been born and ${parityTotalLiv} were living</b> (${parityLost} lost in infancy or youth).</p>
      <div class="medpills">${med.parity.slice(0, 6).map(x => `<a class="medpill" href="#/p/${x.k}">${esc(P[x.k].n)} <span>(${x.living} of ${x.born} living)</span></a>`).join("")}</div>
    </div>` : "";

    const maternalHtml = med.maternal.length ? `<div class="medcallout">
      <b>Maternal risk around childbirth (${med.maternal.length})</b>
      <p>Before antibiotics and modern obstetrics, childbirth carried acute risk across every social class. Records on ${whose} side note ${med.maternal.length === 1 ? "one mother" : `${med.maternal.length} mothers`} who died in childbirth or within the calendar year a child was born:</p>
      <ul class="medmatlist">${med.maternal.slice(0, 8).map(m => `<li><a href="#/p/${m.k}">${esc(P[m.k].n)}</a> (${m.y || "?"})${m.child && known(m.child) ? `, birth year of <a href="#/p/${m.child}">${esc(P[m.child].n)}</a>` : ""}${m.cause && m.cause !== "Died in the year of childbirth" ? ` &middot; <em>${esc(m.cause)}</em>` : ""}</li>`).join("")}</ul>
    </div>` : "";

    const scenesHtml = med.medCuriosities.length ? `<div class="medcallout">
      <b>Epidemics, wartime hospitals &amp; survival in the archives</b>
      <p>Read one-minute primary-record scenes from parish plague registers, Civil War camp hospitals, and village survival rolls:</p>
      <div class="medpills">${med.medCuriosities.map(c => `<a class="medpill accent" href="#/curiosities/${encodeURIComponent(c.slug)}">${esc(c.short || c.title)} &rsaquo;</a>`).join("")}</div>
    </div>` : "";

    survivalBlock = `<div class="medsubsec">
      <h3>Adult survival, childhood loss &amp; maternal risk</h3>
      <p class="cap">Share of relatives with known birth and death years who reached ages 60 and 80, by century of birth. Once a person survived infancy and infectious youth, reaching 60 or 70 was common even in the 1600s and 1700s.</p>
      <div class="legendrow" style="margin-bottom:10px"><span><i style="background:color-mix(in srgb, var(--ev-green) 42%, var(--line))"></i>Reached age 60+</span><span><i style="background:var(--ev-green)"></i>Reached age 80+</span></div>
      <div class="medsurvlist">${survRows}</div>
      ${survTbl}
      ${parityHtml || maternalHtml || scenesHtml ? `<div class="medcallgrid">${parityHtml}${maternalHtml}${scenesHtml}</div>` : ""}
    </div>`;
  }

  // 3. Remarkable Nonagenarians & Centenarians (90+)
  let nonaBlock = "";
  if (med.nonagenarians.length) {
    const nLimit = MED.allNona ? med.nonagenarians.length : 9;
    const gloryCu = (D.curiosities || []).find(c => c.slug === "glory-eller-ninety-four-years-1911");
    const nonaCards = med.nonagenarians.slice(0, nLimit).map(n => {
      const rel = relLabel(n.k);
      const cuLink = gloryCu && (gloryCu.people || []).includes(n.k) && n.k === "I287"
        ? `<a class="mednonalink" href="#/curiosities/glory-eller-ninety-four-years-1911">Read archive scene &rsaquo;</a>`
        : "";
      return `<div class="mednonacard">
        <div class="mednonaage">${n.exact ? "" : "<small>abt</small> "}${n.age}<span>years</span></div>
        <div class="mednonabody">
          <a class="nm" href="#/p/${n.k}">${esc(P[n.k].n)}</a>
          <div class="yr">${esc(yearsOf(n.k))}${rel ? " &middot; " + esc(rel) : ""}</div>
          <div class="span">${esc(n.span)}</div>
          ${cuLink}
        </div>
      </div>`;
    }).join("");
    const nonaMore = med.nonagenarians.length > nLimit
      ? `<p class="morerow" style="margin-top:12px"><button type="button" class="btn ghost" data-medmore="nona">Show all ${med.nonagenarians.length} relatives who reached 90+</button></p>`
      : (MED.allNona && med.nonagenarians.length > 9 ? `<p class="morerow" style="margin-top:12px"><button type="button" class="btn ghost" data-medmore="nona">Show top 9</button></p>` : "");
    nonaBlock = `<div class="medsubsec">
      <h3>Remarkable nonagenarians &amp; centenarians (${med.nonagenarians.length} reached age 90+)</h3>
      <p class="cap">Relatives on ${whose} side with attested birth and death records spanning 90 years or more (open "died before" limits are excluded).</p>
      <div class="mednonagrid">${nonaCards}</div>
      ${nonaMore}
    </div>`;
  }

  // 4. Historical Medical Glossary
  const causeBlob = med.causes.map(c => c.cause).join(" ");
  const glossCards = MED_GLOSSARY.map(g => {
    const seenHere = g.match.test(causeBlob);
    return `<div class="wgitem medglossitem${seenHere ? " seen" : ""}">
      <dt>${esc(g.term)}${seenHere ? `<span class="medglosstag">In ${whose} records</span>` : ""}</dt>
      <div class="medglossorig">${esc(g.origin)}</div>
      <dd>${esc(g.meaning)}</dd>
    </div>`;
  }).join("");
  const glossBlock = `<details class="medglossdet"${med.causes.length ? " open" : ""}>
    <summary>Historical medical glossary: reading old parish &amp; certificate diagnoses</summary>
    <dl class="wgloss medgloss">${glossCards}</dl>
  </details>`;

  return `<section class="chart medsec" id="medicine">
    <h2>Mortality, medicine &amp; survival through the centuries</h2>
    <p class="cap">A respectful look at what parish burial registers, obituaries, and death certificates record about illness, childbirth, medical language, and long life across ${whose} family.</p>
    ${causeBlock}
    ${survivalBlock}
    ${nonaBlock}
    ${glossBlock}
  </section>`;
}

function showNumbers(opts = {}) {
  current = "numbers"; stop();
  // Counted from the active side (reader, spouse, or both) when the tree has their ancestors, otherwise from the site's root person.
  const roots = activeRoots(), rootSet = new Set(roots), whose = esc(sideWhosePlain());
  // Direct ancestors and their generation (nearest path if a person appears twice).
  const gen = {};
  for (const r of roots) {
    const m = upMap(r);
    for (const [k, d] of Object.entries(m)) if (!rootSet.has(k) && (!(k in gen) || d < gen[k])) gen[k] = d;
  }
  const anc = Object.keys(gen).filter(k => !P[k]?.lv);
  const maxG = Math.max(0, ...anc.map(k => gen[k]));
  // The reader's tree (Ryan, 23 November 2026: every view on this page from the person signed in): their direct
  // ancestors, and the families those ancestors made, so the brothers, sisters, half-siblings and husbands and wives
  // count too. Without the brothers and sisters the ages at death would leave out every child who died young.
  const fams = Object.keys(F).filter(f => (F[f].h in gen && !P[F[f].h]?.lv) || (F[f].w in gen && !P[F[f].w]?.lv) || rootSet.has(F[f].h) || rootSet.has(F[f].w));
  const tree = new Set([...roots, ...anc, ...fams.flatMap(f => [F[f].h, F[f].w, ...(F[f].c || [])]).filter(Boolean)].filter(k => !P[k]?.lv));
  const known = [...tree].filter(k => P[k]?.n && !P[k]?.lv);
  const dead = known.filter(k => P[k].dy && P[k].by && !(P[k].dy2 && P[k].dy2 - P[k].dy > 10) && !(P[k].by2 && P[k].by2 - P[k].by > 10));
  const recs = Object.keys(IMG).filter(i => (IMG[i].people || []).some(k => tree.has(k)));
  const places = new Set(known.flatMap(k => [...(P[k].ev || []).map(e => e.pk), P[k].bpk, P[k].dpk].filter(pk => pk && PL[pk])));

  // Research frontier
  const front = [];
  for (let g = 1; g <= maxG; g++) { const n = anc.filter(k => gen[k] === g).length; front.push({g, n, of: roots.length * (2 ** g)}); }
  const frontRows = front.map(f => ({label: f.g === 1 ? "Parents" : f.g === 2 ? "Grandparents" : f.g === 3 ? "Great-grandparents" : `${ord(f.g - 2)} great-grandparents`,
    value: f.n / f.of * 100, text: `${f.n} of ${f.of.toLocaleString()}`, tip: `Generation ${f.g}: ${f.n} found of ${f.of.toLocaleString()} possible (${(f.n / f.of * 100).toFixed(f.n / f.of < .01 ? 2 : 0)}%)`}));

  // Origins by paper trail: each branch's share goes to the birth country of its earliest known non-living ancestor.
  // Memoized across pedigree collapse with a cycle guard, and dividing by Math.max(2, ps.length) when multiple famc exist.
  const share = {}, walkMemo = new Map(), walkBusy = new Set();
  const distFor = (k, near) => {
    const own = P[k]?.lv ? "--c-un" : birthCountry(k);
    const c = (!P[k]?.lv && own !== "--c-un") ? own : near;
    const mKey = `${k}|${c}`;
    if (walkMemo.has(mKey)) return walkMemo.get(mKey);
    const ps = [...new Set(parentsOf(k))].filter(x => P[x] && !walkBusy.has(x));
    if (!ps.length) {
      const leaf = {[c]: 1};
      walkMemo.set(mKey, leaf);
      return leaf;
    }
    walkBusy.add(k);
    const denom = Math.max(2, ps.length);
    const out = {};
    for (const x of ps) {
      const sub = distFor(x, c);
      for (const [cv, sv] of Object.entries(sub)) out[cv] = (out[cv] || 0) + sv / denom;
    }
    if (ps.length === 1) out[c] = (out[c] || 0) + 0.5;
    walkBusy.delete(k);
    walkMemo.set(mKey, out);
    return out;
  };
  for (const r of roots) {
    const d = distFor(r, "--c-un");
    for (const [cv, sv] of Object.entries(d)) share[cv] = (share[cv] || 0) + sv / roots.length;
  }
  const orig = COUNTRIES.map(([v, t]) => ({v, t, f: share[v] || 0})).filter(o => o.f > 0.0005);
  let ox = 0;
  const CW = Math.max(250, Math.min(640, $("#view").clientWidth - 78)), CW2 = Math.min(420, CW), OW = CW;
  const origBar = `<svg viewBox="0 0 ${OW} 54" width="${OW}" height="54" role="img">${orig.map(o => {
    const w = o.f * OW, x = ox; ox += w;
    return `<g class="hov" data-tip="${esc(o.t)}: ${(o.f * 100).toFixed(1)}%"><rect x="${x + 1}" y="0" width="${Math.max(0, w - 2)}" height="30" rx="3" fill="var(${o.v})"></rect>
      ${w > 44 ? `<text class="val" x="${x + w / 2}" y="48" text-anchor="middle">${Math.round(o.f * 100)}%</text>` : ""}</g>`;
  }).join("")}</svg>`;

  // Lifespans by century of birth
  const byC = {};
  dead.forEach(k => { const a = P[k].dy - P[k].by; if (a >= 0 && a < 110) (byC[centuryOf(P[k].by)] ||= []).push(a); });
  const lifeRows = Object.keys(byC).map(Number).sort().filter(c => byC[c].length >= 5).map(c => ({label: centuryName(c), value: median(byC[c]),
    text: `${Math.round(median(byC[c]))}`, tip: `Born in the ${centuryName(c)}: ${byC[c].length} people, median age at death ${Math.round(median(byC[c]))}, youngest ${Math.min(...byC[c])}, oldest ${Math.max(...byC[c])}`, n: byC[c].length}));

  // Children per family, by century of the parents' births
  const kidsC = {};
  fams.map(f => F[f]).forEach(f => {
    const ys = [f.h, f.w].map(x => P[x]?.by).filter(Boolean); if (!ys.length || !(f.c || []).length) return;
    (kidsC[centuryOf(Math.min(...ys))] ||= []).push(f.c.length);
  });
  const kidRows = Object.keys(kidsC).map(Number).sort().filter(c => kidsC[c].length >= 4).map(c => {
    const a = kidsC[c], m = a.reduce((x, y) => x + y, 0) / a.length;
    return {label: centuryName(c), value: m, text: m.toFixed(1), tip: `Parents born in the ${centuryName(c)}: ${a.length} families, ${m.toFixed(1)} children on average, most ${Math.max(...a)}`, n: a.length};
  });

  // Age at first marriage, by century of birth
  const mar = {};
  known.forEach(k => {
    const p = P[k]; if (!p.by) return;
    const ys = (p.fams || []).map(f => (F[f].ev || []).find(e => /Marri/i.test(e.t) && e.y)).filter(Boolean).map(e => e.y);
    if (!ys.length) return;
    const a = Math.floor(Math.min(...ys) - p.by); if (a < 13 || a > 70) return;
    (mar[centuryOf(p.by)] ||= {all: [], M: [], F: []}); mar[centuryOf(p.by)].all.push(a); (mar[centuryOf(p.by)][p.sx] || []).push(a);
  });
  const marRows = Object.keys(mar).map(Number).sort().filter(c => mar[c].all.length >= 5).map(c => {
    const m = mar[c], md = x => x.length ? Math.round(median(x)) : "?";
    return {label: centuryName(c), value: median(m.all), text: `${Math.round(median(m.all))}`, tip: `Born in the ${centuryName(c)}: ${m.all.length} people; median ${md(m.all)} (men ${md(m.M)}, women ${md(m.F)})`, n: m.all.length, men: md(m.M), women: md(m.F)};
  });

  // Most common first names
  const counts = {};
  known.forEach(k => { const g = givenNames(k)[0]; if (g) counts[g] = (counts[g] || 0) + 1; });
  const nameRows = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 15).map(([n, c]) => ({label: n, value: c, text: String(c), tip: `${n}: ${c} people (spellings such as Johann, Jean and John counted together)`}));

  // Repeated names along the direct line: a parent and the child on the root person's line who share a given name.
  const onLine = k => rootSet.has(k) || k in gen;
  const lineChild = k => childrenOf(k).find(onLine);
  const chains = [];
  anc.forEach(k => {
    givenNames(k).forEach(n => {
      if (parentsOf(k).some(p => onLine(p) && givenNames(p).includes(n))) return;   // not the start of a chain
      const ch = [k]; let c = lineChild(k);
      while (c && P[c]?.n && !P[c]?.lv && givenNames(c).includes(n)) { ch.push(c); c = lineChild(c); }
      if (ch.length >= 2) chains.push({n, ch});
    });
  });
  chains.sort((a, b) => b.ch.length - a.ch.length || (P[a.ch[0]].by || 0) - (P[b.ch[0]].by || 0));
  const seen = new Set(), chainsU = chains.filter(c => { const key = c.n + c.ch.join(); if (seen.has(key)) return false; seen.add(key); return true; });
  const byChain = new Map();
  for (const c of chainsU) {
    const ck = c.ch.join();
    if (byChain.has(ck)) {
      const prev = byChain.get(ck);
      if (!prev.names.includes(c.n)) prev.names.push(c.n);
    } else {
      byChain.set(ck, {names: [c.n], ch: c.ch});
    }
  }
  const chainsMerged = [...byChain.values()];
  const sec = (title, cap, body, tbl) => `<section class="chart"><h2>${title}</h2><p class="cap">${cap}</p>${body}${tbl || ""}</section>`;

  // Seasonal wedding & birth rhythms across the 12 months
  const almSeason = buildAlmanacData(SIDE, false).seasonal;
  let seasonalHtml = "";
  if (almSeason.wedSum >= 12 || almSeason.birthSum >= 12) {
    let wedSec = "";
    if (almSeason.wedSum >= 12) {
      const maxW = Math.max(...almSeason.wedTotal);
      const minW = Math.min(...almSeason.wedTotal);
      const peakMons = MONTHS_FULL.filter((_, i) => almSeason.wedTotal[i] === maxW);
      const lowMons = MONTHS_FULL.filter((_, i) => almSeason.wedTotal[i] === minW);
      const wedCap = `Month of marriage across ${almSeason.wedSum} dated weddings (peak in ${joinPlain(peakMons)} at ${maxW}; quietest in ${joinPlain(lowMons)} at ${minW}). In pre-1850 farming parishes, couples married after the autumn harvest before Advent and in winter before Lent; after 1850 the calendar flattened out. Tap a bar to browse that month.`;
      const wedLegend = `<div class="legendrow"><span><i style="background:var(--accent)"></i>Before 1850 (${almSeason.wedPreSum})</span><span><i style="background:var(--c-2)"></i>1850 &amp; later (${almSeason.wedPostSum})</span></div>`;
      wedSec = sec("Weddings across the year", wedCap, seasonalWeddingsSvg(almSeason, CW2) + wedLegend,
        table(["Month", "Weddings", "Before 1850", "1850 & later"], MONTHS_FULL.map((m, i) => [m, almSeason.wedTotal[i], almSeason.wedPre[i], almSeason.wedPost[i]])));
    }
    let birthSec = "";
    if (almSeason.birthSum >= 12) {
      const maxB = Math.max(...almSeason.births);
      const peakBMons = MONTHS_FULL.filter((_, i) => almSeason.births[i] === maxB);
      const bapNote = almSeason.birthBapFallback > 0 ? " Where a register recorded only the baptism (usually within days of birth), that month is used so earlier parish centuries are included." : "";
      const birthCap = `Month of birth across ${almSeason.birthSum} relatives (highest in ${joinPlain(peakBMons)} at ${maxB}), counting each person once.${bapNote} Tap a bar to open that month in the Almanac.`;
      birthSec = sec("Births & baptisms across the year", birthCap, seasonalBirthsSvg(almSeason, CW2),
        table(["Month", "People", "Share"], MONTHS_FULL.map((m, i) => [m, almSeason.births[i], ((almSeason.births[i] / almSeason.birthSum) * 100).toFixed(1) + "%"])));
    }
    seasonalHtml = wedSec && birthSec
      ? `<div class="cols2">${wedSec}${birthSec}</div>`
      : (wedSec || birthSec);
  }

  const medData = buildMedicineData(tree, fams);
  const medicineHtml = renderMedicineSectionHtml(medData, whose, CW);
  const jumpItems = [
    ["num-origins", "Reach & origins"],
    ["num-lifespans", "Lifespans & families"],
    ...(seasonalHtml ? [["num-seasons", "Seasonal rhythms"]] : []),
    ...(medicineHtml ? [["medicine", "Medicine & survival"]] : []),
    ["num-names", "Names handed down"],
  ];
  const jumpBar = `<nav class="chips numjumps" aria-label="Sections on this page">${jumpItems.map(([id, lab]) => `<button type="button" data-numjump="${id}">${esc(lab)}</button>`).join("")}</nav>`;

  $("#view").innerHTML = `<div class="numbers">
    <div class="lwbar">${lifeWorkSwitchHtml("numbers")}${sideSwitchHtml()}</div>
    <h1>The family in numbers</h1>
    <p class="sub">Worked out from ${whose} tree: ${whose} direct ancestors and their families, with the brothers, sisters, husbands and wives. Living relatives are left out, and small groups (under five people) are not shown.</p>
    <div class="tiles">
      <div class="tile"><b>${anc.length}</b><span>direct ancestors found</span></div>
      <div class="tile"><b>${maxG}</b><span>generations back, at the furthest</span></div>
      <div class="tile"><b>${known.length}</b><span>people in ${whose} tree</span></div>
      <div class="tile"><b>${recs.length}</b><span>original records to look at</span></div>
      <div class="tile"><b>${places.size}</b><span>places on the map</span></div>
    </div>
    ${jumpBar}
    <div id="num-origins">
    ${sec("How far back the tree reaches", `Ancestors found in each generation, out of the number ${roots.length > 1 ? "both sides have together" : "every person has"} (${roots.length * 2} parents, ${roots.length * 4} grandparents, ${roots.length * 8} great-grandparents and so on).`, hbars(frontRows, {max: 100, labelW: 215, W: CW}),
      table(["Generation", "Found", "Possible"], front.map((f, i) => [frontRows[i].label, f.n, f.of])))}
    ${sec("Where the family came from", `Each branch of the tree counted back to its earliest known ancestor and that person's country of birth (or, where it is not recorded, the birth country of the nearest non-living descendant on the branch whose birthplace is), as shares of ${whose} ancestry.${D.site?.origins_note ? " " + esc(D.site.origins_note) : ""}`, origBar +
      `<div class="legendrow">${orig.map(o => `<span><i style="background:var(${o.v})"></i>${esc(o.t)} ${(o.f * 100).toFixed(1)}%</span>`).join("")}</div>`,
      table(["Country", "Share"], orig.map(o => [o.t, (o.f * 100).toFixed(1) + "%"])))}
    </div>
    <div class="cols2" id="num-lifespans">
      ${sec("How long they lived", "Median age at death, by century of birth. Children who died young are included, which pulls the earlier centuries down.", vbars(lifeRows, {W: CW2}),
        table(["Born in", "People", "Median age at death"], lifeRows.map(r => [r.label, r.n, Math.round(r.value)])))}
      ${sec("Children per family", `Average number of children recorded in ${whose} ancestors' families, by century the parents were born. Records of babies who died soon after birth are often missing, so these are low.`, vbars(kidRows, {W: CW2}),
        table(["Parents born in", "Families", "Children on average"], kidRows.map(r => [r.label, r.n, r.value.toFixed(1)])))}
    </div>
    <div class="cols2">
      ${sec("Age at first marriage", "Median age at a first recorded marriage, by century of birth. Tap or point at a bar for men and women separately.", vbars(marRows, {W: CW2}),
        table(["Born in", "People", "Median", "Men", "Women"], marRows.map(r => [r.label, r.n, Math.round(r.value), r.men, r.women])))}
      ${sec("The most common first names", `First given names of everyone in ${whose} tree, with spellings in other languages counted together (Johann, Jean and John are all John).`, hbars(nameRows, {labelW: 100, W: CW2}),
        table(["Name", "People"], nameRows.map(r => [r.label, r.value])))}
    </div>
    ${seasonalHtml ? `<div id="num-seasons">${seasonalHtml}</div>` : ""}
    ${medicineHtml}
    <div id="num-names">
    ${sec("Names handed down", `Where a child on ${whose} direct line carries a parent's given name, generation after generation. Spellings in other languages count as the same name (Louis and Lewis, Johann and John).`,
      `<ul class="chains">${chainsMerged.slice(0, 14).map(c => `<li><span class="nm">${esc(c.names.join(" / "))}, ${c.ch.length} generations:</span> ${c.ch.map(k => `<a href="#/p/${k}">${esc(P[k].n)}</a> (${P[k].by || "?"})`).join(" &rarr; ")}</li>`).join("") || "<li>None found.</li>"}</ul>`)}
    </div>
  </div>`;
  const numBox = $("#view .numbers");
  numBox?.addEventListener("click", e => {
    const jb = e.target.closest("[data-numjump]");
    if (jb) {
      const el = document.getElementById(jb.dataset.numjump);
      if (el) el.scrollIntoView({behavior: "smooth", block: "start"});
      return;
    }
    const cb = e.target.closest("[data-medcat]");
    if (cb) {
      MED.cat = MED.cat === cb.dataset.medcat && cb.dataset.medcat !== "all" && cb.classList.contains("medcatrow") ? "all" : cb.dataset.medcat;
      MED.allCases = false;
      showNumbers({keepScroll: "medicine"});
      return;
    }
    const mb = e.target.closest("[data-medmore]");
    if (mb) {
      if (mb.dataset.medmore === "cases") MED.allCases = !MED.allCases;
      if (mb.dataset.medmore === "nona") MED.allNona = !MED.allNona;
      showNumbers({keepScroll: "medicine"});
    }
  });
  if (opts.focus === "medicine" || opts.keepScroll === "medicine") {
    const medEl = document.getElementById("medicine");
    if (medEl) medEl.scrollIntoView({behavior: opts.keepScroll ? "instant" : "smooth", block: "start"});
  }
  document.querySelectorAll(".numbers .hov").forEach(g => {
    g.addEventListener("pointerenter", ev => g.dataset.tip && tip(ev, esc(g.dataset.tip)));
    g.addEventListener("pointermove", ev => g.dataset.tip && tip(ev, esc(g.dataset.tip)));
    g.addEventListener("pointerleave", () => tip());
  });
}

// ---------- work & wealth ----------
const WORK_SECTORS = [
  {id: "farming", label: "Farming & land", short: "Farming", color: "var(--w-farming)"},
  {id: "crafts", label: "Skilled crafts & trades", short: "Crafts", color: "var(--w-crafts)"},
  {id: "industry", label: "Factories, mills & rail", short: "Industry & rail", color: "var(--w-industry)"},
  {id: "commerce", label: "Merchants, clerks & service", short: "Commerce", color: "var(--w-commerce)"},
  {id: "civic", label: "Civic, church & public", short: "Civic & church", color: "var(--w-civic)"},
  {id: "labor", label: "Labor, tenancy & domestic", short: "Labor", color: "var(--w-labor)"},
  {id: "gentry", label: "Gentry & town status", short: "Gentry", color: "var(--w-gentry)"},
  {id: "other", label: "Other", short: "Other", color: "var(--w-other)"},
];
const WORK_SECTOR_BY_ID = Object.fromEntries(WORK_SECTORS.map(s => [s.id, s]));

function classifyOccu(raw) {
  const s = fold(raw || "").replace(/[^a-z0-9&/\s.-]/g, " ").replace(/\s+/g, " ").trim();
  if (!s) return null;
  if (/^bachelor\b.*\bmarriage\b/.test(s) || /^juvenis\b/.test(s) || /^retired business$/.test(s)) {
    return /^retired business$/.test(s) ? "commerce" : null;
  }
  if (/(standard sanitary|american radiator|standard plumbing|truscon|republic steel|stanley steel|carnegie|wilkoff|standard slag|carbon limestone|kentucky refining|lindemann|beich manufacturing|peerless manufacturing|schmutz manufacturing|railroad|railroader|\br\.?r\.?\b|joint car|craneman|grinder|polisher|core cleaner|die setter|\bbrass\b|\bsteel\b|brickyard|grain elevator|rubber plant|chemical operator|machine operator|plumbing (?:factory|supplies))/.test(s)) {
    return "industry";
  }
  if (/(minister|pastor|\bcure\b|acolyte|priest|clergy|deacon|sexton|mesner|kirchenaltester|church elder|church steward|oeconomus|ekonom|attorney|lawyer|notary|tabellion|procureur|bailli|sergent|lieutenant general|burgermeister|mayor|vicepraetor|gerichtsscho|gerichtsverwandt|gerichtsschreiber|schoffe|scabinus|zwolfer|judge|magistrate|sheriff|constable|police|security service|physician|doctor|medical|nurse|teacher|professor|schoolmaster|administrator.*estate|concierge du chateau|musketeer|u\.?s\.? army|u\.?s\.? navy|\barmy\b|archer|soldier|boy scouts)/.test(s)) {
    return "civic";
  }
  if (/(merchant|marchand|\bclerk\b|cashier|salesman|dry goods|hardware|kroger|a\s*&\s*p|store|tavern|saloon|bartender|cafe|hotel|innkeeper|contractor|entrepreneur|business|advertising|owner-manager|manager|insurance|banker|grocer|dealer|trader|bookkeeper|accountant|shoe-shining|shoe black|postmaster|self-employed|hoechst|pharmaceutical|livery)/.test(s)) {
    return "commerce";
  }
  if (/(weaver|leinweber|leineweber|zeugmacher|stuff maker|wool comber|wollenkammer|tailor|schneider|cooper|bottcher|tanner|currier|shoemaker|cordwainer|cobbler|saddler|riemer|sattler|blacksmith|hufschmied|schmied|\bsmith\b|gunsmith|locksmith|schlosser|carpenter|zimmermann|joiner|schreiner|window-maker|fenstermacher|mason|stonemason|millwright|miller|muller|baker|becker|backer|butcher|metzger|barber|printer|engraver|clockmaker|uhrmacher|rope-maker|seiler|caner|sawyer|brick manufacturer|molder|solderer|draftsman|gis tech|repair man|mechanic|plumber|electrician|wheelwright|skibsmand|seaman|sailor|master craftsman)/.test(s)) {
    return "crafts";
  }
  if (/(farmer|farming|\bfarm\b|dairyman|dairy|shepherd|herdsman|swineherd|hirte|schafer|schafmeister|schweinhirt|ovilio|colonus|ackermann|\bbauer\b|bauersmann|laboureur|rebmann|vine-dresser|anspanner|anspaenner|jord bruger|planter|rancher|gardener)/.test(s)) {
    return "farming";
  }
  if (/(\blaborer\b|\blabourer\b|day labor|day labour|tagelohner|taglohner|arbeitsmann|laboriosus|semicmeto|heuerling|heuermann|\btenant\b|domestic|home life|keeps house|housekeeper|servant|maid|worker|employee|helper)/.test(s) || (/\binwohner\b/.test(s) && !/(mitnachbar|ortsburger|burger)/.test(s))) {
    return "labor";
  }
  if (/(seigneur|sieur|ecuyer|gentleman|esquire|noble|chevalier|honorable homme|honnete|bourgeois|ortsburger|mitnachbar|burger)/.test(s)) {
    return "gentry";
  }
  return "other";
}

function stripNegatedClauses(blob) {
  return String(blob || "")
    .replace(/\([^)]*(?:not what the image shows|indexed in error|in error|misread|earlier sidecar|older sidecar|crossed out|withdrawn)[^)]*\)/gi, " ")
    .replace(/([.;])\s+/g, "$1\n")
    .split("\n")
    .filter(cl => !/(?:not what the image shows|indexed in error|in error|misread|earlier sidecar|older sidecar|crossed out|withdrawn|no real estate|no personal estate|nothing in real estate)/i.test(cl))
    .join(". ");
}

function cleanNoteText(s) {
  return String(s || "")
    .replace(/^Evidence:\s*[^.]+\.\s*/i, "")
    .replace(/@I\d+@\s*/g, "")
    .replace(/\s*\((?:claude-sub-[^)]*|[^)]*\b(?:Claude|Gemini|Argon|Neon|Opus|Sonnet|Haiku|GPT)[^)]*|read by [^)]*|worker's reading[^)]*|crop not re-read[^)]*|checked against[^)]*|sources\/[^)]*)\)/gi, "")
    .replace(/\s*(?:(?:Evidence|Identity|Acknowledgement|Conflict|Source):|(?:Reading from|Checked against|Upgraded from|Downgraded from|Written in [^.]*read blind by|Read blind by)\b).*$/is, "")
    .replace(/\bsources\/[^\s;,)]+/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/[.;,\s]+$/, "");
}

// Rough historical US CPI multipliers to ~2025 dollars, shown only as a caveated hover guide.
const US_CPI_DECADE = {
  1790: 35, 1800: 25, 1810: 24, 1820: 29, 1830: 35, 1840: 41, 1850: 40, 1860: 37,
  1870: 25, 1880: 32, 1890: 35, 1900: 38, 1910: 33, 1920: 16, 1930: 19, 1940: 23,
  1950: 13, 1960: 11, 1970: 8, 1980: 4, 1990: 2.4, 2000: 1.9,
};
function approxModernDollars(amt, yr) {
  if (!amt || !yr || yr < 1790 || yr > 2010) return null;
  const dec = Math.min(2000, Math.max(1790, Math.floor(yr / 10) * 10));
  const mult = US_CPI_DECADE[dec];
  if (!mult) return null;
  const est = amt * mult;
  const roundTo = est >= 10000 ? 1000 : est >= 1000 ? 100 : 10;
  return Math.round(est / roundTo) * roundTo;
}

function parseMoneyInt(raw) {
  if (!raw) return null;
  const n = parseInt(String(raw).replace(/,/g, ""), 10);
  return Number.isFinite(n) && n > 0 && n < 5000000 ? n : null;
}

function extractValuations(k, p) {
  if (!p || p.lv || !p.n) return [];
  const byYr = new Map();
  const put = (yr, patch) => {
    if (!yr || yr < 1780 || yr > 2010) return;
    const prev = byYr.get(yr) || {k, yr, real: null, personal: null, farm: null, pk: patch.pk || "", note: ""};
    if (patch.real && (!prev.real || patch.real > prev.real)) prev.real = patch.real;
    if (patch.personal && (!prev.personal || patch.personal > prev.personal)) prev.personal = patch.personal;
    if (patch.farm && (!prev.farm || patch.farm > prev.farm)) prev.farm = patch.farm;
    if (!prev.pk && patch.pk) prev.pk = patch.pk;
    if (!prev.note && patch.note) prev.note = patch.note;
    byYr.set(yr, prev);
  };
  for (const e of (p.ev || [])) {
    const rawBlob = [e.tx, ...(e.nt || []), e.ev || ""].filter(Boolean).join(" ");
    if (!rawBlob) continue;
    const blob = stripNegatedClauses(rawBlob);
    const evYr = e.y ? Math.floor(e.y) : null;
    // Inline multi-year pairs such as "Real estate $1,200 (1850), $1,750 (1860)"
    const multi = [...blob.matchAll(/\$?([0-9][0-9,]*)\s*\((1[789]\d\d)\)/g)];
    if (multi.length >= 2 && /real estate/i.test(blob)) {
      for (const m of multi) {
        const val = parseMoneyInt(m[1]), yr = parseInt(m[2], 10);
        if (val) put(yr, {real: val, pk: e.pk || "", note: cleanNoteText(blob)});
      }
      continue;
    }
    if (!evYr) continue;
    // Ignore non-US currency records here (livres, ecus, florins, £); they stay in the ledger.
    if (/\b(?:livres|ecus|écus|sols|deniers|florins|guilder|thaler|gulden)\b|£/i.test(blob) && !/\$/.test(blob)) continue;
    let real = null, personal = null, farm = null;
    const mRe = blob.match(/\breal estate[^0-9\n.;,]{0,12}\$?([0-9][0-9,]*)/i);
    if (mRe) real = parseMoneyInt(mRe[1]);
    const mPe = blob.match(/\bpersonal(?: estate| property)[^0-9\n.;,]{0,12}\$?([0-9][0-9,]*)/i)
      || blob.match(/\bpersonal\s+\$([0-9][0-9,]*)/i);
    if (mPe) personal = parseMoneyInt(mPe[1]);
    const mFm = blob.match(/\b(?:farm|land|home|house)\b[^0-9\n.;,]{0,20}(?:worth|valued(?:\s+at)?)\s+\$?([0-9][0-9,]*)/i)
      || blob.match(/\b\d+\s+acres\b[^0-9\n.;,]{0,18}(?:valued(?:\s+at)?|worth)\s+\$?([0-9][0-9,]*)/i);
    if (mFm) farm = parseMoneyInt(mFm[1]);
    if (real || personal || farm) {
      put(evYr, {real, personal, farm, pk: e.pk || "", note: cleanNoteText(blob)});
    }
  }
  return [...byYr.values()].map(v => {
    const r = v.real || v.farm || 0, pe = v.personal || 0;
    return {...v, total: r + pe};
  }).filter(v => v.total > 0).sort((a, b) => a.yr - b.yr);
}

function extractWagesRents(k, p) {
  if (!p || p.lv || !p.n) return [];
  const out = [], seen = new Set();
  for (const e of (p.ev || [])) {
    const blob = stripNegatedClauses([e.tx, ...(e.nt || []), e.ev || ""].filter(Boolean).join(" "));
    if (!blob) continue;
    const evYr = e.y ? Math.floor(e.y) : null;
    const mw = blob.match(/\$([0-9][0-9,]*)\s+in\s+(19[34]\d)/);
    if (mw) {
      const amt = parseMoneyInt(mw[1]), yr = parseInt(mw[2], 10);
      const wks = blob.match(/(\d+)\s+weeks/i), hrs = blob.match(/(\d+)\s+hours/i);
      const key = `w:${yr}:${amt}`;
      if (amt && !seen.has(key)) {
        seen.add(key);
        out.push({k, kind: "wage", yr, amt, pk: e.pk || "", detail: cleanNoteText(e.tx || "") + (wks ? "" : ""), extra: wks ? `${wks[1]} weeks` : hrs ? `${hrs[1]} hrs/wk` : ""});
      }
    }
    const mr = blob.match(/\brent(?:ed|ing)?[^0-9\n.;]{0,12}\$([0-9][0-9,]*)(?:\s*(?:a|per|\/)\s*month)?/i);
    if (mr && evYr && /month|rented,\s*\$/i.test(blob)) {
      const amt = parseMoneyInt(mr[1]), key = `r:${evYr}:${amt}`;
      if (amt && !seen.has(key)) {
        seen.add(key);
        out.push({k, kind: "rent", yr: evYr, amt, pk: e.pk || "", detail: "Rented home", extra: ""});
      }
    }
  }
  return out;
}

function extractPropertyLedger(k, p) {
  if (!p || p.lv || !p.n) return [];
  const raw = [];
  for (const e of (p.ev || [])) {
    const t = e.t || "", blob = stripNegatedClauses([e.tx, ...(e.nt || []), e.ev || ""].filter(Boolean).join(" "));
    const yr = e.y ? Math.floor(e.y) : (p.by || p.est || null);
    const estYr = !e.y;
    const pk = e.pk || "", pl = e.pl || "";
    const acresM = blob.match(/\b([0-9][0-9,]*(?:\.\d+)?)\s*(?:acres?|-acre)\b/i);
    const acres = acresM ? acresM[1] : "";
    let kind = "", badges = [], tenure = "", summary = cleanNoteText(e.tx || (e.nt || [])[0] || e.ev || "");
    if (/^(Titl|Title)$/i.test(t)) {
      kind = "title"; badges.push("Title"); tenure = "Landed title";
      summary = cleanNoteText(e.tx || summary);
    } else if (/^Property$/i.test(t) || /^(Land purchase|Land grant|Land sale|Deed|Lease to son)$/i.test(t) || (t === "Event" && /land|deed|patent|lease|lot\b|messuage/i.test(blob))) {
      kind = "land"; badges.push(/sale/i.test(t) ? "Land sale" : "Property");
      if (acres) badges.push(`${acres} acres`);
      tenure = "Owned property";
      if (!summary) summary = t;
    } else if (/^(Will|Prob|Probate)$/i.test(t) || /executrix|renunciation of executorship/i.test(t)) {
      kind = "will"; badges.push(/prob/i.test(t) ? "Probate" : /will/i.test(t) ? "Will" : "Estate");
      if (acres) badges.push(`${acres} acres`);
      if (!summary) summary = t;
    } else if (t === "Occupation" && /heuerling|heuermann/i.test(e.tx || "")) {
      kind = "tenure"; badges.push("Tenant laborer"); tenure = "Tenant / renter";
      summary = cleanNoteText(e.tx);
    } else if (t === "Lived" || t === "Occupation" || t === "Census") {
      if (/owned\s+(?:farm\s+)?free\s+of\s+mortgage|owned\s+free|freehold/i.test(blob)) {
        kind = "tenure"; badges.push("Owned free"); tenure = "Owned property";
      } else if (/mortgaged|owned[^.]{0,25}mortgage/i.test(blob)) {
        kind = "tenure"; badges.push("Mortgaged"); tenure = "Mortgaged";
      } else if (/\brented\b|\brent(?:ing)?\s+\$|\btenant\b/i.test(blob)) {
        kind = "tenure"; badges.push("Rented"); tenure = "Tenant / renter";
      } else if (/owned\s+(?:farm|home|house|a\s+messuage|\d+\s+acres)/i.test(blob)) {
        kind = "land"; badges.push("Owned property"); tenure = "Owned property";
      } else if (acres) {
        kind = "land"; badges.push(`${acres} acres`); tenure = "Owned property";
      }
    }
    if (!kind) continue;
    if (summary.length > 210) summary = summary.slice(0, 207) + "...";
    raw.push({k, yr, estYr, kind, badges, tenure, pk, pl, summary, acres});
  }
  // Collapse consecutive tax/land lines for the same person with identical acreage & summary prefix.
  raw.sort((a, b) => (a.yr || 9999) - (b.yr || 9999));
  const out = [];
  for (const item of raw) {
    const prev = out[out.length - 1];
    if (prev && item.kind === "land" && prev.kind === "land" && item.acres && prev.acres === item.acres
        && item.yr && prev.yr && item.yr - (prev.yrEnd || prev.yr) <= 2
        && ((/tax/i.test(item.summary) && /tax/i.test(prev.summary)) || (/\bpoll\b/i.test(item.summary) && /\bpoll\b/i.test(prev.summary)))) {
      prev.yrEnd = item.yr;
      continue;
    }
    out.push(item);
  }
  return out;
}

const EMP_SUFFIX_RE = /\b(?:Co\.?|Company|Corp\.?|Corporation|Mfg\.?|Manufacturing|Railroad|Steel|Agency|Church|Water Company|Printing|Sanitary|Radiator|Refining|Slag|Limestone|Dry Goods|Hardware|Saloon|Livery|Orphans' Home|Kroger|Boy Scouts|Hoechst-Roussel|Lindemann|Plumbing Co\.?)\b/i;
function extractEmployers(occRecords) {
  const groups = new Map();
  const normKey = name => fold(name)
    .replace(/\([^)]*\)/g, " ")
    .replace(/\b(?:the|mfg|manufacturing|co|company|corp|corporation|inc|llp|llc|and|&)\b/g, " ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
  for (const r of occRecords) {
    let raw = String(r.raw || "").trim();
    if (!raw || !EMP_SUFFIX_RE.test(raw)) continue;
    // Pick the clause/segment naming the workplace.
    const parts = raw.split(/;/).map(x => x.trim()).filter(Boolean);
    const seg = parts.find(x => EMP_SUFFIX_RE.test(x)) || raw;
    let emp = "";
    const cparts = seg.split(",").map(x => x.trim()).filter(Boolean);
    const commaEmp = cparts.slice(1).find(x => EMP_SUFFIX_RE.test(x) && !/^(?:wholesale|retail|plumbing|not at work|\d+ weeks)/i.test(x));
    const atM = seg.match(/\b(?:at|for|from|of)\s+(?:the\s+)?(.+?)(?:\s*\(|$)/i);
    if (commaEmp) {
      emp = commaEmp;
    } else if (atM && EMP_SUFFIX_RE.test(atM[1])) {
      emp = atM[1];
    } else if (/^(?:Baltimore|Joint car|Standard|American|Republic|Truscon|Stratton|Schmutz|Peerless|Kroger|Boy Scouts)/i.test(seg) || (cparts[0] && EMP_SUFFIX_RE.test(cparts[0]) && !/\b(?:cutter|polisher|clerk|craneman|solderer|molder|laborer|worker|salesman|driver|machinist|foreman|operator|bartender|helper)\b/i.test(cparts[0]))) {
      emp = cparts[0];
    }
    emp = emp.replace(/\([^)]*\)/g, "").replace(/^(?:the\s+|employee of the\s+|retired from the\s+|retired,\s+|works at\s+|worked for\s+)/i, "").replace(/^[,\s]+|[,;?\s]+$/g, "").replace(/\b(Co|Corp|Mfg|Inc|Ltd)\.\s*$|\.\s*$/i, (_, abbr) => abbr ? abbr + "." : "").replace(/\b(\d+\s+(?:weeks|hours)|not at work).*$/i, "").trim();
    if (!emp || emp.length < 4 || /^(?:church|railroad|steel mill|plumbing factory|plumbing supplies|wholesale hardware company|livery barn|automobile agency|office building)$/i.test(emp)) continue;
    let key = normKey(emp);
    if (!key) continue;
    if (/standard sanitary|american radiator|standard plumbing/.test(key)) {
      key = "american radiator standard sanitary";
      emp = "American Radiator & Standard Sanitary Corp.";
    } else if (/joint car/.test(key)) {
      key = "joint car record agency";
      emp = "Youngstown Joint Car Record & Demurrage Agency";
    }
    let target = groups.get(key);
    if (!target) {
      for (const [ek, g] of groups.entries()) {
        if ((key.includes(ek) || ek.includes(key)) && Math.min(key.length, ek.length) >= 8) {
          target = g;
          if (emp.length > g.name.length) g.name = emp;
          break;
        }
      }
    }
    if (!target) {
      target = {name: emp, items: []};
      groups.set(key, target);
    }
    target.items.push(r);
  }
  return [...groups.values()]
    .map(g => {
      const seenP = new Set(), uniq = [];
      for (const it of g.items.sort((a, b) => (a.yr || 9999) - (b.yr || 9999))) {
        if (!seenP.has(it.k)) { seenP.add(it.k); uniq.push(it); }
      }
      const yrs = uniq.map(x => x.yr).filter(Boolean);
      return {name: g.name, people: uniq, minY: yrs.length ? Math.min(...yrs) : null, maxY: yrs.length ? Math.max(...yrs) : null};
    })
    .filter(g => g.people.length >= 1)
    .sort((a, b) => b.people.length - a.people.length || (a.minY || 9999) - (b.minY || 9999) || a.name.localeCompare(b.name));
}

const WORK_GLOSSARY = [
  {term: "Ackermann / Bauersmann", re: /\b(?:Ackermann|Bauersmann|Bauer)\b/i, def: "A German peasant farmer who held arable land and farmed full time, higher in village standing than a landless day laborer."},
  {term: "Anspänner", re: /\bAnsp(?:ä|ae)nner\b/i, def: "A farmer who owned a team of draft horses or oxen and owed team-service (carting or plowing) to the manor or community."},
  {term: "Bailli", re: /\bBailli\b/i, def: "In pre-Revolutionary France, the chief royal judge and administrative officer of a bailiwick (bailliage)."},
  {term: "Bourgeois", re: /\bBourgeois\b/i, def: "In old French towns, a recognized townsman holding full civic rights and property privileges rather than rural serf or peasant status."},
  {term: "Bürger / Ortsbürger", re: /\b(?:Ortsb(?:ü|u)rger|B(?:ü|u)rger(?:meister)?)\b/i, def: "A full citizen of a German town or village, carrying voting rights, access to common lands, and guild eligibility."},
  {term: "Colonus", re: /\bcolonus\b/i, def: "Latin parish-register term in Central and Eastern Europe for a settled tenant farmer holding a farmstead (in contrast to a landless laborer)."},
  {term: "Curé", re: /\bCur[eé]\b/i, def: "The parish priest of a Catholic parish in France."},
  {term: "Écuyer", re: /\b[EÉ]cuyer\b/i, def: "French rank of minor nobility ('esquire'), marking gentility and exemption from certain royal taxes."},
  {term: "Gerichtsschöppe / Schöffe", re: /\b(?:Gerichtssch[oö]pp?e|Gerichtsverwandter|Sch[oö]ffe|scabinus|Zw[oö]lfer)\b/i, def: "A lay juror or assessor on a German village court, chosen from respected local householders to witness deeds and settle disputes."},
  {term: "Heuerling / Heuermann", re: /\bHeuer(?:ling|mann)\b/i, def: "In northwestern Germany (especially Hanover/Osnabrück), a tenant cottager who rented a small house and plot from a peasant farmstead in exchange for rent and harvest labor."},
  {term: "Inwohner", re: /\bInwohner\b/i, def: "A village resident in Germany who lived as a lodger or cottager without full citizen rights in the village commons."},
  {term: "Laboureur", re: /\bLaboureur\b/i, def: "In rural France, a substantial plow-owning farmer, not a mere laborer, able to cultivate his own or leased land with his own team."},
  {term: "Leinweber / Zeugmacher", re: /\b(?:Leinweber|Leineweber|Zeugmacher)\b/i, def: "A linen weaver or woolen-stuff weaver; in Thuringia, often a cottage master weaver combining loom work with small farming."},
  {term: "Messuage", re: /\bmessuage\b/i, def: "An English and American legal term in deeds and wills for a dwelling house together with its outbuildings and adjoining yard or land."},
  {term: "Mitnachbar", re: /\bMitnachbar\b/i, def: "Literally 'fellow neighbor': a full-right householder in a Thuringian village community."},
  {term: "Ovilio / Schäfer / Schafmeister", re: /\b(?:ovilio|Sch[aä]fer|Schafmeister|Hirte)\b/i, def: "A village shepherd or master herdsman responsible for tending the community or estate flock."},
  {term: "Rebmann", re: /\bRebmann\b/i, def: "A vineyard worker or vine-dresser in southwestern Germany (Baden)."},
  {term: "Seigneur / Sieur", re: /\b(?:Seigneur|Sieur)\b/i, def: "In France, the lord of a landed estate or fief (Seigneur), or the holder of a lesser estate or title of courtesy (Sieur)."},
  {term: "Sergent royal", re: /\bSergent(?:\s+royal)?\b/i, def: "A royal court officer in Ancien Régime France who served summonses, enforced judgments, and conducted seizures or auctions."},
  {term: "Tabellion", re: /\bTabellion\b/i, def: "A royal or seigneurial notary in Normandy who drew up contracts, marriage settlements, wills, and land deeds."},
  {term: "Tagelöhner / Laboriosus", re: /\b(?:Tagel[oö]hner|Tagl[oö]hner|laboriosus|semicmeto)\b/i, def: "A day laborer paid by the day on farms or roads without owning sufficient land to live from alone."},
  {term: "Vicepraetor", re: /\bVicepraetor\b/i, def: "Latin parish-register term for a deputy mayor or assistant village magistrate."},
];

function workGlossaryHits(records, ledgerItems) {
  const hits = [];
  for (const g of WORK_GLOSSARY) {
    const people = [], seen = new Set();
    for (const r of records) {
      if (g.re.test(r.raw) && !seen.has(r.k)) { seen.add(r.k); people.push(r.k); }
    }
    for (const l of ledgerItems) {
      if (g.re.test(l.summary + " " + l.badges.join(" ")) && !seen.has(l.k)) { seen.add(l.k); people.push(l.k); }
    }
    if (people.length) hits.push({...g, people});
  }
  return hits;
}

// ---------- work & wealth view ----------
const WORK = {region: "", line: "", mode: "era", pick: null, sector: "", ledger: "", ledgerN: 20, q: "", empAll: false};

function workEraOf(y) {
  if (!y) return null;
  if (y < 1600) return {key: "pre1600", label: "Before 1600", sort: 1550};
  if (y >= 1950) return {key: "1950+", label: "1950+", sort: 1950};
  const b = Math.floor(y / 50) * 50;
  return {key: `${b}-${b + 49}`, label: `${b}–${b + 49}`, sort: b};
}
function workGenLabel(g) {
  if (g === 0) return "Reader / self";
  if (g === 1) return "Parents";
  if (g === 2) return "Grandparents";
  if (g === 3) return "Great-grandparents";
  if (g <= 7) return `${ord(g - 2)} great-grandparents`;
  return "8th+ great-grandparents";
}
function workGenKey(g) {
  if (g === 0) return {key: "g0", label: "Reader / self", sort: 0};
  if (g <= 7) return {key: `g${g}`, label: workGenLabel(g), sort: g};
  return {key: "g8+", label: "8th+ great-grandparents", sort: 8};
}

function showWork() {
  current = "work"; stop();
  const roots = activeRoots(), rootSet = new Set(roots);
  const whose = esc(sideWhosePlain());
  const gen = {};
  for (const r of roots) {
    const m = upMap(r);
    for (const [k, d] of Object.entries(m)) if (!(k in gen) || d < gen[k]) gen[k] = d;
  }
  const anc = Object.keys(gen).filter(k => !rootSet.has(k));
  const fams = Object.keys(F).filter(f => F[f].h in gen || F[f].w in gen);
  const fullTree = new Set([...roots, ...anc, ...fams.flatMap(f => [F[f].h, F[f].w, ...(F[f].c || [])]).filter(Boolean)]);
  const myL = myLines();
  let branchSet = fullTree;
  if (WORK.line) {
    const ln = myL.find(l => l.sn === WORK.line);
    if (ln) {
      branchSet = new Set(ln.chain);
      for (const k of fullTree) if (P[k]?.sn === ln.sn) branchSet.add(k);
      for (const k of ln.chain) spousesOf(k).forEach(s => fullTree.has(s) && branchSet.add(s));
    } else {
      WORK.line = "";
    }
  }
  const tree = [...branchSet].filter(k => P[k]?.n && !P[k]?.lv);
  const matchRegion = (pk, k) => !WORK.region || (regionKey(pk) || birthCountry(k)) === WORK.region;

  // Gather all occupation records, valuations, wages/rents, and ledger items in the active scope.
  const occRecords = [], occByPerson = new Map();
  const valuations = [], wagesRents = [], ledgerAll = [];
  for (const k of tree) {
    const p = P[k];
    const gNum = k in gen ? gen[k] : (() => {
      const ds = [...parentsOf(k), ...childrenOf(k), ...spousesOf(k)].filter(x => x in gen).map(x => gen[x]);
      return ds.length ? ds[0] : null;
    })();
    for (const e of (p.ev || [])) {
      if (e.t !== "Occupation" || !e.tx) continue;
      if (!matchRegion(e.pk, k)) continue;
      const sector = classifyOccu(e.tx);
      if (!sector) continue;
      const yr = e.y ? Math.floor(e.y) : (p.by || p.est) ? Math.min((p.by || p.est) + 30, p.dy ? p.dy - 1 : 9999) : (p.dy ? p.dy - 15 : null);
      const rec = {k, raw: e.tx, sector, yr, est: !e.y, pk: e.pk || "", pl: e.pl || "", g: gNum};
      occRecords.push(rec);
      if (!occByPerson.has(k)) occByPerson.set(k, []);
      occByPerson.get(k).push(rec);
    }
    for (const v of extractValuations(k, p)) {
      if (matchRegion(v.pk, k)) valuations.push(v);
    }
    for (const w of extractWagesRents(k, p)) {
      if (matchRegion(w.pk, k)) wagesRents.push(w);
    }
    for (const l of extractPropertyLedger(k, p)) {
      if (matchRegion(l.pk, k)) ledgerAll.push(l);
    }
  }

  // Country filter chips that actually have records in this branch.
  const regCounts = {};
  for (const r of occRecords) { const c = regionKey(r.pk) || birthCountry(r.k); regCounts[c] = (regCounts[c] || 0) + 1; }
  for (const l of ledgerAll) { const c = regionKey(l.pk) || birthCountry(l.k); regCounts[c] = (regCounts[c] || 0) + 1; }
  const regChips = COUNTRIES.filter(([v]) => v !== "--c-un" && regCounts[v]);

  // One representative sector per person per bucket so multi-occupation individuals don't double-weight a single era/generation.
  const bucketMap = new Map();
  for (const r of occRecords) {
    const b = WORK.mode === "gen" ? (r.g !== null ? workGenKey(r.g) : null) : workEraOf(r.yr);
    if (!b) continue;
    let row = bucketMap.get(b.key);
    if (!row) { row = {...b, byPerson: new Map(), counts: {}, total: 0}; bucketMap.set(b.key, row); }
    const cur = row.byPerson.get(r.k);
    if (!cur || (cur.est && !r.est)) row.byPerson.set(r.k, r);
  }
  const buckets = [...bucketMap.values()].sort((a, b) => a.sort - b.sort);
  for (const b of buckets) {
    for (const r of b.byPerson.values()) {
      b.counts[r.sector] = (b.counts[r.sector] || 0) + 1;
      b.total += 1;
    }
  }
  const activeSectors = WORK_SECTORS.filter(s => buckets.some(b => b.counts[s.id]));

  // Stacked 100% horizontal SVG bar chart
  const CW = Math.max(280, Math.min(1020, $("#view").clientWidth - 78));
  const stackNarrow = CW < 540;
  const labelW = stackNarrow ? 0 : 185, rowH = stackNarrow ? 50 : 34, gap = 6;
  const barW = Math.max(120, CW - labelW - 58);
  const chartH = Math.max(40, buckets.length * (rowH + gap));
  const chartSvg = buckets.length ? `<svg viewBox="0 0 ${CW} ${chartH}" width="${CW}" height="${chartH}" role="img" aria-label="Professions over time">${buckets.map((b, i) => {
    const y = i * (rowH + gap), by = stackNarrow ? y + 22 : y + 5, bh = stackNarrow ? 20 : rowH - 10;
    let x = labelW;
    const segs = activeSectors.map(s => {
      const n = b.counts[s.id] || 0;
      if (!n) return "";
      const w = (n / b.total) * barW, sx = x; x += w;
      const pct = Math.round((n / b.total) * 100);
      const samples = [...b.byPerson.values()].filter(r => r.sector === s.id).slice(0, 3).map(r => `${esc(P[r.k].n)} (${esc(r.raw)})`).join("; ");
      const dim = WORK.sector && WORK.sector !== s.id ? " dim" : "";
      const tipTxt = `<b>${esc(b.label)} · ${esc(s.label)}</b><br>${n} of ${b.total} (${pct}%)<br>${samples}`;
      return `<rect class="wbar hov${dim}" data-bucket="${esc(b.key)}" data-sec="${s.id}" data-tip="${esc(tipTxt)}" x="${sx.toFixed(1)}" y="${by}" width="${Math.max(2, w - 1).toFixed(1)}" height="${bh}" rx="2" fill="${s.color}"></rect>`;
    }).join("");
    return `<g>
      ${stackNarrow
        ? `<text class="wrowlab" data-bucket="${esc(b.key)}" x="0" y="${y + 16}">${esc(b.label)} (${b.total})</text>`
        : `<text class="wrowlab" data-bucket="${esc(b.key)}" x="${labelW - 10}" y="${y + rowH / 2 + 5}" text-anchor="end">${esc(b.label)}</text>`}
      ${segs}
      ${stackNarrow ? "" : `<text class="val" x="${labelW + barW + 8}" y="${by + bh / 2 + 5}">${b.total}</text>`}
    </g>`;
  }).join("")}</svg>` : `<p class="sub">No dated occupations match the current filter.</p>`;

  // Drill-down slice if user clicked a bar/row or sector chip
  let sliceHtml = "";
  if (WORK.pick || WORK.sector) {
    const bObj = WORK.pick ? buckets.find(b => b.key === WORK.pick) : null;
    const pool = bObj ? [...bObj.byPerson.values()] : occRecords;
    const picked = pool.filter(r => !WORK.sector || r.sector === WORK.sector);
    const seen = new Set(), cards = [];
    for (const r of picked.sort((a, b) => (a.yr || 9999) - (b.yr || 9999) || P[a.k].n.localeCompare(P[b.k].n))) {
      if (!bObj && seen.has(r.k + "|" + r.raw)) continue;
      seen.add(r.k + "|" + r.raw);
      const sec = WORK_SECTOR_BY_ID[r.sector];
      const rel = relLabel(r.k);
      cards.push(`<a class="wcard" href="#/p/${r.k}"><div class="nm">${esc(P[r.k].n)}</div><div class="meta">${esc(yearsOf(r.k))}${rel ? " · " + esc(rel) : ""}</div><div class="role"><span style="color:${sec.color}">●</span> ${esc(r.raw)}${r.yr && !r.est ? ` (${r.yr})` : ""}${r.pl ? ` · ${esc(r.pl)}` : ""}</div></a>`);
    }
    const title = [bObj ? bObj.label : "All eras", WORK.sector ? WORK_SECTOR_BY_ID[WORK.sector].label : ""].filter(Boolean).join(" · ");
    sliceHtml = `<div class="wslice"><div class="wslicehead"><h3>${esc(title)} (${cards.length})</h3><button type="button" class="btn ghost wclear" id="wclear">Show all</button></div><div class="wcards">${cards.slice(0, 36).join("") || "<p class=\"hint\">No matching entries.</p>"}</div>${cards.length > 36 ? `<p class="hint" style="margin-top:8px">Showing 36 of ${cards.length}. Narrow by era, sector or branch to see the rest.</p>` : ""}</div>`;
  }

  // Generational chains (same sector) & pivots (parent -> child changing sector)
  const personPrimary = new Map();
  for (const [k, list] of occByPerson.entries()) {
    const sorted = [...list].sort((a, b) => (a.est - b.est) || (a.yr || 9999) - (b.yr || 9999));
    personPrimary.set(k, sorted[0]);
  }
  const treeSet = new Set(tree);
  const sameChains = [], pivots = new Map();
  for (const k of tree) {
    const rec = personPrimary.get(k);
    if (!rec) continue;
    const pars = parentsOf(k).filter(x => treeSet.has(x) && personPrimary.has(x));
    for (const par of pars) {
      const pRec = personPrimary.get(par);
      if (pRec.sector !== rec.sector) {
        const pKey = `${pRec.sector}>${rec.sector}`;
        if (!pivots.has(pKey)) pivots.set(pKey, {from: pRec.sector, to: rec.sector, pairs: []});
        pivots.get(pKey).pairs.push({par, child: k, pRec, cRec: rec});
      }
    }
    // Start of a same-sector chain if no parent in tree shares this sector
    if (pars.some(x => personPrimary.get(x).sector === rec.sector)) continue;
    const ch = [k];
    let cur = k;
    while (true) {
      const nxt = childrenOf(cur).find(c => treeSet.has(c) && personPrimary.get(c)?.sector === rec.sector && !ch.includes(c));
      if (!nxt) break;
      ch.push(nxt); cur = nxt;
    }
    if (ch.length >= 2) sameChains.push({sector: rec.sector, ch});
  }
  sameChains.sort((a, b) => b.ch.length - a.ch.length || (P[a.ch[0]].by || 0) - (P[b.ch[0]].by || 0));
  const pivotList = [...pivots.values()].sort((a, b) => b.pairs.length - a.pairs.length);

  // Valuations scatter/trajectory SVG
  let valHtml = "";
  if (valuations.length >= 2) {
    const minY = Math.min(...valuations.map(v => v.yr)), maxY = Math.max(...valuations.map(v => v.yr));
    const y0 = Math.floor((minY - 5) / 10) * 10, y1 = Math.ceil((maxY + 5) / 10) * 10;
    const maxVal = Math.max(...valuations.map(v => v.total), 500);
    const ceilVal = maxVal <= 1000 ? 1000 : Math.ceil(maxVal / 500) * 500;
    const VW = CW, VH = 270, ml = 62, mr = 20, mt = 18, mb = 32;
    const sx = y => ml + ((y - y0) / Math.max(1, y1 - y0)) * (VW - ml - mr);
    const sy = v => VH - mb - (v / ceilVal) * (VH - mt - mb);
    const yTicks = [0, 0.5, 1].map(f => {
      const val = Math.round(ceilVal * f), py = sy(val);
      return `<line class="grid" x1="${ml}" x2="${VW - mr}" y1="${py}" y2="${py}"></line><text x="${ml - 8}" y="${py + 4}" text-anchor="end">$${val.toLocaleString()}</text>`;
    }).join("");
    const xStep = y1 - y0 <= 60 ? 10 : 20;
    const xTicks = [];
    for (let y = y0; y <= y1; y += xStep) xTicks.push(`<text x="${sx(y)}" y="${VH - 8}" text-anchor="middle">${y}</text>`);
    const byP = new Map();
    valuations.forEach(v => { if (!byP.has(v.k)) byP.set(v.k, []); byP.get(v.k).push(v); });
    const linesSvg = [...byP.values()].filter(arr => arr.length >= 2).map(arr => {
      const pts = arr.map(v => `${sx(v.yr).toFixed(1)},${sy(v.total).toFixed(1)}`).join(" ");
      return `<polyline fill="none" stroke="var(--accent)" stroke-width="2" stroke-opacity=".55" points="${pts}"></polyline>`;
    }).join("");
    const dotsSvg = valuations.map(v => {
      const cx = sx(v.yr), cy = sy(v.total);
      const parts = [];
      if (v.real) parts.push(`Real estate $${v.real.toLocaleString()}`);
      if (v.farm && !v.real) parts.push(`Property $${v.farm.toLocaleString()}`);
      if (v.personal) parts.push(`Personal $${v.personal.toLocaleString()}`);
      const mod = approxModernDollars(v.total, v.yr);
      const col = `var(${birthCountry(v.k)})`;
      const tipStr = `<b>${esc(P[v.k].n)} (${v.yr})</b><br>${parts.join(" · ")}${mod ? `<br><i>Roughly ~$${mod.toLocaleString()} in today's purchasing power</i>` : ""}`;
      return `<circle class="wdot hov" data-k="${v.k}" data-tip="${esc(tipStr)}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(byP.get(v.k) || []).length >= 2 ? 6 : 5}" fill="${col}" stroke="var(--surface)" stroke-width="1.5"></circle>`;
    }).join("");
    const valRows = [...valuations].sort((a, b) => a.yr - b.yr || b.total - a.total).map(v => [
      v.yr, P[v.k].n,
      v.real ? "$" + v.real.toLocaleString() : v.farm ? "$" + v.farm.toLocaleString() : "–",
      v.personal ? "$" + v.personal.toLocaleString() : "–",
      "$" + v.total.toLocaleString(),
    ]);
    valHtml = `<svg viewBox="0 0 ${VW} ${VH}" width="${VW}" height="${VH}" role="img" aria-label="Recorded estate values over time">${yTicks}${xTicks.join("")}${linesSvg}${dotsSvg}</svg>
      <p class="hint" style="margin:6px 0 0">Points joined by a line show the same person across multiple censuses or tax rolls. Tap any dot to open their page.</p>
      ${table(["Year", "Person", "Real estate / farm", "Personal estate", "Total"], valRows)}`;
  }

  // Tenure counts and filtered ledger
  const tenureCounts = {};
  for (const l of ledgerAll) if (l.tenure) tenureCounts[l.tenure] = (tenureCounts[l.tenure] || 0) + 1;
  const ledgerFiltered = ledgerAll
    .filter(l => !WORK.ledger || l.kind === WORK.ledger)
    .sort((a, b) => (a.yr || 9999) - (b.yr || 9999));

  // Employers & glossary
  const employers = extractEmployers(occRecords);
  const empShown = WORK.empAll ? employers : employers.slice(0, 12);
  const glossHits = workGlossaryHits(occRecords, ledgerAll);

  // Browse list
  const browsePool = [...occByPerson.entries()].map(([k, list]) => ({
    k,
    yr: Math.min(...list.map(x => x.yr || 9999)),
    roles: [...new Set(list.map(x => x.raw))].join("; "),
    pl: list.find(x => x.pl)?.pl || "",
  })).sort((a, b) => a.yr - b.yr || P[a.k].n.localeCompare(P[b.k].n));

  const wPlats = (D.plats || [])
    .filter(pl => platPeopleIds(pl).some(k => treeSet.has(k)) && (!WORK.region || platPeopleIds(pl).some(k => birthCountry(k) === WORK.region) || (regionKey(pl.region) === WORK.region)))
    .sort((a, b) => (b.acres || 0) - (a.acres || 0));

  const sec = (title, cap, body, right = "") => `<section class="chart"><div class="workhead"><div><h2>${title}</h2><p class="cap">${cap}</p></div>${right}</div>${body}</section>`;

  $("#view").innerHTML = `<div class="work">
    <div class="lwbar">${lifeWorkSwitchHtml("work")}${sideSwitchHtml()}</div>
    <h1>Work &amp; wealth</h1>
    <p class="sub">Professions, trades, landholdings, and recorded property across ${whose} tree (${tree.length} non-living relatives). Historical records rarely wrote down women's unpaid farm and household work, and landowners left more paper than laborers, so these numbers reflect what survived in the archives.</p>
    <div class="tiles">
      <div class="tile"><b>${occByPerson.size}</b><span>relatives with a recorded job or status</span></div>
      <div class="tile"><b>${valuations.length}</b><span>US estate &amp; farm valuations</span></div>
      <div class="tile"><b>${ledgerAll.length}</b><span>land, will, tenure &amp; title records</span></div>
      <div class="tile"><b>${employers.length}</b><span>named workplaces &amp; employers</span></div>
    </div>
    <div class="workctl">
      ${regChips.length ? `<div class="chips" role="group" aria-label="Filter by country or region"><button type="button" data-reg="" aria-pressed="${!WORK.region}">All places</button>${regChips.map(([v, t]) => `<button type="button" data-reg="${v}" aria-pressed="${WORK.region === v}">${esc(t)}</button>`).join("")}</div>` : ""}
      ${myL.length ? `<label class="kindepth">Branch <select id="wbranch"><option value="">All branches</option>${myL.map(l => `<option value="${esc(l.sn)}"${WORK.line === l.sn ? " selected" : ""}>${esc(l.sn)} (${l.gens} gen.)</option>`).join("")}</select></label>` : ""}
    </div>

    ${sec("How the family's work changed over time",
      "Each bar divides a generation or 50-year era into broad kinds of work. Tap any bar or sector below to see the relatives inside it.",
      chartSvg +
      `<div class="wlegend" role="group" aria-label="Filter by sector">${activeSectors.map(s => `<button type="button" data-sec="${s.id}" aria-pressed="${WORK.sector === s.id}"><i style="background:${s.color}"></i>${esc(s.label)}</button>`).join("")}</div>` +
      sliceHtml +
      (buckets.length ? table(["Period", ...activeSectors.map(s => s.short), "Total"], buckets.map(b => [b.label, ...activeSectors.map(s => b.counts[s.id] || 0), b.total])) : ""),
      `<div class="treeswitch" role="group" aria-label="Group by"><button type="button" class="${WORK.mode === "era" ? "on" : ""}" aria-pressed="${String(WORK.mode === "era")}" data-mode="era">By era</button><button type="button" class="${WORK.mode === "gen" ? "on" : ""}" aria-pressed="${String(WORK.mode === "gen")}" data-mode="gen">By generation</button></div>`)}

    <div class="cols2">
      ${sec("Trades handed down",
        "Parents and children in the same line who worked in the same sector.",
        `<ul class="chains">${sameChains.slice(0, 10).map(c => {
          const s = WORK_SECTOR_BY_ID[c.sector];
          return `<li><span class="nm" style="color:${s.color}">${esc(s.short)}, ${c.ch.length} generations:</span> ${c.ch.map(k => {
            const r = personPrimary.get(k);
            return `<a href="#/p/${k}">${esc(P[k].n)}</a> <span class="hint">(${esc(r.raw)}${r.yr && !r.est ? ", " + r.yr : ""})</span>`;
          }).join(" &rarr; ")}</li>`;
        }).join("") || "<li>No multi-generation trade chains found in this view.</li>"}</ul>`)}
      ${sec("Turning points",
        "Where a child moved into a different kind of work than their parent, often across emigration or industrialization.",
        `<ul class="chains">${pivotList.slice(0, 8).map(pv => {
          const f = WORK_SECTOR_BY_ID[pv.from], t = WORK_SECTOR_BY_ID[pv.to];
          const ex = pv.pairs.slice(0, 2).map(x => `<a href="#/p/${x.par}">${esc(P[x.par].n)}</a> (${esc(x.pRec.raw)}) &rarr; <a href="#/p/${x.child}">${esc(P[x.child].n)}</a> (${esc(x.cRec.raw)})`).join("; ");
          return `<li><span class="nm">${esc(f.short)} &rarr; ${esc(t.short)} (${pv.pairs.length}):</span> <span class="hint">${ex}</span></li>`;
        }).join("") || "<li>No cross-sector transitions found in this view.</li>"}</ul>`)}
    </div>

    ${valuations.length >= 2 || wagesRents.length ? sec("Recorded estates, farms & wages",
      "Real estate, personal property, and farm values recorded in US censuses (1850–1870, 1940) and tax rolls, shown in original historical dollars.",
      (valHtml || `<p class="sub">Fewer than two estate valuations match this filter.</p>`) +
      (wagesRents.length ? `<div class="wwages">${wagesRents.map(w => `<div class="wwage"><b>$${w.amt.toLocaleString()}</b> <span class="hint">${w.kind === "rent" ? "/ mo rent" : "annual wages"} (${w.yr})</span><br><a href="#/p/${w.k}">${esc(P[w.k].n)}</a>${w.extra ? ` <span class="hint">· ${esc(w.extra)}</span>` : ""}</div>`).join("")}</div>` : "")) : ""}

    ${ledgerAll.length || wPlats.length ? sec("Land, wills, tenure & titles",
      "Deeds, land patents, probate records, home ownership or tenancy, and European titles recorded in the tree.",
      (wPlats.length ? `<div class="wplats">
          <div class="wplatshead">
            <div><b>Surveyed frontier homesteads &amp; land plats (${wPlats.length})</b><span class="hint"> · Drawn to scale from original metes-and-bounds surveys and chains of title</span></div>
            <a class="btn ghost wplatall" href="#/plats">Explore all ${wPlats.length} on the map &rsaquo;</a>
          </div>
          <div class="wplatgrid">${wPlats.slice(0, 4).map(pl => {
            const acShort = pl.acres ? `${pl.acres} ${pl.unit === "ruthen" ? "Acker" : "acres"}` : (pl.acres_label || "");
            return `<a class="wplatcard" href="#/plats/${encodeURIComponent(pl.slug)}">
              ${surveyPlatSvg(pl, true)}
              <div>
                <div class="k">${esc(pl.span || pl.y || "")}${acShort ? ` · ${esc(acShort)}` : ""}</div>
                <b>${esc(pl.short || pl.title)}</b>
                <div class="hint">${esc(pl.creek || pl.region || "")}</div>
              </div>
            </a>`;
          }).join("")}</div>
        </div>` : "") +
      (Object.keys(tenureCounts).length ? `<div class="legendrow" style="margin:0 0 12px">${Object.entries(tenureCounts).map(([t, n]) => `<span class="wtag">${esc(t)}: ${n}</span>`).join("")}</div>` : "") +
      (ledgerAll.length ? `<div class="chips" role="group" aria-label="Kind of property record">
        <button type="button" data-led="" aria-pressed="${!WORK.ledger}">All (${ledgerAll.length})</button>
        ${[["land", "Land & property"], ["will", "Wills & probate"], ["tenure", "Home tenure"], ["title", "Titles & status"]].filter(([id]) => ledgerAll.some(l => l.kind === id)).map(([id, lab]) => `<button type="button" data-led="${id}" aria-pressed="${WORK.ledger === id}">${lab}</button>`).join("")}
      </div>
      <ul class="wledger">${ledgerFiltered.slice(0, WORK.ledgerN).map(l => {
        const ytxt = l.yr ? (l.yrEnd ? `${l.yr}–${l.yrEnd}` : l.estYr ? `~${l.yr}` : String(l.yr)) : "?";
        const plHit = (l.kind === "land" || l.kind === "will") ? personPlats(l.k)[0] : null;
        return `<li><div class="wrow"><span class="yr">${esc(ytxt)}</span><a href="#/p/${l.k}">${esc(P[l.k].n)}</a>${l.badges.map(b => `<span class="wtag">${esc(b)}</span>`).join("")}${plHit ? `<a class="wtag wplatlink" href="#/plats/${encodeURIComponent(plHit.slug)}">Survey plat &rsaquo;</a>` : ""}${l.pl ? `<span class="hint">${esc(l.pl)}</span>` : ""}</div>${l.summary ? `<div class="sum">${esc(l.summary)}</div>` : ""}</li>`;
      }).join("")}</ul>
      ${ledgerFiltered.length > WORK.ledgerN ? `<div class="morerow"><button type="button" class="btn ghost" id="wmoreled">Show more (${ledgerFiltered.length - WORK.ledgerN} left)</button></div>` : ""}` : "")) : ""}

    ${employers.length ? sec("Where they worked",
      "Named companies, railroads, churches, and workshops where relatives worked.",
      `<div class="wemp">${empShown.map(g => `<div class="wempcard"><h3>${esc(g.name)}</h3><div class="meta">${g.people.length} ${g.people.length === 1 ? "relative" : "relatives"}${g.minY ? ` · ${g.minY}${g.maxY && g.maxY !== g.minY ? "–" + g.maxY : ""}` : ""}</div><ul>${g.people.map(it => `<li><a href="#/p/${it.k}">${esc(P[it.k].n)}</a> <span class="hint">(${esc(it.raw)}${it.yr && !it.est ? ", " + it.yr : ""})</span></li>`).join("")}</ul></div>`).join("")}</div>` +
      (employers.length > 12 ? `<div class="morerow"><button type="button" class="btn ghost" id="wallemp">${WORK.empAll ? "Show fewer workplaces" : `Show all ${employers.length} workplaces`}</button></div>` : "")) : ""}

    ${glossHits.length ? sec("What old titles & trades meant",
      "Plain-English meanings for the historical German, French, Latin, and legal terms that appear in this branch.",
      `<dl class="wgloss">${glossHits.map(g => `<div class="wgitem"><dt>${esc(g.term)}</dt><dd>${esc(g.def)}</dd><div class="wgex">In the tree: ${g.people.slice(0, 4).map(k => `<a href="#/p/${k}">${esc(P[k].n)}</a>`).join(", ")}${g.people.length > 4 ? ` and ${g.people.length - 4} more` : ""}</div></div>`).join("")}</dl>`) : ""}

    ${browsePool.length ? sec("Browse all recorded occupations",
      `Search all ${browsePool.length} relatives with a recorded occupation by name, trade, place, or year.`,
      `<details class="wbrowse"${WORK.q ? " open" : ""}><summary>Open searchable occupation list</summary>
        <input id="wq" type="search" placeholder="Filter by name, job, or place" aria-label="Filter occupations" value="${esc(WORK.q)}">
        <p class="hint" id="wqcount"></p>
        <div class="wcards" id="wqlist"></div>
      </details>`) : ""}
  </div>`;

  // Wire interactions cleanly
  document.querySelectorAll(".work .hov").forEach(g => {
    g.addEventListener("pointerenter", ev => g.dataset.tip && tip(ev, g.dataset.tip));
    g.addEventListener("pointermove", ev => g.dataset.tip && tip(ev, g.dataset.tip));
    g.addEventListener("pointerleave", () => tip());
  });
  document.querySelectorAll(".work [data-reg]").forEach(b => b.addEventListener("click", () => { WORK.region = b.dataset.reg; WORK.pick = null; showWork(); }));
  $("#wbranch")?.addEventListener("change", e => { WORK.line = e.target.value; WORK.pick = null; WORK.ledgerN = 20; showWork(); });
  document.querySelectorAll(".work [data-mode]").forEach(b => b.addEventListener("click", () => { WORK.mode = b.dataset.mode; WORK.pick = null; showWork(); }));
  document.querySelectorAll(".work [data-bucket]").forEach(el => el.addEventListener("click", () => {
    WORK.pick = WORK.pick === el.dataset.bucket && (!el.dataset.sec || WORK.sector === el.dataset.sec) ? null : el.dataset.bucket;
    if (el.dataset.sec) WORK.sector = el.dataset.sec;
    showWork();
  }));
  document.querySelectorAll(".work [data-sec]").forEach(b => b.addEventListener("click", () => {
    WORK.sector = WORK.sector === b.dataset.sec ? "" : b.dataset.sec;
    showWork();
  }));
  $("#wclear")?.addEventListener("click", () => { WORK.pick = null; WORK.sector = ""; showWork(); });
  document.querySelectorAll(".work .wdot").forEach(c => c.addEventListener("click", () => { location.hash = "#/p/" + c.dataset.k; }));
  document.querySelectorAll(".work [data-led]").forEach(b => b.addEventListener("click", () => { WORK.ledger = b.dataset.led; WORK.ledgerN = 20; showWork(); }));
  $("#wmoreled")?.addEventListener("click", () => { WORK.ledgerN += 30; showWork(); });
  $("#wallemp")?.addEventListener("click", () => { WORK.empAll = !WORK.empAll; showWork(); });

  const drawBrowse = () => {
    const el = $("#wqlist"), cnt = $("#wqcount");
    if (!el) return;
    const words = fold(WORK.q).split(/\s+/).filter(Boolean);
    const hits = words.length
      ? browsePool.filter(x => words.every(w => fold(`${P[x.k].n} ${x.roles} ${x.pl} ${x.yr === 9999 ? "" : x.yr}`).includes(w)))
      : browsePool;
    cnt.textContent = words.length ? `${hits.length} matching ${hits.length === 1 ? "person" : "people"}.` : `Showing ${Math.min(hits.length, 48)} of ${hits.length}. Type to filter.`;
    el.innerHTML = hits.slice(0, 48).map(x => `<a class="wcard" href="#/p/${x.k}"><div class="nm">${esc(P[x.k].n)}</div><div class="meta">${esc(yearsOf(x.k))}${x.pl ? " · " + esc(x.pl) : ""}</div><div class="role">${esc(x.roles)}</div></a>`).join("");
  };
  drawBrowse();
  $("#wq")?.addEventListener("input", e => { WORK.q = e.target.value; drawBrowse(); });
}

// ---------- time machine & same age as you (#/years) ----------
function lifeWorkSwitchHtml(mode) {
  return `<div class="treeswitch lifeworkswitch" role="group" aria-label="Life and work views"><a href="#/work" class="${mode === "work" ? "on" : ""}">Work &amp; wealth</a><a href="#/years" class="${mode === "years" ? "on" : ""}">Time machine &amp; ages</a><a href="#/almanac" class="${mode === "almanac" ? "on" : ""}">Family almanac</a><a href="#/numbers" class="${mode === "numbers" ? "on" : ""}">Numbers &amp; patterns</a></div>`;
}

const TM = {
  mode: "year",
  year: null,
  age: null,
  scope: "anc",
  stage: "",
  ageScope: "near",
  ageKind: "",
  sort: "gen",
  q: "",
  limit: 48,
};

const TM_SPAN_TYPES = new Set(["Lived", "Occupation", "Education", "Title", "Property", "Military service", "Military Service"]);

function tmEventSpan(e) {
  if (!e || e.y == null) return null;
  const d = String(e.d || "");
  const before = /^before\b/i.test(d), after = /^after\b/i.test(d);
  const y1 = Math.floor(e.y);
  let y2 = y1;
  if (e.y2 != null && Math.floor(e.y2) > y1) {
    y2 = Math.floor(e.y2);
  } else if (TM_SPAN_TYPES.has(e.t)) {
    const m = /\bto\b.*?(\d{4})\b/i.exec(d);
    if (m && +m[1] > y1 && +m[1] - y1 <= 60) y2 = +m[1];
  }
  return {y1, y2, before, after};
}

function tmLifeBounds(k) {
  const p = P?.[k];
  if (!p || p.lv || !p.n) return null;
  const by = p.by || null, bq = p.bq || "";
  const evs = p.ev || [];
  const hasChr = by != null && evs.some(e => (e.t === "Christened" || e.t === "Baptized") && e.y != null && Math.abs(Math.floor(e.y) - by) <= 2);
  let firstLiving = null, lastLiving = null;
  const bump = (y1, y2) => {
    if (firstLiving === null || y1 < firstLiving) firstLiving = y1;
    if (lastLiving === null || y2 > lastLiving) lastLiving = y2;
  };
  for (const e of evs) {
    if (e.t === "Died" || e.t === "Buried" || e.t === "Probate") continue;
    const sp = tmEventSpan(e);
    if (sp && !sp.before) bump(sp.y1, sp.y2);
  }
  for (const f of (p.fams || [])) {
    const fam = F?.[f];
    if (!fam) continue;
    for (const e of (fam.ev || [])) {
      const sp = tmEventSpan(e);
      if (sp && !sp.before) bump(sp.y1, sp.y1);
    }
    for (const c of (fam.c || [])) {
      const cp = P?.[c];
      if (cp && cp.by && (cp.bq || "") !== "before ") {
        const cy = cp.by - (p.sx === "M" ? 1 : 0);
        if (lastLiving === null || cy > lastLiving) lastLiving = cy;
      }
    }
  }
  let startY = null, ageKnown = false, approxAge = false;
  if (by != null && (bq !== "before " || hasChr)) {
    startY = by;
    ageKnown = true;
    approxAge = bq === "about ";
  } else if (firstLiving !== null) {
    startY = firstLiving;
    ageKnown = false;
    approxAge = true;
  } else {
    return null;
  }
  const dy = p.dy || null, dy2 = p.dy2 || null, dq = p.dq || "";
  const buriEv = evs.find(e => e.t === "Buried" && e.y != null && !/^before\b/i.test(e.d || ""));
  const buriY = buriEv ? Math.floor(buriEv.y) : null;
  let endY = null, diedIn = null, approxDeath = false;
  if (dy != null && dy2 != null && dy2 > dy + 2) {
    endY = Math.max(dy2, lastLiving !== null ? lastLiving : dy);
    diedIn = null;
    approxDeath = true;
  } else if (dy != null && (dq === "" || dq === "about ")) {
    endY = dy;
    diedIn = dy;
    approxDeath = dq === "about ";
  } else if (dy != null && dq === "before " && buriY !== null && Math.abs(buriY - dy) <= 1) {
    endY = buriY;
    diedIn = buriY;
  } else if (dy != null && dq === "after ") {
    endY = Math.max(dy, lastLiving !== null ? lastLiving : startY);
  } else {
    endY = lastLiving !== null ? lastLiving : startY;
  }
  if (endY < startY) endY = startY;
  if (ageKnown && endY - startY > 110) return null;
  if (!ageKnown && endY - startY > 90) endY = startY + 90;
  return {startY, endY, by: ageKnown ? by : null, ageKnown, approxAge, diedIn, approxDeath};
}

function tmReaderAge() {
  if (!viewYou()) return null;
  const me = P?.[ME.anchor];
  if (!me || !me.by) return null;
  const a = new Date().getFullYear() - me.by;
  return a >= 1 && a <= 105 ? a : null;
}

function tmGenLabel(g) {
  if (!g || g < 1) return "Extended family";
  if (g === 1) return "Parents";
  if (g === 2) return "Grandparents";
  if (g === 3) return "Great-grandparents";
  return `${ord(g - 2)} great-grandparents`;
}

function tmBuildPool() {
  const roots = activeRoots(), rootSet = new Set(roots);
  const gen = {};
  for (const r of roots) {
    const m = upMap(r);
    for (const [k, d] of Object.entries(m)) {
      if (!rootSet.has(k) && (!(k in gen) || d < gen[k])) gen[k] = d;
    }
  }
  const ancKeys = Object.keys(gen).filter(k => known(k) && !P[k].lv);
  const fams = Object.keys(F || {}).filter(f => F[f].h in gen || F[f].w in gen || rootSet.has(F[f].h) || rootSet.has(F[f].w));
  const extSet = new Set([
    ...ancKeys,
    ...fams.flatMap(f => [F[f].h, F[f].w, ...(F[f].c || [])]).filter(k => k && !rootSet.has(k) && known(k) && !P[k].lv),
  ]);
  if (extSet.size === 0) {
    for (const k of Object.keys(P || {})) if (!rootSet.has(k) && known(k) && !P[k].lv) extSet.add(k);
  }
  const boundsMap = new Map();
  for (const k of extSet) {
    const b = tmLifeBounds(k);
    if (b) boundsMap.set(k, b);
  }
  const ancValid = ancKeys.filter(k => boundsMap.has(k));
  const extValid = [...extSet].filter(k => boundsMap.has(k));
  const useAll = TM.scope === "all" || ancValid.length < 3;
  const activeKeys = useAll ? extValid : ancValid;
  const items = activeKeys.map(k => {
    const g = k in gen ? gen[k] : (() => {
      const near = [...parentsOf(k), ...childrenOf(k), ...spousesOf(k)].filter(x => x in gen).map(x => gen[x]);
      return near.length ? Math.min(...near) : 99;
    })();
    return {k, g, isAnc: k in gen, b: boundsMap.get(k)};
  });
  return {items, boundsMap, ancCount: ancValid.length, extCount: extValid.length, useAll};
}

function tmSnapshotAtYear(k, yr, b, boundsMap, tol = 0) {
  const p = P[k], evs = p.ev || [];
  const age = b.ageKnown ? yr - b.by : null;
  const ageLabel = age === null ? "Age unrecorded" : age <= 0 ? (b.approxAge ? "Born about this year" : "Newborn") : `${b.approxAge ? "About age " : "Age "}${age}`;
  const events = [];
  const inWin = (y1, y2) => yr >= y1 - tol && yr <= y2 + tol;
  const birthShown = {done: false};
  const buriHit = evs.find(e => e.t === "Buried" && e.y != null && !/^before\b/i.test(e.d || "") && Math.abs(Math.floor(e.y) - yr) <= tol);

  for (const e of evs) {
    const sp = tmEventSpan(e);
    if (!sp) continue;
    if (e.t === "Born" || e.t === "Christened" || e.t === "Baptized") {
      if (!birthShown.done && tol === 0 && Math.abs(sp.y1 - yr) === 0 && !sp.before) {
        birthShown.done = true;
        const verb = e.t === "Born" ? "Born" : "Baptized";
        events.push({kind: "birth", y: sp.y1, text: `${verb}${e.d ? " " + e.d : ""}${e.pl ? " in " + e.pl : ""}`});
      }
      continue;
    }
    if (e.t === "Died" || e.t === "Buried") {
      if (e.t === "Died" && sp.after && Math.abs(sp.y1 - yr) <= tol) {
        events.push({kind: "civic", y: sp.y1, text: `Recorded alive (${e.d.replace(/^after\s+/i, "")})${e.pl ? " · " + e.pl : ""}`});
      } else if (b.diedIn !== null && Math.abs(b.diedIn - yr) <= tol) {
        if (e.t === "Died" && sp.before && buriHit) continue;
        if (e.t === "Buried" && events.some(x => x.kind === "death")) continue;
        if (!events.some(x => x.kind === "death")) {
          const when = e.t === "Buried" ? `buried ${e.d || b.diedIn}` : (e.d && !sp.before ? e.d : String(b.diedIn));
          events.push({kind: "death", y: b.diedIn, text: `Passed away (${when})${e.pl ? " · " + e.pl : ""}`});
        }
      }
      continue;
    }
    if (sp.before || !inWin(sp.y1, sp.y2)) continue;
    if (e.t === "Occupation" || e.t === "Title") {
      if (e.tx) events.push({kind: "work", y: sp.y1, text: `${e.t === "Title" ? "Status" : "Working as"}: ${e.tx}${e.pl ? " · " + e.pl : ""}${sp.y2 > sp.y1 ? ` (${sp.y1} to ${sp.y2})` : ""}`});
    } else if (e.t === "Education") {
      events.push({kind: "work", y: sp.y1, text: `Education: ${e.tx || e.pl || "recorded"}${e.d ? " (" + e.d + ")" : ""}`});
    } else if (e.t === "Immigrated" || e.t === "Emigrated") {
      events.push({kind: "move", y: sp.y1, text: `${e.t === "Emigrated" ? "Left" : "Arrived"}${e.pl ? " at " + e.pl : ""}${e.tx ? " (" + e.tx + ")" : ""}${e.d ? " · " + e.d : ""}`});
    } else if (e.t === "Naturalized") {
      events.push({kind: "move", y: sp.y1, text: `Naturalized${e.pl ? " in " + e.pl : ""}${e.d ? " (" + e.d + ")" : ""}`});
    } else if (/^Military/i.test(e.t)) {
      events.push({kind: "civic", y: sp.y1, text: `${e.t}${e.tx ? ": " + e.tx : ""}${e.pl ? " · " + e.pl : ""}${sp.y2 > sp.y1 ? ` (${sp.y1} to ${sp.y2})` : ""}`});
    } else if (e.t === "Lived") {
      if (e.pl || e.tx) events.push({kind: "civic", y: sp.y1, text: `Recorded at ${e.pl || e.tx}${sp.y2 > sp.y1 ? ` (${sp.y1} to ${sp.y2})` : e.d ? ` (${e.d})` : ""}`});
    } else if (e.t === "Will" || e.t === "Land grant" || e.t === "Property") {
      events.push({kind: "work", y: sp.y1, text: `${e.t}${e.tx ? ": " + e.tx : ""}${e.pl ? " · " + e.pl : ""}${e.d ? " (" + e.d + ")" : ""}`});
    } else if (e.tx || e.pl) {
      events.push({kind: "civic", y: sp.y1, text: `${e.t}${e.tx ? ": " + e.tx : ""}${e.pl ? " · " + e.pl : ""}`});
    }
  }

  let marriedSpouse = null, kidsBornByThen = 0;
  for (const f of (p.fams || [])) {
    const fam = F?.[f];
    if (!fam) continue;
    const sp = fam.h === k ? fam.w : fam.h;
    const spOk = sp && known(sp) && !P[sp].lv;
    for (const e of (fam.ev || [])) {
      const msp = tmEventSpan(e);
      if (!msp || msp.before) continue;
      if (Math.abs(msp.y1 - yr) <= tol) {
        if (e.t === "Married") {
          events.push({kind: "family", y: msp.y1, text: `Married${spOk ? " " + P[sp].n : ""}${e.d ? " (" + e.d + ")" : ""}${e.pl ? " · " + e.pl : ""}`});
        } else if (e.t === "Divorced") {
          events.push({kind: "family", y: msp.y1, text: `Divorced${spOk ? " " + P[sp].n : ""}${e.d ? " (" + e.d + ")" : ""}`});
        }
      }
      if (e.t === "Married" && msp.y1 <= yr && spOk) marriedSpouse = sp;
    }
    for (const c of (fam.c || [])) {
      const cp = P?.[c];
      if (!cp || cp.lv || !cp.n || !cp.by || (cp.bq || "") === "before ") continue;
      if (cp.by <= yr) kidsBornByThen++;
      if (Math.abs(cp.by - yr) <= tol) {
        const cPl = (cp.ev || []).find(ce => ce.t === "Born" || ce.t === "Christened" || ce.t === "Baptized")?.pl || "";
        events.push({kind: "family", y: cp.by, text: `${word(cp.sx, "Son", "Daughter", "Child")} ${cp.n} born (${cp.by})${cPl ? " · " + cPl : ""}`});
      }
    }
  }

  // Placed location at or nearest to yr
  const placed = [];
  for (const e of evs) {
    if (!e.pl || e.t === "Buried") continue;
    const sp = tmEventSpan(e);
    if (sp && !sp.before) placed.push({y1: sp.y1, y2: sp.y2, pl: e.pl, pk: e.pk || e.pl});
  }
  for (const f of (p.fams || [])) {
    const fam = F?.[f];
    if (!fam) continue;
    for (const e of (fam.ev || [])) {
      const sp = tmEventSpan(e);
      if (e.pl && sp && !sp.before) placed.push({y1: sp.y1, y2: sp.y1, pl: e.pl, pk: e.pk || e.pl});
    }
    for (const c of (fam.c || [])) {
      const cp = P?.[c];
      if (!cp || cp.lv || !cp.by || (cp.bq || "") === "before ") continue;
      const bEv = (cp.ev || []).find(ce => (ce.t === "Born" || ce.t === "Christened" || ce.t === "Baptized") && ce.pl);
      if (bEv) placed.push({y1: cp.by, y2: cp.by, pl: bEv.pl, pk: bEv.pk || bEv.pl});
    }
  }
  placed.sort((a, c) => a.y1 - c.y1);
  let loc = placed.find(x => yr >= x.y1 && yr <= x.y2) || null;
  let exactLoc = !!loc;
  if (!loc && placed.length) {
    const earlier = placed.filter(x => x.y1 <= yr);
    loc = earlier.length ? earlier[earlier.length - 1] : placed[0];
  }
  const cVar = (loc && regionKey(loc.pk)) || birthCountry(k);
  const isEur = loc && coords(loc.pk) ? isEurope(coords(loc.pk)) : (cVar !== "--c-1" && cVar !== "--c-un");

  // Context bits (ongoing occupation, marriage/widowhood, children count)
  const ctx = [];
  if (!events.some(x => x.kind === "work") && (age === null || age >= 16)) {
    const occs = evs.filter(e => (e.t === "Occupation" || e.t === "Title") && e.tx);
    if (occs.length) {
      const dated = occs.filter(e => e.y != null).sort((a, c) => a.y - c.y);
      const pick = [...dated].reverse().find(e => Math.floor(e.y) <= yr + 5) || dated[0] || occs[0];
      if (pick) ctx.push(pick.tx);
    }
  }
  if (marriedSpouse && !events.some(x => x.kind === "family" && x.text.startsWith("Married "))) {
    const spB = boundsMap?.get(marriedSpouse);
    if (spB && spB.diedIn !== null && spB.diedIn < yr) ctx.push(`Widowed (${P[marriedSpouse].n} died ${spB.diedIn})`);
    else ctx.push(`Married to ${P[marriedSpouse].n}`);
  }
  if (kidsBornByThen > 0) {
    ctx.push(`${kidsBornByThen} ${kidsBornByThen === 1 ? "child" : "children"} born by ${yr}`);
  }

  // Matching scan near yr
  const imgKey = (p.img || []).find(ik => IMG?.[ik]?.yr && Math.abs(IMG[ik].yr - yr) <= Math.max(1, tol)) || null;

  return {
    k,
    yr,
    age,
    ageLabel,
    approxAge: b.approxAge,
    loc: loc ? loc.pl : "",
    pk: loc ? loc.pk : "",
    exactLoc,
    cVar,
    isEur,
    events,
    ctx,
    imgKey,
  };
}

function tmHistoryForYear(yr, snaps) {
  if (!Array.isArray(H) || !H.length) return [];
  const aliveSet = new Set(snaps.map(s => s.k));
  const regs = new Set(["world"]);
  const pks = [];
  for (const s of snaps) {
    for (const r of (P[s.k]?.regions || [])) regs.add(r);
    if (s.pk) {
      pks.push(s.pk);
      for (const r of regionsOf(s.pk)) regs.add(r);
    }
  }
  return H.filter(h => {
    const hy2 = h.y2 || h.y;
    if (yr < h.y || yr > hy2) return false;
    if ((h.people || []).some(pk => aliveSet.has(pk))) return true;
    if (h.near) {
      const re = new RegExp(h.near);
      return pks.some(pk => re.test(pk));
    }
    return (h.regions || []).some(r => regs.has(r));
  });
}

function tmPresetYears(y0, y1, items) {
  const CANDIDATES = [
    [1635, "1635 · Early parishes"],
    [1700, "1700"],
    [1753, "1753 · Colonial frontier"],
    [1776, "1776 · Revolution"],
    [1815, "1815 · After Waterloo"],
    [1843, "1843 · Ship crossings"],
    [1860, "1860 · Civil War eve"],
    [1880, "1880"],
    [1900, "1900"],
    [1920, "1920"],
    [1944, "1944 · World War II"],
  ];
  const aliveAt = y => items.reduce((n, x) => n + (y >= x.b.startY && y <= x.b.endY ? 1 : 0), 0);
  const hits = CANDIDATES.filter(([y]) => y >= y0 && y <= y1 && aliveAt(y) >= 1);
  if (hits.length >= 3) return hits;
  const out = [];
  const step = Math.max(10, Math.round((y1 - y0) / 5 / 10) * 10);
  for (let y = Math.ceil(y0 / 10) * 10; y <= y1; y += step) {
    if (aliveAt(y) >= 1) out.push([y, String(y)]);
  }
  return out.slice(0, 8);
}

function tmYearSkylineSvg(y0, y1, items, curY) {
  const CW = Math.max(300, Math.min(1040, ($("#view")?.clientWidth || 960) - 76));
  const CH = 138, padL = 36, padR = 18, padT = 22, padB = 26;
  const plotW = CW - padL - padR, plotH = CH - padT - padB;
  const span = Math.max(10, y1 - y0);
  const step = span > 260 ? 4 : span > 120 ? 2 : 1;
  const samples = [];
  let maxN = 1;
  for (let y = y0; y <= y1; y += step) {
    let eur = 0, ame = 0;
    for (const it of items) {
      if (y < it.b.startY || y > it.b.endY) continue;
      const c = birthCountry(it.k);
      if (c === "--c-1") ame++;
      else eur++;
    }
    const tot = eur + ame;
    if (tot > maxN) maxN = tot;
    samples.push({y, eur, ame, tot});
  }
  if (!samples.length || samples[samples.length - 1].y < y1) {
    let eur = 0, ame = 0;
    for (const it of items) {
      if (y1 >= it.b.startY && y1 <= it.b.endY) {
        if (birthCountry(it.k) === "--c-1") ame++; else eur++;
      }
    }
    samples.push({y: y1, eur, ame, tot: eur + ame});
    if (eur + ame > maxN) maxN = eur + ame;
  }
  const sx = y => padL + ((y - y0) / span) * plotW;
  const sy = n => padT + plotH - (n / maxN) * plotH;
  const base = padT + plotH;
  const totPts = samples.map(s => `${sx(s.y).toFixed(1)},${sy(s.tot).toFixed(1)}`).join(" ");
  const eurPts = samples.map(s => `${sx(s.y).toFixed(1)},${sy(s.eur).toFixed(1)}`).join(" ");
  const totArea = `M${sx(samples[0].y).toFixed(1)},${base} L${totPts} L${sx(samples[samples.length - 1].y).toFixed(1)},${base} Z`;
  const eurArea = `M${sx(samples[0].y).toFixed(1)},${base} L${eurPts} L${sx(samples[samples.length - 1].y).toFixed(1)},${base} Z`;
  const tickStep = span > 320 ? 50 : span > 140 ? 25 : 10;
  const ticks = [];
  for (let y = Math.ceil(y0 / tickStep) * tickStep; y <= y1; y += tickStep) {
    const x = sx(y);
    if (x < padL + 14 || x > CW - padR - 14) continue;
    ticks.push(`<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${padT}" y2="${base}" stroke="var(--line)" stroke-dasharray="2 3"></line><text x="${x.toFixed(1)}" y="${CH - 6}" text-anchor="middle" class="tmchartax">${y}</text>`);
  }
  const yTicks = [0, Math.round(maxN / 2), maxN].filter((v, i, a) => a.indexOf(v) === i).map(v =>
    `<text x="${padL - 6}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end" class="tmchartax">${v}</text>`
  ).join("");
  const px = sx(Math.max(y0, Math.min(y1, curY)));
  return `<svg class="tmskyline" id="tmskyline" viewBox="0 0 ${CW} ${CH}" width="${CW}" height="${CH}" data-y0="${y0}" data-y1="${y1}" data-padl="${padL}" data-plotw="${plotW}" role="img" aria-label="Living relatives over time from ${y0} to ${y1}">
    <line x1="${padL}" x2="${CW - padR}" y1="${base}" y2="${base}" stroke="var(--line)"></line>
    ${ticks.join("")}
    ${yTicks}
    <path d="${totArea}" fill="var(--map-america)" fill-opacity=".28" stroke="var(--map-america)" stroke-width="1.5"></path>
    <path d="${eurArea}" fill="var(--map-europe)" fill-opacity=".34" stroke="var(--map-europe)" stroke-width="1.5"></path>
    <g id="tmplayhead" transform="translate(${px.toFixed(1)},0)">
      <line x1="0" x2="0" y1="${padT - 8}" y2="${base}" stroke="var(--accent)" stroke-width="2.5"></line>
      <circle cx="0" cy="${padT - 8}" r="5" fill="var(--accent)"></circle>
    </g>
  </svg>`;
}

function tmAgeCurveSvg(maxAge, ageItems, curAge) {
  const CW = Math.max(300, Math.min(1040, ($("#view")?.clientWidth || 960) - 76));
  const CH = 132, padL = 36, padR = 18, padT = 20, padB = 26;
  const plotW = CW - padL - padR, plotH = CH - padT - padB, base = padT + plotH;
  const counts = [];
  let maxN = 1;
  for (let a = 0; a <= maxAge; a += 1) {
    let n = 0;
    for (const it of ageItems) if (it.b.endY - it.b.by >= a) n++;
    if (n > maxN) maxN = n;
    counts.push({a, n});
  }
  const sx = a => padL + (a / Math.max(1, maxAge)) * plotW;
  const sy = n => padT + plotH - (n / maxN) * plotH;
  const pts = counts.map(c => `${sx(c.a).toFixed(1)},${sy(c.n).toFixed(1)}`).join(" ");
  const area = `M${sx(0).toFixed(1)},${base} L${pts} L${sx(maxAge).toFixed(1)},${base} Z`;
  const ticks = [0, 18, 25, 35, 50, 65, 77, 90].filter(a => a <= maxAge).map(a => {
    const x = sx(a);
    return `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${padT}" y2="${base}" stroke="var(--line)" stroke-dasharray="2 3"></line><text x="${x.toFixed(1)}" y="${CH - 6}" text-anchor="middle" class="tmchartax">${a}</text>`;
  }).join("");
  const yTicks = [0, Math.round(maxN / 2), maxN].filter((v, i, arr) => arr.indexOf(v) === i).map(v =>
    `<text x="${padL - 6}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end" class="tmchartax">${v}</text>`
  ).join("");
  const px = sx(Math.max(1, Math.min(maxAge, curAge)));
  return `<svg class="tmskyline" id="tmskyline" viewBox="0 0 ${CW} ${CH}" width="${CW}" height="${CH}" data-y0="1" data-y1="${maxAge}" data-padl="${padL}" data-plotw="${plotW}" role="img" aria-label="Ancestors known to reach each age up to ${maxAge}">
    <line x1="${padL}" x2="${CW - padR}" y1="${base}" y2="${base}" stroke="var(--line)"></line>
    ${ticks}
    ${yTicks}
    <path d="${area}" fill="var(--map-europe)" fill-opacity=".26" stroke="var(--map-europe)" stroke-width="1.8"></path>
    <g id="tmplayhead" transform="translate(${px.toFixed(1)},0)">
      <line x1="0" x2="0" y1="${padT - 6}" y2="${base}" stroke="var(--accent)" stroke-width="2.5"></line>
      <circle cx="0" cy="${padT - 6}" r="5" fill="var(--accent)"></circle>
    </g>
  </svg>`;
}

function tmCardHtml(s, it, mode, targetAge) {
  const p = P[s.k], rel = relLabel(s.k);
  const badgeTxt = mode === "age"
    ? `In ${s.yr} · ${s.approxAge ? "about age " : "age "}${targetAge}`
    : s.ageLabel;
  const kindDot = {birth: "var(--ev-green)", family: "var(--w-crafts)", move: "var(--ev-blue)", work: "var(--w-labor)", civic: "var(--ev-purple)", death: "var(--muted)"};
  const evHtml = s.events.length
    ? `<ul class="tmevs">${s.events.slice(0, 4).map(ev => `<li><i style="background:${kindDot[ev.kind] || "var(--accent)"}"></i><span>${esc(ev.text)}</span></li>`).join("")}</ul>`
    : "";
  const ctxLine = s.ctx.length ? `<div class="tmctx">${esc(s.ctx.join(" · "))}</div>` : "";
  const imgBtn = s.imgKey && IMG[s.imgKey]
    ? `<button type="button" class="tmrecbtn" data-img="${esc(s.imgKey)}"><img loading="lazy" src="${esc(IMG[s.imgKey].th)}" alt=""><span>${esc(IMG[s.imgKey].title || `Record (${IMG[s.imgKey].yr || s.yr})`)}</span></button>`
    : "";
  const badgeHtml = mode === "age"
    ? `<button type="button" class="tmagebadge tmjump" data-tmjump="year:${s.yr}" title="See everyone in the family alive in ${s.yr}">${esc(badgeTxt)} &rsaquo;</button>`
    : (s.age !== null && s.age >= 1 && s.age <= 100
        ? `<button type="button" class="tmagebadge tmjump" data-tmjump="age:${s.age}" title="See ancestors at age ${s.age}">${esc(badgeTxt)} &rsaquo;</button>`
        : `<span class="tmagebadge">${esc(badgeTxt)}</span>`);
  return `<article class="tmcard${s.events.length ? " has-ev" : ""}">
    <div class="tmcardtop">
      <div>
        <a class="tmnm" href="#/p/${s.k}">${esc(p.n)}</a>
        <div class="tmrel">${esc(yearsOf(s.k))}${rel ? " · " + esc(rel) : ""}</div>
      </div>
      ${badgeHtml}
    </div>
    ${s.loc ? `<div class="tmwhere"><i style="background:var(${s.cVar})"></i><span>${esc(s.loc)}${s.exactLoc ? "" : " (nearest recorded place)"}</span></div>` : ""}
    ${evHtml}
    ${ctxLine}
    ${imgBtn}
  </article>`;
}

function showYears(opts = {}) {
  current = "years"; stop();
  if (opts.mode) TM.mode = opts.mode;
  const pool = tmBuildPool();
  const {items, boundsMap, ancCount, extCount, useAll} = pool;
  const whose = esc(sideWhosePlain());

  if (!items.length) {
    $("#view").innerHTML = `<div class="work tmview">
      <div class="lwbar">${lifeWorkSwitchHtml("years")}${sideSwitchHtml()}</div>
      <h1>Time machine &amp; ages</h1>
      <p class="sub">No non-living relatives with dated records are available in this view yet.</p>
    </div>`;
    return;
  }

  const yMin = Math.floor(Math.min(...items.map(x => x.b.startY)) / 5) * 5;
  const yMax = Math.min(new Date().getFullYear(), Math.max(...items.map(x => x.b.endY)));
  const ageItems = items.filter(x => x.b.ageKnown);
  const maxAge = Math.min(100, Math.max(80, ...ageItems.map(x => x.b.endY - x.b.by)));
  const myAge = tmReaderAge();
  const si = sideInfo();
  const spAge = (() => {
    const spBy = si?.sp && P?.[si.sp]?.by;
    if (!spBy) return null;
    const a = new Date().getFullYear() - spBy;
    return a >= 1 && a <= 105 ? a : null;
  })();
  const prefAge = SIDE === "spouse" ? (spAge || myAge) : myAge;

  if (TM.mode === "year") {
    if (opts.val != null && !isNaN(opts.val)) TM.year = Math.max(yMin, Math.min(yMax, Math.round(opts.val)));
    else if (TM.year === null || TM.year < yMin || TM.year > yMax) {
      TM.year = (1880 >= yMin && 1880 <= yMax) ? 1880 : Math.round(yMin + (yMax - yMin) * 0.68);
    }
  } else {
    if (opts.val != null && !isNaN(opts.val)) TM.age = Math.max(1, Math.min(maxAge, Math.round(opts.val)));
    else if (TM.age === null) TM.age = prefAge || 30;
    TM.age = Math.max(1, Math.min(maxAge, TM.age));
  }
  if (opts.syncUrl) {
    const target = TM.mode === "year" ? `#/years/${TM.year}` : `#/years/age/${TM.age}`;
    if (location.hash !== target) history.replaceState(null, "", target);
  }

  const presets = TM.mode === "year"
    ? tmPresetYears(yMin, yMax, items)
    : (() => {
        const base = [[18, "Age 18"], [25, "Age 25"], [35, "Age 35"], [50, "Age 50"], [65, "Age 65"], [77, "Age 77"], [85, "Age 85"]].filter(([a]) => a <= maxAge);
        const personal = [];
        if (SIDE !== "spouse" && myAge && myAge <= maxAge) personal.push([myAge, `Your age (${myAge})`]);
        if ((SIDE === "spouse" || SIDE === "both") && spAge && spAge <= maxAge) {
          if (!personal.some(([a]) => a === spAge)) personal.push([spAge, `${si.spName}'s age (${spAge})`]);
        }
        for (const [pa, plab] of personal.reverse()) {
          const idx = base.findIndex(([a]) => a === pa);
          if (idx >= 0) base[idx] = [pa, plab];
          else base.unshift([pa, plab]);
        }
        return base;
      })();

  const curVal = TM.mode === "year" ? TM.year : TM.age;
  const minVal = TM.mode === "year" ? yMin : 1;
  const maxVal = TM.mode === "year" ? yMax : maxAge;
  const chartSvg = TM.mode === "year"
    ? tmYearSkylineSvg(yMin, yMax, items, curVal)
    : tmAgeCurveSvg(maxAge, ageItems, curVal);

  $("#view").innerHTML = `<div class="work tmview">
    <div class="lwbar">${lifeWorkSwitchHtml("years")}${sideSwitchHtml()}</div>
    <div class="tmhero">
      <div>
        <h1>${TM.mode === "year" ? "Year in the family" : "Same age as you"}</h1>
        <p class="sub">${TM.mode === "year"
          ? `Slide to any year between ${yMin} and ${yMax} to see who in ${whose} family was alive, how old they were, where they lived, and what was happening around them. Living relatives are left out.`
          : `Choose an age to see what ${whose} ancestors were doing when they were that old, across the centuries. Living relatives are left out.`}</p>
      </div>
      <div class="treeswitch tmmode" role="group" aria-label="Time machine mode">
        <button type="button" data-tmmode="year" class="${TM.mode === "year" ? "on" : ""}">Year in the family</button>
        <button type="button" data-tmmode="age" class="${TM.mode === "age" ? "on" : ""}">Same age as you</button>
      </div>
    </div>

    <section class="chart tmscrubber" aria-label="${TM.mode === "year" ? "Choose a year" : "Choose an age"}">
      <div class="tmscrubtop">
        <div class="tmdial">
          <button type="button" class="btn ghost tmstep" data-step="${TM.mode === "year" ? -10 : -5}" aria-label="${TM.mode === "year" ? "Back 10 years" : "Back 5 years"}">${TM.mode === "year" ? "&minus;10" : "&minus;5"}</button>
          <button type="button" class="btn ghost tmstep" data-step="-1" aria-label="Decrease by 1">&minus;1</button>
          <label class="tmnumwrap">
            <span class="tmnumpre">${TM.mode === "year" ? "Year" : "Age"}</span>
            <input id="tmnum" type="number" min="${minVal}" max="${maxVal}" value="${curVal}" aria-label="${TM.mode === "year" ? "Selected year" : "Selected age"}">
          </label>
          <button type="button" class="btn ghost tmstep" data-step="1" aria-label="Increase by 1">+1</button>
          <button type="button" class="btn ghost tmstep" data-step="${TM.mode === "year" ? 10 : 5}" aria-label="${TM.mode === "year" ? "Forward 10 years" : "Forward 5 years"}">${TM.mode === "year" ? "+10" : "+5"}</button>
        </div>
        ${ancCount >= 3 && extCount > ancCount ? `<div class="treeswitch tmscope" role="group" aria-label="Family scope">
          <button type="button" data-tmscope="anc" class="${!useAll ? "on" : ""}">Direct ancestors (${ancCount})</button>
          <button type="button" data-tmscope="all" class="${useAll ? "on" : ""}">With aunts, uncles &amp; cousins (${extCount})</button>
        </div>` : ""}
      </div>
      <div class="tmsliderrow">
        <span>${minVal}</span>
        <input id="tmslider" type="range" min="${minVal}" max="${maxVal}" value="${curVal}" aria-label="${TM.mode === "year" ? "Year slider" : "Age slider"}">
        <span>${maxVal}</span>
      </div>
      ${chartSvg}
      <div class="tmchartkey">
        ${TM.mode === "year"
          ? `<span><i style="background:var(--map-europe)"></i>Born in Europe</span><span><i style="background:var(--map-america)"></i>Born in America</span><span class="hint">Tap or drag the chart or slider to move through time.</span>`
          : `<span><i style="background:var(--map-europe)"></i>Ancestors known to reach each age</span><span class="hint">Tap an age preset below or slide to any age from 1 to ${maxAge}.</span>`}
      </div>
      <div class="chips tmpresets" role="group" aria-label="${TM.mode === "year" ? "Notable years" : "Milestone ages"}">
        ${presets.map(([v, lab]) => `<button type="button" data-tmpreset="${v}" aria-pressed="${v === curVal}">${esc(lab)}</button>`).join("")}
      </div>
    </section>

    <div id="tmresults"></div>
  </div>`;

  const syncPlayhead = val => {
    const svg = $("#tmskyline"), ph = $("#tmplayhead");
    if (!svg || !ph) return;
    const a0 = +svg.dataset.y0, a1 = +svg.dataset.y1, padL = +svg.dataset.padl, plotW = +svg.dataset.plotw;
    const x = padL + ((val - a0) / Math.max(1, a1 - a0)) * plotW;
    ph.setAttribute("transform", `translate(${x.toFixed(1)},0)`);
  };

  const syncHash = () => {
    const target = TM.mode === "year" ? `#/years/${TM.year}` : `#/years/age/${TM.age}`;
    if (location.hash !== target) history.replaceState(null, "", target);
  };

  const renderBody = () => {
    const box = $("#tmresults");
    if (!box) return;
    if (TM.mode === "year") {
      const yr = TM.year;
      const alive = items
        .filter(it => yr >= it.b.startY && yr <= it.b.endY)
        .map(it => ({it, s: tmSnapshotAtYear(it.k, yr, it.b, boundsMap, 0)}));
      const hist = tmHistoryForYear(yr, alive.map(x => x.s));
      const withAge = alive.filter(x => x.s.age !== null);
      const youngest = withAge.length ? withAge.reduce((a, c) => c.s.age < a.s.age ? c : a) : null;
      const oldest = withAge.length ? withAge.reduce((a, c) => c.s.age > a.s.age ? c : a) : null;
      const gensSet = new Set(alive.filter(x => x.it.isAnc).map(x => x.it.g));
      const eurCount = alive.filter(x => x.s.isEur).length, ameCount = alive.length - eurCount;
      const recInYr = alive.filter(x => x.s.events.length > 0);

      const stageCounts = {
        recorded: recInYr.length,
        child: alive.filter(x => x.s.age !== null && x.s.age < 18).length,
        young: alive.filter(x => x.s.age !== null && x.s.age >= 18 && x.s.age < 35).length,
        mid: alive.filter(x => x.s.age !== null && x.s.age >= 35 && x.s.age < 60).length,
        elder: alive.filter(x => x.s.age !== null && x.s.age >= 60).length,
      };
      if (TM.stage && !stageCounts[TM.stage]) TM.stage = "";

      const words = fold(TM.q).split(/\s+/).filter(Boolean);
      const filtered = alive.filter(({s}) => {
        if (TM.stage === "recorded" && !s.events.length) return false;
        if (TM.stage === "child" && !(s.age !== null && s.age < 18)) return false;
        if (TM.stage === "young" && !(s.age !== null && s.age >= 18 && s.age < 35)) return false;
        if (TM.stage === "mid" && !(s.age !== null && s.age >= 35 && s.age < 60)) return false;
        if (TM.stage === "elder" && !(s.age !== null && s.age >= 60)) return false;
        if (words.length) {
          const blob = fold([P[s.k].n, s.loc, ...s.events.map(e => e.text), ...s.ctx].join(" "));
          if (!words.every(w => blob.includes(w))) return false;
        }
        return true;
      });

      filtered.sort((a, c) => {
        if (TM.sort === "old") return (c.s.age ?? -1) - (a.s.age ?? -1) || a.it.g - c.it.g || P[a.s.k].n.localeCompare(P[c.s.k].n);
        if (TM.sort === "young") return (a.s.age ?? 999) - (c.s.age ?? 999) || a.it.g - c.it.g || P[a.s.k].n.localeCompare(P[c.s.k].n);
        return a.it.g - c.it.g || (c.s.events.length - a.s.events.length) || (c.s.age ?? -1) - (a.s.age ?? -1) || P[a.s.k].n.localeCompare(P[c.s.k].n);
      });

      const shown = filtered.slice(0, TM.limit);
      let cardsHtml = "";
      if (!filtered.length) {
        cardsHtml = `<div class="cuempty"><p>No matching relatives for ${yr}${TM.stage || TM.q ? " under the current filter" : ""}.</p>${TM.stage || TM.q ? `<button type="button" class="btn ghost" id="tmresetf">Clear filters</button>` : ""}</div>`;
      } else if (TM.sort === "gen") {
        const groups = new Map();
        for (const row of shown) {
          const gk = row.it.isAnc ? row.it.g : 99;
          if (!groups.has(gk)) groups.set(gk, []);
          groups.get(gk).push(row);
        }
        cardsHtml = [...groups.entries()].map(([g, rows]) => `<section class="tmgen">
          <h3 class="tmgenhead">${esc(g === 99 ? "Aunts, uncles, cousins & spouses" : tmGenLabel(g))} <span>(${rows.length})</span></h3>
          <div class="tmgrid">${rows.map(r => tmCardHtml(r.s, r.it, "year", null)).join("")}</div>
        </section>`).join("");
      } else {
        cardsHtml = `<div class="tmgrid">${shown.map(r => tmCardHtml(r.s, r.it, "year", null)).join("")}</div>`;
      }

      const yearHighlights = recInYr
        .flatMap(({s}) => s.events.map(ev => ({k: s.k, n: P[s.k].n, ageLabel: s.ageLabel, ...ev})))
        .slice(0, 10);

      box.innerHTML = `
        <div class="tiles tmtiles">
          <div class="tile"><b>${alive.length}</b><span>${useAll ? "relatives" : "direct ancestors"} known alive in ${yr}${gensSet.size ? ` (${gensSet.size} ${gensSet.size === 1 ? "generation" : "generations"})` : ""}</span></div>
          <div class="tile"><b>${youngest && oldest ? `${youngest.s.age === 0 ? "Newborn" : youngest.s.age} to ${oldest.s.age}` : "–"}</b><span>${oldest ? `oldest: ${esc(P[oldest.s.k].n)}` : "age range in " + yr}</span></div>
          <div class="tile"><b>${ameCount && eurCount ? `${ameCount} US · ${eurCount} Europe` : ameCount ? `${ameCount} in America` : `${eurCount} in Europe`}</b><span>where they were born or living</span></div>
          <div class="tile"><b>${recInYr.length}</b><span>with a dated event or census in ${yr}</span></div>
        </div>

        ${yearHighlights.length || hist.length ? `<div class="cols2 tmhapwrap">
          ${yearHighlights.length ? `<section class="chart tmhap"><h2>Happening in the family in ${yr}</h2>
            <ul class="tmhaplist">${yearHighlights.map(x => `<li><a href="#/p/${x.k}"><b>${esc(x.n)}</b></a> <span class="hint">(${esc(x.ageLabel)})</span>: ${esc(x.text)}</li>`).join("")}</ul>
          </section>` : ""}
          ${hist.length ? `<section class="chart tmhap tmhaphist"><h2>In the wider world in ${yr}</h2>
            <ul class="tmhaplist">${hist.slice(0, 5).map(h => `<li><b>${esc(h.title)}</b> <span class="hint">(${h.y}${h.y2 ? " to " + h.y2 : ""})</span>${h.text ? `<div class="tmhisttxt">${esc(h.text)}</div>` : ""}</li>`).join("")}</ul>
          </section>` : ""}
        </div>` : ""}

        <div class="tmfilterbar">
          <div class="chips" role="group" aria-label="Filter by life stage">
            <button type="button" data-tmstage="" aria-pressed="${!TM.stage}">All living (${alive.length})</button>
            ${stageCounts.recorded ? `<button type="button" data-tmstage="recorded" aria-pressed="${TM.stage === "recorded"}">Recorded in ${yr} (${stageCounts.recorded})</button>` : ""}
            ${stageCounts.child ? `<button type="button" data-tmstage="child" aria-pressed="${TM.stage === "child"}">Under 18 (${stageCounts.child})</button>` : ""}
            ${stageCounts.young ? `<button type="button" data-tmstage="young" aria-pressed="${TM.stage === "young"}">Ages 18 to 34 (${stageCounts.young})</button>` : ""}
            ${stageCounts.mid ? `<button type="button" data-tmstage="mid" aria-pressed="${TM.stage === "mid"}">Ages 35 to 59 (${stageCounts.mid})</button>` : ""}
            ${stageCounts.elder ? `<button type="button" data-tmstage="elder" aria-pressed="${TM.stage === "elder"}">Ages 60+ (${stageCounts.elder})</button>` : ""}
          </div>
          <div class="tmfilterright">
            <input id="tmq" class="cusearch tmsearch" type="search" placeholder="Filter by name, town, or trade" aria-label="Filter relatives" value="${esc(TM.q)}">
            <label class="kindepth">Sort <select id="tmsort">
              <option value="gen"${TM.sort === "gen" ? " selected" : ""}>By generation</option>
              <option value="old"${TM.sort === "old" ? " selected" : ""}>Oldest first</option>
              <option value="young"${TM.sort === "young" ? " selected" : ""}>Youngest first</option>
            </select></label>
          </div>
        </div>

        ${cardsHtml}
        ${filtered.length > TM.limit ? `<div class="morerow"><button type="button" class="btn ghost" id="tmmore">Show more (${filtered.length - TM.limit} remaining)</button></div>` : ""}
      `;
    } else {
      // "Same age as you" mode
      const age = TM.age;
      const tol = TM.ageScope === "exact" ? 0 : 1;
      const reached = ageItems
        .filter(it => it.b.endY - it.b.by >= age)
        .map(it => {
          const yr = it.b.by + age;
          return {it, s: tmSnapshotAtYear(it.k, yr, it.b, boundsMap, tol)};
        });

      const exactCount = reached.filter(({it, s}) => {
        const s0 = tol === 0 ? s : tmSnapshotAtYear(it.k, it.b.by + age, it.b, boundsMap, 0);
        return s0.events.length > 0;
      }).length;
      const nearCount = reached.filter(({it, s}) => {
        const s1 = tol === 1 ? s : tmSnapshotAtYear(it.k, it.b.by + age, it.b, boundsMap, 1);
        return s1.events.length > 0;
      }).length;

      // Auto-widen if exact/near has 0 entries on a small tree
      let effScope = TM.ageScope;
      if (effScope === "exact" && exactCount === 0) effScope = nearCount > 0 ? "near" : "reached";
      if (effScope === "near" && nearCount === 0) effScope = "reached";

      const scopedBase = reached.map(({it}) => ({
        it,
        s: tmSnapshotAtYear(it.k, it.b.by + age, it.b, boundsMap, effScope === "exact" ? 0 : 1),
      })).filter(({s}) => effScope === "reached" ? true : s.events.length > 0);

      const kindCounts = {
        family: scopedBase.filter(x => x.s.events.some(e => e.kind === "family")).length,
        move: scopedBase.filter(x => x.s.events.some(e => e.kind === "move")).length,
        work: scopedBase.filter(x => x.s.events.some(e => e.kind === "work")).length,
        civic: scopedBase.filter(x => x.s.events.some(e => e.kind === "civic" || e.kind === "death")).length,
      };
      if (TM.ageKind && !kindCounts[TM.ageKind]) TM.ageKind = "";

      const words = fold(TM.q).split(/\s+/).filter(Boolean);
      const filtered = scopedBase.filter(({s}) => {
        if (TM.ageKind === "family" && !s.events.some(e => e.kind === "family")) return false;
        if (TM.ageKind === "move" && !s.events.some(e => e.kind === "move")) return false;
        if (TM.ageKind === "work" && !s.events.some(e => e.kind === "work")) return false;
        if (TM.ageKind === "civic" && !s.events.some(e => e.kind === "civic" || e.kind === "death")) return false;
        if (words.length) {
          const blob = fold([P[s.k].n, s.loc, String(s.yr), ...s.events.map(e => e.text), ...s.ctx].join(" "));
          if (!words.every(w => blob.includes(w))) return false;
        }
        return true;
      });

      filtered.sort((a, c) => {
        if (TM.sort === "chrono") return a.s.yr - c.s.yr || a.it.g - c.it.g;
        if (TM.sort === "recent") return c.s.yr - a.s.yr || a.it.g - c.it.g;
        return (c.s.events.length > 0 ? 1 : 0) - (a.s.events.length > 0 ? 1 : 0) || a.it.g - c.it.g || c.s.yr - a.s.yr || P[a.s.k].n.localeCompare(P[c.s.k].n);
      });

      const marriedByAge = reached.filter(({s}) => s.ctx.some(c => c.startsWith("Married to ") || c.startsWith("Widowed")) || s.events.some(e => e.text.startsWith("Married"))).length;
      const marriedPct = reached.length ? Math.round((marriedByAge / reached.length) * 100) : 0;
      const minTurnYr = reached.length ? Math.min(...reached.map(x => x.s.yr)) : null;
      const maxTurnYr = reached.length ? Math.max(...reached.map(x => x.s.yr)) : null;

      const shown = filtered.slice(0, TM.limit);
      const cardsHtml = shown.length
        ? `<div class="tmgrid">${shown.map(r => tmCardHtml(r.s, r.it, "age", age)).join("")}</div>`
        : `<div class="cuempty"><p>No matching relatives at age ${age}${TM.ageKind || TM.q ? " under the current filter" : ""}.</p>${TM.ageKind || TM.q ? `<button type="button" class="btn ghost" id="tmresetf">Clear filters</button>` : ""}</div>`;

      box.innerHTML = `
        <div class="tiles tmtiles">
          <div class="tile"><b>${reached.length}</b><span>${useAll ? "relatives" : "direct ancestors"} known to have reached age ${age}</span></div>
          <div class="tile"><b>${nearCount}</b><span>documented in a record around age ${age} (${exactCount} in that exact year)</span></div>
          <div class="tile"><b>${reached.length ? marriedPct + "%" : "–"}</b><span>married or widowed by age ${age} (in recorded marriages)</span></div>
          <div class="tile"><b>${minTurnYr && maxTurnYr ? `${minTurnYr} to ${maxTurnYr}` : "–"}</b><span>years when they turned ${age}</span></div>
        </div>

        <div class="tmfilterbar">
          <div class="chips" role="group" aria-label="Filter age matches">
            ${exactCount ? `<button type="button" data-tmagescope="exact" aria-pressed="${effScope === "exact"}">Exact age ${age} (${exactCount})</button>` : ""}
            ${nearCount ? `<button type="button" data-tmagescope="near" aria-pressed="${effScope === "near"}">Around age ${age}, &plusmn;1 yr (${nearCount})</button>` : ""}
            <button type="button" data-tmagescope="reached" aria-pressed="${effScope === "reached"}">All who reached ${age} (${reached.length})</button>
          </div>
          <div class="tmfilterright">
            <input id="tmq" class="cusearch tmsearch" type="search" placeholder="Filter by name, town, or trade" aria-label="Filter relatives" value="${esc(TM.q)}">
            <label class="kindepth">Sort <select id="tmsort">
              <option value="gen"${TM.sort === "gen" ? " selected" : ""}>Closest generation first</option>
              <option value="recent"${TM.sort === "recent" ? " selected" : ""}>Most recent century first</option>
              <option value="chrono"${TM.sort === "chrono" ? " selected" : ""}>Earliest century first</option>
            </select></label>
          </div>
        </div>

        ${(kindCounts.family || kindCounts.move || kindCounts.work || kindCounts.civic) ? `<div class="chips tmkindchips" role="group" aria-label="Filter by kind of milestone">
          <button type="button" data-tmkind="" aria-pressed="${!TM.ageKind}">All milestones (${scopedBase.length})</button>
          ${kindCounts.family ? `<button type="button" data-tmkind="family" aria-pressed="${TM.ageKind === "family"}">Marriages &amp; children (${kindCounts.family})</button>` : ""}
          ${kindCounts.work ? `<button type="button" data-tmkind="work" aria-pressed="${TM.ageKind === "work"}">Work, school &amp; wills (${kindCounts.work})</button>` : ""}
          ${kindCounts.move ? `<button type="button" data-tmkind="move" aria-pressed="${TM.ageKind === "move"}">Ocean crossings &amp; citizenship (${kindCounts.move})</button>` : ""}
          ${kindCounts.civic ? `<button type="button" data-tmkind="civic" aria-pressed="${TM.ageKind === "civic"}">Census &amp; military (${kindCounts.civic})</button>` : ""}
        </div>` : ""}

        ${cardsHtml}
        ${filtered.length > TM.limit ? `<div class="morerow"><button type="button" class="btn ghost" id="tmmore">Show more (${filtered.length - TM.limit} remaining)</button></div>` : ""}
      `;
    }

    // Wire dynamic controls inside #tmresults
    box.querySelectorAll("[data-tmjump]").forEach(b => b.addEventListener("click", () => {
      const [m, v] = (b.dataset.tmjump || "").split(":");
      if (m === "year" && v) {
        TM.mode = "year"; TM.year = +v; TM.stage = ""; TM.limit = 48;
        showYears({keepState: true}); syncHash();
      } else if (m === "age" && v) {
        TM.mode = "age"; TM.age = +v; TM.ageKind = ""; TM.limit = 48;
        showYears({keepState: true}); syncHash();
      }
    }));
    box.querySelectorAll("[data-tmstage]").forEach(b => b.addEventListener("click", () => {
      TM.stage = b.dataset.tmstage;
      TM.limit = 48;
      renderBody();
    }));
    box.querySelectorAll("[data-tmagescope]").forEach(b => b.addEventListener("click", () => {
      TM.ageScope = b.dataset.tmagescope;
      TM.limit = 48;
      renderBody();
    }));
    box.querySelectorAll("[data-tmkind]").forEach(b => b.addEventListener("click", () => {
      TM.ageKind = b.dataset.tmkind === TM.ageKind ? "" : b.dataset.tmkind;
      TM.limit = 48;
      renderBody();
    }));
    $("#tmsort", box)?.addEventListener("change", e => {
      TM.sort = e.target.value;
      renderBody();
    });
    $("#tmq", box)?.addEventListener("input", e => {
      const pos = e.target.selectionStart;
      TM.q = e.target.value;
      TM.limit = 48;
      renderBody();
      const nq = $("#tmq", box);
      if (nq) { nq.focus(); try { nq.setSelectionRange(pos, pos); } catch (_) { /* ignore */ } }
    });
    $("#tmresetf", box)?.addEventListener("click", () => {
      TM.stage = "";
      TM.ageKind = "";
      TM.q = "";
      TM.limit = 48;
      renderBody();
    });
    $("#tmmore", box)?.addEventListener("click", () => {
      TM.limit += 48;
      renderBody();
    });
  };

  const setVal = (raw, commitHash) => {
    const v = Math.max(minVal, Math.min(maxVal, Math.round(raw)));
    if (TM.mode === "year") TM.year = v;
    else TM.age = v;
    const sl = $("#tmslider"), nm = $("#tmnum");
    if (sl && +sl.value !== v) sl.value = String(v);
    if (nm && document.activeElement !== nm) nm.value = String(v);
    document.querySelectorAll(".tmpresets [data-tmpreset]").forEach(b => {
      b.setAttribute("aria-pressed", String(+b.dataset.tmpreset === v));
    });
    syncPlayhead(v);
    TM.limit = 48;
    renderBody();
    if (commitHash) syncHash();
  };

  renderBody();

  // Wire top-level shell controls
  document.querySelectorAll(".tmview [data-tmmode]").forEach(b => b.addEventListener("click", () => {
    const next = b.dataset.tmmode;
    if (next === TM.mode) return;
    TM.mode = next;
    TM.stage = "";
    TM.ageKind = "";
    TM.sort = "gen";
    TM.limit = 48;
    showYears({keepState: true});
    syncHash();
  }));
  document.querySelectorAll(".tmview [data-tmscope]").forEach(b => b.addEventListener("click", () => {
    TM.scope = b.dataset.tmscope;
    TM.limit = 48;
    showYears({keepState: true});
  }));
  document.querySelectorAll(".tmview .tmstep").forEach(b => b.addEventListener("click", () => {
    const cur = TM.mode === "year" ? TM.year : TM.age;
    setVal(cur + (+b.dataset.step), true);
  }));
  document.querySelectorAll(".tmview [data-tmpreset]").forEach(b => b.addEventListener("click", () => {
    setVal(+b.dataset.tmpreset, true);
  }));
  const slider = $("#tmslider");
  slider?.addEventListener("input", e => setVal(+e.target.value, false));
  slider?.addEventListener("change", e => setVal(+e.target.value, true));
  const numIn = $("#tmnum");
  numIn?.addEventListener("change", e => {
    if (e.target.value !== "" && !isNaN(+e.target.value)) setVal(+e.target.value, true);
  });
  numIn?.addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.value !== "" && !isNaN(+e.target.value)) {
      e.preventDefault();
      setVal(+e.target.value, true);
    }
  });
  const sky = $("#tmskyline");
  if (sky) {
    const pickSky = (ev, commit) => {
      const r = sky.getBoundingClientRect();
      const a0 = +sky.dataset.y0, a1 = +sky.dataset.y1, padL = +sky.dataset.padl, plotW = +sky.dataset.plotw;
      const svgX = ((ev.clientX - r.left) / Math.max(1, r.width)) * (+sky.getAttribute("width"));
      const f = Math.max(0, Math.min(1, (svgX - padL) / Math.max(1, plotW)));
      setVal(a0 + f * (a1 - a0), commit);
    };
    sky.addEventListener("pointerdown", ev => {
      sky.setPointerCapture(ev.pointerId);
      pickSky(ev, false);
      sky.onpointermove = e2 => pickSky(e2, false);
    });
    sky.addEventListener("pointerup", ev => {
      if (sky.onpointermove) { sky.onpointermove = null; pickSky(ev, true); }
    });
    sky.addEventListener("pointercancel", () => { sky.onpointermove = null; });
  }
}

// ---------- records & signatures ("In their own hand") ----------
const REC = {group: "", q: "", n: 24, all: false, lensOnly: false, list: []};
const REC_GROUPS = ["Family photographs", "Births and baptisms", "Marriages", "Deaths and burials", "Censuses", "Arrivals and citizenship", "Military", "Wills and estates", "Land and court records", "Other records"];
const SG = {kind: "", order: "chrono", q: "", scanOnly: false, allSides: false, spot: ""};
const SG_KINDS = {
  french: {id: "french", label: "French script & paraphes", short: "French & paraphe", color: "var(--ev-purple)"},
  kurrent: {id: "kurrent", label: "German Kurrent", short: "German Kurrent", color: "var(--ev-blue)"},
  monogram: {id: "monogram", label: "Marks, monograms & seals", short: "Mark / monogram", color: "var(--w-crafts)"},
  english: {id: "english", label: "English & American cursive", short: "English cursive", color: "var(--ev-green)"},
};
function signaturesForSide(mode = SIDE, forceAll = false) {
  const all = D?.signatures || [];
  if (!all.length) return {list: [], total: 0, filtered: false};
  const tset = treeSetForRoots(activeRoots(mode));
  const scored = all.map((s, idx) => ({s, idx, hits: (s.people || []).filter(p => tset.has(p)).length}));
  if (forceAll) return {list: scored.sort((a, b) => (a.s.y || 9999) - (b.s.y || 9999) || a.idx - b.idx).map(x => x.s), total: all.length, filtered: false};
  const matched = scored.filter(x => x.hits > 0).sort((a, b) => (a.s.y || 9999) - (b.s.y || 9999) || a.idx - b.idx);
  if (!matched.length && !hasOwnBranchFilter()) return {list: all, total: all.length, filtered: false};
  return {list: matched.map(x => x.s), total: all.length, filtered: matched.length < all.length};
}
function recordsForSide(mode = SIDE, forceAll = false) {
  const every = Object.keys(IMG || {}).sort((a, b) => (IMG[a].yr || 9999) - (IMG[b].yr || 9999));
  if (!every.length) return {list: [], total: 0, filtered: false};
  if (forceAll) return {list: every, total: every.length, filtered: false};
  const si = sideInfo(), ownFilter = hasOwnBranchFilter();
  const scope = si ? treeSetForRoots(activeRoots(mode)) : familyScope();
  const matched = every.filter(k => ownFilter
    ? ((IMG[k].people || []).length > 0 && IMG[k].people.some(p => scope.has(p)))
    : (!(IMG[k].people || []).length || IMG[k].people.some(p => scope.has(p))));
  if (!matched.length && !ownFilter) return {list: every, total: every.length, filtered: false};
  return {list: matched, total: every.length, filtered: matched.length < every.length};
}
function personSignatures(k) {
  return (D?.signatures || []).filter(s => (s.people || []).includes(k));
}
function recordSwitchHtml(mode, docCount) {
  const sgCnt = signaturesForSide(SIDE, SG.allSides).list.length;
  const hasSg = mode === "signatures" || sgCnt > 0 || (!hasOwnBranchFilter() && (D?.signatures || []).length > 0);
  const hasMem = !!ME.email || mode === "memories";
  if (!hasSg && !hasMem) return "";
  const rcCnt = docCount != null ? docCount : recordsForSide(SIDE, REC.all).list.length;
  return `<div class="treeswitch recswitch" role="group" aria-label="Records view"><a href="#/records" class="${mode === "records" ? "on" : ""}">Original documents (${rcCnt})</a>${hasSg ? `<a href="#/signatures" class="${mode === "signatures" ? "on" : ""}">In their own hand (${sgCnt})</a>` : ""}${hasMem ? `<a href="#/memories" class="${mode === "memories" ? "on" : ""}">Share memories</a>` : ""}</div>`;
}
function sigSpecimenHtml(s, compact = false) {
  const imgKey = s.file && FILEKEY[s.file];
  const im = imgKey && IMG[imgKey];
  if (im && Array.isArray(s.crop) && s.crop.length === 4) {
    const cx = (s.crop[0] / 100) * im.w, cy = (s.crop[1] / 100) * im.h;
    const cw = Math.max(20, (s.crop[2] / 100) * im.w), ch = Math.max(16, (s.crop[3] / 100) * im.h);
    return `<button type="button" class="sigcropbtn${compact ? " compact" : ""}" data-img="${imgKey}" aria-label="Open full original scan for ${esc(s.diplomatic || s.title)}">
      <svg class="sigcropsvg" viewBox="0 0 ${cw.toFixed(1)} ${ch.toFixed(1)}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Handwritten signature or mark: ${esc(s.diplomatic || "")}">
        <svg x="0" y="0" width="${cw.toFixed(1)}" height="${ch.toFixed(1)}" viewBox="${cx.toFixed(1)} ${cy.toFixed(1)} ${cw.toFixed(1)} ${ch.toFixed(1)}">
          <image href="${esc(im.src)}" width="${im.w}" height="${im.h}"></image>
        </svg>
      </svg>
      <span class="sigcrophint">Original scan · tap to open full document</span>
    </button>`;
  }
  if (s.specimen_kind === "cauldron") {
    return `<div class="sigplate sigplate-emblem${compact ? " compact" : ""}">
      ${cuEmblemSvg("cauldron")}
      <div>
        <div class="sigdiplo">${esc(s.diplomatic || "")}</div>
        <div class="sigplatecap">Registered blazon in d'Hozier's Armorial général</div>
      </div>
    </div>`;
  }
  if (s.specimen_kind === "mark") {
    const pron = /^(Hannah|Naome|Glorin|Bridget)$/i.test(s.mark_left || "") ? "her" : /&/.test(s.mark_left || "") ? "their" : "his";
    return `<div class="sigplate sigplate-mark${compact ? " compact" : ""}" aria-label="Transcribed mark: ${esc(s.diplomatic || "")}">
      <div class="sigmarkrow">
        <span class="sigclerk">${esc(s.mark_left || "")}</span>
        <span class="sigmarkstack"><small>${pron}</small><strong class="sigmarkglyph">${esc(s.mark_symbol || "X")}</strong><small>mark</small></span>
        <span class="sigclerk">${esc(s.mark_right || "")}</span>
      </div>
      <div class="sigplatecap">Transcribed mark layout from original record</div>
    </div>`;
  }
  if (s.specimen_kind === "engraved") {
    return `<div class="sigplate sigplate-engraved${compact ? " compact" : ""}">
      <div class="sigengraved">${esc(s.diplomatic || "")}</div>
      <div class="sigplatecap">Incised maker's signature on rifle barrel</div>
    </div>`;
  }
  return `<div class="sigplate sig-transcribed${compact ? " compact" : ""}">
    <div class="sigdiplo">${esc(s.diplomatic || "")}</div>
    <div class="sigplatecap">Recorded spelling transcribed from original record (no scan on file)</div>
  </div>`;
}
function personSignaturesHtml(k, first) {
  const list = personSignatures(k);
  if (!list.length) return "";
  return `<div class="psigs" aria-label="In ${first}'s own hand">
    <div class="psigshead"><b>In ${first}'s own hand</b><a href="#/signatures/${encodeURIComponent(list[0].slug)}">All signatures &amp; marks &rsaquo;</a></div>
    <div class="psiglist">${list.slice(0, 2).map(s => `<div class="psigitem">
      ${sigSpecimenHtml(s, true)}
      <div class="psigmeta"><a href="#/signatures/${encodeURIComponent(s.slug)}">${esc(s.short || s.title)}</a><span>${esc(s.region || "")}</span></div>
    </div>`).join("")}</div>
  </div>`;
}
function sigEraChartHtml(items) {
  if (items.length < 4) return "";
  const eras = [
    {label: "Before 1700", test: y => y < 1700},
    {label: "1700–1775", test: y => y >= 1700 && y <= 1775},
    {label: "1776–1849", test: y => y >= 1776 && y <= 1849},
    {label: "1850–1945", test: y => y >= 1850},
  ];
  const kinds = Object.values(SG_KINDS);
  const rows = eras.map(er => {
    const sub = items.filter(s => er.test(s.y || 0));
    return {label: er.label, total: sub.length, counts: Object.fromEntries(kinds.map(kd => [kd.id, sub.filter(s => s.kind === kd.id).length]))};
  }).filter(r => r.total > 0);
  if (!rows.length) return "";
  return `<section class="sigchart" aria-label="Script styles and marks across eras">
    <div class="sigcharthead">
      <h2>How penmanship &amp; scripts shifted across generations</h2>
      <div class="vlkey sigkey">${kinds.map(kd => `<span><i style="background:${kd.color}"></i>${esc(kd.label)}</span>`).join("")}</div>
    </div>
    <div class="sigeras">${rows.map(r => `<div class="sigera">
      <div class="sigeralab"><b>${esc(r.label)}</b><span>${r.total} ${r.total === 1 ? "record" : "records"}</span></div>
      <div class="sigerabar">${kinds.filter(kd => r.counts[kd.id] > 0).map(kd => {
        const pct = (r.counts[kd.id] / r.total * 100).toFixed(1);
        return `<span class="sigeraseg" style="width:${pct}%;background:${kd.color}" title="${esc(kd.label)}: ${r.counts[kd.id]}">${r.counts[kd.id] >= 2 ? r.counts[kd.id] : ""}</span>`;
      }).join("")}</div>
    </div>`).join("")}</div>
  </section>`;
}
function showSignatures(slug) {
  current = "signatures"; stop();
  if (slug) {
    const target = (D?.signatures || []).find(x => x.slug === slug);
    if (target) {
      const ownHits = signaturesForSide("own").list.some(x => x.slug === slug);
      const spHits = signaturesForSide("spouse").list.some(x => x.slug === slug);
      syncSideForSlug(ownHits, spHits, SG, "allSides");
      SG.kind = ""; SG.q = ""; SG.scanOnly = false; SG.spot = slug;
    }
  }
  const {list: sideList, total: totalAll, filtered: sideFiltered} = signaturesForSide(SIDE, SG.allSides);
  const hasScan = s => !!(s.file && FILEKEY[s.file] && IMG[FILEKEY[s.file]] && Array.isArray(s.crop));
  const withScanCount = sideList.filter(hasScan).length;
  const usedKinds = Object.values(SG_KINDS).filter(kd => sideList.some(s => s.kind === kd.id));
  if (SG.kind && !usedKinds.some(kd => kd.id === SG.kind)) SG.kind = "";
  if (SG.scanOnly && !withScanCount) SG.scanOnly = false;
  const yrs = sideList.map(s => s.y).filter(Boolean);
  const spanTxt = yrs.length >= 2 ? `${Math.min(...yrs)}–${Math.max(...yrs)}` : "";

  $("#view").innerHTML = `<div class="records cuview sgview">
    <div class="nbtopbar">${recordSwitchHtml("signatures")}${branchSwitchHtml(SG.allSides, signaturesForSide)}</div>
    <h1>In their own hand</h1>
    <p class="sub">Autograph signatures, house marks, monograms, and seals across the generations${spanTxt ? ` (${spanTxt})` : ""}. Trace how ancestors signed their names or made their marks, how scripts shifted from French secretary paraphes and German Kurrent to American cursive, and how distinctive marks sorted out same-name cousins.</p>

    ${sigEraChartHtml(sideList)}

    ${sideList.length ? `<div class="cucontrols sgcontrols">
      <div class="chips cuchips sgchips" role="group" aria-label="Filter by script or mark kind">
        <button type="button" data-sgkind="" aria-pressed="${String(!SG.kind && !SG.scanOnly)}">All (${sideList.length})</button>
        ${usedKinds.map(kd => {
          const n = sideList.filter(s => s.kind === kd.id).length;
          return `<button type="button" data-sgkind="${kd.id}" aria-pressed="${String(SG.kind === kd.id)}"><i class="nbdot" style="background:${kd.color}"></i>${esc(kd.label)} (${n})</button>`;
        }).join("")}
        ${withScanCount ? `<button type="button" data-sgscan="1" aria-pressed="${String(SG.scanOnly)}">With original scan (${withScanCount})</button>` : ""}
      </div>
      <div class="curow2">
        <input id="sgq" class="cusearch" type="search" placeholder="Search ancestor, spelling, or place..." aria-label="Search signatures and marks" value="${esc(SG.q)}">
        <div class="treeswitch sgorder" role="group" aria-label="Sort order">
          <button type="button" data-sgord="chrono" class="${SG.order === "chrono" ? "on" : ""}" aria-pressed="${String(SG.order === "chrono")}">Oldest first</button>
          <button type="button" data-sgord="recent" class="${SG.order === "recent" ? "on" : ""}" aria-pressed="${String(SG.order === "recent")}">Newest first</button>
        </div>
      </div>
    </div>

    <p class="hint cucount" id="sgcount" aria-live="polite"></p>
    <div class="cugrid sggrid" id="sggrid"></div>`
      : `<div class="cuempty"><p>No signatures, marks, or seals have been curated for ${esc(sideWhosePlain())} side yet.</p></div>`}
    ${sideFiltered ? `<p style="margin-top:18px"><button type="button" class="btn ghost" id="sgallsides">${esc(scopeExpandLabel(totalAll, "signatures & marks"))}</button></p>` : ""}
  </div>`;

  const renderGallery = () => {
    const words = fold(SG.q).split(/\s+/).filter(Boolean);
    let vis = sideList.filter(s => {
      if (SG.kind && s.kind !== SG.kind) return false;
      if (SG.scanOnly && !hasScan(s)) return false;
      if (words.length) {
        const pNames = (s.people || []).filter(known).map(k => P[k].n).join(" ");
        const hay = fold(`${s.title} ${s.short || ""} ${s.diplomatic || ""} ${s.region || ""} ${s.date || ""} ${s.text || ""} ${pNames}`);
        if (!words.every(w => hay.includes(w))) return false;
      }
      return true;
    });
    vis = [...vis].sort((a, b) => SG.order === "recent" ? (b.y || 0) - (a.y || 0) : (a.y || 9999) - (b.y || 9999));

    const cntEl = $("#sgcount"), gridEl = $("#sggrid");
    if (cntEl) {
      cntEl.textContent = vis.length === sideList.length
        ? `Showing all ${vis.length} signatures, marks, and seals.`
        : `Showing ${vis.length} of ${sideList.length} entries.`;
    }
    if (!gridEl) return;
    if (!vis.length) {
      gridEl.innerHTML = `<div class="cuempty"><p>No signatures or marks match that filter.</p><button type="button" class="btn ghost" id="sgreset">Show all entries</button></div>`;
      $("#sgreset")?.addEventListener("click", () => { SG.kind = ""; SG.q = ""; SG.scanOnly = false; const qEl = $("#sgq"); if (qEl) qEl.value = ""; renderGallery(); });
      return;
    }
    gridEl.innerHTML = vis.map(s => {
      const kd = SG_KINDS[s.kind] || SG_KINDS.english;
      const who = (s.people || []).filter(known);
      const isSpot = SG.spot === s.slug;
      return `<article class="cucard sgcard${isSpot ? " spotlight" : ""}" data-slug="${esc(s.slug)}">
        <div class="vycardtop cucardtop">
          <span class="cudate">${esc(s.date || s.y || "")}${s.region ? ` · ${esc(s.region)}` : ""}</span>
          <span class="vltiebadge cubadge" style="--tc:${kd.color}"><i></i>${esc(kd.short)}</span>
        </div>
        <h2>${esc(s.title)}</h2>
        ${sigSpecimenHtml(s, false)}
        ${who.length ? `<div class="nbwho">${who.map(k => {
          const rl = relLabel(k);
          const rlCap = rl ? rl[0].toUpperCase() + rl.slice(1) : "";
          return `<a class="nbperson" href="#/p/${k}"><b>${esc(P[k].n)}</b>${rlCap ? `<span>${esc(rlCap)}</span>` : ""}</a>`;
        }).join("")}</div>` : ""}
        <p class="cubody">${esc(s.text || "")}</p>
        ${(s.links || []).length ? `<div class="nblinks culinks">${s.links.map(lk => {
          const href = safeHref(lk.href);
          const ext = /^https?:/i.test(href);
          return ext
            ? `<a class="btn ghost nbsv" href="${esc(href)}" target="_blank" rel="noopener">${esc(lk.label)} &#8599;</a>`
            : `<a class="btn ghost nbsv" href="${esc(href)}">${esc(lk.label)} &rsaquo;</a>`;
        }).join("")}</div>` : ""}
        ${s.src ? `<details class="srcnote"><summary>About the sources</summary><p>${citeHtml(s.src)}</p></details>` : ""}
      </article>`;
    }).join("");
  };

  renderGallery();

  document.querySelectorAll(".sgchips [data-sgkind]").forEach(b => b.addEventListener("click", () => {
    if (!b.dataset.sgkind) { SG.kind = ""; SG.scanOnly = false; }
    else SG.kind = SG.kind === b.dataset.sgkind ? "" : b.dataset.sgkind;
    SG.spot = "";
    showSignatures(null);
  }));
  document.querySelector(".sgchips [data-sgscan]")?.addEventListener("click", () => {
    SG.scanOnly = !SG.scanOnly;
    SG.spot = "";
    showSignatures(null);
  });
  document.querySelectorAll(".sgorder [data-sgord]").forEach(b => b.addEventListener("click", () => {
    SG.order = b.dataset.sgord;
    document.querySelectorAll(".sgorder [data-sgord]").forEach(x => {
      const on = x.dataset.sgord === SG.order;
      x.classList.toggle("on", on);
      x.setAttribute("aria-pressed", String(on));
    });
    renderGallery();
  }));
  $("#sgq")?.addEventListener("input", e => { SG.q = e.target.value; SG.spot = ""; renderGallery(); });
  $("#sgallsides")?.addEventListener("click", () => { expandToBothSides(SG, "allSides", signaturesForSide); showSignatures(null); });

  if (slug && SG.spot === slug) {
    setTimeout(() => document.querySelector(`.sgcard[data-slug="${CSS.escape(slug)}"]`)?.scrollIntoView({behavior: "smooth", block: "center"}), 60);
  }
}
function showRecords() {
  current = "records"; stop(); REC.n = 24;
  const {list: all, total: everyCount, filtered: sideFiltered} = recordsForSide(SIDE, REC.all);
  const count = g => all.filter(k => (IMG[k].group || "Other records") === g).length;
  const lensCount = all.filter(k => IMG[k].lens).length;
  if (REC.lensOnly && !lensCount) REC.lensOnly = false;
  if (REC.group && !count(REC.group)) REC.group = "";
  const hasSgHere = signaturesForSide(SIDE, false).list.length > 0;
  const rsw = recordSwitchHtml("records", all.length);
  const bsw = branchSwitchHtml(REC.all, recordsForSide);
  const topBar = (rsw || bsw) ? `<div class="nbtopbar">${rsw}${bsw}</div>` : "";
  $("#view").innerHTML = `<div class="records">${topBar}<h1>Records</h1><p class="sub">${all.length} ${all.length === 1 ? "image" : "images"} of original records and photographs, oldest first. Tap one to look at it closely${lensCount ? `, or use the Magic Lens on ${lensCount} deciphered ${lensCount === 1 ? "manuscript" : "manuscripts"} to read the original handwriting side by side with plain English` : ""}.${hasSgHere ? ` Explore <a href="#/signatures">In their own hand</a> to compare signatures, house marks, and scripts across generations.` : ""}</p>
    ${all.length ? `<div class="chips" role="group" aria-label="Kind of record"><button type="button" data-g="">All (${all.length})</button>${REC_GROUPS.filter(count).map(g => `<button type="button" data-g="${g}">${g} (${count(g)})</button>`).join("")}${lensCount ? `<button type="button" data-lensonly="1" aria-pressed="${REC.lensOnly}">Deciphered manuscripts (${lensCount})</button>` : ""}${(sideFiltered || (REC.all && !sideInfo() && hasOwnBranchFilter())) ? `<button type="button" data-all="1" aria-pressed="${REC.all}">Show all branches (${everyCount})</button>` : ""}</div>
    <input id="rq" type="search" placeholder="Search by name, place or year" aria-label="Search the records" value="${esc(REC.q)}">
    <p class="hint" id="rcount" role="status"></p>
    <div class="grid" id="rgrid"></div><div class="morerow"><button class="btn ghost" id="rmore" type="button">Show more records</button></div>`
      : `<div class="cuempty"><p>No original document scans are saved for ${esc(sideWhosePlain())} side yet.</p>${sideFiltered ? `<p style="margin-top:12px"><button type="button" class="btn ghost" id="rallsides">Show all ${everyCount} records across ${sideInfo() ? "both sides" : "the wider family"}</button></p>` : ""}</div>`}</div>`;
  if (!all.length) {
    $("#rallsides")?.addEventListener("click", () => { expandToBothSides(REC, "all", recordsForSide); showRecords(); });
    return;
  }
  const draw = () => {
    const t = fold(REC.q).split(/\s+/).filter(Boolean);
    const list = all.filter(k => (!REC.group || (IMG[k].group || "Other records") === REC.group)
      && (!REC.lensOnly || !!IMG[k].lens)
      && (!t.length || t.every(w => fold(IMG[k].title + " " + IMG[k].cite + " " + (IMG[k].tr || "") + " " + IMG[k].people.map(nameOf).join(" ")).includes(w))));
    REC.list = list;
    $("#rgrid").innerHTML = list.slice(0, REC.n).map(recCard).join("");
    $("#rcount").textContent = list.length === all.length ? "" : list.length ? `${list.length} record${list.length === 1 ? "" : "s"} found.` : "No records found. Try a surname or a year.";
    $("#rmore").hidden = list.length <= REC.n;
    document.querySelectorAll(".chips button[data-g]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.g === "" ? (!REC.group && !REC.lensOnly) : b.dataset.g === REC.group)));
    document.querySelector(".chips button[data-lensonly]")?.setAttribute("aria-pressed", String(REC.lensOnly));
  };
  draw();
  $("#rq").addEventListener("input", e => { REC.q = e.target.value; REC.n = 24; draw(); });
  $(".chips").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.all) {
      if (REC.all) REC.all = false;
      else expandToBothSides(REC, "all", recordsForSide);
      showRecords();
      return;
    }
    if (b.dataset.lensonly) { REC.lensOnly = !REC.lensOnly; REC.n = 24; draw(); return; }
    if (b.dataset.g === "") { REC.group = ""; REC.lensOnly = false; REC.n = 24; draw(); return; }
    REC.group = REC.group === b.dataset.g ? "" : b.dataset.g; REC.n = 24; draw();
  });
  $("#rmore").addEventListener("click", () => { REC.n += 48; draw(); });
}

// ---------- guided memory prompts (#/memories): personalized questions & 1-tap voice recording ----------
const MEM = {filter: "all", openId: "", photoMode: false, answered: new Set()};

function memShortPlace(raw) {
  if (!raw) return "";
  let parts = String(raw).split(",").map(s => s.trim()).filter(Boolean);
  if (parts.length && /^(USA|United States|British America)$/i.test(parts[parts.length - 1])) parts.pop();
  parts = parts.filter(seg => !/^(?:not stated|unknown|unrecorded|(?:ward|precinct|enumeration district|ed|district)\s+[\w-]+)$/i.test(seg));
  while (parts.length > 1 && (/^\d+\s+/.test(parts[0]) || /\b(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Blvd|Boulevard|Ct|Court|Way|Hwy|Highway)\.?$/i.test(parts[0]))) {
    parts.shift();
  }
  if (parts.length >= 3) return `${parts[0]}, ${parts[parts.length - 1]}`;
  return parts.slice(0, 2).join(", ");
}

function formatMemOccClause(first, rawTx, place) {
  const cleaned = cleanNoteText(rawTx || "").replace(/\(\?\)/g, "").replace(/\s*;\s*\d+\s+weeks.*$/i, "").trim();
  if (!cleaned) return "";
  const low = cleaned[0].toLowerCase() + cleaned.slice(1);
  if (/^(?:worked|employed|retired|farming|farmed|keeping|keeps|kept|served|teaching|taught)\b/i.test(cleaned)) {
    return `${first} ${low}${place ? ` in ${place}` : ""}`;
  }
  return `${first} worked as ${/^[aeiou]/i.test(low) ? "an" : "a"} ${low}${place ? ` in ${place}` : ""}`;
}

function buildMemoryPrompts(focusPid = null) {
  const roots = activeRoots(SIDE).filter(r => r && P?.[r]);
  if (!roots.length && ME.anchor && P?.[ME.anchor]) roots.push(ME.anchor);
  const candidates = [];
  const seen = new Set();
  const pushCand = (k, bucket, rank, allowLivingFocus = false) => {
    if (!k || seen.has(k) || !known(k)) return;
    // Never generate past-tense memorial prompts for living spouses, parents, or siblings;
    // keep only the present-tense self prompt (or an explicitly chosen relative).
    if (P[k]?.lv && !(k === ME.anchor && viewYou()) && !allowLivingFocus) return;
    seen.add(k);
    candidates.push({k, bucket, rank});
  };
  if (focusPid && known(focusPid)) pushCand(focusPid, "close", -1, true);
  for (const r of roots) {
    pushCand(r, "close", 1);
    for (const sp of spousesOf(r)) pushCand(sp, "close", 2);
    for (const sib of siblingsOf(r)) pushCand(sib, "close", 4);
    const anc = upMap(r);
    const orderedAnc = Object.entries(anc).sort((a, b) => a[1] - b[1] || (P[b[0]]?.by || 0) - (P[a[0]]?.by || 0));
    for (const [ak, d] of orderedAnc) {
      if (d === 0) continue;
      if (d <= 2) {
        pushCand(ak, "close", d === 1 ? 0 : 2);
        for (const au of siblingsOf(ak)) pushCand(au, "aunts", d === 1 ? 3 : 5);
      } else if (d === 3) {
        pushCand(ak, "aunts", 6);
      }
    }
  }
  candidates.sort((a, b) => a.rank - b.rank || (P[b.k]?.by || 0) - (P[a.k]?.by || 0));

  const out = [];
  for (const c of candidates.slice(0, 20)) {
    const k = c.k, p = P[k];
    const first = firstName(k);
    const subj = word(p.sx, "he", "she", "they"), poss = word(p.sx, "his", "her", "their");
    const evs = p.ev || [];
    const milEv = evs.find(e => /^Military/i.test(e.t || ""));
    const occEv = evs.find(e => e.t === "Occupation" && e.tx);
    const liveEv = [...evs].reverse().find(e => (e.t === "Lived" || e.t === "Born") && e.pl);
    const place = memShortPlace(liveEv?.pl || occEv?.pl || "");
    const needsPhoto = !portraitInfoOf(k);
    let question = "";
    if (k === ME.anchor && viewYou()) {
      question = `What is a favorite childhood memory, hometown address, or family tradition you want the next generation to hear in your own words?`;
    } else if (P[k]?.lv) {
      question = `What favorite family story, shared memory, or photograph with ${first} would you like to preserve for the archive?`;
    } else if (milEv) {
      const unit = milEv.tx ? ` (${cleanNoteText(milEv.tx)})` : "";
      question = `Records show ${first}'s wartime service${unit}. Did ${subj} ever talk about ${poss} years in uniform, or keep letters, medals, or snapshots from that time?`;
    } else if (occEv && formatMemOccClause(first, occEv.tx, place)) {
      const clause = formatMemOccClause(first, occEv.tx, place);
      question = place
        ? `${clause}. What do you remember or what were you told about ${poss} daily life, personality, or home there?`
        : `${clause}. What stories, skills, or habits do you associate with ${word(p.sx, "him", "her", "them")}?`;
    } else if (place) {
      question = `${first} lived in ${place}${liveEv?.d ? ` (${liveEv.d})` : ""}. What details of ${poss} house, Sunday gatherings, voice, or sayings come to mind?`;
    } else {
      question = `What stories, personality traits, or family sayings were handed down about ${first}?`;
    }
    const photoQuestion = `We do not have a portrait of ${p.n} on the website yet. Do you have a photograph, wedding picture, or snapshot in an album you could photograph with your phone?`;
    out.push({
      id: `mem-${k}`,
      k,
      bucket: c.bucket,
      needsPhoto,
      question,
      photoQuestion,
      sharedCount: (D?.memories?.[k] || []).length,
    });
  }
  return out;
}

function showMemories(focusPid = null) {
  current = "memories"; stop();
  stopActiveVoice();
  if (focusPid && known(focusPid)) {
    syncSideFromPerson(focusPid);
    MEM.openId = `mem-${focusPid}`;
    MEM.filter = "all";
    MEM.photoMode = false;
  }
  const rsw = recordSwitchHtml("memories");
  const ssw = sideSwitchHtml();
  const topBar = (rsw || ssw) ? `<div class="nbtopbar">${rsw}${ssw}</div>` : "";
  if (!ME.email) {
    $("#view").innerHTML = `<div class="records memview">${topBar}
      <h1>Questions only you can answer</h1>
      <p class="sub">Census sheets and parish registers give us dates and addresses, but only family members remember how someone laughed, what their kitchen smelled like, or which photograph in a shoebox shows their face.</p>
      <div class="cuempty"><p>Sign in to record a voice memory with one tap, write down a family story, or upload a photograph from your phone or computer.</p>
        <p style="margin-top:12px"><a class="btn" href="signin">Sign in to share memories</a></p></div>
    </div>`;
    return;
  }

  const prompts = buildMemoryPrompts(focusPid);
  const countClose = prompts.filter(x => x.bucket === "close").length;
  const countAunts = prompts.filter(x => x.bucket === "aunts").length;
  const countPhotos = prompts.filter(x => x.needsPhoto).length;
  if (MEM.filter === "close" && !countClose) MEM.filter = "all";
  if (MEM.filter === "aunts" && !countAunts) MEM.filter = "all";
  if (MEM.filter === "photos" && !countPhotos) MEM.filter = "all";

  const vis = prompts.filter(x => {
    if (MEM.filter === "close") return x.bucket === "close";
    if (MEM.filter === "aunts") return x.bucket === "aunts";
    if (MEM.filter === "photos") return x.needsPhoto;
    return true;
  });

  $("#view").innerHTML = `<div class="records memview">${topBar}
    <h1>Questions only you can answer</h1>
    <p class="sub">Archives tell us where our family lived and worked, not what they sounded like or the stories told around the table. Pick any question below and press <b>Record a voice memory</b> to talk for a minute or two, or type a note and attach a photo. Everything goes privately to ${esc(OWNER)}.</p>

    <div class="cucontrols memcontrols">
      <div class="chips" role="group" aria-label="Filter memory prompts">
        <button type="button" data-memf="all" aria-pressed="${String(MEM.filter === "all")}">All prompts (${prompts.length})</button>
        ${countClose ? `<button type="button" data-memf="close" aria-pressed="${String(MEM.filter === "close")}">Parents &amp; grandparents (${countClose})</button>` : ""}
        ${countAunts ? `<button type="button" data-memf="aunts" aria-pressed="${String(MEM.filter === "aunts")}">Aunts, uncles &amp; greats (${countAunts})</button>` : ""}
        ${countPhotos ? `<button type="button" data-memf="photos" aria-pressed="${String(MEM.filter === "photos")}">Photos we are looking for (${countPhotos})</button>` : ""}
      </div>
      <div class="search" style="margin-top:10px;max-width:420px">
        <label for="mempick" class="hint" style="display:block;margin-bottom:4px">Or jump to anyone else in the family:</label>
        <input id="mempick" type="search" autocomplete="off" placeholder="Type a relative's name..." style="width:100%;min-height:var(--tap);padding:8px 12px;border:1px solid var(--muted);border-radius:10px;background:var(--surface);color:var(--ink)">
        <div class="qres" id="mempickres" role="listbox"></div>
      </div>
    </div>

    <div class="memgrid" id="memgrid">${vis.map(item => {
      const p = P[item.k], rel = relLabel(item.k), po = portraitInfoOf(item.k);
      const isOpen = MEM.openId === item.id;
      const usePhotoQ = MEM.filter === "photos" || (isOpen && MEM.photoMode && item.needsPhoto);
      const activeQ = usePhotoQ ? item.photoQuestion : item.question;
      const done = MEM.answered.has(item.id);
      return `<article class="memcard${isOpen ? " open" : ""}" data-memid="${esc(item.id)}" data-k="${esc(item.k)}">
        <div class="memtop">
          ${po ? `<img class="cardpic" loading="lazy" src="${esc(po.im.th)}" alt="" style="object-position:${esc(po.pos)}">` : ""}
          <div class="memmeta">
            ${rel ? `<span class="rel">${esc(rel)}</span>` : ""}
            <h2><a href="#/p/${item.k}">${esc(p.n)}</a></h2>
            <div class="dates" style="font-size:.88rem">${esc(yearsOf(item.k))}${item.sharedCount ? ` · ${item.sharedCount} family ${item.sharedCount === 1 ? "memory" : "memories"} shared` : ""}</div>
          </div>
        </div>
        <p class="memq">${esc(activeQ)}</p>
        ${done && !isOpen ? `<div class="memdone">Thank you. Your memory was sent to ${esc(OWNER)}.</div>` : ""}
        ${isOpen
          ? `<div>${contribForm(item.k, activeQ, true)}<p style="margin:8px 0 0"><button type="button" class="btn ghost" data-memclose="${esc(item.id)}" style="min-height:38px;padding:4px 14px;font-size:.88rem">Close</button></p></div>`
          : `<div class="memactions">
              <button type="button" class="btn" data-memopen="${esc(item.id)}" data-photo="0">${done ? "Add another memory" : "Record voice or write answer"}</button>
              ${item.needsPhoto && MEM.filter !== "photos" ? `<button type="button" class="btn ghost" data-memopen="${esc(item.id)}" data-photo="1">Share a photo</button>` : ""}
            </div>`}
      </article>`;
    }).join("") || `<div class="cuempty"><p>Use the search box above to pick any relative and record a story or upload a photo.</p></div>`}</div>
  </div>`;

  const viewEl = $("#view");
  wireContribForms(viewEl);
  attachSearch($("#mempick"), $("#mempickres"), k => { location.hash = `#/memories/${k}`; }, {peopleOnly: true});

  const confirmDiscardDraft = () => !hasUnsentContrib(viewEl) || confirm("You have an unsubmitted voice recording or note. Discard it?");
  viewEl.querySelectorAll("[data-memf]").forEach(b => b.addEventListener("click", () => {
    if (!confirmDiscardDraft()) return;
    MEM.filter = b.dataset.memf;
    MEM.openId = "";
    MEM.photoMode = false;
    showMemories(null);
  }));
  viewEl.querySelectorAll("[data-memopen]").forEach(b => b.addEventListener("click", () => {
    if (MEM.openId && MEM.openId !== b.dataset.memopen && !confirmDiscardDraft()) return;
    MEM.openId = b.dataset.memopen;
    MEM.photoMode = b.dataset.photo === "1";
    const sc = window.scrollY;
    showMemories(null);
    const card = document.querySelector(`.memcard[data-memid="${CSS.escape(MEM.openId)}"]`);
    if (card) card.scrollIntoView({behavior: "smooth", block: "nearest"});
    else window.scrollTo(0, sc);
  }));
  viewEl.querySelectorAll("[data-memclose]").forEach(b => b.addEventListener("click", () => {
    if (!confirmDiscardDraft()) return;
    stopActiveVoice();
    MEM.openId = "";
    MEM.photoMode = false;
    const sc = window.scrollY;
    showMemories(null);
    window.scrollTo(0, sc);
  }));
  viewEl.querySelectorAll("form.contrib").forEach(f => f.addEventListener("memory-sent", () => {
    const card = f.closest(".memcard");
    if (card?.dataset?.memid) MEM.answered.add(card.dataset.memid);
  }));
}

// ---------- record viewer: opening a record adds a history entry, so the Back button closes it ----------
const LB = {key: null, list: [], z: 1, fitW: 0, opener: null, loupe: false, ink: false, tab: "both", hi: "", quizIdx: 0, quizPick: "", quizSolved: false, pin: null, closing: false};

function highlightOrigHtml(orig, spots, activeWord) {
  const lines = String(orig || "").split("\n").filter(ln => ln.trim().length > 0);
  if (!lines.length) return "";
  const sortedSpots = [...(spots || [])].filter(s => s && s.w && s.w.length >= 2).sort((a, b) => b.w.length - a.w.length);
  const actLow = String(activeWord || "").toLowerCase();
  return `<ol class="lboriglines">${lines.map(ln => {
    const lnLow = ln.toLowerCase();
    const hits = [];
    for (const sp of sortedSpots) {
      const wLow = sp.w.toLowerCase();
      let from = 0;
      while (from < lnLow.length) {
        const at = lnLow.indexOf(wLow, from);
        if (at < 0) break;
        const end = at + sp.w.length;
        if (!hits.some(h => at < h.end && end > h.start)) hits.push({start: at, end, sp});
        from = end;
      }
    }
    hits.sort((a, b) => a.start - b.start);
    let out = "", pos = 0;
    for (const h of hits) {
      out += esc(ln.slice(pos, h.start));
      const isOn = actLow && h.sp.w.toLowerCase() === actLow;
      out += `<mark class="lbmark${isOn ? " on" : ""}" data-spotw="${esc(h.sp.w)}" tabindex="0" role="button" aria-pressed="${String(!!isOn)}" title="${esc(h.sp.m)}">${esc(ln.slice(h.start, h.end))}</mark>`;
      pos = h.end;
    }
    out += esc(ln.slice(pos));
    return `<li>${out}</li>`;
  }).join("")}</ol>`;
}

function lensQuizChoices(spots, idx) {
  if (!spots || spots.length < 2) return [];
  const target = spots[idx % spots.length];
  const others = spots.filter((_, j) => j !== (idx % spots.length)).map(s => s.w);
  for (const fb of ["eodem die", "uxor eius", "filius legit."]) {
    if (others.length >= 2) break;
    if (fb.toLowerCase() !== target.w.toLowerCase() && !others.some(o => o.toLowerCase() === fb.toLowerCase())) others.push(fb);
  }
  const d1 = others[idx % others.length], d2 = others[(idx + 1) % others.length];
  const distractors = d1 === d2 ? [d1] : [d1, d2];
  const slot = (idx * 2 + 1) % (distractors.length + 1);
  const res = [...distractors];
  res.splice(slot, 0, target.w);
  return res;
}

function lensPanelHtml(im) {
  const lens = im.lens;
  if (!lens) return im.tr ? `<p class="trans">${esc(im.tr)}</p><p class="hint">Reading or translation from the research notes.</p>` : "";
  const spots = lens.spots || [];
  const plain = lens.plain || im.tr || "";
  const tab = (LB.tab === "words" && !spots.length) || (LB.tab === "quiz" && spots.length < 2) ? "both" : LB.tab;
  const activeSp = spots.find(s => LB.hi && s.w.toLowerCase() === LB.hi.toLowerCase());
  const spotKindLab = {date: "Date", person: "Person", term: "Archive term"};

  let body = "";
  if (tab === "both") {
    body = `
      ${lens.orig ? `<div class="lblensbox">
        <div class="lblenscap"><b>As written in the manuscript</b>${spots.length ? `<span>Tap a highlighted phrase to decode</span>` : ""}</div>
        ${highlightOrigHtml(lens.orig, spots, LB.hi)}
        ${activeSp ? `<div class="lbspotexplain"><b>&ldquo;${esc(activeSp.w)}&rdquo;</b> &rarr; ${esc(activeSp.m)}</div>` : ""}
      </div>` : ""}
      ${plain ? `<div class="lblensbox plain">
        <div class="lblenscap"><b>In plain English</b></div>
        <p class="lbplain">${esc(plain)}</p>
      </div>` : ""}
      ${(lens.notes || []).length ? `<details class="lbnotes"><summary>Paleography notes (${lens.notes.length})</summary><ul>${lens.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul></details>` : ""}
      ${lens.alt ? `<details class="lbnotes"><summary>Compare second independent reading</summary><pre class="lbalt">${esc(lens.alt)}</pre></details>` : ""}`;
  } else if (tab === "words") {
    body = `
      ${lens.orig ? `<div class="lblensbox compact">${highlightOrigHtml(lens.orig, spots, LB.hi)}</div>` : ""}
      <div class="lbwordlist">${spots.map(sp => {
        const on = LB.hi && sp.w.toLowerCase() === LB.hi.toLowerCase();
        return `<button type="button" class="lbwordcard${on ? " on" : ""}" data-spotw="${esc(sp.w)}">
          <div class="lbwordtop"><i>&ldquo;${esc(sp.w)}&rdquo;</i><span>${esc(spotKindLab[sp.k] || "Word")}</span></div>
          <div class="lbwordmean">${esc(sp.m)}</div>
        </button>`;
      }).join("")}</div>`;
  } else if (tab === "quiz") {
    const idx = LB.quizIdx % spots.length;
    const target = spots[idx];
    const choices = lensQuizChoices(spots, idx);
    const pickedWrong = LB.quizPick && !LB.quizSolved;
    const wrongMatch = pickedWrong ? spots.find(s => s.w === LB.quizPick) : null;
    body = `<div class="lbquiz">
      <div class="lbquizprog">Word ${idx + 1} of ${spots.length}</div>
      <p class="lbquizask">Scan the manuscript (try turning on <b>Magic lens</b> below the image) and spot how the scribe wrote:</p>
      <div class="lbquizclue">${esc(target.m)}</div>
      <div class="lbquizopts">${choices.map(ch => {
        const isRight = LB.quizSolved && ch === target.w;
        const isWrong = pickedWrong && ch === LB.quizPick;
        return `<button type="button" class="lbquizbtn${isRight ? " right" : isWrong ? " wrong" : ""}" data-qpick="${esc(ch)}" ${LB.quizSolved ? "disabled" : ""}>&ldquo;${esc(ch)}&rdquo;</button>`;
      }).join("")}</div>
      ${LB.quizSolved ? `<div class="lbquizfb ok"><b>Spot on!</b> Written in the record as <i>&ldquo;${esc(target.w)}&rdquo;</i>.${lens.orig ? highlightOrigHtml(lens.orig, spots, target.w) : ""}
        <button type="button" class="btn lbquiznext" id="lbquiznext">Next word &rsaquo;</button></div>`
        : pickedWrong ? `<div class="lbquizfb try">Not quite: <i>&ldquo;${esc(LB.quizPick)}&rdquo;</i>${wrongMatch ? ` means ${esc(wrongMatch.m)}` : " belongs to another entry"}. Try another choice, or <button type="button" class="linkbtn" id="lbquizreveal">show me in the text</button>.</div>`
        : `<button type="button" class="linkbtn lbquizskip" id="lbquizreveal">Show me in the text</button>`}
    </div>`;
  }

  return `<div class="lblens">
    <div class="lbbadgerow">
      <span class="lblang">Magic Lens · ${esc(lens.lang || "Manuscript")}</span>
      ${im.yr ? `<span class="lbyr">${im.yr}</span>` : ""}
    </div>
    <div class="treeswitch lbtabs" role="group" aria-label="Manuscript decoder mode">
      <button type="button" data-lbtab="both" class="${tab === "both" ? "on" : ""}" aria-pressed="${String(tab === "both")}">Side by side</button>
      ${spots.length ? `<button type="button" data-lbtab="words" class="${tab === "words" ? "on" : ""}" aria-pressed="${String(tab === "words")}">Key words (${spots.length})</button>` : ""}
      ${spots.length >= 2 ? `<button type="button" data-lbtab="quiz" class="${tab === "quiz" ? "on" : ""}" aria-pressed="${String(tab === "quiz")}">Spot a word</button>` : ""}
    </div>
    ${body}
  </div>`;
}

function openImage(key, keepHistory, focusNavDir = 0) {
  if (D?.partial && !ARCHIVE_LOADED) {
    ensureArchive().then(() => openImage(key, keepHistory, focusNavDir));
    return;
  }
  const im = IMG[key], lb = $("#lightbox"); if (!im) return;
  LB.closing = false;
  if (!keepHistory) {
    LB.opener = document.activeElement;
    if (current === "records" && REC.list.includes(key)) LB.list = REC.list;
    else {
      const dom = [...new Set([...$("#view").querySelectorAll(".grid [data-img], .sigcropbtn[data-img]")].map(el => el.dataset.img))];
      LB.list = dom.includes(key) ? dom : [key];
    }
    LB.tab = "both";
  }
  LB.key = key; LB.z = 1; LB.hi = ""; LB.quizIdx = 0; LB.quizPick = ""; LB.quizSolved = false; LB.pin = null;
  const idx = LB.list.indexOf(key), hasNav = LB.list.length > 1 && idx >= 0;
  const title = im.title || im.cite.split(",").slice(0, 2).join(","), who = im.people.filter(known);
  const swapKey = im.crop_key && IMG[im.crop_key] ? im.crop_key : im.page_key && IMG[im.page_key] ? im.page_key : null;
  const swapLab = im.crop_key && IMG[im.crop_key] ? "Entry close-up" : "Full page";

  lb.classList.toggle("has-lens", !!im.lens);
  lb.innerHTML = `<div class="lbimg">
      <div class="imgbox"><img src="${esc(im.src)}" alt="${esc(title)}" class="${LB.ink ? "crisp" : ""}"></div>
      <div class="lbloupe" id="lbloupe" hidden><div class="lbloupecap" id="lbloupecap"></div></div>
      <div class="lbtools">
        ${hasNav ? `<button type="button" data-nav="-1" ${idx === 0 ? "disabled" : ""} aria-label="Previous record">&lsaquo; Prev</button><span class="lbcount">${idx + 1} of ${LB.list.length}</span>` : ""}
        <button type="button" data-z="out" aria-label="Make the image smaller">&minus;</button><button type="button" data-z="fit">Fit</button><button type="button" data-z="in" aria-label="Make the image larger">+</button>
        <button type="button" class="lblensbtn" data-lens="loupe" aria-pressed="${String(LB.loupe)}">Magic lens</button>
        <button type="button" data-lens="ink" aria-pressed="${String(LB.ink)}">Crisp ink</button>
        ${swapKey ? `<button type="button" data-swap="${swapKey}">${swapLab}</button>` : ""}
        ${hasNav ? `<button type="button" data-nav="1" ${idx === LB.list.length - 1 ? "disabled" : ""} aria-label="Next record">Next &rsaquo;</button>` : ""}
      </div></div>
    <div class="side"><button class="btn ghost lbclose" type="button">Close</button><h2>${esc(title)}</h2>
      <div id="lblensmount"></div>
      ${who.length ? `<p class="who">In this record: ${who.map(x => `<a href="#/p/${x}">${esc(P[x].n)}</a>`).join(", ")}</p>` : ""}
      <details><summary>Where this record comes from</summary><p class="src">${citeHtml(im.cite).replace(/<button[^>]*>|<\/button>/g, "")}</p></details>
      <p class="hint">Use <b>Magic lens</b> to glide a 2.6&times; reading glass over the handwriting (click the scan to pin it in place), or <b>Crisp ink</b> to darken faded strokes.</p></div>`;

  const renderLensMount = () => {
    const m = $("#lblensmount", lb);
    if (!m) return;
    m.innerHTML = lensPanelHtml(im);
    m.querySelectorAll("[data-lbtab]").forEach(b => b.addEventListener("click", () => {
      LB.tab = b.dataset.lbtab;
      renderLensMount();
    }));
    m.querySelectorAll("[data-spotw]").forEach(el => {
      const toggleSpot = () => {
        const w = el.dataset.spotw;
        LB.hi = LB.hi === w ? "" : w;
        renderLensMount();
        m.querySelector(`[data-spotw="${CSS.escape(w)}"]`)?.focus({preventScroll: true});
      };
      el.addEventListener("click", toggleSpot);
      if (el.tagName !== "BUTTON") {
        el.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleSpot(); } });
      }
    });
    m.querySelectorAll("[data-qpick]").forEach(b => b.addEventListener("click", () => {
      const spots = im.lens?.spots || [];
      const target = spots[LB.quizIdx % spots.length];
      LB.quizPick = b.dataset.qpick;
      if (target && b.dataset.qpick === target.w) {
        LB.quizSolved = true;
        LB.hi = target.w;
      }
      renderLensMount();
    }));
    $("#lbquizreveal", m)?.addEventListener("click", () => {
      const spots = im.lens?.spots || [];
      const target = spots[LB.quizIdx % spots.length];
      if (target) { LB.quizSolved = true; LB.hi = target.w; renderLensMount(); }
    });
    $("#lbquiznext", m)?.addEventListener("click", () => {
      LB.quizIdx++;
      LB.quizPick = "";
      LB.quizSolved = false;
      LB.hi = "";
      renderLensMount();
    });
  };
  renderLensMount();

  lb.setAttribute("aria-label", title);
  lb.classList.add("on");
  for (const bgSel of ["#top", "#view"]) {
    const bgEl = $(bgSel);
    if (bgEl) { bgEl.inert = true; bgEl.setAttribute("aria-hidden", "true"); }
  }
  lbFit();

  const lbimg = $(".lbimg", lb), imgbox = $(".imgbox", lb), img = $(".imgbox img", lb), loupe = $("#lbloupe", lb), loupeCap = $("#lbloupecap", lb);
  const MAG = 2.6;
  const moveLoupeAt = (fx, fy, liftY = 0) => {
    if (!LB.loupe || !loupe) return;
    loupe.hidden = false;
    const LW = loupe.offsetWidth || 248, LH = loupe.offsetHeight || 144;
    const sRect = lbimg.getBoundingClientRect(), iRect = img.getBoundingClientRect();
    if (!iRect.width || !iRect.height) return;
    fx = Math.max(0, Math.min(1, fx));
    fy = Math.max(0, Math.min(1, fy));
    const px = iRect.left + fx * iRect.width, py = iRect.top + fy * iRect.height;
    const left = Math.max(8, Math.min(sRect.width - LW - 8, (px - sRect.left) - LW / 2));
    const rawTop = (py - sRect.top) - LH / 2 - liftY;
    const top = Math.max(8, Math.min(imgbox.clientHeight - LH - 8, rawTop));
    const bgW = Math.round(iRect.width * MAG), bgH = Math.round(iRect.height * MAG);
    loupe.style.left = Math.round(left) + "px";
    loupe.style.top = Math.round(top) + "px";
    const safeSrc = safeCssUrl(im.src);
    loupe.style.backgroundImage = safeSrc ? `url("${safeSrc}")` : "none";
    loupe.style.backgroundSize = `${bgW}px ${bgH}px`;
    loupe.style.backgroundPosition = `${Math.round(LW / 2 - fx * bgW)}px ${Math.round(LH / 2 - fy * bgH)}px`;
    loupe.classList.toggle("pinned", !!LB.pin);
    if (loupeCap) loupeCap.textContent = LB.pin ? "Pinned · tap scan to move" : "2.6× Magic Lens · tap to pin";
  };
  LB.recenterLoupe = () => { if (LB.loupe) moveLoupeAt(LB.pin ? LB.pin[0] : 0.5, LB.pin ? LB.pin[1] : 0.42); };
  const updateLoupeFromEvent = (clientX, clientY, isTouch = false) => {
    const iRect = img.getBoundingClientRect(), sRect = lbimg.getBoundingClientRect();
    if (!iRect.width || !iRect.height) return null;
    const fx = (clientX - iRect.left) / iRect.width, fy = (clientY - iRect.top) / iRect.height;
    if (fx < -0.04 || fx > 1.04 || fy < -0.04 || fy > 1.04) {
      if (!LB.pin && loupe) loupe.hidden = true;
      return null;
    }
    const LH = loupe?.offsetHeight || 144;
    const liftY = !isTouch ? 0 : ((clientY - sRect.top) > LH + 36 ? (LH / 2 + 32) : -(LH / 2 + 32));
    moveLoupeAt(fx, fy, liftY);
    return [Math.max(0, Math.min(1, fx)), Math.max(0, Math.min(1, fy))];
  };
  if (LB.loupe) setTimeout(() => moveLoupeAt(0.5, 0.42), 30);

  let down = null, dragged = false;
  imgbox.addEventListener("pointerdown", ev => {
    if (ev.pointerType !== "mouse" || ev.button !== 0 || LB.z <= 1) return;
    ev.preventDefault();
    down = [ev.clientX, ev.clientY, imgbox.scrollLeft, imgbox.scrollTop];
    dragged = false;
  });
  imgbox.addEventListener("pointermove", ev => {
    if (LB.loupe && !LB.pin && !down) updateLoupeFromEvent(ev.clientX, ev.clientY);
    if (!down) return;
    const dx = ev.clientX - down[0], dy = ev.clientY - down[1];
    if (Math.abs(dx) + Math.abs(dy) > 6) {
      if (!dragged) { dragged = true; imgbox.classList.add("dragging"); imgbox.setPointerCapture(ev.pointerId); }
      imgbox.scrollLeft = down[2] - dx; imgbox.scrollTop = down[3] - dy;
      if (LB.pin) moveLoupeAt(LB.pin[0], LB.pin[1]);
    }
  });
  imgbox.addEventListener("pointerleave", () => { if (LB.loupe && !LB.pin && loupe) loupe.hidden = true; });
  imgbox.addEventListener("scroll", () => { if (LB.loupe && LB.pin) moveLoupeAt(LB.pin[0], LB.pin[1]); }, {passive: true});
  img.addEventListener("touchmove", ev => {
    if (!LB.loupe || ev.touches.length !== 1) return;
    ev.preventDefault();
    LB.pin = null;
    updateLoupeFromEvent(ev.touches[0].clientX, ev.touches[0].clientY, true);
  }, {passive: false});
  const endPan = () => { if (down) { down = null; imgbox.classList.remove("dragging"); } };
  imgbox.addEventListener("pointerup", endPan);
  imgbox.addEventListener("pointercancel", endPan);
  img.addEventListener("click", ev => {
    if (dragged) { dragged = false; return; }
    if (LB.loupe) {
      if (LB.pin) { LB.pin = null; updateLoupeFromEvent(ev.clientX, ev.clientY); }
      else {
        const iRect = img.getBoundingClientRect();
        LB.pin = [Math.max(0, Math.min(1, (ev.clientX - iRect.left) / (iRect.width || 1))), Math.max(0, Math.min(1, (ev.clientY - iRect.top) / (iRect.height || 1)))];
        moveLoupeAt(LB.pin[0], LB.pin[1]);
      }
      return;
    }
    LB.z = LB.z > 1 ? 1 : 2.5;
    lbApply();
  });
  imgbox.addEventListener("click", e => { if (e.target === imgbox && !dragged) closeLightbox(); });
  $(".lbtools", lb).addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.nav) { const next = LB.list[idx + (+b.dataset.nav)]; if (next) openImage(next, true, +b.dataset.nav); return; }
    if (b.dataset.swap) { openImage(b.dataset.swap, true, 99); return; }
    if (b.dataset.lens === "loupe") {
      LB.loupe = !LB.loupe;
      LB.pin = null;
      b.setAttribute("aria-pressed", String(LB.loupe));
      imgbox.classList.toggle("loupe-on", LB.loupe);
      if (LB.loupe) moveLoupeAt(0.5, 0.42);
      else if (loupe) loupe.hidden = true;
      return;
    }
    if (b.dataset.lens === "ink") {
      LB.ink = !LB.ink;
      b.setAttribute("aria-pressed", String(LB.ink));
      img.classList.toggle("crisp", LB.ink);
      loupe?.classList.toggle("crisp", LB.ink);
      return;
    }
    const z = b.dataset.z; if (!z) return;
    LB.z = z === "fit" ? 1 : Math.max(1, Math.min(8, LB.z * (z === "in" ? 1.5 : 1 / 1.5)));
    lbApply();
    if (LB.loupe && LB.pin) moveLoupeAt(LB.pin[0], LB.pin[1]);
  });
  imgbox.classList.toggle("loupe-on", LB.loupe);
  loupe?.classList.toggle("crisp", LB.ink);
  $(".lbclose", lb).addEventListener("click", closeLightbox);
  // A link to a person replaces the viewer's history entry, so Back does not return to a closed viewer.
  lb.querySelectorAll(".who a").forEach(a => a.addEventListener("click", e => { e.preventDefault(); hideLightbox(); location.replace(a.href); }));
  if (!keepHistory && !(history.state && history.state.lightbox)) history.pushState({lightbox: 1}, "");
  if (!keepHistory) $(".lbclose", lb)?.focus();
  else if (focusNavDir === 99) ($("[data-swap]", lb) || $(".lbclose", lb))?.focus();
  else if (focusNavDir) ($(`button[data-nav="${focusNavDir}"]:not(:disabled)`, lb) || $(".lbclose", lb))?.focus();
}
function lbFit() {
  const box = $("#lightbox .imgbox"), im = IMG[LB.key]; if (!box || !im) return;
  // Fit the box; a small crop is enlarged, up to three times, so it can be read.
  LB.fitW = im.w * Math.min((box.clientWidth - 24) / im.w, (box.clientHeight - 24) / im.h, 3);
  lbApply();
}
function lbApply() {
  const box = $("#lightbox .imgbox"), img = $("#lightbox .imgbox img");
  if (img) img.style.width = Math.round(LB.fitW * LB.z) + "px";
  if (box) box.classList.toggle("zoomed", LB.z > 1);
}
function closeLightbox() {
  if (LB.closing) return;
  if (history.state && history.state.lightbox) { LB.closing = true; history.back(); }
  else hideLightbox();
}
function hideLightbox() {
  LB.closing = false;
  for (const bgSel of ["#top", "#view"]) {
    const bgEl = $(bgSel);
    if (bgEl) { bgEl.inert = false; bgEl.removeAttribute("aria-hidden"); }
  }
  const lb = $("#lightbox"); if (!lb || !lb.classList.contains("on")) return;
  lb.classList.remove("on"); lb.innerHTML = ""; LB.key = null; LB.list = [];
  if (LB.opener && document.contains(LB.opener)) LB.opener.focus({preventScroll: true});
  LB.opener = null;
}
addEventListener("resize", () => {
  if ($("#lightbox")?.classList.contains("on")) { lbFit(); LB.recenterLoupe?.(); }
});
addEventListener("keydown", e => {
  const lb = $("#lightbox"); if (!lb || !lb.classList.contains("on")) return;
  if (e.key === "Escape") return closeLightbox();
  if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && LB.list.length > 1 && LB.z <= 1) {
    const idx = LB.list.indexOf(LB.key), dir = e.key === "ArrowRight" ? 1 : -1, next = LB.list[idx + dir];
    if (next) { e.preventDefault(); openImage(next, true, dir); }
    return;
  }
  if (e.key === "Tab") {   // keep the keyboard inside the viewer while it is open, skipping links inside closed <details>
    const f = [...lb.querySelectorAll('button:not(:disabled), a[href], summary, [data-spotw][tabindex="0"]')]
      .filter(el => el.tagName === "SUMMARY" || !el.closest("details:not([open])"));
    if (!f.length) return;
    const i = f.indexOf(document.activeElement);
    e.preventDefault();
    const nextIdx = i < 0 ? 0 : (i + (e.shiftKey ? -1 : 1) + f.length) % f.length;
    f[nextIdx].focus();
  }
});

// ---------- home: a welcome, a search, the reader's own family, the stories and the other pages ----------
// Events with an exact date that fall today, or on the next day within a week that has any. Living people are
// left out, and so are dates the research notes grade as a lead, a possibility or a conflict, or outside the reader's family scope.
function onThisDay() {
  const MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  const scope = familyScope();
  const weak = e => /lead|possible|not recorded|conflict/i.test((e.ev || "").slice(0, 70));
  const verb = {Born: "was born", Died: "died", Christened: "was baptized", Baptized: "was baptized", Buried: "was buried"};
  const all = [];
  const add = (e, text, k, living = false) => {
    const m = /^(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})(?:\/(\d{2,4}))?$/.exec(e.d || "");
    const mStr = m ? (m[2][0].toUpperCase() + m[2].slice(1).toLowerCase()) : "";
    if (m && MON.indexOf(mStr) >= 0 && (living || !weak(e))) all.push({day: +m[1], mon: MON.indexOf(mStr), y: resolveDualYr(m[3], m[4]), text, k, pl: living ? "" : e.pl, living});
  };
  for (const k in P) {
    const p = P[k];
    if (!scope.has(k) || !p.n) continue;
    if (p.lv) {
      (p.ev || []).forEach(e => e.t === "Born" && add(e, `${p.n}'s birthday`, k, true));
    } else {
      (p.ev || []).forEach(e => verb[e.t] && add(e, `${p.n} ${verb[e.t]}`, k, false));
    }
  }
  for (const f in F) {
    const fam = F[f];
    if ((!scope.has(fam.h) && !scope.has(fam.w)) || !known(fam.h) || !known(fam.w)) continue;
    const lv = !!(P[fam.h].lv || P[fam.w].lv);
    (fam.ev || []).forEach(e => e.t === "Married" && add(e, lv ? `${P[fam.h].n} and ${P[fam.w].n}'s wedding anniversary` : `${P[fam.h].n} and ${P[fam.w].n} were married`, fam.h, lv));
  }
  const now = new Date();
  for (let off = 0; off < 7; off++) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + off);
    const hits = all.filter(x => x.mon === d.getMonth() && x.day === d.getDate()).sort((a, b) => ((b.living ? 1 : 0) - (a.living ? 1 : 0)) || (a.y - b.y));
    if (hits.length) return {off, d, hits: hits.slice(0, 6), year: d.getFullYear()};
  }
  return null;
}
function surprise() {
  const scope = familyScope();
  const mine = Object.keys(upMapC(ME.anchor)).filter(k => k !== ME.anchor && known(k) && !P[k].lv);
  const rich = mine.filter(k => (P[k].story || []).length || (P[k].img || []).length);
  const pool = rich.length > 5 ? rich : mine.length ? mine : [...scope].filter(k => known(k) && !P[k].lv);
  if (pool.length) location.hash = "#/p/" + pool[Math.floor(Math.random() * pool.length)];
}
function showHome() {
  current = "home"; stop();
  const me = ME.anchor, linked = viewYou(), scope = familyScope(), ownFilter = hasOwnBranchFilter();
  const hhSeeds = [me, ...spousesOf(me)].filter(x => P[x]);
  const gens = Math.max(0, ...hhSeeds.flatMap(s => Object.values(upMapC(s))));
  const people = [...scope].filter(known).length, stories = D.stories || [];
  const totalRecs = Object.keys(IMG).length;
  const recCount = Object.keys(IMG).filter(i => ownFilter
    ? ((IMG[i].people || []).length > 0 && IMG[i].people.some(k => scope.has(k)))
    : (!(IMG[i].people || []).length || IMG[i].people.some(k => scope.has(k)))).length;
  const close = [...new Set([me, ...spousesOf(me), ...parentsOf(me), ...parentsOf(me).flatMap(parentsOf)])].filter(known);
  const big = k => personCardHtml(k, relLabel(k));
  const founderYr = k => P[k]?.by ? (P[k].bq || "") + P[k].by : P[k]?.est ? "about " + P[k].est : (effBirthYear(k) ? "about " + effBirthYear(k) : "");
  const lines = myLines("own").slice(0, 8).map(l => {
    const fy = founderYr(l.founder);
    return `<a class="tile2" href="#/line/${encodeURIComponent(l.sn)}"><b>${esc(l.sn)}</b><span>${l.gens} generations${fy ? ", from " + esc(fy) : ""}</span></a>`;
  }).join("");
  const ownAnc = upMapC(me), ownLineNames = new Set(linesForRoots([me]).map(l => l.sn));
  const scopeLineNames = new Set([...linesForRoots(hhSeeds.length ? hhSeeds : [me]).map(l => l.sn), ...[...scope].map(k => P?.[k]?.sn).filter(Boolean)]);
  const scopeStories = stories.filter(st => {
    const pids = [...(st.people || []).map(x => String(x).replace(/^@|@$/g, "")), ...(st.steps || []).map(x => x.person)].filter(Boolean);
    if (pids.length) return pids.some(p => scope.has(p));
    return !st.line || scopeLineNames.has(st.line);
  });
  const shownStories = (!ownFilter && !scopeStories.length) ? stories : scopeStories;
  const storyRank = st => {
    if ((st.line && ownLineNames.has(st.line)) || (st.steps || []).some(x => x.person && x.person in ownAnc) || (st.people || []).some(x => String(x).replace(/^@|@$/g, "") in ownAnc)) return 0;
    if ((st.steps || []).some(x => x.person && scope.has(x.person)) || (st.people || []).some(x => scope.has(String(x).replace(/^@|@$/g, "")))) return 1;
    return 2;
  };
  const topStories = [...shownStories].sort((a, b) => storyRank(a) - storyRank(b)).slice(0, 3);
  const cuAll = (D.curiosities || []).length || ((D.partial && D.counts?.curiosities) || 0), cuOwn = (D.partial && !D.curiosities?.length) ? cuAll : (ownFilter ? (D.curiosities || []).filter(c => (c.people || []).some(p => scope.has(p))).length : cuAll);
  const plAll = (D.plats || []).length || ((D.partial && D.counts?.plats) || 0), plOwn = (D.partial && !D.plats?.length) ? plAll : (ownFilter ? (D.plats || []).filter(pl => platPeopleIds(pl).some(p => scope.has(p))).length : plAll);
  const nbAll = (D.neighborhoods || []).length || ((D.partial && D.counts?.neighborhoods) || 0), nbOwn = (D.partial && !D.neighborhoods?.length) ? nbAll : (ownFilter ? (D.neighborhoods || []).filter(nb => (nb.stops || []).some(s => (s.people || []).some(p => scope.has(p)))).length : nbAll);
  const vlAll = (D.villages || []).length || ((D.partial && D.counts?.villages) || 0), vlOwn = (D.partial && !D.villages?.length) ? vlAll : (ownFilter ? (D.villages || []).filter(vl => clusterPeopleIds(vl).some(p => scope.has(p))).length : vlAll);
  const allSv = buildAllService(), svAll = allSv.length || ((D.partial && D.counts?.service) || 0), svOwn = (D.partial && !allSv.length) ? svAll : (ownFilter ? allSv.filter(s => s.person && scope.has(s.person)).length : svAll);
  const allVy = buildAllVoyages(), vyAll = allVy.length || ((D.partial && D.counts?.voyages) || 0), vyOwn = (D.partial && !allVy.length) ? vyAll : (ownFilter ? allVy.filter(v => (v.people || []).some(p => scope.has(p))).length : vyAll);
  const sgAll = (D.signatures || []).length || ((D.partial && D.counts?.signatures) || 0), sgOwn = (D.partial && !D.signatures?.length) ? sgAll : (ownFilter ? (D.signatures || []).filter(s => (s.people || []).some(p => scope.has(p))).length : sgAll);
  const siHome = sideInfo();
  const scopeNote = siHome && !siHome.guestBridge ? ` across ${linked ? "your and " + esc(siHome.spName) + "'s" : esc(viewName()) + " and " + esc(siHome.spName) + "'s"} lines` : "";
  const withParts = [];
  if (shownStories.length) withParts.push(`${shownStories.length} ${shownStories.length === 1 ? "story" : "stories"}`);
  if (recCount) withParts.push(`${recCount} original ${recCount === 1 ? "record" : "records"}`);
  const day = onThisDay();
  const hello = ME.name ? `Welcome, ${esc(ME.name.split(" ")[0])}` : "Welcome";
  const myAge = linked && P[me]?.by ? Math.max(1, Math.min(100, new Date().getFullYear() - P[me].by)) : null;

  const allTiles = [
    {id: "years", own: true, href: myAge ? `#/years/age/${myAge}` : "#/years", title: myAge ? `Ancestors at age ${myAge}` : "Time machine & ages", desc: myAge ? `See where your ancestors lived and what they were doing at age ${myAge}, or scrub to any year.` : "Pick any year to see who was alive, or see what ancestors were doing at your age."},
    {id: "tree", own: true, href: "#/tree", title: "Family tree", desc: `${linked ? "Everyone you descend from" : `Everyone ${esc(viewName())} descends from`}, in one interactive chart.`},
    {id: "almanac", own: true, href: "#/almanac", title: "Family almanac", desc: "Browse all 12 months of family birthdays, anniversaries, weddings, and milestones."},
    ...(cuAll ? [{id: "curiosities", own: cuOwn > 0, href: "#/curiosities", title: "Cabinet of curiosities", desc: `${cuOwn || cuAll} short, true one-minute scenes from court rolls, wills, and parish margins.`}] : []),
    ...(nbAll ? [{id: "neighborhoods", own: nbOwn > 0, href: "#/neighborhoods", title: "Old neighborhoods", desc: `Walk the streets, churches, and workplaces of ${nbOwn || nbAll} family ${(nbOwn || nbAll) === 1 ? "city" : "cities"}.`}] : []),
    {id: "map", own: true, href: "#/map", title: "Map & journeys", desc: "Follow each family branch from Europe to America, year by year."},
    {id: "related", own: true, href: "#/related", title: "How are we related?", desc: "Pick any two people to trace their link, or explore double cousins and tangled roots."},
    ...(vyAll ? [{id: "voyages", own: vyOwn > 0, href: "#/voyages", title: "Across the Atlantic", desc: "Ships, ports, and crossings for the ancestors who came from Europe."}] : []),
    ...(svAll ? [{id: "service", own: svOwn > 0, href: "#/service", title: "Military service", desc: `${svOwn || svAll} relatives' wartime service, stop by stop on a map.`}] : []),
    ...((recCount || totalRecs) ? [{id: "records", own: recCount > 0 || !ownFilter, href: "#/records", title: "Records & photos", desc: `${recCount || totalRecs} saved documents and photographs you can inspect closely.`}] : []),
    {id: "timeline", own: true, href: "#/timeline", title: "Lifespan timeline", desc: "Every ancestor's life, century by century, grouped by family line."},
    {id: "work", own: true, href: "#/work", title: "Work & wealth", desc: "How the family made a living, and what they owned, across the centuries."},
    ...(vlAll ? [{id: "villages", own: vlOwn > 0, href: "#/villages", title: "Ancestral villages", desc: "Neighboring parishes where families stood as godparents, witnesses, and neighbors."}] : []),
    ...(plAll ? [{id: "plats", own: plOwn > 0, href: "#/plats", title: "Land & plats", desc: `${plOwn || plAll} frontier land grants, metes-and-bounds survey plats, and chains of title.`}] : []),
    ...(sgAll ? [{id: "signatures", own: sgOwn > 0, href: "#/signatures", title: "In their own hand", desc: `${sgOwn || sgAll} ancestor signatures, monograms, house marks, and seals.`}] : []),
    {id: "numbers", own: true, href: "#/numbers", title: "Numbers & survival", desc: "Lifespans, seasonal weddings, historical medicine, and names handed down."},
  ];
  const ownTiles = allTiles.filter(t => t.own);
  const widerOnly = allTiles.filter(t => !t.own);
  const featuredTiles = ownTiles.slice(0, 4);
  const extraTiles = ownTiles.slice(4);
  const renderTile = t => `<a class="tile2" href="${esc(t.href)}"><b>${esc(t.title)}</b><span>${esc(t.desc)}</span></a>`;

  $("#view").innerHTML = `<div class="home">
    <section class="hero" style="margin-top:0">
      <h1>${hello}</h1>
      <p class="lead">This is our family's history: ${people} people${scopeNote} over ${gens} generations${withParts.length ? `, with ${withParts.join(" and ")}` : ""}. Find someone you know, ${shownStories.length ? "read a story" : "trace a family line"}, or follow a family across the map.</p>
      <div class="search bigsearch"><label for="hq">Search people, places, ships, and stories</label>
        <input id="hq" type="search" autocomplete="off" placeholder="Type a name, town, ship, or topic (for example ${esc((P[parentsOf(me)[0]] || {}).sn || (myLines("own")[0] || {}).sn || "Smith")})"><div class="qres" id="hqres" role="listbox"></div></div>
    </section>
    ${close.length >= 2 ? `<section><h2>${linked ? "Start with you" : `Start with ${esc(viewName())}'s family`}</h2><p class="sub">Tap a name to read about that person. Each page leads on to their parents, and theirs.</p><div class="cards big">${close.map(big).join("")}</div></section>`
      : `<section><h2>The family lines</h2><p class="sub">Each surname, followed back as far as the records go.</p><div class="tilegrid">${lines}</div></section>`}
    ${shownStories.length ? `<section><h2>Read a story</h2><p class="sub">Each chapter tells how one branch of the family came to be where it is.</p>
      <div class="storylist">${topStories.map(st => `<a class="storycard" href="#/story/${esc(st.slug)}"><div class="storymeta"><span class="k">${esc(st.line ? "The " + st.line + " line" : "Family chapter")}</span><span class="readtime">${storyReadMins(st)} min read</span></div><h3>${esc(st.title)}</h3><p>${esc(st.subtitle)}</p></a>`).join("")}</div>
      <div class="homestorylinks">${shownStories.length > 3 ? `<a class="more" href="#/stories">All ${shownStories.length} branch chapters &rsaquo;</a>` : ""}${cuOwn ? `<a class="more" href="#/curiosities">Cabinet of curiosities: ${cuOwn} one-minute archive scenes &rsaquo;</a>` : ""}</div></section>` : ""}
    ${day ? `<section><h2>${day.off === 0 ? "On this day in the family" : `Coming up on ${day.d.getDate()} ${MONTHS_FULL[day.d.getMonth()]}`}</h2>
      <ul class="onthisday">${day.hits.map(x => {
        const span = day.year === x.y ? "this year" : `${day.year - x.y} ${day.year - x.y === 1 ? "year" : "years"} ago`;
        return `<li><span class="yr">${x.y}</span><a href="#/p/${x.k}">${esc(x.text)}</a> (${span})${x.pl ? `<div class="where">${esc(x.pl)}</div>` : ""}</li>`;
      }).join("")}</ul>
      <p style="margin:8px 0 0"><a class="more" href="#/almanac/${day.d.getMonth() + 1}/${day.d.getDate()}">Open the 12-month family almanac: check your birthday or anniversary &rsaquo;</a></p></section>` : ""}
    ${ME.email ? `<section class="askbox"><h2>Questions only you can answer</h2><p>Old photographs, voices, and the stories told around the table are the parts of this history no archive holds. Tap below to record a quick voice memory or upload a photo for your parents, grandparents, or aunts and uncles.</p><p style="margin:12px 0 0"><a class="btn" href="#/memories">Share a voice memory or photo &rsaquo;</a></p></section>` : ""}
    <section><h2>Explore the archive</h2>
      <div class="tilegrid">${featuredTiles.map(renderTile).join("")}</div>
      ${extraTiles.length ? `<details class="moreviews"><summary>All maps, charts &amp; archive tools (${extraTiles.length} more)</summary>
        <div class="tilegrid">${extraTiles.map(renderTile).join("")}</div>
        ${widerOnly.length ? `<p class="hint" style="margin:12px 0 0">Also on other branches of the wider family: ${widerOnly.map(t => `<a href="${esc(t.href)}">${esc(t.title)}</a>`).join(" · ")}.</p>` : ""}
      </details>` : ""}
      <p style="margin-top:16px"><button class="btn ghost" type="button" data-surprise>Surprise me: show me an ancestor</button></p>
    </section>
  </div>`;
  attachSearch($("#hq"), $("#hqres"), k => { location.hash = "#/p/" + k; });
}

// ---------- how are we related: kinship paths, double cousins, and pedigree collapse ----------
const REL = {a: null, b: null};
let ANCDAG_P = null, ANCDAG_F = null, ANCDAG = {};
function relPersonName(k) {
  if (known(k)) return P[k].n;
  if (k && k === D?.root && ROOTNAME) return ROOTNAME;
  return "Living relative";
}
function relShortName(k) {
  if (known(k)) return firstName(k);
  if (k && k === D?.root && ROOTNAME) return ROOTNAME;
  return "a living relative";
}
function ancTerm(d, sx) {
  if (d <= 1) return word(sx, "father", "mother", "parent");
  if (d === 2) return word(sx, "grandfather", "grandmother", "grandparent");
  return greats(d - 2, word(sx, "grandfather", "grandmother", "grandparent"));
}
function descTerm(d, sx) {
  if (d <= 1) return word(sx, "son", "daughter", "child");
  if (d === 2) return word(sx, "grandson", "granddaughter", "grandchild");
  return greats(d - 2, word(sx, "grandson", "granddaughter", "grandchild"));
}
function cousinTermFor(da, db, sx) {
  if (dtIsZero(da, db)) return da === 0 ? descTerm(db, sx) : ancTerm(da, sx);
  if (da === 1 && db === 1) return word(sx, "brother", "sister", "sibling");
  if (da === 1) return greats(db - 2, word(sx, "nephew", "niece", "nephew or niece"));
  if (db === 1) return greats(da - 2, word(sx, "uncle", "aunt", "uncle or aunt"));
  const deg = Math.min(da, db) - 1, rem = Math.abs(da - db);
  return `${ord(deg)} cousin${rem ? (rem === 1 ? " once removed" : rem === 2 ? " twice removed" : ` ${rem} times removed`) : ""}`;
}
function dtIsZero(da, db) { return da === 0 || db === 0; }
function pluralKinTerm(term) {
  if (!term) return "relatives";
  if (/\bcousin\b/.test(term)) return term.replace(/\bcousin\b/, "cousins");
  if (term === "brother" || term === "sister" || term === "sibling") return "siblings";
  return term + "s";
}
function joinPlain(arr) {
  if (!arr.length) return "";
  if (arr.length === 1) return arr[0];
  if (arr.length === 2) return `${arr[0]} and ${arr[1]}`;
  return `${arr.slice(0, -1).join(", ")}, and ${arr[arr.length - 1]}`;
}
function ancDag(desc) {
  if (!desc || !P?.[desc]) return null;
  if (ANCDAG_P !== P || ANCDAG_F !== F) { ANCDAG_P = P; ANCDAG_F = F; ANCDAG = {}; }
  if (ANCDAG[desc]) return ANCDAG[desc];
  const minDist = {[desc]: 0}, maxDist = {[desc]: 0}, down = {}, q = [desc];
  while (q.length) {
    const x = q.shift();
    for (const p of parentsOf(x)) {
      if (!down[p]) down[p] = [];
      if (!down[p].includes(x)) down[p].push(x);
      if (!(p in minDist)) {
        minDist[p] = minDist[x] + 1;
        maxDist[p] = minDist[p];
        q.push(p);
      }
    }
  }
  const ways = {[desc]: 1}, state = {};
  const countWays = x => {
    if (x in ways) return ways[x];
    if (state[x] === 1) return 0;
    state[x] = 1;
    let sum = 0;
    for (const c of (down[x] || [])) sum += countWays(c);
    state[x] = 2;
    return (ways[x] = sum);
  };
  const calcMax = x => {
    if (x === desc) return 0;
    if (state["m" + x] === 2) return maxDist[x];
    if (state["m" + x] === 1) return minDist[x] || 0;
    state["m" + x] = 1;
    let best = minDist[x] || 0;
    for (const c of (down[x] || [])) best = Math.max(best, calcMax(c) + 1);
    state["m" + x] = 2;
    return (maxDist[x] = best);
  };
  for (const x in minDist) {
    countWays(x);
    calcMax(x);
    if (down[x]) down[x].sort((a, b) => (minDist[a] - minDist[b]) || String(a).localeCompare(String(b)));
  }
  return (ANCDAG[desc] = {desc, minDist, maxDist, down, ways});
}
function collapseDiamond(desc, anc, maxPaths = 6) {
  const dag = ancDag(desc);
  if (!dag || !anc || anc === desc || !(anc in dag.minDist)) return null;
  const total = dag.ways[anc] || 0;
  if (total < 2) return null;
  // Best-first enumeration of distinct simple paths from anc down to desc, ordered shortest-first
  // while spreading across distinct split children before repeating sub-branches.
  const paths = [], seenSecond = new Set();
  const frontier = [{est: dag.minDist[anc], path: [anc]}];
  while (frontier.length && paths.length < maxPaths) {
    let bestIdx = 0;
    for (let i = 1; i < frontier.length; i++) {
      const fi = frontier[i], fb = frontier[bestIdx];
      const bi = fi.path.length > 1 && !seenSecond.has(fi.path[1]) ? -0.01 : 0;
      const bb = fb.path.length > 1 && !seenSecond.has(fb.path[1]) ? -0.01 : 0;
      if (fi.est + bi < fb.est + bb) bestIdx = i;
    }
    const cur = frontier.splice(bestIdx, 1)[0];
    const tail = cur.path[cur.path.length - 1];
    if (tail === desc) {
      paths.push(cur.path);
      if (cur.path.length > 1) seenSecond.add(cur.path[1]);
      continue;
    }
    for (const c of (dag.down[tail] || [])) {
      if (cur.path.includes(c)) continue;
      frontier.push({est: cur.path.length + (dag.minDist[c] || 0), path: [...cur.path, c]});
    }
    if (frontier.length > 140) {
      frontier.sort((x, y) => x.est - y.est);
      frontier.length = 100;
    }
  }
  if (paths.length < 2) return null;
  const minLen = Math.min(...paths.map(p => p.length));
  let pre = 0;
  while (pre < minLen - 1 && paths.every(p => p[pre] === paths[0][pre])) pre++;
  let suf = 0;
  while (suf < minLen - pre && paths.every(p => p[p.length - 1 - suf] === paths[0][paths[0].length - 1 - suf])) suf++;
  const upperTrunk = paths[0].slice(0, pre);
  const splitAt = upperTrunk[upperTrunk.length - 1];
  const lowerStem = paths[0].slice(paths[0].length - suf);
  const rejoinAt = lowerStem[0];
  const branches = paths.map(p => p.slice(pre, p.length - suf));
  const firstKids = [...new Set(branches.map(br => br[0]).filter(Boolean))];
  const splitMate = spousesOf(splitAt).find(m => m !== anc && firstKids.length && firstKids.every(c => parentsOf(c).includes(m))) || null;
  const topMate = upperTrunk.length > 1 ? (spousesOf(anc).find(m => parentsOf(upperTrunk[1]).includes(m)) || null) : splitMate;
  const rejoinEnds = [...new Set(branches.map(br => br[br.length - 1]).filter(Boolean))];
  const depths = [...new Set(paths.map(p => p.length - 1))];
  if (dag.maxDist[anc] && !depths.includes(dag.maxDist[anc])) depths.push(dag.maxDist[anc]);
  depths.sort((x, y) => x - y);
  return {desc, anc, total, paths, upperTrunk, splitAt, splitMate, topMate, lowerStem, rejoinAt, rejoinEnds, firstKids, branches, depths};
}
function tangledGatewaysForDesc(desc, sideTag = "") {
  const dag = ancDag(desc);
  if (!dag) return {gateways: [], upstream: [], multiCount: 0};
  const multi = Object.keys(dag.ways).filter(k => k !== desc && dag.ways[k] >= 2 && known(k) && !P[k].lv);
  const paired = new Set(), gateways = [], upstream = [];
  const sorted = [...multi].sort((a, b) => (dag.minDist[a] - dag.minDist[b]) || ((P[a].by || 9999) - (P[b].by || 9999)) || P[a].n.localeCompare(P[b].n));
  for (const k of sorted) {
    if (paired.has(k)) continue;
    const kids = dag.down[k] || [];
    if (kids.length >= 2) {
      const kidKey = [...kids].sort().join(",");
      const mate = spousesOf(k).find(m => !paired.has(m) && known(m) && !P[m].lv && dag.ways[m] >= 2 && [...(dag.down[m] || [])].sort().join(",") === kidKey) || null;
      let h = k, w = mate;
      if (w && P[h]?.sx === "F" && P[w]?.sx === "M") { h = mate; w = k; }
      paired.add(h);
      if (w) paired.add(w);
      const dm = collapseDiamond(desc, h, 6);
      gateways.push({
        desc, top: h, mate: w, total: dag.ways[h], minGen: dag.minDist[h], maxGen: dag.maxDist[h],
        kids, rejoinAt: dm ? dm.rejoinAt : desc, rejoinEnds: dm ? dm.rejoinEnds : [],
        depths: dm ? dm.depths : [dag.minDist[h]], sideTag,
      });
    } else {
      const mate = spousesOf(k).find(m => !paired.has(m) && known(m) && !P[m].lv && dag.ways[m] === dag.ways[k] && (dag.down[m] || [])[0] === kids[0]) || null;
      let h = k, w = mate;
      if (w && P[h]?.sx === "F" && P[w]?.sx === "M") { h = mate; w = k; }
      paired.add(h);
      if (w) paired.add(w);
      upstream.push({desc, top: h, mate: w, total: dag.ways[h], minGen: dag.minDist[h], maxGen: dag.maxDist[h], via: kids[0] || null, sideTag});
    }
  }
  gateways.sort((a, b) => (a.minGen - b.minGen) || (b.total - a.total) || ((P[a.top]?.by || 9999) - (P[b.top]?.by || 9999)));
  upstream.sort((a, b) => (a.minGen - b.minGen) || ((P[a.top]?.by || 9999) - (P[b.top]?.by || 9999)));
  return {gateways, upstream, multiCount: multi.length};
}
function tangledForSide(mode = SIDE) {
  const si = sideInfo();
  if (!si) {
    const r = parentsOf(ME.anchor).length ? ME.anchor : D?.root;
    return Object.assign({mode, filtered: false}, tangledGatewaysForDesc(r));
  }
  if (mode === "own") return Object.assign({mode, filtered: true}, tangledGatewaysForDesc(si.me, si.myLabel));
  if (mode === "spouse") return Object.assign({mode, filtered: true}, tangledGatewaysForDesc(si.sp, `${si.spName}'s side`));
  // Both sides: keep each spouse's own perspective for single-side collapses so generation counts read naturally,
  // and include any cross-spouse shared gateways under si.both when a child unites both trees.
  const ownT = tangledGatewaysForDesc(si.me, si.myLabel);
  const spT = tangledGatewaysForDesc(si.sp, `${si.spName}'s side`);
  const seen = new Set([...ownT.gateways.map(g => g.top), ...spT.gateways.map(g => g.top)]);
  const crossG = [], crossU = [];
  let multiSet = new Set();
  for (const r of [si.me, si.sp]) {
    const dag = ancDag(r);
    if (dag) for (const k in dag.ways) if (k !== r && dag.ways[k] >= 2 && known(k) && !P[k].lv) multiSet.add(k);
  }
  if (si.both) {
    const bothT = tangledGatewaysForDesc(si.both, "Both sides");
    const dagBoth = ancDag(si.both);
    if (dagBoth) for (const k in dagBoth.ways) if (k !== si.both && dagBoth.ways[k] >= 2 && known(k) && !P[k].lv) multiSet.add(k);
    for (const g of bothT.gateways) if (!seen.has(g.top) && (!g.mate || !seen.has(g.mate))) crossG.push(g);
    const seenU = new Set([...ownT.upstream.map(u => u.top), ...spT.upstream.map(u => u.top), ...seen]);
    for (const u of bothT.upstream) if (!seenU.has(u.top) && (!u.mate || !seenU.has(u.mate))) crossU.push(u);
  }
  const gateways = [...crossG, ...ownT.gateways, ...spT.gateways].sort((a, b) => (a.minGen - b.minGen) || (b.total - a.total));
  const upstream = [...crossU, ...ownT.upstream, ...spT.upstream].sort((a, b) => (a.minGen - b.minGen));
  return {mode, filtered: false, gateways, upstream, multiCount: multiSet.size};
}
function collateralLcaGroups(a, b) {
  if (!a || !b || a === b) return [];
  const A = upPrev(a), B = upPrev(b);
  if ((b in A.d) || (a in B.d)) return [];
  const dagA = ancDag(a), dagB = ancDag(b);
  const common = new Set(Object.keys(A.d).filter(x => x in B.d));
  if (!common.size) return [];
  const lcas = [...common].filter(x => {
    const kids = new Set([...(dagA?.down[x] || []), ...(dagB?.down[x] || [])]);
    for (const c of kids) if (common.has(c)) return false;
    return true;
  });
  const down = (U, top, to) => { const out = []; let x = top; while (x !== to) { x = U.prev[x]; out.push(x); } return out; };
  const used = new Set(), groups = [];
  lcas.sort((x, y) => (A.d[x] + B.d[x]) - (A.d[y] + B.d[y]) || String(x).localeCompare(String(y)));
  for (const x of lcas) {
    if (used.has(x)) continue;
    const lx = down(A, x, a), rx = down(B, x, b);
    const mate = spousesOf(x).find(m => !used.has(m) && lcas.includes(m) && down(A, m, a)[0] === lx[0] && down(B, m, b)[0] === rx[0]) || null;
    let top = x, co = mate;
    if (co && P[top]?.sx === "F" && P[co]?.sx === "M") { top = mate; co = x; }
    used.add(top);
    if (co) used.add(co);
    const da = A.d[top], db = B.d[top];
    groups.push({top, mate: co, da, db, left: down(A, top, a), right: down(B, top, b), term: cousinTermFor(da, db, P[b]?.sx)});
  }
  groups.sort((x, y) => (x.da + x.db) - (y.da + y.db) || Math.min(x.da, x.db) - Math.min(y.da, y.db));
  return groups;
}
function personTangledInfo(k) {
  if (!k || !known(k)) return null;
  const si = sideInfo();
  const candidates = [];
  if (ME.anchor && P?.[ME.anchor]) candidates.push({desc: ME.anchor, mine: viewYou(), who: viewYou() ? "your" : `${viewName()}'s`, whoCap: viewYou() ? "Your" : `${viewName()}'s`});
  if (si?.sp) candidates.push({desc: si.sp, mine: false, who: `${si.spName}'s`, whoCap: `${si.spName}'s`});
  for (const sp of spousesOf(ME.anchor)) {
    if (sp !== si?.sp && P?.[sp]) {
      const nm = known(sp) ? `${firstName(sp)}'s` : `${word(P[sp]?.sx, "husband", "wife", "spouse")}'s`;
      candidates.push({desc: sp, mine: false, who: viewYou() ? `your ${nm}` : nm, whoCap: viewYou() ? `Your ${nm}` : nm[0].toUpperCase() + nm.slice(1)});
    }
  }
  if (D?.root && !candidates.some(c => c.desc === D.root)) candidates.push({desc: D.root, mine: false, who: `${ROOTNAME}'s`, whoCap: `${ROOTNAME}'s`});
  let hit = null;
  for (const c of candidates) {
    const dm = collapseDiamond(c.desc, k, 6);
    if (dm) { hit = Object.assign({}, c, {dm}); break; }
  }
  const cousinSpouses = [];
  for (const sp of spousesOf(k)) {
    if (!known(sp)) continue;
    const gs = collateralLcaGroups(k, sp);
    if (gs.length) cousinSpouses.push({sp, groups: gs});
  }
  if (!hit && !cousinSpouses.length) return null;
  return { dm: hit ? hit.dm : null, who: hit ? hit.who : "", whoCap: hit ? hit.whoCap : "", mine: hit ? hit.mine : false, cousinSpouses };
}
function personTangledHtml(k, info) {
  if (!info) return "";
  const parts = [];
  if (info.dm) {
    const dm = info.dm, p = P[k];
    const rels = dm.depths.map(d => ancTerm(d, p?.sx));
    const times = dm.total === 2 ? "twice over" : `${dm.total} times over`;
    const relText = rels.length > 1 ? `both ${info.who} ${joinPlain(rels)}` : `${info.who} ${rels[0]} ${times}`;
    let body = "";
    if (dm.splitAt === k) {
      const mateStr = dm.splitMate && known(dm.splitMate) ? ` and ${esc(P[dm.splitMate].n)}` : "";
      const kidsStr = joinPlain(dm.firstKids.map(c => esc(relPersonName(c))));
      body = `${esc(info.whoCap)} family descends from ${esc(firstName(k))}${mateStr} along <b>${dm.total} separate lines</b> (${esc(relText)}), branching through ${kidsStr} and reuniting in ${esc(relPersonName(dm.rejoinAt))}.`;
    } else {
      body = `${esc(info.whoCap)} family reaches ${esc(firstName(k))} along <b>${dm.total} separate lines</b> (${esc(relText)}), splitting below at ${esc(relPersonName(dm.splitAt))} and reuniting in ${esc(relPersonName(dm.rejoinAt))}.`;
    }
    const pills = dm.branches.slice(0, 4).map((br, idx) => {
      const firstC = br[0], lastC = br[br.length - 1];
      const span = firstC && lastC && firstC !== lastC ? `${esc(relPersonName(firstC))} &rarr; ${esc(relPersonName(lastC))}` : esc(relPersonName(firstC || dm.rejoinAt));
      return `<span class="ptangledline"><b>Line ${idx + 1}</b> ${span}</span>`;
    }).join("");
    parts.push(`<div class="ptangledrow">
      <div class="ptangledbadge">Tangled roots &middot; ${dm.total} lines of descent</div>
      <p>${body}</p>
      ${pills ? `<div class="ptangledlines">${pills}</div>` : ""}
      <a class="btn ghost ptangledbtn" href="#/related/${dm.desc}/${k}">See parallel descent chart &rsaquo;</a>
    </div>`);
  }
  for (const cs of info.cousinSpouses) {
    const gs = cs.groups;
    const double = gs.length >= 2;
    const desc = gs.slice(0, 3).map(g => {
      const pair = g.mate && known(g.mate) ? `${esc(relPersonName(g.top))} &amp; ${esc(P[g.mate].n)}` : esc(relPersonName(g.top));
      return `${esc(pluralKinTerm(g.term))} through ${pair}`;
    }).join("; and ");
    parts.push(`<div class="ptangledrow cousin">
      <div class="ptangledbadge">${double ? `Double-cousin marriage &middot; ${gs.length} shared lines` : "Cousin marriage"}</div>
      <p>${esc(firstName(k))} and ${esc(P[cs.sp].n)} were ${desc}.</p>
      <a class="btn ghost ptangledbtn" href="#/related/${k}/${cs.sp}">See how they were related &rsaquo;</a>
    </div>`);
  }
  return `<div class="ptangled">${parts.join("")}</div>`;
}
let UPPREV_P = null, UPPREV_F = null;
const UPPREV_CACHE = {};
function upPrev(k) {
  if (UPPREV_P !== P || UPPREV_F !== F) {
    UPPREV_P = P; UPPREV_F = F;
    for (const ck of Object.keys(UPPREV_CACHE)) delete UPPREV_CACHE[ck];
  }
  if (UPPREV_CACHE[k]) return UPPREV_CACHE[k];
  const d = {[k]: 0}, prev = {}, q = [k];
  while (q.length) { const x = q.shift(); for (const p of parentsOf(x)) if (!(p in d)) { d[p] = d[x] + 1; prev[p] = x; q.push(p); } }
  return (UPPREV_CACHE[k] = {d, prev});
}
function kinPath(a, b) {
  const A = upPrev(a), B = upPrev(b);
  let top = null;
  for (const x in A.d) if (x in B.d && (!top || A.d[x] + B.d[x] < A.d[top] + B.d[top])) top = x;
  if (!top) return null;
  const down = (U, from) => { const out = []; let x = top; while (x !== from) { x = U.prev[x]; out.push(x); } return out; };
  const mate = spousesOf(top).find(m => m in A.d && m in B.d && A.d[m] === A.d[top] && B.d[m] === B.d[top]) || null;
  return {top, mate, left: down(A, a), right: down(B, b)};
}
function marriageBridge(a, b) {
  // Closest blood relative x of a whose spouse y is related by blood to b.
  const ancA = upMapC(a), pool = new Set();
  const q = Object.keys(ancA);
  for (const x of q) pool.add(x);
  const dq = [...q];
  while (dq.length) {
    const x = dq.shift();
    for (const c of childrenOf(x)) if (!pool.has(c)) { pool.add(c); dq.push(c); }
  }
  let best = null, bestScore = Infinity;
  for (const x of pool) {
    if (x === a) continue;
    const p1 = kinPath(a, x);
    if (!p1) continue;
    const d1 = p1.left.length + p1.right.length;
    if (d1 >= bestScore) continue;
    for (const y of spousesOf(x)) {
      const p2 = y === b ? {top: b, mate: null, left: [], right: []} : kinPath(y, b);
      if (!p2) continue;
      const score = d1 + (p2.left.length + p2.right.length) * 0.05;
      if (score < bestScore) { bestScore = score; best = {x, y, p1, p2}; }
    }
  }
  return best;
}
function renderDiamondHtml(dm, card, stem) {
  const upperHtml = dm.upperTrunk.map((u, idx) => {
    const isSplit = idx === dm.upperTrunk.length - 1;
    const mate = isSplit ? dm.splitMate : (idx === 0 ? dm.topMate : (spousesOf(u).find(m => parentsOf(dm.upperTrunk[idx + 1]).includes(m)) || null));
    return `${idx > 0 ? `<div class="relcenter">${stem}</div>` : ""}<div class="reltop">${card(u, isSplit ? "Shared ancestor" : "")}${mate ? card(mate, isSplit ? "Shared ancestor" : "") : ""}</div>`;
  }).join("");
  const kidNames = joinPlain(dm.firstKids.map(c => esc(relPersonName(c))));
  const colClass = `cols-${Math.min(4, Math.max(2, dm.branches.length))}`;
  const colsHtml = dm.branches.map((br, bi) => {
    const gens = dm.paths[bi].length - 1;
    const firstC = br[0];
    const otherPar = !dm.splitMate && firstC ? parentsOf(firstC).find(p => p !== dm.splitAt && known(p)) : null;
    const viaSub = `${gens} generations${firstC ? " · via " + esc(relShortName(firstC)) : ""}${otherPar ? " (with " + esc(P[otherPar].n) + ")" : ""}`;
    const body = br.map((k, idx) => {
      let role = "";
      if (idx === 0) role = `${word(P[k]?.sx, "Son", "Daughter", "Child")} of ${esc(relShortName(dm.splitAt))}`;
      else if (idx === br.length - 1 && br.length > 1) role = `${word(P[k]?.sx, "Father", "Mother", "Parent")} of ${esc(relShortName(dm.rejoinAt))}`;
      return stem + card(k, role);
    }).join("");
    return `<div class="relbranchcol"><div class="relcolhead"><b>Line ${bi + 1}</b><span>${viaSub}</span></div>${body}</div>`;
  }).join("");
  const ends = dm.rejoinEnds;
  let rejoinText = `The ${dm.branches.length} branches come back together in <b>${esc(relPersonName(dm.rejoinAt))}</b>.`;
  if (ends.length === 2 && spousesOf(ends[0]).includes(ends[1]) && known(ends[0]) && known(ends[1])) {
    const cRel = relation(ends[0], ends[1], true);
    const cNote = cRel ? ` (${esc(pluralKinTerm(cRel))} who married)` : " (who married)";
    rejoinText = `<b>${esc(P[ends[0]].n)}</b> and <b>${esc(P[ends[1]].n)}</b>${cNote} had <b>${esc(relPersonName(dm.rejoinAt))}</b>. <a class="relinline" href="#/related/${ends[0]}/${ends[1]}">See their cousin link &rsaquo;</a>`;
  }
  const lowerHtml = `<div class="relcols one"><div>${dm.lowerStem.map((k, idx) => (idx === 0 ? stem : stem) + card(k, idx === 0 ? "Lines reunite here" : "")).join("")}</div></div>`;
  const moreNote = dm.total > dm.branches.length ? `<p class="hint">Showing the ${dm.branches.length} shortest paths out of ${dm.total} total lines of descent.</p>` : "";
  return `<p class="hint">Read down from parent to child: the line splits into ${dm.branches.length} cousin branches and comes back together below.</p>
    ${upperHtml}
    <div class="relfork"><span class="relpill">Splits into ${dm.branches.length} lines</span><span>Through ${kidNames}</span></div>
    <div class="relbranches ${colClass}">${colsHtml}</div>
    <div class="relrejoin"><span class="relpill reunite">Lines reunite</span><span>${rejoinText}</span></div>
    ${lowerHtml}${moreNote}`;
}
function tangledExplorerHtml(activeA, activeB) {
  const tg = tangledForSide(SIDE);
  const si = sideInfo();
  const whose = sideWhosePlain(SIDE);
  if (!tg.gateways.length) {
    if (si && SIDE !== "both") {
      const otherT = tangledForSide("both");
      const otherNote = otherT.gateways.length
        ? ` (${otherT.gateways.length} multi-line ancestral ${otherT.gateways.length === 1 ? "couple appears" : "couples appear"} when viewing both sides)`
        : "";
      return `<section class="tangledsec" id="tangledroots">
        <h2>Double cousins &amp; tangled roots</h2>
        <p class="sub">No multiple-line ancestors have been found on ${esc(whose)} side of the tree yet${esc(otherNote)}.</p>
        ${otherT.gateways.length ? `<p><button class="btn ghost" type="button" data-side="both">Show both sides</button></p>` : ""}
      </section>`;
    }
    return "";
  }
  const cards = tg.gateways.map(g => {
    const coupleName = g.mate ? `${esc(P[g.top].n)} &amp; ${esc(P[g.mate].n)}` : esc(P[g.top].n);
    const coupleYrs = g.mate ? `${esc(yearsOf(g.top))} &middot; ${esc(yearsOf(g.mate))}` : esc(yearsOf(g.top));
    const mine = g.desc === ME.anchor && viewYou();
    const whoPoss = mine ? "your" : `${esc(relPersonName(g.desc))}'s`;
    const baseNoun = g.mate ? "grandparents" : word(P[g.top]?.sx, "grandfather", "grandmother", "grandparent");
    const genTerms = g.depths.map(d => d <= 1 ? (g.mate ? "parents" : ancTerm(1, P[g.top]?.sx)) : d === 2 ? baseNoun : greats(d - 2, baseNoun));
    const genStr = `${whoPoss} ${genTerms.join(" &amp; ")}`;
    const kidsStr = joinPlain(g.kids.map(c => esc(relPersonName(c))));
    const ends = g.rejoinEnds;
    const isMarriedEnds = ends.length === 2 && spousesOf(ends[0]).includes(ends[1]) && known(ends[0]) && known(ends[1]);
    const reuniteWho = isMarriedEnds
      ? `${esc(relPersonName(g.rejoinAt))} (child of ${esc(P[ends[0]].n)} &amp; ${esc(P[ends[1]].n)})`
      : esc(relPersonName(g.rejoinAt));
    const active = (activeA === g.desc && (activeB === g.top || (g.mate && activeB === g.mate))) || (activeB === g.desc && (activeA === g.top || (g.mate && activeA === g.mate)));
    const sideBadge = SIDE === "both" && g.sideTag ? `<span class="tgside">${esc(g.sideTag)}</span>` : "";
    return `<article class="tgcard${active ? " on" : ""}">
      <div class="tgtop"><span class="tgcount">${g.total} lines of descent</span>${sideBadge}</div>
      <h3><a href="#/related/${g.desc}/${g.top}">${coupleName}</a></h3>
      <div class="tgyrs">${coupleYrs} &middot; ${genStr}</div>
      <dl class="tgmeta">
        <div><dt>Branches through</dt><dd>${kidsStr}</dd></div>
        <div><dt>Reunites in</dt><dd>${reuniteWho}</dd></div>
      </dl>
      <div class="tglinks">
        <a class="btn ghost" href="#/related/${g.desc}/${g.top}">${active ? "Viewing parallel paths" : "See parallel paths &rsaquo;"}</a>
        ${isMarriedEnds ? `<a class="tglink2" href="#/related/${ends[0]}/${ends[1]}">Cousin marriage &rsaquo;</a>` : ""}
      </div>
    </article>`;
  }).join("");
  const upHtml = tg.upstream.length ? `<details class="tgupstream"><summary>Also ${tg.upstream.length} earlier ${tg.upstream.length === 1 ? "ancestor" : "ancestors"} reached along multiple lines above ${tg.gateways.length === 1 ? "this couple" : "these couples"}</summary>
    <div class="tgupchips">${tg.upstream.map(u => {
      const nm = u.mate ? `${esc(P[u.top].n)} &amp; ${esc(P[u.mate].n)}` : esc(P[u.top].n);
      return `<a class="tgupchip" href="#/related/${u.desc}/${u.top}">${nm} <span>(${u.total} lines)</span></a>`;
    }).join("")}</div></details>` : "";
  return `<section class="tangledsec" id="tangledroots">
    <h2>Double cousins &amp; tangled roots</h2>
    <p class="sub">In small farming parishes, island settlements, and frontier counties, cousin lines often crossed a few generations later. On ${esc(whose)} side, <b>${tg.multiCount} ${tg.multiCount === 1 ? "ancestor is" : "ancestors are"}</b> reached along two or more separate family lines, anchored at <b>${tg.gateways.length} branch-splitting ${tg.gateways.length === 1 ? "founder or couple" : "couples and founders"}</b>. Tap one to draw the parallel descent chart above.</p>
    <div class="tggrid">${cards}</div>
    ${upHtml}
  </section>`;
}
function showRelated(a, b) {
  current = "related"; stop();
  const si = sideInfo();
  if (si && SIDE !== "both" && a) {
    if (a === si.sp) SIDE = "spouse";
    else if (a === si.me) SIDE = "own";
    else if (si.both && a === si.both) SIDE = "both";
  }
  let defA = known(sideTreeRoot()) ? sideTreeRoot() : (known(ME.anchor) ? ME.anchor : null);
  if (!defA) {
    const base = sideTreeRoot() || ME.anchor || D?.root;
    if (base && P?.[base]) {
      const ancEntries = Object.entries(upMapC(base)).filter(([k]) => known(k) && !P[k]?.lv).sort((x, y) => x[1] - y[1]);
      if (ancEntries.length) defA = ancEntries[0][0];
    }
  }
  a = a || defA;
  REL.a = a; REL.b = b || null;
  const whoA = a && (known(a) || a === D?.root) ? relPersonName(a) : "", whoB = b && (known(b) || b === D?.root) ? relPersonName(b) : "";
  const card = (k, role = "") => known(k)
    ? `<a class="card" href="#/p/${k}">${role ? `<div class="k">${role}</div>` : ""}<div class="nm">${esc(P[k].n)}</div><div class="yr">${esc(yearsOf(k))}</div></a>`
    : `<div class="card lv">${role ? `<div class="k">${role}</div>` : ""}<div class="nm">${esc(relPersonName(k))}</div></div>`;
  const stem = '<div class="relstem"></div>';
  let out = `<p class="sub">Choose a second person above, or pick one of the tangled-root couples below to trace parallel lines of descent.</p>`;
  if (a && b && a === b) out = `<p class="relsay">That is the same person twice. Choose someone else.</p>`;
  else if (a && b) {
    const mine = a === ME.anchor && viewYou();
    const whoPoss = mine ? "your" : `${esc(relPersonName(a))}'s`;
    const dagA = ancDag(a), dagB = ancDag(b);
    const bAncOfA = dagA && (b in dagA.minDist) && (dagA.ways[b] || 0) >= 2;
    const aAncOfB = !bAncOfA && dagB && (a in dagB.minDist) && (dagB.ways[a] || 0) >= 2;
    if (bAncOfA || aAncOfB) {
      const desc = bAncOfA ? a : b, anc = bAncOfA ? b : a;
      const dm = collapseDiamond(desc, anc, 6);
      if (dm) {
        const terms = dm.depths.map(d => bAncOfA ? ancTerm(d, P[b]?.sx) : descTerm(d, P[b]?.sx));
        const termText = terms.length > 1 ? `${whoPoss} ${terms.map(esc).join(` and also ${whoPoss} `)}` : `${whoPoss} ${esc(terms[0])}`;
        const say = `${esc(relPersonName(b))} is ${termText} (${dm.total} separate lines of descent).`;
        out = `<p class="relsay">${say}</p>${renderDiamondHtml(dm, card, stem)}`;
      }
    } else {
      const lcaGroups = collateralLcaGroups(a, b);
      const alsoMarried = spousesOf(a).includes(b);
      if (lcaGroups.length >= 2) {
        const summary = joinPlain(lcaGroups.slice(0, 4).map(g => {
          const pair = g.mate ? `${esc(relPersonName(g.top))} and ${esc(relPersonName(g.mate))}` : esc(relPersonName(g.top));
          return `<b>${esc(pluralKinTerm(g.term))}</b> through ${pair}`;
        }));
        const col = ks => ks.map(k => stem + card(k)).join("");
        const bridges = lcaGroups.slice(0, 4).map((g, gi) => `<div class="relbridgecard">
          <div class="relbridgehead"><span class="relpill">Shared line ${gi + 1} of ${lcaGroups.length}</span><span>${esc(g.term)}</span></div>
          <div class="reltop">${card(g.top)}${g.mate ? card(g.mate) : ""}</div>
          <div class="relcols"><div>${col(g.left)}</div><div>${col(g.right)}</div></div>
        </div>`).join("");
        out = `<p class="relsay">${esc(relPersonName(b))} and ${mine ? "you" : esc(relPersonName(a))} share <b>${lcaGroups.length} separate ancestral lines</b> (${lcaGroups.length === 2 ? "double cousins" : "multiple cousin ties"}): ${summary}.${alsoMarried ? " They also married each other." : ""}</p>
          <p class="hint">Each box below traces one independent common ancestor or couple from parent to child.</p>
          <div class="reldoublegrid">${bridges}</div>`;
      } else {
        let path = kinPath(a, b), via = "";
        // No shared ancestor: try through a husband or wife on either side.
        if (!path) for (const m of spousesOf(b)) { const p2 = kinPath(a, m); if (p2) { path = p2; via = `${relPersonName(b)} married ${relPersonName(m)}.`; break; } }
        if (!path) for (const m of spousesOf(a)) { const p2 = kinPath(m, b); if (p2) { path = p2; via = `${relPersonName(a)} married ${relPersonName(m)}.`; break; } }
        const r = relation(a, b);
        const say = r && r !== "you" ? `${esc(relPersonName(b))} is ${whoPoss} ${esc(r.replace(" of your ", mine ? " of your " : " of their "))}.${alsoMarried && r !== "husband" && r !== "wife" && r !== "spouse" ? " They also married each other." : ""}` : "";
        if (!path) {
          // Not related by blood: do the two lines meet later, in someone descended from both, or through a marriage bridge?
          const dn = k => { const d = {[k]: 0}, q = [k]; while (q.length) { const x = q.shift(); for (const c of childrenOf(x)) if (!(c in d)) { d[c] = d[x] + 1; q.push(c); } } return d; };
          const da = dn(a), db = dn(b);
          let meet = null;
          for (const x in da) if (x in db && (!meet || da[x] + db[x] < da[meet] + db[meet])) meet = x;
          if (meet) {
            const rb = a === ME.anchor ? relLabel(b) : "";
            out = `<p class="relsay">${mine ? "You" : esc(relPersonName(a))} and ${esc(relPersonName(b))} are not related to each other by blood${rb ? ` (${esc(relPersonName(b))} is ${esc(rb[0].toLowerCase() + rb.slice(1))})` : ""}. Their two families come together in ${known(meet) ? esc(relPersonName(meet)) : "a living relative"}, who descends from both.</p><div class="reltop">${card(meet)}</div>`;
          } else {
            const br = marriageBridge(a, b);
            if (br) {
              const rx = relation(a, br.x, true), ry = relation(br.y, b, true);
              const whoX = rx ? `${whoPoss} ${esc(rx)} ${esc(relPersonName(br.x))}` : esc(relPersonName(br.x));
              const whoY = ry && ry !== "you" ? `, and ${esc(relPersonName(b))} is ${esc(known(br.y) ? firstName(br.y) : relPersonName(br.y))}'s ${esc(ry)}` : "";
              const col = ks => ks.map(k => stem + card(k)).join("");
              const p2 = br.p2, one = !p2.left.length || !p2.right.length;
              out = `<p class="relsay">${mine ? "You" : esc(relPersonName(a))} and ${esc(relPersonName(b))} are connected by marriage: ${whoX} married ${esc(relPersonName(br.y))}${whoY}.</p>
                <div class="reltop">${card(br.x)}${card(br.y)}</div>
                ${br.y !== b ? `<p class="hint" style="margin-top:18px">${esc(known(br.y) ? firstName(br.y) : relPersonName(br.y))}'s blood link to ${esc(relPersonName(b))}:</p>
                <div class="reltop">${card(p2.top)}${p2.mate ? card(p2.mate) : ""}</div>
                <div class="relcols${one ? " one" : ""}">${p2.left.length ? `<div>${col(p2.left)}</div>` : ""}${p2.right.length ? `<div>${col(p2.right)}</div>` : ""}</div>` : ""}`;
            } else {
              out = `<p class="relsay">The tree does not yet show a link between ${esc(relPersonName(a))} and ${esc(relPersonName(b))}.</p>`;
            }
          }
        } else {
          const col = ks => ks.map(k => stem + card(k)).join("");
          const one = !path.left.length || !path.right.length;
          out = `${say ? `<p class="relsay">${say}</p>` : ""}${via ? `<p class="sub">${esc(via)} The chart shows the link by blood.</p>` : ""}
            <p class="hint">${one ? "Read down the chart, from parent to child." : "Both lines come down from the same " + (path.mate ? "couple" : "ancestor") + " at the top. Read each side from parent to child."}</p>
            <div class="reltop">${card(path.top)}${path.mate ? card(path.mate) : ""}</div>
            <div class="relcols${one ? " one" : ""}">${path.left.length ? `<div>${col(path.left)}</div>` : ""}${path.right.length ? `<div>${col(path.right)}</div>` : ""}</div>`;
        }
      }
    }
  }
  const subHint = k => k && known(k) ? `<p class="hint">${esc(yearsOf(k))}${k !== ME.anchor && relLabel(k) ? " · " + esc(relLabel(k)) : ""}</p>` : "";
  const swapBar = a && b ? `<div class="relswapbar"><a class="btn ghost" href="#/related/${b}/${a}">Swap direction</a><a class="btn ghost" href="#/related/${a}">Clear second person</a></div>` : "";
  $("#view").innerHTML = `<div class="related"><h1>How are we related?</h1>
    <p class="sub">Pick any two people in the family to see the link between them, or explore ancestors reached along more than one family line.</p>
    ${sideSwitchHtml()}
    <div class="pickers">
      <div class="search"><label for="ra">First person</label><input id="ra" type="search" autocomplete="off" placeholder="Type a name" value="${esc(whoA)}"><div class="qres" id="rares" role="listbox"></div>${subHint(a)}</div>
      <div class="search"><label for="rb">Second person</label><input id="rb" type="search" autocomplete="off" placeholder="Type a name" value="${esc(whoB)}"><div class="qres" id="rbres" role="listbox"></div>${subHint(b)}</div>
    </div>
    ${swapBar}
    <div id="relout">${out}</div>
    ${tangledExplorerHtml(a, b)}</div>`;
  attachSearch($("#ra"), $("#rares"), k => { location.hash = `#/related/${k}/${b || ""}`; }, {keepValue: true, peopleOnly: true});
  attachSearch($("#rb"), $("#rbres"), k => { location.hash = `#/related/${a || k}/${a ? k : ""}`; }, {keepValue: true, peopleOnly: true});
}

addEventListener("DOMContentLoaded", boot);
