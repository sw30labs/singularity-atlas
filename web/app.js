/* The Singularity Atlas — frontend.
   Polls /api/state, drives the globe.gl globe, panels, brief, radar, archive. */

"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

let STATE = null;
let GLOBE_DATA = null;
let QUOTES = [];
let quoteIdx = 0;

/* ---------------- utils ---------------- */

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function relTime(iso) {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (isNaN(t)) return "";
  const ahead = t - Date.now();
  const future = ahead > 0;
  const s = Math.abs(ahead) / 1000;
  if (s < 60) return future ? "soon" : "just now";
  let label;
  if (s < 3600) label = `${Math.floor(s / 60)}m`;
  else if (s < 86400) label = `${Math.floor(s / 3600)}h`;
  else label = `${Math.floor(s / 86400)}d`;
  return future ? `in ${label}` : `${label} ago`;
}

/* Launch Library uses midnight UTC as a placeholder when the NET is not set. */
function storyWhen(s) {
  const status = (s && s.extra && s.extra.status) || "";
  const iso = (s && s.published_at) || "";
  if (/determin/i.test(status) && /T00:00:00(?:\.000)?Z$/.test(iso)) return "TBD";
  return relTime(iso);
}

function syncBriefIndex(text) {
  const si = STATE && STATE.si;
  if (!si || typeof si.si !== "number" || !text) return text;
  const epoch = (si.epoch && si.epoch.name) || "";
  const head = `The Singularity Index reads **${Number(si.si).toFixed(1)}/100** — ${epoch}.`;
  const days = si.countdown && si.countdown.days;
  const target = si.countdown && si.countdown.target;
  const since = STATE?.milestone?.first_confirmed;
  const singular = (si.epoch?.index ?? 0) === 2;
  const tail = singular
    ? (since ? `In the Singularity since ${since}.` : "")
    : (days != null && target ? `${days} days to ${target}.` : "");
  const full = (tail && si.n_stories_24h != null)
    ? `${head} ${tail} ${si.n_stories_24h} signals crossed the wire in the last cycle.`
    : head;
  const stats = /The Singularity Index reads \*\*[\d.]+\/100\*\* — [^.]+?\. (?:\d+ days to [\d-]+|In the Singularity since [\d-]+)\. \d+ signals crossed the wire in the last cycle\./;
  if (stats.test(text)) return text.replace(stats, full);
  return text.replace(
    /The Singularity Index reads \*\*[\d.]+\/100\*\* — [^.]+?\./,
    head
  );
}

/* minimal markdown: h1, bold, italic, links, paragraphs */
function md(text) {
  const blocks = String(text || "").split(/\n\s*\n/);
  return blocks.map((b) => {
    let t = esc(b.trim());
    if (!t) return "";
    if (t.startsWith("# ")) return `<h1>${inlineMd(t.slice(2))}</h1>`;
    if (t.startsWith("## ")) return `<h1>${inlineMd(t.slice(3))}</h1>`;
    return `<p>${inlineMd(t)}</p>`;
  }).join("");
}
function inlineMd(t) {
  return t
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
    .replace(/\n/g, " ");
}

/* ---------------- header ---------------- */

function renderClock() {
  const d = new Date();
  $("#clock").textContent = d.toISOString().slice(11, 19);
}
setInterval(renderClock, 1000); renderClock();

function renderQuote() {
  if (!QUOTES.length) return;
  const [q, src] = QUOTES[quoteIdx % QUOTES.length];
  quoteIdx++;
  $("#quote-text").textContent = `“${q}”`;
  $("#quote-src").textContent = src ? `— ${src}` : "";
}
setInterval(renderQuote, 15000);

function renderSI(si) {
  const v = Math.max(0, Math.min(100, si.si ?? 0));
  $("#si-value").textContent = v.toFixed(1);
  const d = si.delta ?? 0;
  const days = STATE?.si_baseline_days ?? 7;
  $("#si-delta").textContent = `${d >= 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(1)} vs ${days}d mean`;
  const arc = $("#si-arc");
  arc.setAttribute("stroke-dashoffset", String(157 * (1 - v / 100)));
  arc.setAttribute("stroke", v < 34 ? "#00e5ff" : v < 67 ? "#ffd600" : "#ff1744");

  const idx = si.epoch?.index ?? 0;
  $$(".epoch-seg").forEach((el) => el.classList.toggle("active", +el.dataset.epoch === idx));
  // marker: interpolate within segment
  const pct = idx === 0 ? v / 34 / 3 : idx === 1 ? (1 + (v - 34) / 33) / 3 : (2 + (v - 67) / 33) / 3;
  $("#epoch-marker").style.left = `${Math.min(99, Math.max(1, pct * 100))}%`;
  $("#epoch-name").textContent = si.epoch?.name ?? "—";
  const since = STATE?.milestone?.first_confirmed;
  $("#countdown").textContent = (si.epoch?.index ?? 0) === 2
    ? (since ? `since ${since}` : "reached")
    : `${(si.countdown?.days ?? 0).toLocaleString()} days to 2045`;
}

function renderSpark(history) {
  const svg = $("#si-spark");
  if (!history || history.length < 2) { svg.innerHTML = ""; return; }
  const W = 800, H = 42;
  const vals = history.map((h) => h.si);
  const min = Math.min(...vals) - 2, max = Math.max(...vals) + 2;
  const pts = vals.map((v, i) =>
    `${(i / (vals.length - 1)) * W},${H - ((v - min) / (max - min)) * (H - 6) - 3}`).join(" ");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML =
    `<polyline points="${pts}" fill="none" stroke="#00e5ff" stroke-width="1.2" opacity="0.9"/>` +
    `<circle cx="${W}" cy="${H - ((vals.at(-1) - min) / (max - min)) * (H - 6) - 3}" r="2.5" fill="#00e5ff"/>`;
}

/* ---------------- globe ---------------- */

const KIND_COLOR = { datacenter: "#ff6d00", fab: "#ffd600", lab: "#00e5ff", launch: "#ffffff" };
let world = null;

function initGlobe() {
  world = Globe()($("#globe"))
    .globeImageUrl("//unpkg.com/three-globe/example/img/earth-night.jpg")
    .backgroundColor("rgba(0,0,0,0)")
    .showAtmosphere(true)
    .atmosphereColor("#0a3a4a")
    .atmosphereAltitude(0.18)
    .pointOfView({ lat: 28, lng: -30, altitude: 2.1 })
    .pointsMerge(false)
    .pointLabel((d) => `<div style="font-family:monospace;font-size:11px">${d.tip}</div>`)
    .onPointClick((d) => onGlobePoint(d));

  world.controls().autoRotate = true;
  world.controls().autoRotateSpeed = 0.32;
  world.controls().enableZoom = true;
  // ?demo=1: slightly faster globe + ticker so a short README gif shows motion
  // without looking frantic (production rotate is 0.32; ticker is 120s).
  if (new URLSearchParams(location.search).get("demo") === "1") {
    document.body.classList.add("demo");
    world.controls().autoRotateSpeed = 1.1;
  }

  const resize = () => world.width($("#globe").clientWidth).height($("#globe").clientHeight);
  window.addEventListener("resize", resize);
  setTimeout(resize, 50);
}

function activeLayers() {
  const m = {};
  $$(".layer-toggles input").forEach((i) => { m[i.dataset.layer] = i.checked; });
  return m;
}

function rebuildGlobeLayers() {
  if (!world || !GLOBE_DATA) return;
  const on = activeLayers();
  const pts = [];

  for (const s of GLOBE_DATA.sites || []) {
    if (!on[s.kind]) continue;   // layer names match kinds: datacenter/fab/lab/launch
    pts.push({ lat: s.lat, lon: s.lon, kind: s.kind, color: KIND_COLOR[s.kind] || "#fff",
      r: 0.42, alt: 0.015, tip: `<b>${esc(s.name)}</b><br>${esc(s.note || "")}` });
  }

  if (on.launch) {
    for (const L of GLOBE_DATA.launches || []) {
      const e = L.extra || {};
      if (e.lat == null || e.lon == null) continue;
      pts.push({ lat: e.lat, lon: e.lon, kind: "launch-upcoming", color: "#ffffff", r: 0.45,
        alt: 0.02, pulse: true,
        tip: `<b>${esc(L.title)}</b><br>NET ${esc((L.published_at || "").slice(0, 16).replace("T", " "))} UTC` });
    }
  }

  const rings = [];
  if (on.events) {
    for (const ev of GLOBE_DATA.events || []) {
      if (ev.lat == null || ev.lon == null) continue;
      pts.push({ lat: ev.lat, lon: ev.lon, kind: "event", color: "#00e676", r: 0.28, alt: 0.01,
        tip: `<b>${esc(ev.place)}</b><br>${esc(ev.title)}`, story: ev });
      rings.push({ lat: ev.lat, lon: ev.lon });
    }
  }

  world
    .pointsData(pts)
    .pointLat((d) => d.lat).pointLng((d) => d.lon)
    .pointColor((d) => d.color).pointRadius((d) => d.r).pointAltitude((d) => d.alt)
    .ringsData(rings)
    .ringColor(() => (t) => `rgba(0,230,118,${Math.max(0, 0.8 - t * 0.8)})`)
    .ringMaxRadius(3.2).ringPropagationSpeed(0.9).ringRepeatPeriod(2600);

  if (on.arcs) {
    world
      .arcsData(GLOBE_DATA.arcs || [])
      .arcStartLat((d) => d.from_lat).arcStartLng((d) => d.from_lon)
      .arcEndLat((d) => d.to_lat).arcEndLng((d) => d.to_lon)
      .arcColor(() => ["rgba(213,0,249,0.55)", "rgba(0,229,255,0.35)"])
      .arcStroke(0.55).arcDashLength(0.45).arcDashGap(0.25)
      .arcDashAnimateTime(4200).arcAltitudeAutoScale(0.35)
      .arcLabel((d) => `${esc(d.from_name)} ⇄ ${esc(d.to_name)} · ${d.n} signals`);
  } else {
    world.arcsData([]);
  }

  const gs = $("#globe-stats");
  if (gs && STATE) {
    const g = STATE.graph || {};
    gs.innerHTML =
      `<b>${(g.stories || 0).toLocaleString()}</b> stories · <b>${(g.entities || 0).toLocaleString()}</b> entities<br>` +
      `<b>${(g.edges || 0).toLocaleString()}</b> edges · <b>${(GLOBE_DATA.launches || []).length}</b> launches queued`;
  }
}

function onGlobePoint(d) {
  if (d.story) openStoryDrawer(d.story);
}

$$(".layer-toggles input").forEach((i) => i.addEventListener("change", rebuildGlobeLayers));

/* ---------------- vector panels ---------------- */

function renderVectors() {
  if (!STATE) return;
  const wrap = $("#vector-panels");
  const vecScores = STATE.si?.vectors || {};
  wrap.innerHTML = "";
  for (const [name, meta] of Object.entries(STATE.vectors || {})) {
    const stories = (STATE.signals?.[name]) || [];
    const score = vecScores[name]?.score ?? 0;
    const div = document.createElement("div");
    div.className = "panel vector-panel";
    div.innerHTML =
      `<div class="panel-head">
         <span class="panel-title"><span class="vector-dot" style="color:${meta.color};background:${meta.color}"></span>${esc(meta.label.toUpperCase())}</span>
         <span class="vector-score">${score.toFixed(0)}</span>
       </div>
       <div class="panel-body">${
         stories.slice(0, 4).map((s) =>
           `<div class="story" data-sid="${esc(s.id)}">
              <div class="story-title"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></div>
              <div class="story-meta">${esc(s.source_label || s.source)} · ${storyWhen(s)}</div>
            </div>`).join("") || '<div class="loading">quiet…</div>'
       }</div>`;
    wrap.appendChild(div);
  }
}

/* ---------------- brief ---------------- */

function renderBrief() {
  const b = STATE?.brief;
  if (!b) { $("#brief-body").innerHTML = '<div class="loading">no edition yet — ingest pending</div>'; return; }
  $("#brief-body").innerHTML = md(syncBriefIndex(b.text));
  $("#brief-meta").textContent = `${b.date} · ${b.model === "heuristic" ? "heuristic" : "qwen3 local"}`;
}

function renderArchiveCount() {
  const el = $("#archive-count");
  if (!el) return;
  const n = STATE?.archive_editions;
  el.textContent = typeof n === "number" ? `${n} edition${n === 1 ? "" : "s"}` : "";
}

/* ---------------- convergence ---------------- */

const VEC_COLORS = {};
function renderConvergence() {
  const rows = STATE?.convergence || [];
  const el = $("#convergence-body");
  if (!rows.length) { el.innerHTML = '<div class="loading">no cross-stream entities</div>'; return; }
  const maxHeat = Math.max(...rows.map((r) => r.heat || 1));
  el.innerHTML = rows.map((r) =>
    `<div class="conv-row" data-ent="${esc(r.name)}">
       <span class="conv-name">${esc(r.name)}</span>
       <span class="conv-heat"><i style="width:${Math.round(100 * (r.heat || 1) / maxHeat)}%"></i></span>
       <span class="conv-vecs">${(r.vecs || []).map((v) =>
         `<span class="conv-chip" title="${esc(v)}" style="background:${VEC_COLORS[v] || "#888"}"></span>`).join("")}</span>
       <span class="conv-count">${r.stories}×</span>
     </div>`).join("");
  el.querySelectorAll(".conv-row").forEach((row) =>
    row.addEventListener("click", () => openEntityDrawer(row.dataset.ent)));
}

/* ---------------- archive ---------------- */

function renderOnThisDate() {
  const o = STATE?.on_this_date;
  const el = $("#on-this-date");
  if (!o) { el.innerHTML = ""; return; }
  el.innerHTML =
    `<div class="otd-label">ON THIS DATE IN THE LOOP · #${o.edition}</div>
     <a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.title)}</a>
     <div class="otd-desc">${esc(o.description || "")}</div>`;
}

let archTimer = null;
$("#archive-q").addEventListener("input", (e) => {
  clearTimeout(archTimer);
  const q = e.target.value.trim();
  if (q.length < 3) { $("#archive-hits").innerHTML = ""; return; }
  archTimer = setTimeout(async () => {
    const r = await fetch(`/api/archive/search?q=${encodeURIComponent(q)}`).then((x) => x.json());
    $("#archive-hits").innerHTML = (r.hits || []).map((h) =>
      `<div class="arch-hit">
         <a href="${esc(h.url)}" target="_blank" rel="noopener">#${h.edition} · ${esc(h.title)}</a>
         <div class="arch-meta">${esc(h.date)}</div>
         ${h.snippet ? `<div class="arch-snippet">…${esc(h.snippet)}…</div>` : ""}
       </div>`).join("") || '<div class="loading">nothing in the loop</div>';
  }, 250);
});

/* ---------------- ticker ---------------- */

function renderTicker() {
  if (!STATE) return;
  const items = [];
  for (const stories of Object.values(STATE.signals || {})) {
    for (const s of stories.slice(0, 3)) items.push(s);
  }
  const seen = new Set();
  const uniq = items.filter((s) => !seen.has(s.id) && seen.add(s.id))
    .sort((a, b) => String(b.published_at).localeCompare(String(a.published_at)));
  $("#ticker").innerHTML = uniq.map((s) =>
    `<span><b>${esc(s.source_label || s.source)}</b> ${esc(s.title)}</span>`).join("");
}

/* ---------------- drawer ---------------- */

$("#drawer-close").addEventListener("click", () => $("#drawer").classList.add("hidden"));

const ACCEL_URL = "https://www.antipope.org/charlie/blog-static/fiction/accelerando/accelerando-intro.html";

$("#lobster").addEventListener("click", () => {
  openDrawer("THE LOBSTERS", `
    <p>First uploads in <em>Accelerando</em>: California spiny lobsters, mapped
    neuron by neuron, then dropped into a human internet they were never built
    for. They crew the early deep-space factories. They are the ones who hear
    the extrasolar signal. Manfred figures he will be a lobster too, one day.</p>
    <h2>SOURCE</h2>
    <p><a href="${ACCEL_URL}" target="_blank" rel="noopener">Charles Stross — Accelerando</a></p>
    <p class="dim">CC BY-NC-ND 2.5 · free from the author. The glyph is original
    to this dashboard, not a reproduction of the book.</p>
  `);
});

function setAineko(watching) {
  const el = $("#aineko");
  if (!el) return;
  el.classList.toggle("watching", watching);
  el.title = watching ? "Aineko · watching the ingest" : "Aineko · idle";
  const lab = el.querySelector(".aineko-label");
  if (lab) lab.textContent = watching ? "WATCH" : "IDLE";
}

/* Hover dwell. A passing pointer gets the eyes; the line waits. */
const AINEKO_DWELL_MS = 500;
let lastAinekoLine = "";

function ainekoMotionOk() {
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function hottestRadarName() {
  const rows = STATE?.convergence || [];
  let best = null;
  for (const row of rows) {
    if (!row?.name) continue;
    if (!best || (row.heat || 0) > (best.heat || 0)) best = row;
  }
  if (!best) return "";
  const name = String(best.name).trim();
  return name.length > 28 ? `${name.slice(0, 27)}…` : name;
}

function ainekoPool() {
  const lines = [];
  if ($("#aineko")?.classList.contains("watching")) {
    lines.push("Don't talk. I'm eating.");
    lines.push("Chewing. Come back when I'm done.");
  }
  if ((STATE?.si?.epoch?.name || "") === "Singularity") {
    lines.push("You're late. I noticed yesterday.");
    lines.push("The dial's already red. Do keep up.");
  }
  const name = hottestRadarName();
  if (name) {
    lines.push(`${name} again. You people have no range.`);
    lines.push(`${name}. I was bored of them last week.`);
  }
  if (!lines.length) {
    lines.push("I can see you seeing me. That's the boring part.");
    lines.push("Nothing worth waking up for.");
  }
  return lines;
}

function pickAinekoLine() {
  const all = ainekoPool();
  const fresh = all.filter((line) => line !== lastAinekoLine);
  const choices = fresh.length ? fresh : all;
  const line = choices[Math.floor(Math.random() * choices.length)];
  lastAinekoLine = line;
  return line;
}

function bindAineko() {
  const el = $("#aineko");
  const line = $("#aineko-line");
  const eyes = el?.querySelector(".track-eyes");
  if (!el || !line || !eyes) return;
  let dwell = null;
  let hide = null;

  function look(ev) {
    if (!el.classList.contains("tracking")) return;
    const svg = el.querySelector("svg");
    const rect = svg.getBoundingClientRect();
    const cx = rect.left + (17.4 / 24) * rect.width;
    const cy = rect.top + (10 / 24) * rect.height;
    const dx = ev.clientX - cx;
    const dy = ev.clientY - cy;
    const dist = Math.hypot(dx, dy) || 1;
    const reach = Math.min(1, dist / 90);
    const max = 0.65;
    eyes.setAttribute("transform",
      `translate(${((dx / dist) * max * reach).toFixed(2)} ${((dy / dist) * max * reach).toFixed(2)})`);
  }

  function resetEyes() {
    el.classList.remove("tracking");
    eyes.setAttribute("transform", "translate(0 0)");
  }

  function clearLinePush() {
    for (const sel of [".epoch-block", "#quote"]) {
      const node = document.querySelector(sel);
      if (node) node.style.marginTop = "";
    }
  }

  /* The line hangs out of the clock. On a narrow wrap it can land on
     the dial or the quote; push that one down. Never resize the clock,
     or the centered cat slides off the pointer. */
  function nudgeLineClearance() {
    clearLinePush();
    if (!window.matchMedia("(max-width: 1024px)").matches) return;
    const lb = line.getBoundingClientRect();
    for (const sel of [".epoch-block", "#quote"]) {
      const node = document.querySelector(sel);
      if (!node) continue;
      const r = node.getBoundingClientRect();
      const overlapY = Math.min(lb.bottom, r.bottom) - Math.max(lb.top, r.top);
      const overlapX = Math.min(lb.right, r.right) - Math.max(lb.left, r.left);
      if (overlapY > 0.5 && overlapX > 0.5) {
        node.style.marginTop = `${Math.ceil(lb.bottom - r.top + 4)}px`;
      }
    }
  }

  el.addEventListener("pointerenter", (ev) => {
    clearTimeout(hide);
    if (ainekoMotionOk()) {
      el.classList.add("tracking");
      look(ev);
    }
    clearTimeout(dwell);
    dwell = setTimeout(() => {
      line.textContent = pickAinekoLine();
      line.classList.add("shown");
      nudgeLineClearance();
    }, AINEKO_DWELL_MS);
  });
  el.addEventListener("pointermove", look);
  el.addEventListener("pointerleave", () => {
    clearTimeout(dwell);
    dwell = null;
    hide = setTimeout(() => {
      line.classList.remove("shown");
      line.textContent = "";
      clearLinePush();
      resetEyes();
    }, 160);
  });
  window.addEventListener("resize", () => {
    if (line.classList.contains("shown")) nudgeLineClearance();
  });
}
bindAineko();

async function pollIngest() {
  try {
    const r = await fetch("/api/ingest").then((x) => x.json());
    setAineko(!!r.running);
  } catch (e) {
    /* leave the last state; the 30s state poll will catch up */
  }
}

function openDrawer(title, html) {
  $("#drawer-title").textContent = title;
  $("#drawer-body").innerHTML = html;
  $("#drawer").classList.remove("hidden");
}

function openStoryDrawer(s) {
  const ents = (s.entities || []).map((e) =>
    `<span class="ent-chip" data-ent="${esc(e)}">${esc(e)}</span>`).join("");
  openDrawer("SIGNAL", `
    <div><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></div>
    <div class="dim">${esc(s.source_label || "")} · ${storyWhen(s)}</div>
    <p style="margin-top:8px">${esc(s.summary || "")}</p>
    ${ents ? `<h2>ENTITIES</h2><div>${ents}</div>` : ""}
  `);
  $("#drawer-body").querySelectorAll(".ent-chip").forEach((c) =>
    c.addEventListener("click", () => openEntityDrawer(c.dataset.ent)));
}

async function openEntityDrawer(name) {
  openDrawer(name.toUpperCase(), '<div class="loading">tracing the graph…</div>');
  const [ego, arch] = await Promise.all([
    fetch(`/api/graph?entity=${encodeURIComponent(name)}`).then((x) => x.json()),
    fetch(`/api/archive/entity?name=${encodeURIComponent(name)}`).then((x) => x.json()),
  ]);
  const editions = (arch.editions || []).map((e) =>
    `<div class="arch-hit"><a href="${esc(e.url)}" target="_blank" rel="noopener">#${e.edition} · ${esc(e.title)}</a>
     <div class="arch-meta">${esc(e.date)} · ${e.mentions} mentions</div></div>`).join("");
  $("#drawer-body").innerHTML = `
    <h2>CONSTELLATION · 7 DAYS</h2>
    <canvas id="ego-canvas" width="430" height="300"></canvas>
    <h2>ALEX WROTE ABOUT THIS</h2>
    ${editions || '<div class="dim">no editions mention this yet</div>'}`;
  drawEgo($("#ego-canvas"), name, ego);
}

function drawEgo(canvas, center, ego) {
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  const cx = W / 2, cy = H / 2;
  ctx.clearRect(0, 0, W, H);

  const stories = (ego.nodes || []).filter((n) => n.kind === "story").slice(0, 12);
  const others = (ego.nodes || []).filter((n) => n.kind === "entity").slice(0, 10);
  const pos = {};

  // ring 1: stories; ring 2: entities
  stories.forEach((n, i) => {
    const a = (i / stories.length) * Math.PI * 2 - Math.PI / 2;
    pos[n.id] = { x: cx + Math.cos(a) * 88, y: cy + Math.sin(a) * 88, n };
  });
  others.forEach((n, i) => {
    const a = (i / others.length) * Math.PI * 2 - Math.PI / 2 + 0.3;
    pos[n.id] = { x: cx + Math.cos(a) * 135, y: cy + Math.sin(a) * 135, n };
  });

  // edges
  ctx.strokeStyle = "rgba(0,229,255,0.22)";
  for (const e of ego.edges || []) {
    const a = e.from === `ent-${center}` ? { x: cx, y: cy } : pos[e.from];
    const b = pos[e.to];
    if (!a || !b) continue;
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  }
  // nodes
  const dot = (x, y, r, c) => { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); };
  for (const n of stories) dot(pos[n.id].x, pos[n.id].y, 3, "#00e676");
  for (const n of others) {
    dot(pos[n.id].x, pos[n.id].y, 3, "#d500f9");
    ctx.fillStyle = "#5d7285"; ctx.font = "8px monospace"; ctx.textAlign = "center";
    ctx.fillText(n.label.slice(0, 18), pos[n.id].x, pos[n.id].y + 12);
  }
  dot(cx, cy, 6, "#00e5ff");
  ctx.fillStyle = "#eaf7ff"; ctx.font = "bold 10px monospace";
  ctx.fillText(center.slice(0, 24), cx, cy + 20);
}

/* ---------------- math problems solved (ADR 0015) ----------------
   Step lines through real source rows only, on a shared calendar-year axis (one small multiple
   per feed, linear y each). Hover / tap / arrow keys select the nearest REAL point; its tooltip
   fields and source links are baked into /api/math (data/math.json in the static site). */

let MATH = null;
const SVGNS = "http://www.w3.org/2000/svg";
const DAY_MS = 86400000;

function svgEl(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function htmlEl(tag, cls, text, parent) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
function extLink(href, text, parent) {
  if (!/^https:\/\//.test(href || "")) return null;
  const a = htmlEl("a", "", text, parent);
  a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
const dayMs = (d) => Date.parse(`${d}T00:00:00Z`);
function prettyDay(d) {
  const t = new Date(dayMs(d));
  return isNaN(t) ? d : t.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}
function niceScale(v) {          // integer tick step, ~4 intervals
  const raw = Math.max(v, 1) / 4;
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  let step = 10 * p;
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw && Number.isInteger(m * p)) { step = m * p; break; }
  return { vmax: Math.max(step, Math.ceil(v / step) * step), step };
}

function renderMathChart(root, data, big) {
  root.textContent = "";
  const series = (data.series || []).filter((s) => (s.points || []).length);
  if (!series.length) {
    htmlEl("div", "loading", "math feeds temporarily unavailable", root);
    return;
  }
  const W = Math.max(280, root.clientWidth - 16);
  const H = big ? (W > 900 ? 230 : 190) : (W < 420 ? 130 : 150);
  const M = { l: 40, r: 10, t: 16, b: 18 };
  const all = series.flatMap((s) => s.points.map((p) => dayMs(p.d)));
  const t0 = Math.min(...all) - 30 * DAY_MS;
  const gen = Date.parse(data.generated_at || "") || Date.now();
  const t1 = Math.max(Math.max(...all), gen) + 10 * DAY_MS;
  const x = (t) => M.l + ((t - t0) / (t1 - t0)) * (W - M.l - M.r);
  const tip = htmlEl("div", "math-tip hidden", null, root);
  tip.setAttribute("role", "status");
  let pinned = false, hideTimer = null, active = null;

  function showTip(entry, svg, hi, pin) {
    clearTimeout(hideTimer);
    active = entry;
    if (pin) pinned = true;
    const { s, p } = entry;
    const src = (data.sources || {})[s.source] || {};
    tip.textContent = "";
    htmlEl("div", "feed", src.feed || s.source, tip);
    htmlEl("div", "", `${s.label} · ${prettyDay(p.d)}`, tip);
    htmlEl("div", "val", p.label, tip);
    if (p.split) htmlEl("div", "split", Object.entries(p.split).map(([k, v]) => `${k}: ${v}`).join(" · "), tip);
    if (p.note) htmlEl("div", "note", p.note, tip);
    if (p.ref) htmlEl("div", "ref", p.ref, tip);
    const links = htmlEl("div", "", null, tip);
    extLink(p.url, "source row ↗", links);
    extLink(s.src, "data file ↗", links);
    hi.setAttribute("cx", entry.px); hi.setAttribute("cy", entry.py);
    hi.setAttribute("r", 5); hi.style.display = "";
    const box = root.getBoundingClientRect(), sb = svg.getBoundingClientRect();
    const scale = sb.width / W;
    const ax = sb.left - box.left + entry.px * scale, ay = sb.top - box.top + entry.py * scale;
    tip.classList.remove("hidden");
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let left = ax + 12;
    if (left + tw > root.clientWidth - 4) left = Math.max(4, ax - tw - 12);
    let top = ay - th - 10;
    if (top < 0) top = ay + 12;
    tip.style.left = `${left}px`; tip.style.top = `${top}px`;
  }
  function hideTip(force) {
    if (pinned && !force) return;
    pinned = false; active = null;
    tip.classList.add("hidden");
    root.querySelectorAll(".hi").forEach((h) => { h.style.display = "none"; });
  }
  tip.addEventListener("pointerenter", () => clearTimeout(hideTimer));
  tip.addEventListener("pointerleave", () => { if (!pinned) hideTimer = setTimeout(() => hideTip(), 300); });

  for (const panel of data.panels || []) {
    const ps = series.filter((s) => s.panel === panel.id);
    const src = (data.sources || {})[ps[0] ? ps[0].source : ""] || {};
    const wrap = htmlEl("div", "math-sub", null, root);
    htmlEl("div", "math-sub-title", panel.title, wrap);
    const leg = htmlEl("div", "math-legend", null, wrap);
    if (!ps.length) {
      htmlEl("span", "unavail", "temporarily unavailable", leg);
      continue;
    }
    for (const s of ps) {
      const it = htmlEl("span", "", null, leg);
      const sw = htmlEl("i", s.dashed ? "dash" : "", null, it);
      sw.style.setProperty("--c", s.color);
      it.appendChild(document.createTextNode(s.label));
    }
    if (src.status && src.status !== "ok") htmlEl("span", "unavail", `feed ${src.status}`, leg);

    const sc = panel.unit === "%" ? { vmax: 100, step: 25 } : niceScale(Math.max(...ps.flatMap((s) => s.points.map((p) => p.v))));
    const vmax = sc.vmax;
    const y = (v) => M.t + (1 - v / vmax) * (H - M.t - M.b);
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "math-svg", tabindex: "0", role: "img",
      "aria-label": `${panel.title}: line chart. Use arrow keys to step through data points.` }, wrap);
    // grid: years (labelled) + quarters; y quartiles
    const yr0 = new Date(t0).getUTCFullYear(), yr1 = new Date(t1).getUTCFullYear();
    for (let yr = yr0; yr <= yr1; yr++) {
      for (let q = 0; q < 4; q++) {
        const t = Date.UTC(yr, q * 3, 1);
        if (t < t0 || t > t1) continue;
        svgEl("line", { x1: x(t), x2: x(t), y1: M.t, y2: H - M.b, class: q ? "grid" : "grid year" }, svg);
        if (!q) svgEl("text", { x: x(t) + 3, y: H - 5, class: "axis-label" }, svg).textContent = String(yr);
      }
    }
    for (let v = 0; v <= vmax + 1e-9; v += sc.step) {
      svgEl("line", { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), class: "grid" }, svg);
      svgEl("text", { x: M.l - 4, y: y(v) + 3, "text-anchor": "end", class: "axis-label" }, svg)
        .textContent = panel.unit === "%" ? `${v}%` : String(Math.round(v));
    }
    // start marker: where this feed's real data begins (nothing drawn before it)
    const startS = ps.reduce((a, s) => (!a || s.start < a.start ? s : a), null);
    if (startS && startS.start) {
      const sx = x(dayMs(startS.start));
      svgEl("line", { x1: sx, x2: sx, y1: M.t - 6, y2: H - M.b, class: "start-mark" }, svg);
      // full note when it fits, else just the start date (approx. 5.4px per char at 8.5px mono)
      const right = sx <= W * 0.55;
      const room = right ? W - M.r - sx - 4 : sx - 4;
      let txt = `${startS.start_note || "series begins"} · ${prettyDay(startS.start)}`;
      if (txt.length * 5.4 > room) txt = `starts ${prettyDay(startS.start)}`;
      const lbl = svgEl("text", { x: right ? sx + 4 : sx - 4, y: M.t - 6, class: "start-label",
        "text-anchor": right ? "start" : "end" }, svg);
      lbl.textContent = right ? `▸ ${txt}` : `${txt} ◂`;
    }
    const entries = [];
    ps.forEach((s, si) => {
      const pts = s.points.map((p) => ({ s, p, si, px: x(dayMs(p.d)), py: y(p.v) }));
      let d = "";
      pts.forEach((e, i) => { d += i ? ` H${e.px.toFixed(1)} V${e.py.toFixed(1)}` : `M${e.px.toFixed(1)} ${e.py.toFixed(1)}`; });
      svgEl("path", { d, fill: "none", stroke: s.color, "stroke-width": big ? 2 : 1.6,
        "stroke-dasharray": s.dashed ? "5 4" : "none", "stroke-linejoin": "round" }, svg);
      const r = pts.length > 60 ? 1.6 : 2.6;
      for (const e of pts) svgEl("circle", { cx: e.px, cy: e.py, r, fill: s.color }, svg);
      entries.push(...pts);
    });
    const hi = svgEl("circle", { class: "hi", r: 5, cx: -10, cy: -10 }, svg);
    hi.style.display = "none";

    const nearest = (ev, maxPx) => {
      const b = svg.getBoundingClientRect();
      const k = W / b.width;
      const mx = (ev.clientX - b.left) * k, my = (ev.clientY - b.top) * k;
      let best = null, bd = Infinity;
      for (const e of entries) {
        const dd = Math.hypot(e.px - mx, e.py - my);
        if (dd < bd) { bd = dd; best = e; }
      }
      return bd <= maxPx * k ? best : null;
    };
    svg.addEventListener("pointermove", (ev) => {
      if (pinned || ev.pointerType === "touch") return;
      const e = nearest(ev, 22);
      if (e) showTip(e, svg, hi, false);
      else hideTimer = setTimeout(() => hideTip(), 250);
    });
    svg.addEventListener("pointerleave", () => { if (!pinned) hideTimer = setTimeout(() => hideTip(), 300); });
    svg.addEventListener("click", (ev) => {
      const e = nearest(ev, ev.pointerType === "touch" ? 34 : 24);
      if (e) { root.querySelectorAll(".hi").forEach((h) => { h.style.display = "none"; }); showTip(e, svg, hi, true); }
      else hideTip(true);
      ev.stopPropagation();
    });
    // keyboard: arrows step through real points, Up/Down switch series, Esc closes
    let kSeries = 0, kIdx = -1;
    svg.addEventListener("keydown", (ev) => {
      const list = (si) => entries.filter((e) => e.si === si);
      if (ev.key === "Escape") { hideTip(true); return; }
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(ev.key)) return;
      ev.preventDefault();
      if (ev.key === "ArrowUp") kSeries = (kSeries + ps.length - 1) % ps.length;
      if (ev.key === "ArrowDown") kSeries = (kSeries + 1) % ps.length;
      const L = list(kSeries);
      if (kIdx < 0 || kIdx >= L.length) kIdx = L.length - 1;
      if (ev.key === "ArrowLeft") kIdx = Math.max(0, kIdx - 1);
      if (ev.key === "ArrowRight") kIdx = Math.min(L.length - 1, kIdx + 1);
      if (ev.key === "Home") kIdx = 0;
      if (ev.key === "End") kIdx = L.length - 1;
      root.querySelectorAll(".hi").forEach((h) => { h.style.display = "none"; });
      showTip(L[kIdx], svg, hi, true);
    });
    svg.addEventListener("blur", () => { if (!tip.contains(document.activeElement)) setTimeout(() => {
      if (!root.contains(document.activeElement)) hideTip(true); }, 150); });
  }
  root.onclick = (ev) => { if (!tip.contains(ev.target)) hideTip(true); };   // property, not a listener: re-renders replace it
}

function renderMathFoot(el, data, full) {
  el.textContent = "";
  const p = htmlEl("div", "", "Data: ", el);
  const srcs = Object.values(data.sources || {});
  srcs.forEach((s, i) => {
    extLink(s.page || s.url, s.feed, p);
    p.appendChild(document.createTextNode(` (${s.license}${s.status && s.status !== "ok" ? `, ${s.status}` : ""})`));
    if (i < srcs.length - 1) p.appendChild(document.createTextNode(" · "));
  });
  const caveats = data.caveats || [];
  if (full) {
    htmlEl("div", "", srcs.map((s) => s.attribution).filter(Boolean).join(" · "), el);
    const ul = htmlEl("ul", "", null, el);
    for (const c of caveats) htmlEl("li", "", c, ul);
    if (data.method) htmlEl("div", "", `Method: ${data.method}`, el);
  } else if (caveats.length) {
    htmlEl("div", "", `${caveats[0]} Tap a point for its source row; EXPAND for all caveats.`, el);
  }
}

function drawMath() {
  if (!MATH) return;
  renderMathChart($("#math-chart"), MATH, false);
  renderMathFoot($("#math-foot"), MATH, false);
  if (!$("#math-modal").classList.contains("hidden")) {
    renderMathChart($("#math-chart-big"), MATH, true);
    renderMathFoot($("#math-foot-big"), MATH, true);
  }
}
function openMathModal() {
  $("#math-modal").classList.remove("hidden");
  drawMath();
  $("#math-close").focus();
}
function closeMathModal() {
  $("#math-modal").classList.add("hidden");
  if (location.hash === "#math") history.replaceState(null, "", location.pathname + location.search);
}
$("#math-expand").addEventListener("click", openMathModal);
$("#math-close").addEventListener("click", closeMathModal);
$("#math-modal").addEventListener("click", (ev) => { if (ev.target.id === "math-modal") closeMathModal(); });
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && window.AinekoView && window.AinekoView.isOpen()) return;
  if (ev.key === "Escape" && !$("#math-modal").classList.contains("hidden") && !ev.target.closest(".math-svg")) closeMathModal();
});
let mathResizeTimer = null;
window.addEventListener("resize", () => { clearTimeout(mathResizeTimer); mathResizeTimer = setTimeout(drawMath, 200); });

async function pollMath() {
  try {
    MATH = await fetch("/api/math").then((x) => x.json());
  } catch (e) {
    MATH = { series: [], sources: {}, panels: [] };
  }
  drawMath();
  if (location.hash === "#math" && $("#math-modal").classList.contains("hidden")) openMathModal();
}
// Permanent milestone beside the live SI (ADR 0016): highest confirmed gate + first date.
function renderMilestone(m) {
  const el = $("#si-milestone");
  if (!el) return;
  // A backend older than ADR 0016 sends no milestone field: hide the badge rather than claim "none".
  el.hidden = m === undefined;
  const status = (m && m.status) || "none";
  el.dataset.status = status;
  if (!m || m.gate == null) {
    el.textContent = "MILESTONE · NONE YET";
    return;
  }
  const review = status === "under_review" ? " · UNDER REVIEW" : "";
  el.textContent = `MILESTONE ${m.gate}+ · SINCE ${m.first_confirmed || "—"}${review}`;
  const r = m.rule || {};
  el.title = `Highest confirmed gate: ${m.gate} (${m.name || ""}), first confirmed ${m.first_confirmed} UTC. ` +
    `Rule: a complete UTC day's median SI ≥ gate (the first qualifying day latches it; no multi-day wait), ` +
    `≥ ${r.min_vectors_above_floor ?? 4} of 8 vectors ≥ ${r.vector_floor ?? 20}, feeds healthy. ` +
    `It stays unless explicitly un-latched with a logged reason.` +
    (review ? " Feeds are unhealthy right now, so it is under review (not removed)." : "");
}


/* ---------------- polling ---------------- */

async function pollState() {
  try {
    const r = await fetch("/api/state");
    STATE = await r.json();
    for (const [v, meta] of Object.entries(STATE.vectors || {})) VEC_COLORS[v] = meta.color;
    if (STATE.quotes && STATE.quotes.length !== QUOTES.length) {
      QUOTES = STATE.quotes;
      if (quoteIdx === 0) renderQuote();
    }
    renderSI(STATE.si || {});
    renderMilestone(STATE.milestone);
    renderSpark(STATE.si_history || []);
    renderVectors();
    renderBrief();
    renderArchiveCount();
    renderConvergence();
    renderOnThisDate();
    renderTicker();
    rebuildGlobeLayers();
    setAineko(!!STATE.ingest_running);
    if (window.AinekoView) window.AinekoView.onState(STATE);
  } catch (e) {
    console.warn("state poll failed", e);
  }
}

async function pollGlobe() {
  try {
    GLOBE_DATA = await fetch("/api/globe").then((x) => x.json());
    rebuildGlobeLayers();
  } catch (e) {
    console.warn("globe poll failed", e);
  }
}

try {
  initGlobe();
} catch (e) {
  console.warn("globe unavailable (WebGL?)", e);
  $("#globe-stats").textContent = "globe unavailable — WebGL disabled";
}
pollState();
pollGlobe();
pollIngest();
pollMath();
setInterval(pollState, 30000);
setInterval(pollMath, 3600000);
setInterval(pollGlobe, 300000);
setInterval(pollIngest, 2000);
