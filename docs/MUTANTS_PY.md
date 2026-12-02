# Mutants for the Python tests

**Layer:** MK48 · **PRD:** R40 · **Status:** 20/20 caught, 1/1 control survived

## Why

The PRD's non-functional section says *"every check can fail"*. For forty releases that was enforced only for the
Verilog: 23 RTL mutants, each a deliberate break the testbenches must catch. The **Python** suite — the part that
verifies the physics, the API, the NoC, the power budget — was trusted, never tested.

A test that cannot fail is worse than no test, because it is counted. This is the cheapest way to find out.

## How

`tools/mutants_py.py` applies a **semantic change** to a backend function and requires the named tests to fail:

| id | module | change | caught by |
|---|---|---|---|
| M1 | mosfet | `+ gamma·√(2φf)` → `−` | `test_all_checks_pass` |
| M2 | mosfet | swing `60·T/300` → `60·300/T` | `test_the_subthreshold_swing_follows_the_thermal_limit` |
| M3 | tcad_mos | `ni(T)` returns the 300 K constant | `test_the_threshold_falls_with_temperature` |
| M4 | noc | east and west swapped | `test_routing_is_dimension_order_by_construction` |
| M5 | noc | Y before X (the premise that makes the deadlock proof hold) | same |
| M6 | power | leakage multiplied by frequency | `test_static_power_does_not_depend_on_frequency_or_activity` |
| M7 | power | arrays charged full price regardless of activity | `test_memory_costs_nothing_when_nothing_is_written` |
| M8 | traps | `max` → `min` | `tests/test_traps.py` |
| M9 | jobs | `get()` annotated as never returning `None` | `test_the_two_real_defects_it_found_stay_fixed` |
| M10 | synth | the availability guard drops its `pnr is None` half | same |
| M11 | consistency | the 0.45 V flat-band offset → 0.55 | `tests/test_consistency.py` |
| M12 | schemas | `MosRequest.na_cm3` upper bound 1e19 → 1e18 | `tests/test_schema_bounds.py` |
| M13 | schemas | `MosRequest.na_cm3` lower bound 1e14 → 1e13 | same |
| M14 | api | the 422-vs-500 mapping collapses to 500 | `tests/test_api_validation.py` |
| M15 | benchmark | every draw uses seed 1 | `tests/test_benchmark.py` |
| M16 | calibrate | `recover()` renamed out of existence | `tests/test_calibration_recovery.py` |
| M17 | power | the total is the switching term alone | `test_every_term_is_present_and_the_total_is_the_sum` |
| M18 | tcad_mos | `ni(300 K)` off by 0.01 % | `test_nothing_moves_at_300_k` |
| M19 | noc | a FIFO accepts one packet past its depth | `test_a_fifo_never_exceeds_its_depth` |
| M20 | calibrate | decimal-comma tables lose their comma-to-dot conversion | `test_decimal_commas_from_a_spreadsheet_parse` |

Several of these deliberately target **this project's own recent fixes** — the temperature sign, the leakage
scaling, the guard/use mismatch. A fix whose test cannot fail is a fix nobody is protecting.

## The three survivors this found (MK49)

Extending the suite from eleven to nineteen mutants found **three holes**, which is the point of doing it:

1. **`MosRequest.na_cm3`'s range was decoration.** Tightening the upper bound to 1e18 *and* loosening the lower
   bound to 1e13 both passed the whole suite — no test ever sent a value outside 1e14–1e19. Fixed by
   `tests/test_schema_bounds.py`, which checks each declared bound **at the boundary itself**: just inside must be
   accepted, just outside must be a 422.
2. **"Nothing moves at 300 K" only checked to a millivolt.** A mutant that changed `ni(300 K)` by 0.01 % moved Vt
   by far less than that and survived. The values are now pinned to the last digit.
3. **Nothing checked that a FIFO stops at its declared depth.** Only the local port's capacity was tested; a
   mutant that let a non-local FIFO hold one extra packet survived. Now every port is filled through the model's
   own `ready()` and must refuse the packet after `depth`.

## The control

`C1` adds a **comment** to `benchmark.py` and must **survive**. Without a control, a harness that reports
everything as "caught" looks perfect. This is the only way to know the suite can tell a real break from a
harmless edit — and it is why the report has two lines, not one.

## Safety

Every mutation is applied to a copy of the file's text and restored in a `finally`, and the file's SHA-256 is
verified after restoration. If a restore ever failed, the harness raises rather than continuing — a mutation
suite that leaves the tree changed would be worse than none.

## The guard on the guard

`tests/test_python_mutants.py` checks the things that make this meaningful, cheaply:

* every mutant's target text still exists and is **unique** — a mutant whose target moved is silently skipped,
  and a skipped mutant is not a check;
* every mutant names a test that exists;
* the control really is a no-op;
* the mutants span at least six modules, so one file cannot stand in for the backend;
* and, in the slow shard, the whole suite runs and must report 11/11 caught with the control surviving.

## What this does not prove

That the suite is complete. Mutation testing finds tests that *cannot* fail; it cannot find a behaviour nobody
thought to test. Coverage (MK38) bounds the first from the other side: 63 % of statements are executed at all.
