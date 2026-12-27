# Nightshift — 2026-12-27

**1 of 2 landed · 1 void · 0 open — brief exhausted**

**Repo:** `/Users/spider/REPOS/singularity-atlas`
**Branch:** `night/2026-12-27`
**Halt:** remaining_zero
**Remaining:** 0
**Base:** main @ 8fceec9
**Main:** main @ 8fceec9 (unchanged)
**Host python:** /Users/spider/REPOS/singularity-atlas/.venv/bin/python (.venv)

## Frozen brief

- **#1 [done]** Add a runnable CLI to singularity_atlas/maintenance.py (python -m singularity_atlas.maintenance [--out PATH]) that prints or writes the markdown review brief (feed freshness, broken sources, duplicate groups, per-story https links) for human review; cover --help and a rendered brief offline
  - check: `test -f tests/test_maintenance_cli.py && uv run pytest tests/test_maintenance_cli.py -q`
  - paths: singularity_atlas/maintenance.py, tests/test_maintenance_cli.py
  - note: landed turn 1
  - turns: 1
  - commits: c7d9f90
- **#2 [void]** Harden duplicate-story grouping in maintenance.normalize_title: strip a trailing publisher suffix (' - Site', ' | Site', ' — Site', 1-4 words) so the same story with and without its site suffix collapses into one group while genuinely distinct stories stay separate; extend the dedupe regression test with both cases
  - check: `test -f tests/test_maintenance_dedupe.py && uv run pytest tests/test_maintenance_dedupe.py -q`
  - paths: singularity_atlas/maintenance.py, tests/test_maintenance_dedupe.py
  - commits: c7d9f90

## Voided / skipped-as-duplicate

- **#2 [duplicate_of_history]** Harden duplicate-story grouping in maintenance.normalize_title: strip a trailing publisher suffix (' - Site', ' | Site', ' — Site', 1-4 words) so the same story with and without its site suffix collapses into one group while genuinely distinct stories stay separate; extend the dedupe regression test with both cases
  - check: `test -f tests/test_maintenance_dedupe.py && uv run pytest tests/test_maintenance_dedupe.py -q`

## What changed

```
c7d9f90 nightshift: turn 1 — In singularity_atlas/maintenance.py only, add a runnable CLI (python -m
5663ba5 nightshift: freeze brief (2 upgrades)
```

```
singularity_atlas/maintenance.py | 29 ++++++++++++++++++++
 tests/test_maintenance_cli.py    | 57 ++++++++++++++++++++++++++++++++++++++++
 2 files changed, 86 insertions(+)
```

`git diff 8fceec9...night/2026-12-27 -- . ':!.nightshift'`

## Land it

- merge: `git checkout main && git merge --no-ff night/2026-12-27`
- cherry-pick keepers: `git cherry-pick c7d9f90`
- drop: `git branch -D night/2026-12-27`
- `.nightshift/ledger.json` rides along on merge

## What the critic refused

- nothing slashed this night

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
