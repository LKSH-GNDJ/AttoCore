# The edges of the RTL coverage

**Layer:** MK46 · **PRD:** R38 · **Status:** measured, guarded

## What this document corrects

My own "lacking areas" list said:

> *"Lane counts above 4 and sizes above 8×8 are only exercised through the large sweep, not as standing tests."*

**That was wrong**, and checking it took one command. MK28 parametrised every large configuration as its own
test — `test_big_config_matches_golden[32x32-lanes16]` and nine siblings — precisely because the single combined
test had never finished inside a tool timeout and the 32×32 case was reported as "not re-run" for a dozen
releases.

So the configurations *are* standing tests. What was genuinely missing is that nothing recorded **why they are
slow**, nothing guarded their existence, and one user-visible string still claimed the opposite.

## The measured runtimes

Measured in MK46 on this 2-core pod, one configuration per run:

| configuration | test id | measured |
|---|---|---|
| 32×32, 16 lanes | `[32x32-lanes16]` | **179 s** |
| 24×24, 12 lanes | `[24x24-lanes12]` | ~85 s |
| 10×13, 8 lanes (non-square) | `[10x13-lanes8]` | ~84 s |

The remaining seven configurations are in the same parametrised set but were **not re-measured in MK46** — this
table records what was measured, not what was remembered.

## Why they are marked `slow`

179 s for one configuration. The fast shard is meant to finish in a couple of minutes, so these run in the slow
shard, which `tools/suite.sh` and the CI workflow both invoke separately (R19). Marking them slow is a choice
about *where* they run, not whether they do — and `tests/test_rtl_edges.py` fails if the marker disappears.

## What the guard checks

* every entry in `BIG_CONFIGS` has a parametrised test case — the parametrisation is derived from the list, so a
  new configuration cannot be added without a test;
* the test that carries them is marked `slow`, and `slow` is a registered marker (R19);
* the largest configuration still exists in the list, so deleting the hard case fails a fast test;
* the lane counts above 4 and the sizes above 8×8 are actually present in the list — the coverage claim itself;
* the evidence string served to the GUI no longer says the opposite.

## What is still not simulated

Sizes above 32×32, widths above 12, and lane counts above 16. Those are stated in the README and in the
component status, and they are boundaries of what was run, not of what the RTL supports.
