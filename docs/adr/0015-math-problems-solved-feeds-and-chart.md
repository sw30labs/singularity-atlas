# 0015. Math problems solved: three public feeds, grounded step-line chart on a year axis

- **Status:** Proposed (branch `feature/math-problems-solved`; not merged, not published)
- **Date:** 2026-11-29

## Context

The Atlas tracks the approach to the singularity; machine-assisted mathematics is now one of the clearest signals (e.g. Epoch's open problems getting solved by AI in 2026). We want a "math problems solved" view that shows the long-run trend across years without inventing history, works in the backend-free public site (ADR 0012), and passes the public-output guardrails (ADR 0011).

## Decision

### Sources (public, no key; ADR 0007) and columns actually found (inspected 2026-11-29)

| Feed | URL | Licence | Columns used | True start of the series |
|---|---|---|---|---|
| Erdős problems database (teorth/erdosproblems) | `https://raw.githubusercontent.com/teorth/erdosproblems/main/data/statistics_history.csv` | Apache-2.0 | `commit,date,total_problems,lean_formalized,oeis_linked,total_solved,proved,disproved,solved,lean_solved,open` — one row per data commit (2,115 rows). Rows before 2025-12-12 have 10 fields (no `open`). `total_solved = proved + disproved + solved`. `lean_solved` = problems with a Lean-formalized *solution* (not necessarily a subset of solved, per the repo's STATISTICS.md). | **2025-08-31** (first commit of the database; the file's first row) |
| Epoch AI · FrontierMath: Open Problems | `https://epoch.ai/data/open_problems_data.zip` → `open_problems_metadata.csv` | CC BY 4.0 | `problem_id,title,field,short_description,notability,tags,attribution,solved,solved_by_human,solved_by_ai_and_human,solved_date` (49 problems, 10 solved). `open_problems_prompts.csv` is never read or shipped. | **2026-06-09** (first `solved_date`; the list itself was published Mar 2026) |
| Epoch AI · Benchmarking hub (FrontierMath) | `https://epoch.ai/data/benchmark_data.zip` → `frontiermath.csv` (Tiers 1–3 v1), `frontiermath_tiers_1_3_v2.csv`, `frontiermath_tier_4.csv`, `frontiermath_tier_4_v2.csv`, `frontiermath_erdos.csv` | CC BY 4.0 | `Model version,mean_score,Best score (across scorers),Release date,Organization,Country,Training compute (FLOP),Training compute notes,stderr,Log viewer,Logs,Started at,id`. Kept: model, organization, best score, release date, run date (`Started at`), id. **Dropped:** `Logs` (links into a private staging bucket) and everything else. | **2024-01-25** (earliest model *release date* in `frontiermath_tiers_1_3_v2.csv`; evaluations themselves run from 2025-03-06 (v1) / 2026-06-09 (v2)) |

Optional erdosproblems.ai (plasma-ai/erdos) AI-share lower bound: **not implemented** in this change (see Consequences).

### Metrics

- **Erdős panel:** cumulative `total_solved`, `lean_solved`, and `total_problems` (database coverage, dashed) — database totals, **no AI attribution**.
- **Epoch panel:** cumulative solves by solver type, from `solved_date`. Solver: `solved_by_human` → human; `solved_by_ai_and_human` → human+AI; otherwise a solved problem is AI. One point per solve date with the exact cumulative AI / human+AI / human split.
- **FrontierMath panel:** running best score per tier, dated by model release date. A point exists only where a model sets a new best (a real row); the tooltip also gives the evaluation run date.

### Grounding rules

- Every plotted point is one real source row; each carries baked tooltip fields (`d, v, label, split, note, ref, url`) and every series a `src` data-file URL. Erdős points link to the row's commit; Epoch points to the problem page; FrontierMath points to the benchmark page plus file/row/id.
- Erdős is compacted to the last row of each UTC day on which that column changed, plus the first and last rows — still only real rows.
- **No interpolation, extrapolation or back-fill.** Lines are step lines between real points (value holds until the next row) and end at the last real point. Nothing is drawn before a series' first row; each panel has a start marker ("Erdős tracking begins …", "first recorded solve …", "earliest-released model scored …").
- **Axis:** one shared calendar-year x-axis from the earliest real point (Jan 2024) to now, as small multiples (one panel per feed) with a linear y each. Scales differ by orders of magnitude (≈1,200 vs ≈10 vs 0–100 %), so a shared or log axis would hide the Epoch series or distort counts; small multiples keep each honest. Documented in the payload's `method` field.

### Pipeline

- `singularity_atlas/math_feeds.py` (stdlib only): conditional GET (ETag / If-Modified-Since, 30 s timeout, 20 MB cap) with raw copies in gitignored `data/math_cache/`; writes `data/math.json`. On fetch failure: cached copy, status `stale`; no cache: previous good series, or empty with `temporarily unavailable`. Parse failure (format change) keeps the previous series. Never raises.
- Daily: `scripts/publish_public_site.sh` runs `python -m singularity_atlas.math_feeds` before the build; the in-process scheduler also refreshes every 24 h with boot catch-up (ADR 0004). `GET /api/math` serves the file.
- Live static app: `build_live_site.py` bakes `data/math.json` (field whitelist, https links only, neutral status strings), falling back to the local file when the running backend predates `/api/math`. `static-shim.js` maps `/api/math`. The chart is drawn by `web/app.js` as inline SVG (no library, no inline script/handlers; CSP unchanged): a panel in the right column plus an EXPAND modal (`/#math`). Hover, click/tap (pins) and arrow keys select the nearest real point; links open with `target=_blank rel=noopener noreferrer`.
- `/board/`: `export_public_snapshot.py` embeds a static SVG from `singularity_atlas/math_chart.py` (native `<title>` tooltips, each dot linked to its source) with attribution and caveats.
- Guardrails: allowlist and live-data scan accept `data/math.json` (cap 200 KB; every point must have an https `url` and `ref`, every series an https `src`); leak scan also rejects `epoch-benchmarks-staging-private` / `inspect_ai_logs`.

### Why not scrape erdosproblems.com

Its 2026-10-06 policy removed problem statuses and solved counts from the site; the maintained, licensed, machine-readable source is the teorth/erdosproblems repository (Apache-2.0). Scraping would be brittle, unlicensed, and against the maintainers' stated wishes. Note: the same policy moved the counts off the repo's front page ("open questions … rather than a scoreboard") though the data is still published; the chart presents it as a trend with that context and links back.

## Consequences

**Positive** — a multi-year view where every pixel traces to a source row; works offline in the static site; no new dependencies; degrades to "temporarily unavailable".

**Negative / caveats**
- Erdős has no AI attribution and no pre-Aug-2025 history; its Sep 2025 jump is database entry, not new solutions.
- Epoch's AI vs human split covers 49 curated problems only; "human" has no recorded solves yet (flat 0).
- FrontierMath v1 and v2 tiers are different problem sets; release-date dating means a 2024 model can set an early record from a 2026 evaluation.
- erdosproblems.ai AI-share lower bound not included (would need its own licence/format review; if added, label it "minimum").
- Innermost Loop annotations (titles/links only) not added in this change.
- CC BY 4.0 attribution must stay visible wherever the chart is shown (panel footer, modal, board).

## Evidence

- `singularity_atlas/math_feeds.py`, `singularity_atlas/math_chart.py`, `web/app.js`, `web/static-shim.js`, `scripts/build_live_site.py`, `scripts/export_public_snapshot.py`, `scripts/publish_public_site.sh`
- `tests/test_math_feeds.py`, `tests/fixtures/math/`
