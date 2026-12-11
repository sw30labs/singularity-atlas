# Nightshift — 2026-12-05

**2 of 2 landed · 0 void · 0 open — brief exhausted**

**Repo:** `/Users/spider/REPOS/singularity-atlas`
**Branch:** `night/2026-12-05`
**Halt:** remaining_zero
**Remaining:** 0
**Base:** main @ f6a1446
**Main:** main @ f6a1446 (unchanged)
**Host python:** /Users/spider/REPOS/singularity-atlas/.venv/bin/python (.venv)

## Frozen brief

- **#1 [done]** Add feeds.feed_status(now, stale_after_h) classifying every configured feed as ok/stale/broken/never and expose it from /api/feeds; cover all four states offline
  - check: `test -f tests/test_feed_freshness.py && uv run pytest tests/test_feed_freshness.py -q`
  - paths: singularity_atlas/feeds.py, singularity_atlas/config.py, singularity_atlas/api.py, tests/test_feed_freshness.py
  - note: landed turn 1
  - turns: 1
  - commits: acd175b
- **#2 [done]** Add read-only singularity_atlas/maintenance.py: group duplicate stories by normalized title and render a short markdown review brief with feed freshness, broken sources, duplicate groups, and per-story source links; cover it offline
  - check: `test -f tests/test_maintenance.py && uv run pytest tests/test_maintenance.py -q`
  - paths: singularity_atlas/maintenance.py, tests/test_maintenance.py
  - note: landed turn 2
  - turns: 1
  - commits: 9f3bf8e

## Voided / skipped-as-duplicate

- none

## What changed

```
9f3bf8e nightshift: turn 2 — Create singularity_atlas/maintenance.py as a read-only module that group
acd175b nightshift: turn 1 — In singularity_atlas/feeds.py add feed_status(now, stale_after_h) return
9e6c3de nightshift: freeze brief (2 upgrades)
```

```
singularity_atlas/api.py         |   2 +-
 singularity_atlas/config.py      |   1 +
 singularity_atlas/feeds.py       |  55 ++++++++++++++
 singularity_atlas/maintenance.py | 152 +++++++++++++++++++++++++++++++++++++++
 tests/test_feed_freshness.py     |  97 +++++++++++++++++++++++++
 tests/test_maintenance.py        | 145 +++++++++++++++++++++++++++++++++++++
 6 files changed, 451 insertions(+), 1 deletion(-)
```

`git diff f6a1446...night/2026-12-05 -- . ':!.nightshift'`

## Land it

- merge: `git checkout main && git merge --no-ff night/2026-12-05`
- cherry-pick keepers: `git cherry-pick acd175b 9f3bf8e`
- drop: `git branch -D night/2026-12-05`
- `.nightshift/ledger.json` rides along on merge

## What the critic refused

- turn 1
  - Upgrade 1 host check passed: tests/test_feed_freshness.py exists and all 10 tests passed.
  - All changed files are within current_job_paths; no out-of-scope writes detected.
  - Upgrade 2 was not passed because its host check failed (tests/test_maintenance.py missing or failing).
- turn 2
  - Upgrade 2 host check passed: tests/test_maintenance.py exists and all 9 tests passed.
  - The only new project files are singularity_atlas/maintenance.py and tests/test_maintenance.py, both within current_job_paths.
  - The .nightshift/brief.json and .nightshift/turns.jsonl changes are orchestrator bookkeeping, not writer project edits.
  - No out-of-scope project files to revert.

## Owner portfolio priority (scope for this night)
{
  "id": "singularity-atlas",
  "group": "Maintain",
  "allocation": 5,
  "night": "Check feed freshness, broken sources and duplicate stories; draft a short brief with source links for human review.",
  "human": "For one week, record which sourced signals change a project decision or produce a useful article angle.",
  "gate": "Retain weekly maintenance only if useful signals outweigh reading and upkeep time; otherwise use a simpler feed list.",
  "amend": "Use as the lab’s bounded intelligence input and distribution aid. Cap dashboard development; distinguish its editorial index from a calibrated forecast.",
  "source": "https://raw.githubusercontent.com/sw30labs/.github/main/docs/porter-data.json",
  "sha256": "95865d11218bbec9f727a45e0c30b9faf42c28abebf2a318066b96fa01e6750c",
  "assessment_date": "2026-09-06",
  "selection_reason": "lowest attempted-nights / allocation; highest allocation breaks ties"
}
Choose only small host-checkable work advancing the night objective above. Do not substitute generic cleanup, add scope, change allocations, or execute the human/gate work. If prerequisite decisions are missing, halt with a concrete blocker. Porter pressure scores are market context, not execution rankings. TwinOps is background memory, not authority to override current owner priorities.
