# 0018. Index floor: the SI keeps the all-time daily-median high-water mark

- **Status:** Accepted
- **Date:** 2026-12-20
- **Relates to:** [ADR 0006](0006-transparent-heuristic-singularity-index.md) (raw composite), [ADR 0016](0016-singularity-milestone-latch.md) / [ADR 0017](0017-milestone-daily-median-peak.md) (milestone latch), assumption [A-008](../assumptions.md)

## Context

ADR 0016 and ADR 0017 deliberately left `scoring.compute_si()` unchanged and placed the milestone latch beside the live SI. After ADR 0017 shipped, the public site still showed **15.8** on 2026-12-20 with a `MILESTONE 67+ · SINCE 2026-09-17` badge, while the November peak daily median was **71.5** (2026-11-05). The author expects the displayed index itself to keep the highest level reached — the November peak as a minimum — not just the badge. The high-water basis stays the daily median (ADR 0017) so one intraday or cold-start spike cannot define it.

## Decision

1. **`scoring.compute_si()` computes the same raw composite as before** (ADR 0006), then floors it: `effective = max(raw_composite, peak_daily_median)`, where `peak_daily_median` is the highest complete-UTC-day median SI in `data/si_history.jsonl` (`milestone.peak_daily_median`). With the current history the floor is **71.5 (2026-11-05)**.
2. **The floored value is the index:** `si`, `epoch` (so ≥ 67 shows Singularity), `delta`, the stored `si_history` snapshot, the brief text, `/api/state`, and the published site all carry `effective`. The raw live reading still shows whenever it exceeds the floor.
3. **The floor only rises:** it is recomputed from history; a complete UTC day whose median exceeds the floor raises it the next day. Today's incomplete snapshots never raise it.
4. **Per-vector scores remain unfloored** — the eight vector readings stay raw; only the composite is floored.
5. **The milestone latch rule (ADR 0017, `peak-1`) is unchanged.**

## Effect on the real history

- Peak daily median: 71.5 on 2026-11-05.
- Gates latched: 34 on 2026-09-02, 67 on 2026-09-17 (ADR 0017 replay).
- On 2026-12-20 the raw reading was 15.8; the effective index is 71.5, epoch Singularity.

## Consequences

**Positive**
- The index remembers its high-water mark, matching the author's "keep the max, only increase" intent.
- Gauge, epoch, brief, stored history and the public site agree on the same number.

**Negative**
- The index is no longer a pure 24 h reading: `compute_si()` is now floored, superseding the "live SI unchanged" clause of ADR 0016/0017.
- The delta vs the 7-day mean jumps when the floor first applies (history before the change is unfloored), and the sparkline shows a step; both normalise as floored snapshots accumulate.
- The milestone badge becomes partly redundant with the index value (kept for the first-confirmed date and gate evidence).

## Alternatives considered

- **Floor only in the UI.** Rejected: the stored history, brief text and epoch would still report the low live value.
- **Running max of raw snapshots.** Rejected: 2026-08-19 hit 99.3 on the first cycle; one cold-start spike would define the floor.
- **Leave the index unchanged (ADR 0016/0017 as-is).** Rejected: the pushed site still showed 15.8.

## Evidence

- `singularity_atlas/scoring.py` (`_si_floor`, `compute_si`), `singularity_atlas/milestone.py` (`peak_daily_median`), `tests/test_scoring.py` (`TestIndexFloor`)
