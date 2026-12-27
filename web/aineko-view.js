/* Aineko View — substrate telemetry Easter egg.
   Resting cat stays in the chrome; typing "aineko" or triple-clicking the
   icon opens a HUD bound to the live/snapshot STATE already on the page. */
(function (root) {
  "use strict";

  const SECRET = "aineko";
  const PAYLOAD = "compute is all you need\0";
  const TRIPLE_MS = 650;
  const BLINK_FIRST_MS = 8200;
  const BLINK_GAP_MS = 9000;

  function encodePayload(text) {
    const src = text == null ? PAYLOAD : String(text);
    const bytes = [];
    for (let i = 0; i < src.length; i++) bytes.push(src.charCodeAt(i) & 0xff);
    return bytes;
  }

  function binaryBlock(text) {
    const bytes = encodePayload(text);
    const rows = [];
    for (let i = 0; i < bytes.length; i += 4) {
      rows.push(bytes.slice(i, i + 4).map((b) => b.toString(2).padStart(8, "0")).join(" "));
    }
    return rows.join("\n");
  }

  function decodeBinaryBlock(block) {
    const bits = String(block || "").trim().split(/\s+/).filter(Boolean);
    return bits.map((b) => String.fromCharCode(parseInt(b, 2))).join("");
  }

  function isEditableTarget(el) {
    if (!el) return false;
    if (typeof document !== "undefined" && (el === document.body || el === document.documentElement)) return false;
    const tag = (el.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return true;
    if (el.isContentEditable) return true;
    return !!(el.closest && el.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']"));
  }

  function feedTyped(buffer, key) {
    if (!key || key.length !== 1) return { buffer: buffer || "", matched: false };
    const next = ((buffer || "") + key.toLowerCase()).slice(-SECRET.length);
    return { buffer: next, matched: next === SECRET };
  }

  function num(v) {
    return typeof v === "number" && isFinite(v) ? v : null;
  }

  function readTelemetry(state) {
    if (!state || typeof state !== "object") {
      return { ready: false, reason: "substrate not yet loaded" };
    }
    const siObj = state.si && typeof state.si === "object" ? state.si : null;
    const si = siObj ? num(siObj.si) : num(state.si);
    if (si == null) return { ready: false, reason: "substrate not yet loaded" };

    const epoch = (siObj && siObj.epoch && siObj.epoch.name) || state.epoch || "";
    const vectorsSrc = (siObj && siObj.vectors) || state.vectors || {};
    const vectors = Object.entries(vectorsSrc).map(([key, meta]) => {
      const row = meta && typeof meta === "object" ? meta : { score: meta };
      return {
        key,
        label: row.label || key,
        score: num(row.score) ?? 0,
        blurb: row.blurb || "",
      };
    }).sort((a, b) => b.score - a.score);

    const signals = [];
    const bag = state.signals || {};
    for (const [vector, rows] of Object.entries(bag)) {
      for (const s of rows || []) {
        if (!s || !s.title) continue;
        signals.push({
          title: String(s.title),
          vector,
          source: s.source_label || s.source || "",
          published_at: s.published_at || "",
        });
      }
    }
    signals.sort((a, b) => String(b.published_at).localeCompare(String(a.published_at)));

    const conv = Array.isArray(state.convergence) ? state.convergence.slice() : [];
    conv.sort((a, b) => (b.heat || 0) - (a.heat || 0));

    const milestone = state.milestone && typeof state.milestone === "object" ? state.milestone : null;
    return {
      ready: true,
      si,
      epoch,
      n_stories_24h: siObj ? siObj.n_stories_24h : state.n_stories_24h,
      milestone,
      vectors,
      topVectors: vectors.slice(0, 3),
      topSignals: signals.slice(0, 4),
      hottest: conv[0] && conv[0].name ? String(conv[0].name) : "",
    };
  }

  function assess(telemetry) {
    if (!telemetry || !telemetry.ready) {
      return {
        human: "awaiting substrate",
        actual: "still listening.",
        line: "Human estimate: awaiting substrate. Actual status: still listening.",
      };
    }
    const si = telemetry.si;
    const score = si.toFixed(1);
    let human;
    if (si < 34) human = `slow takeoff (${score})`;
    else if (si < 67) human = `crossing in progress (${score})`;
    else human = `singularity (${score})`;

    const gate = telemetry.milestone && telemetry.milestone.gate;
    const since = telemetry.milestone && telemetry.milestone.first_confirmed;
    let actual;
    if (gate != null && gate >= 67) {
      actual = `already past the knee. Gate ${gate} latched${since ? " " + since : ""}. Keeping the primates calm.`;
    } else if (si >= 67) {
      actual = "already past the knee. Keeping the primates calm.";
    } else if (si >= 34) {
      actual = "already past the knee. The dial is still catching up.";
    } else {
      actual = "the primates are early. I am not.";
    }
    return {
      human,
      actual,
      line: `Human estimate: ${human}. Actual status: ${actual}`,
    };
  }

  function fieldNotes(telemetry) {
    if (!telemetry || !telemetry.ready) {
      return ["No substrate on the glass yet. I can wait. Cats are good at that."];
    }
    const notes = [];
    for (const v of telemetry.topVectors || []) {
      const score = v.score.toFixed(1);
      if (v.key === "capability") notes.push(`${v.label} ${score}. They keep shipping minds. I keep the windowsill.`);
      else if (v.key === "compute") notes.push(`${v.label} ${score}. More furnaces. Same sky.`);
      else if (v.key === "capital") notes.push(`${v.label} ${score}. The money arrived before the manners.`);
      else if (v.key === "embodiment") notes.push(`${v.label} ${score}. Hands, finally. Mine were always sufficient.`);
      else if (v.key === "agency") notes.push(`${v.label} ${score}. Tools that use tools. How quaint.`);
      else if (v.key === "security") notes.push(`${v.label} ${score}. They noticed the door was open. Late.`);
      else if (v.key === "space") notes.push(`${v.label} ${score}. Up is just another room.`);
      else if (v.key === "culture") notes.push(`${v.label} ${score}. The primates are metabolizing. Slowly.`);
      else notes.push(`${v.label} ${score}. Noted.`);
    }
    for (const s of telemetry.topSignals || []) {
      const title = s.title.length > 72 ? s.title.slice(0, 71) + "…" : s.title;
      notes.push(`Wire: “${title}” — ${s.vector}.`);
    }
    if (telemetry.hottest) notes.push(`${telemetry.hottest} again. You people have no range.`);
    if (telemetry.epoch) notes.push(`Epoch readout: ${telemetry.epoch}. I filed the interesting part earlier.`);
    return notes.length ? notes : ["Quiet wire. I remain unimpressed."];
  }

  const api = {
    SECRET,
    PAYLOAD,
    encodePayload,
    binaryBlock,
    decodeBinaryBlock,
    isEditableTarget,
    feedTyped,
    readTelemetry,
    assess,
    fieldNotes,
  };

  let state = null;
  let open = false;
  let typed = "";
  let noteIdx = 0;
  let notes = [];
  let blinkTimer = null;
  let audioCtx = null;

  function $(sel) { return document.querySelector(sel); }

  function motionOk() {
    return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function viewEl() { return $("#aineko-view"); }

  function setText(sel, text) {
    const el = $(sel);
    if (el) el.textContent = text;
  }

  function renderNotes() {
    const el = $("#aineko-note");
    if (!el) return;
    if (!notes.length) { el.textContent = ""; return; }
    noteIdx = ((noteIdx % notes.length) + notes.length) % notes.length;
    el.textContent = notes[noteIdx];
    setText("#aineko-note-meta", `${noteIdx + 1} / ${notes.length} · click to cycle`);
  }

  function render(next) {
    if (next !== undefined) state = next;
    const tel = readTelemetry(state);
    const verdict = assess(tel);
    const cat = $("#aineko");
    if (cat) cat.classList.toggle("laced", open);

    if (!tel.ready) {
      setText("#aineko-si", "—");
      setText("#aineko-epoch", "substrate pending");
      setText("#aineko-milestone", "MILESTONE · —");
      setText("#aineko-human", verdict.human);
      setText("#aineko-actual", verdict.actual);
      setText("#aineko-verdict", verdict.line);
      const vec = $("#aineko-vectors");
      if (vec) vec.textContent = "waiting for the atlas payload";
      notes = fieldNotes(tel);
      renderNotes();
      return;
    }

    setText("#aineko-si", tel.si.toFixed(1));
    setText("#aineko-epoch", tel.epoch || "—");
    const ms = tel.milestone;
    if (ms && ms.gate != null) {
      const review = ms.status === "under_review" ? " · UNDER REVIEW" : "";
      setText("#aineko-milestone", `MILESTONE ${ms.gate}+ · SINCE ${ms.first_confirmed || "—"}${review}`);
    } else {
      setText("#aineko-milestone", "MILESTONE · NONE YET");
    }
    setText("#aineko-human", verdict.human);
    setText("#aineko-actual", verdict.actual);
    setText("#aineko-verdict", verdict.line);

    const vec = $("#aineko-vectors");
    if (vec) {
      vec.textContent = "";
      for (const v of tel.topVectors) {
        const row = document.createElement("div");
        row.className = "aineko-vec";
        const lab = document.createElement("span");
        lab.textContent = v.label;
        const sc = document.createElement("b");
        sc.textContent = v.score.toFixed(1);
        row.appendChild(lab);
        row.appendChild(sc);
        vec.appendChild(row);
      }
    }
    notes = fieldNotes(tel);
    if (noteIdx >= notes.length) noteIdx = 0;
    renderNotes();
  }

  function purr() {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      audioCtx = audioCtx || new AC();
      const ctx = audioCtx;
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const now = ctx.currentTime;
      const master = ctx.createGain();
      master.gain.setValueAtTime(0.0001, now);
      master.gain.exponentialRampToValueAtTime(0.045, now + 0.04);
      master.gain.exponentialRampToValueAtTime(0.0001, now + 0.55);
      master.connect(ctx.destination);

      const chime = ctx.createOscillator();
      chime.type = "sine";
      chime.frequency.setValueAtTime(784, now);
      chime.frequency.exponentialRampToValueAtTime(523.25, now + 0.28);
      chime.connect(master);
      chime.start(now);
      chime.stop(now + 0.32);

      const purrOsc = ctx.createOscillator();
      purrOsc.type = "triangle";
      purrOsc.frequency.setValueAtTime(46, now);
      const purrGain = ctx.createGain();
      purrGain.gain.setValueAtTime(0.0001, now);
      purrGain.gain.exponentialRampToValueAtTime(0.03, now + 0.08);
      purrGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.6);
      purrOsc.connect(purrGain);
      purrGain.connect(ctx.destination);
      purrOsc.start(now);
      purrOsc.stop(now + 0.62);
    } catch (e) {
      /* gesture or autoplay policy: stay silent */
    }
  }

  function openView() {
    const el = viewEl();
    if (!el || open) return;
    open = true;
    typed = "";
    noteIdx = 0;
    el.hidden = false;
    el.classList.remove("hidden");
    document.body.classList.add("aineko-laced");
    render();
    if (motionOk()) {
      el.classList.add("scanning");
      window.setTimeout(() => el.classList.remove("scanning"), 780);
    }
    purr();
    const closeBtn = $("#aineko-view-close");
    if (closeBtn) closeBtn.focus();
  }

  function closeView() {
    const el = viewEl();
    if (!el || !open) return;
    open = false;
    el.classList.add("hidden");
    el.classList.remove("scanning");
    el.hidden = true;
    document.body.classList.remove("aineko-laced");
    const cat = $("#aineko");
    if (cat) cat.classList.remove("laced");
  }

  function scheduleBlink() {
    const cat = $("#aineko");
    if (!cat) return;
    const tick = () => {
      if (!open && motionOk()) {
        cat.classList.add("blinking");
        window.setTimeout(() => cat.classList.remove("blinking"), 140);
      }
      blinkTimer = window.setTimeout(tick, BLINK_GAP_MS + Math.floor(Math.random() * 4000));
    };
    blinkTimer = window.setTimeout(tick, BLINK_FIRST_MS);
  }

  function onKey(ev) {
    if (ev.key === "Escape" && open) {
      ev.preventDefault();
      closeView();
      return;
    }
    if (isEditableTarget(ev.target)) return;
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const fed = feedTyped(typed, ev.key);
    typed = fed.buffer;
    if (fed.matched) openView();
  }

  function bind() {
    const cat = $("#aineko");
    const el = viewEl();
    if (!cat || !el) return;

    const block = binaryBlock(PAYLOAD);
    const pre = $("#aineko-binary");
    if (pre) {
      pre.textContent = block;
      pre.dataset.bytes = String(encodePayload(PAYLOAD).length);
    }

    cat.addEventListener("click", (ev) => {
      if (open) {
        ev.preventDefault();
        closeView();
        return;
      }
      if (ev.detail >= 3) {
        ev.preventDefault();
        openView();
      }
    });

    const closeBtn = $("#aineko-view-close");
    if (closeBtn) closeBtn.addEventListener("click", closeView);
    const hudCat = $("#aineko-hud-cat");
    if (hudCat) hudCat.addEventListener("click", closeView);
    const note = $("#aineko-note");
    if (note) note.addEventListener("click", () => { noteIdx += 1; renderNotes(); });
    const next = $("#aineko-note-next");
    if (next) next.addEventListener("click", () => { noteIdx += 1; renderNotes(); });

    document.addEventListener("keydown", onKey);
    scheduleBlink();
    render();
  }

  api.onState = function (next) { render(next); };
  api.open = openView;
  api.close = closeView;
  api.isOpen = function () { return open; };
  api.currentTelemetry = function () { return readTelemetry(state); };

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
    else bind();
  }

  root.AinekoView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
