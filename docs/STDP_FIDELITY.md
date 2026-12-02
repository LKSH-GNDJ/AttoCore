# STDP fidelity under load — event counters (MK9 layer)

**Status:** specified here, built in this tree. **Verification level:** RTL-simulated against the golden
model (40 seeds x 11 testbenches, the sweep, the lane configs), plus a measured under-load study.
**Source:** `docs/AUDIT.md`, "Not fixed (stated, not hidden)": *"STDP engine falls behind the ideal model
under load."* It has been the project's first listed limitation since v0.7.

## 1. The problem

The engine services one synapse per lane per cycle from a **1-bit pending flag** per synapse. A second
event on a synapse whose flag is still set **merged** into the first — one update instead of two. Under
heavy load that is most of the traffic, so the hardware applied a small fraction of the updates the ideal
immediate-update model applies:

| 16x16, p = 0.10, 600 cycles | ideal | lanes = 1 | 2 | 4 |
|---|---|---|---|---|
| weight changes applied (before) | 943 | 189 | 248 | 362 |

## 2. The change

Replace the flag with a **3-bit saturating event counter** per synapse, per class (`cnt_ltp`, `cnt_ltd`):

* an event increments (saturating at 7) instead of overwriting a flag;
* a drain decrements, and the synapse stays pending while the count is non-zero;
* the stored `dt` is still a single 4-bit value — the **most recent** event's.

So a burst of *k* events now produces *k* updates instead of one. The `dt` approximation is unchanged and
is the subject of §4.

## 3. Measured

Same study, same seeds (`tools/stdp_load_study.py`):

| 8x8, p = 0.05 | ideal | lanes = 1 | 2 | 4 |
|---|---|---|---|---|
| applied (before) | 210 | 136 | 188 | 202 |
| applied (after) | 210 | **193** | **207** | **206** |
| distance to ideal (before) | — | 150 | 85 | 65 |
| distance to ideal (after) | — | **134** | **52** | **26** |

At 8x8 the engine is now close to the ideal model and the distance roughly halves at 2 and 4 lanes.

## 4. The result that did not improve, and why

| 16x16, p = 0.10 | ideal | lanes = 1 | 2 | 4 |
|---|---|---|---|---|
| applied (before) | 943 | 189 | 248 | 362 |
| applied (after) | 943 | **381** | **599** | **654** |
| distance to ideal (before) | — | 935 | 924 | 890 |
| distance to ideal (after) | — | **1022** | **1038** | **977** |

The undercount is fixed — applied updates roughly double — but at 16x16 the **distance to the ideal model
got worse**. That is not a regression in the code: it is what happens when a burst of seven events is
applied seven times *with the same stored `dt`*. The ideal model applies each event with its own `dt`, and
the LUT is steep in `dt` (3 at bucket 0, 1 by bucket 3), so repeating the last event's magnitude
compounds in one direction and overshoots.

So the dominant error under heavy load is no longer *how many* updates are applied — it is *which
magnitude* each one uses. That is now the named next step, and it is a bigger change: storing `k` `dt`
values (or a small per-bucket histogram) per synapse instead of one.

Reported rather than buried, in the same spirit as the power model's non-monotone energy-vs-rate.

## 5. Cost, and what it touches

* **Area:** 3 bits x 2 classes x N_FLAGS flip-flops instead of 1 bit. At 32x32 that is 6144 extra FFs;
  the engine already holds its pending state in flip-flops and the synthesis numbers move accordingly.
* **Testbenches:** the drain window after the stimulus had to grow by the same factor (64 → 256 cycles,
  `_drain()` x7), because the pending work is now up to 7x larger. The first symptom was a *one-update*
  weight difference at the end of a heavy-load run — a testbench window, not a logic mismatch.
* **Checked-in vectors:** `hdl/crossbar_stdp_*.hex` were regenerated from the golden model, as CI does.

## 6. Checks

Everything that was checked before is still checked, against the new semantics: 40 seeds x 11 testbenches,
the configuration sweep, the lane configs (including uneven splits), the reset test, and 23 mutants. The
Python-level properties were updated where the semantics genuinely changed (`test_repeated_events_merge_…`
became `…accumulate_then_saturate`), and nowhere else.

## 7. Out of scope next

Per-event `dt` storage (the §4 result); a per-bucket histogram per synapse, which would make the engine
exact at the cost of area; and any scheduling that reorders updates across synapses, which the ideal model
does not do either.

---

# MK10: pending work by magnitude, not by age

**Why.** MK9 (above) fixed the *count* — a burst of k events produced k updates — but applied all k with
one stored `dt`, and the measurement showed the consequence: at 16x16 the distance to the ideal model
*grew* (935 → 1022). The dominant error was the magnitude, not the count.

**The structural observation that made the fix cheap.** The LUT never returns anything but **3, 2 or 1**
(buckets 0 / 1–2 / 3–7). The engine does not need the `dt`; it needs the *weight change*. So each synapse
now carries three 2-bit saturating counters per class — one per magnitude — instead of one `dt` and a
count. An event increments the counter for `lut[dt]`; a drain takes the largest pending magnitude and
decrements it. Six bits per synapse per class, against three before, and the `dt` register disappears
entirely.

**Measured** (`tools/stdp_load_study.py`, 5 seeds, 600 cycles, distance to the ideal model):

| | ideal | lanes 1 | 2 | 4 |
|---|---|---|---|---|
| 4x4 p=0.15 (flag → MK9 → MK10) | 49 | 60 → 55 → **44** | 55 → 43 → **37** | 43 → 29 → **15** |
| 8x8 p=0.05 | 210 | 150 → 134 → **71** | 85 → 52 → **12** | 65 → 26 → **2** |
| 16x16 p=0.10 | 943 | 935 → 1022 → **954** | 924 → 1038 → **913** | 890 → 977 → **859** |

At 8x8 the engine is now within **2** of the ideal model at four lanes, out of 64 synapses. At 16x16 it is
better than either earlier design at 2 and 4 lanes, and the applied-update count is *lower* than MK9's
(422 vs 654 at four lanes) while the distance is smaller — fewer, correctly-sized updates beat more,
wrongly-sized ones. That is the clearest statement of what went wrong in MK9.

**What still limits 16x16.** The engine applies at most `lanes` updates per cycle, and at p = 0.10 a 16x16
crossbar generates hundreds of events per cycle. The backlog saturates the counters (3 per magnitude, so 9
per synapse per class) and the rest are lost — structural, not a modelling error, and the same reason the
ideal model is unreachable under that load at any lane count. What can be fixed is which updates are
applied, and that is what this layer did.

**Cost.** 6 bits × 2 classes × N_FLAGS flip-flops (at 32x32: 12288, against 6144 in MK9 and 2048 with the
original flags). The drain still takes one update per cycle, so the testbench drain window is unchanged.

**One mutant had to be retargeted**, not weakened: "LTD adds instead of subtracts" pointed at a line that
no longer exists (`ltd_lut(bucket)` → `ltd_mag`). It is still caught, and 23/23 mutants pass.
