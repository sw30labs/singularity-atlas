# 0017. Milestone latch: single-day daily-median high-water mark

- **Status:** Accepted; the live-SI-unchanged clause is superseded by [ADR 0018](0018-index-floor-daily-median-high-water-mark.md)
- **Date:** 2026-12-20
- **Relates to:** [ADR 0016](0016-singularity-milestone-latch.md) (rule revised here), [ADR 0006](0006-transparent-heuristic-singularity-index.md) (the live index, unchanged), assumption [A-008](../assumptions.md)

## Context

ADR 0016 required a gate to be held for **3 consecutive qualifying UTC days** before it latched. In the real history that made the 67 gate effectively unreachable: gate 34 latched on 2026-09-11, but 67 never did, even though eight complete days had a daily-median SI ≥ 67 and met every health and breadth test (2026-09-17, 2026-11-05, 2026-11-18, 2026-11-24, 2026-12-01, 2026-12-04, 2026-12-11, 2026-12-16).

The author's position: once the index reaches a level it should stay there and only rise; waiting three days is unnecessary. A raw snapshot high-water mark is still rejected — the all-time raw max is 99.3 on 2026-08-19, a cold-start spike on the first cycle (90 stories) — so the high-water mark is taken over the daily value, not over individual snapshots.

## Decision

1. **`scoring.compute_si()` and the live SI are unchanged** (ADR 0006). The milestone remains a separate module, `singularity_atlas/milestone.py`.
2. **Daily value stays the median** of that UTC day's SI snapshots; only complete UTC days count (today is never evaluated). The median ignores intraday spikes.
3. **A gate g (34 / 67 / 100) latches on the FIRST complete UTC day that qualifies** — no multi-day confirmation window (`CONFIRM_DAYS = 1`, rule version `peak-1`). A day qualifies when:
   - its daily-median SI ≥ g;
   - ≥ 4 of the 8 vectors have a daily-median score ≥ 20;
   - it is not thin: median `n_stories_24h` ≥ 30;
   - feeds were healthy: ≥ 48 snapshots that day and, where observations exist, the median feed-OK share ≥ 0.75.
4. **Monotonic:** the shown milestone is the highest latched gate; it only rises. An explicit, logged `unlatch` remains the only way a gate goes away.
5. **Ledger and surfaces unchanged:** append-only `data/si_milestones.jsonl`, `review_open` / `review_close` when feeds are unhealthy or history goes stale, `/api/milestone`, `/api/state.milestone`, the header badge, and the published `state.json` / `snapshot.json` fields. The latch record keeps the qualifying day's evidence (median, coverage, vectors, stories, feed source, snapshot hash).
6. **Existing ledger rebuilt for the new rule.** The old `latch-1` record for gate 34 (first confirmed 2026-09-11) is superseded; the ledger is replayed under `peak-1` from `data/si_history.jsonl`.

## Replay over the real history (2026-08-19 → 2026-12-20, 7,803 snapshots, 114 complete UTC days)

- **Peak daily median: 71.5 on 2026-11-05.**
- **34 (Point of Inflexion): latched 2026-09-02** (daily median 57.6, 51 snapshots).
- **67 (Singularity): latched 2026-09-17** (daily median 68.6, 96 snapshots).
- **100: not latched** (no day has a median of 100).

## Consequences

**Positive**
- Reaching a gate is remembered on the first day it is genuinely reached, on healthy, broad data.
- The 67 gate is no longer gated behind a rare three-day streak; the record matches what the index actually reached.
- Intraday spikes still cannot latch a gate, because the daily value is the median.

**Negative**
- A single qualifying day is enough, so a one-day burst can latch a gate permanently (unless explicitly un-latched). The breadth, story-count, coverage and feed-health floors are the only protection.
- The first day of the history (2026-08-19) has only 47 snapshots and does not qualify; a gate reached on a partial first day waits for the next qualifying day.

## Alternatives considered

- **Raw snapshot high-water mark** (any single cycle). Rejected: 2026-08-19 hit 99.3 on the first cycle; one cold-start artifact would permanently define the peak.
- **Keep the 3-day confirmation window.** Rejected: it made 67 unreachable and delays what is meant to be a one-way record.
- **Daily max instead of daily median.** Rejected: the daily max is the 2026-08-19 spike again (99.3).

## Evidence

- `singularity_atlas/milestone.py`, `tests/test_milestone.py`, `web/app.js`, `web/index.html`
- Replay: `uv run python -m singularity_atlas.milestone replay` over `data/si_history.jsonl`
