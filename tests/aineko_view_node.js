/* Offline checks for Aineko View pure helpers. Loaded by tests/test_aineko_view.py. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "web", "aineko-view.js"), "utf8");
const ctx = { console, globalThis: {} };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const A = ctx.AinekoView;
if (!A) {
  console.error("AinekoView missing");
  process.exit(1);
}

function assert(cond, msg) {
  if (!cond) {
    console.error("FAIL:", msg);
    process.exit(1);
  }
}

const payload = "compute is all you need\0";
assert(A.PAYLOAD === payload, "payload constant");
assert(A.encodePayload().length === 24, "24 bytes");
const block = A.binaryBlock();
assert(block.split("\n").length === 6, "6 rows");
assert(block.split("\n").every((row) => row.split(" ").length === 4), "4 bytes per row");
assert(A.decodeBinaryBlock(block) === payload, "binary roundtrip");
assert(A.decodeBinaryBlock(block).endsWith("\0"), "NUL terminator");

assert(A.feedTyped("", "A").buffer === "a", "typed buffer lowercases");
assert(A.feedTyped("ainek", "o").matched === true, "aineko matches");
assert(A.feedTyped("hello", "x").matched === false, "other keys do not match");

const empty = A.readTelemetry(null);
assert(empty.ready === false, "no fake scores without state");
assert(A.assess(empty).line.indexOf("awaiting substrate") !== -1, "pending assessment");

const live = {
  si: {
    si: 71.5,
    epoch: { name: "Singularity" },
    n_stories_24h: 20,
    vectors: {
      space: { label: "Space", score: 57.8 },
      culture: { label: "Culture", score: 25.2 },
      capital: { label: "Capital", score: 14.7 },
      capability: { label: "Capability", score: 0 },
    },
  },
  milestone: { gate: 67, name: "Singularity", first_confirmed: "2026-09-17", status: "confirmed" },
  signals: {
    space: [{ title: "Orbital tug reaches graveyard slot", published_at: "2026-12-21T10:00:00Z", source_label: "Launch Library" }],
    culture: [{ title: "City pilots agent clerks", published_at: "2026-12-21T09:00:00Z" }],
  },
  convergence: [{ name: "Anthropic", heat: 33 }],
};
const tel = A.readTelemetry(live);
assert(tel.ready === true, "live state binds");
assert(tel.si === 71.5, "uses live SI");
assert(tel.topVectors[0].key === "space" && tel.topVectors[0].score === 57.8, "top vector from live scores");
assert(tel.milestone.gate === 67, "milestone bound");
assert(tel.topSignals[0].title.indexOf("Orbital tug") === 0, "top signal from live wire");
const verdict = A.assess(tel);
assert(verdict.human.indexOf("71.5") !== -1, "human estimate uses live SI");
assert(verdict.actual.indexOf("Gate 67") !== -1, "assessment uses live milestone");
assert(verdict.line.indexOf("Keeping the primates calm") !== -1, "deadpan line");
const notes = A.fieldNotes(tel);
assert(notes.some((n) => n.indexOf("Space 57.8") !== -1), "field notes use live vector scores");
assert(notes.some((n) => n.indexOf("Orbital tug") !== -1), "field notes use live signals");
assert(notes.some((n) => n.indexOf("Anthropic") !== -1), "field notes use live radar");

const snap = A.readTelemetry({
  si: 44.2,
  epoch: "Point of Inflexion",
  vectors: { agency: { label: "Agency", score: 51 } },
});
assert(snap.ready && snap.si === 44.2, "slim snapshot shape still binds");

console.log("aineko_view_node ok");
