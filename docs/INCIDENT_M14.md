# Incident: a mutant shipped in the tree (M14)

**Found:** MK77, 2026-11-14, while running the fast shard with the EDA tools on `PATH`.
**Cause:** `tools/mutants_py.py` did not verify that it had restored a source file after testing a mutant.
**Effect:** `/api/synth` returned **500** for a validation error instead of **422**, for four delivered releases.
**Status:** fixed in MK77; the runner now verifies the restore by SHA-256, and three tests guard the tree.

## What happened

Mutation testing works by editing the source, running tests, and putting the file back. M14 replaces

```python
code = 422 if err.startswith("ValueError:") else 500
```

with

```python
code = 500
```

in the job hand-off inside `backend/api.py`. At some point the restore did not happen — the most likely cause is a
run killed by the tool's timeout while a mutant was applied, since the restore lived in the same process.

The comment above the line still read *"a validation failure inside the job must still reach the caller as 422, not
500"*, which is how it was eventually spotted: the code contradicted its own comment.

## Which packages carried it

Determined by reading `backend/api.py` out of each delivered archive:

| release | state |
|---|---|
| MK70 | clean |
| MK71 | clean |
| **MK72** | **corrupted** — `code = 500` |
| **MK73** | **corrupted** |
| **MK74** | **corrupted** |
| **MK75** | **corrupted** |
| MK76 | never delivered (built, superseded by MK77 in the same session) |
| MK77 | fixed |

## Why the checks did not catch it

1. **The mutant reported `stale`, not "applied".** It looks for its original text; that text had been replaced *by
   the mutant itself*, so an un-restored mutation and ordinary code drift produced the same message. MK73 recorded
   "two stale mutants" as though they were the same kind of thing.
2. **MK76 then repointed M14 at a different line** — the mosfet endpoint's 422 raise — which made the mutant run
   green while the corruption stayed. A stale mutant was treated as a maintenance chore rather than a signal.
3. **The failing test only fails with the EDA tools installed.** `tests/test_api_validation.py` asserts 422; without
   `nextpnr` on `PATH` the endpoint returns 422 for an unrelated reason, so the test passed on most runs.

## What changed

* `tools/mutants_py.py` hashes the file before the mutant and after the restore, and **stops the run** on a
  mismatch.
* `tests/test_mutants_restore.py` asserts that no mutant's replacement text is present in the tree, that every
  mutant's original text exists, and that the 422 mapping holds.
* A stale mutant is now read as a signal, not a chore: either the code moved, or a mutation was left behind.

## What this incident says about the project

Every defect found since MK70 has been a way the apparatus could report success for work it did not do — a test
file never run, a record never made, mutants that had become no-ops, a harness that lied about being a response, a
shard that skips and exits 0. This one is the worst of them, because the instrument that finds defects had corrupted
the thing it measures, and reported it as routine drift.
