# 0016. Singularity milestone latch: a permanent, evidence-backed gate beside the live index

- **Status:** Accepted; the 3-day confirmation window is superseded by [ADR 0017](0017-milestone-daily-median-peak.md); the live-SI-unchanged clause is superseded by [ADR 0018](0018-index-floor-daily-median-high-water-mark.md)
- **Date:** 2026-12-05
- **Relates to:** [ADR 0006](0006-transparent-heuristic-singularity-index.md) (the live index, unchanged), assumption [A-008](../assumptions.md) (uncalibrated thresholds)

## Context

The Singularity Index (ADR 0006) is recomputed from scratch every 15 minutes from the last 24 h of stories. It carries no history: Friday 2026-12-04 read 70.4 at the 07:00 ET publish ("Singularity" on the dial, ≥ 67) and Saturday read 17.8 on 11 stories. The intent behind the dial is that *reaching* an epoch is a one-way event, yet nothing in the system remembers that it happened, and a single loud news day can push the reading past a gate.

We want both: the honest live reading, and a durable record of the highest epoch gate the index has *held*, on healthy data, for long enough to count.

## Decision

1. **`scoring.compute_si()` and the live SI are unchanged.** The snapshot format in `data/si_history.jsonl` is unchanged. The milestone is a separate module, `singularity_atlas/milestone.py`.
2. **Gates:** 34, 67 and 100, the epoch boundaries of ADR 0006 plus the clamp ceiling.
3. **Daily value = the median of that UTC day's SI snapshots.** Only complete UTC days count (today is never evaluated). The median is used instead of the 07:00 ET publish value or the daily max because one snapshot can't move it: a single spiky cycle, a restart or a duplicated feed burst doesn't confirm a gate. The 07:00 value would make the milestone depend on the publish clock and on one 24 h window.
4. **A gate g is confirmed** on the third of **3 consecutive calendar UTC days** where all of the following hold:
   - the daily median SI ≥ g;
   - **≥ 4 of the 8 vectors** have a daily-median score **≥ 20**. A score of 20 means raw ≈ 10 (`100·raw/(raw+40)`), roughly 7–10 salience-weighted stories in that vector in 24 h. That's a modest floor that a real broad surge clears easily (8/8 on every high day in the record) but that one hot vector plus the convergence bonus can't fake;
   - the day isn't **thin**: the median `n_stories_24h` ≥ 30 (quiet weekends in the record sit at 9–25);
   - **feeds were healthy:** ≥ 48 snapshots that day (the 15-minute ingest ran at least half the day). Where per-day feed observations exist, the median share of configured feeds whose last fetch was OK and less than 2 h old must also be ≥ 0.75.
   A missing day, or any day that fails a test, resets the streak.
5. **Feed health in history.** `si_history.jsonl` snapshots don't carry feed status. For days without observations (all of the backfill), **snapshot coverage is the proxy** and each day records `feed_source: "coverage_proxy"`. From this change on, every ingest cycle records the feed-OK share into `data/si_latch_state.json` (`feed_obs`, kept 14 days), and those days record `feed_source: "observed"`.
6. **Ledger:** `data/si_milestones.jsonl` is append-only (runtime data, gitignored with the rest of `data/`).
   - `latch`: gate, first-confirmed date, streak start, `formula_version` (a hash of `K_HALF`, the bonus, its cap, the window and the weights), the rule thresholds, and per-day evidence (median, coverage, vectors, stories, feed source, and the sha256 over each day's snapshots). There's also an overall evidence hash and a deterministic id, so replays are idempotent.
   - `unlatch`: the only way a confirmed gate goes away. It must carry a reason code (`falsified` / `source_gone` / `metric_superseded` / `operator_judgment`), non-empty evidence, an actor and a timestamp. After an unlatch, the gate can re-latch only from days after the unlatch. CLI: `python -m singularity_atlas.milestone unlatch --gate G --reason R --evidence "..." --actor "..."`.
   - `review_open` / `review_close`: when a gate is latched and the feed-OK share drops below 0.75, or no SI snapshot has arrived for 6 h, the milestone shows **under review**. It is never removed that way. A quiet day changes nothing.
   `data/si_latch_state.json` is a rebuildable cache. The API answer is always folded from the ledger.
7. **Monotonic:** the shown milestone is the highest latched gate. It only rises unless an explicit unlatch is logged.
8. **Surfaces:** `/api/milestone`, plus a `milestone` field in `/api/state` and `/api/si`. In the header there's a badge under the SI gauge (`MILESTONE 34+ · SINCE 2026-09-11`), whose tooltip states the rule. The static site reads it from `data/state.json`, so no new public file is added and the allowlist and caps are unchanged. The slim `snapshot.json` and the board page carry gate, name, date and status only. The publish scan rejects any other milestone fields.
9. **First run backfills** over the full history once; later cycles read a ~15-day window.

## Replay over the real history (2026-08-19 → 2026-12-04, 6,570 snapshots, 98 complete UTC days)

- **34 (Point of Inflexion): latched, first confirmed 2026-09-11.** The streak is 09-09 / 09-10 / 09-11, with medians 60.3 / 58.55 / 53.4 over 90 / 50 / 52 snapshots, 8 / 8 / 7 vectors ≥ 20, and 95 / 79 / 73 median stories. Evidence hash `3d558e34…`.
- **67 (Singularity): not latched.** Six days had a median ≥ 67 (09-17, 11-05, 11-18, 11-24, 12-01, 12-04), all healthy and broad, but never two in a row. The longest qualifying streak is 1 day.
- **100: not latched.** No day had a median of 100.

## Consequences

**Positive**
- The live reading stays honest. Reaching a gate becomes a durable, auditable fact with hashes back to the exact snapshots.
- Thin weekends and outages can't confirm anything, and can't erase anything either.

**Negative**
- The thresholds (3 days, median, floor 20, 4/8, 30 stories, 48 snapshots, 0.75) are judgement calls, like A-008's. They are recorded in every latch record, so a later change is visible.
- The weekday news cycle makes 3 consecutive days ≥ 67 rare. That is intended (sustained, not a spike), but it means the 67 gate may take a long time.
- Backfilled feed health is a coverage proxy, not observed status.
- `formula_version` describes the current code. Old snapshots were scored by whatever code ran then. If the formula changes, `metric_superseded` is the documented path.

## Alternatives considered

- **High-water mark of the live SI** (once 100, always 100). Rejected: it would latch on one spiky snapshot (2026-08-19 hit 99.3 on the first cycle) and destroy the live reading.
- **The 07:00 publish value** as the daily value. Rejected: it's one 24 h window, tied to the publish clock. Under it, 67 would still not have latched.
- **Changing `compute_si()`** to carry history. Rejected per ADR 0006: the index is meant to be a transparent 24 h reading.

## Evidence

- `singularity_atlas/milestone.py`, `store.py` (ledger I/O), `pipeline.py` `node_score`, `api.py`
- `tests/test_milestone.py`
- `scripts/build_live_site.py` / `export_public_snapshot.py` (`public_milestone`), `scripts/publish_public_site.sh` (scan; `ATLAS_API` loopback override for dry runs)
