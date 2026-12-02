# Audit log (history)

Chronological record of real bugs found and fixed, kept so the project's verification claims can be checked. The current state is in `README.md`; the current audit is in `AUDIT.md`. Items that mention files removed in later versions (the 64-entry STDP queue and `tests/test_stdp_queue_mechanics.py`, replaced by the v0.4 flag-matrix engine; `python/lif_reference.py`, removed in 0.7.1) describe the code as it was then.

## Phases 1 to 3

A debug/audit pass (carried over from Phase 1, extended in Phase 2) found
and fixed one real hardware bug plus several smaller issues:

**Accumulator headroom bug (fixed).** `ACC_WIDTH` in `lif_neuron.v` was
originally `WIDTH + 2`, independent of `IN_WIDTH`. Since the GUI allows
`IN_WIDTH` up to 16 while `WIDTH` can be as low as 4, the intermediate sum
could exceed what `ACC_WIDTH` bits represent and silently wrap around in
two's complement instead of triggering overflow -> spike -- wrong (usually
missed) spikes with no visible symptom for small test values. Found by
emulating the RTL's exact fixed-width arithmetic in Python and diffing
against the golden model: **33 of 105 tested configs disagreed.** Fixed
with `ACC_WIDTH = max(WIDTH, IN_WIDTH) + 3`; re-verified at 0/105
mismatches. Permanent regression test: `tests/test_accumulator_width.py`.

**Same class of bug, checked proactively in Phase 2.** Before shipping
`crossbar_core.v`, its two-stage arithmetic (weighted-sum accumulator ->
per-neuron LIF core) was checked the same way across the crossbar's full
parameter space (108 configs). Result: 0 mismatches on the first pass --
the fixed `ACC_WIDTH` formula from the Phase 1 fix generalized correctly.
Permanent regression test: `tests/test_crossbar_arithmetic.py`.

**Two real bugs in `stdp_update.v`'s pending-update queue (fixed).** A
follow-up debug pass wrote a Python emulation of the queue's pointer
arithmetic rather than trusting the "architecturally reasoned through"
label the file originally shipped with. First bug: 7-bit pointers (sized
for a different circular-buffer pattern) were used unmasked as indices
into a 64-entry array, out of range for pointer values 64-127. Second bug,
introduced while fixing the first: masking the array index to 6 bits while
keeping the 7-bit pointer's full-check formula mixed two incompatible
circular-buffer patterns -- the full check never tripped until the
pointers were 127 apart, so a 100-item single-cycle burst produced **36
silent collisions** instead of the expected 37 clean drops. Fixed by
switching to 6-bit pointers matching `QUEUE_DEPTH` exactly (the simpler
"waste one slot" pattern), where the two schemes can't be mixed. A third,
independent issue was fixed in the same pass: the enqueue loop can add
multiple entries in one clock cycle (the normal case), but was computing
each entry's slot from `q_tail` itself, which only updates via
non-blocking assignment -- multiple simultaneous enqueues would have
collided on the same slot. Fixed with a blocking `next_tail` scratch
pointer. All three verified via `tests/test_stdp_queue_mechanics.py`
(0 collisions, 0 out-of-range, correct conservation across 5000 cycles of
randomized concurrent bursts). This tests the queue's pointer mechanics
only, not the STDP math itself -- see the updated honesty note at the top
of `hdl/stdp_update.v`. CI now at least elaborates this file for syntax
errors on every push, though no functional testbench exists for it yet.

**Phase 3: the promised `stdp_update.v` testbench surfaced two more real
bugs before it could even be built, plus confirmed a third by finally
completing the loop.** Building `python/crossbar_stdp_golden.py` (a
cycle-accurate model matching the hardware's actual deferred-update
timing, as opposed to `backend/core/stdp.py`'s simplified immediate-update
model) required tracing through `stdp_update.v`'s read/write timing by
hand first, which found:

- **LUT off-by-one.** The hardcoded `ltp_lut`/`ltd_lut` case statements
  in `stdp_update.v` had bucket 7 mapped to 0, but `build_stdp_lut()`
  actually computes 1 for that bucket (`round(3*exp(-7/4)) = round(0.521)
  = 1`). The comment claiming these matched had never actually been
  checked against the function it cited. Fixed by running the real
  function and copying its output instead of re-deriving the formula by
  eye.
- **Read/write address mismatch.** `crossbar_core.v` had no weight *read*
  port at all -- only write. The natural-looking fix (routing
  `weight_rdata` through the existing registered write-address output)
  would have read one queue entry's weight while writing a *different*
  entry's address to it, because the write address is a registered
  (one-cycle-delayed) signal. Fixed by adding a genuinely separate,
  purely combinational read port to `crossbar_core.v`, driven directly
  from the queue head in `stdp_update.v`, so a given cycle's
  read-modify-write always refers to the same synapse. Found by tracing
  through the timing by hand *before* writing the testbench, not by
  running one -- the testbench came after, once the design being tested
  was no longer obviously broken.
- With those fixed, `hdl/crossbar_stdp_tb.v` (new) wires
  `crossbar_core.v` + `stdp_update.v` together and checks both the
  post-synaptic spike raster and the final learned weight matrix against
  `python/crossbar_stdp_golden.py`. `tests/test_stdp_hardware_timing.py`
  separately sanity-checks the golden model itself (weight bounds,
  determinism, no-spikes-means-no-learning). CI runs the full integration
  testbench with Icarus Verilog on every push.

**Smaller fixes:** an unused `ValidationError` import in `backend/api.py`;
a missing `shift_n < width` validator on `HdlRequest` (present on
`SimulateFixedRequest` but not the other schema, causing inconsistent 422
vs. 400 for the same bad input); both frontends could select an invalid
`shift_n >= width` via independent sliders -- now clamped live; and the
heuristic resource/power estimator was sized off the old (buggy)
`WIDTH + 2` formula.

## Audit log addendum: Phase 4a (first real simulator run)

Icarus Verilog became installable, so all three testbenches were run for real for the first time. Result: they did NOT all pass, despite earlier Python-emulation sign-off.

- `lif_neuron.v`: `in_valid ? $signed(weighted_in) : {N{1'b0}}` is an UNSIGNED expression (the replication operand is unsigned), so negative inputs were zero-extended into huge positives and caused spurious spikes. Fixed with explicit signed operands.
- `python/crossbar_stdp_golden.py` (the model was wrong, not the RTL): the weight write path is two registers deep (one cycle later than modelled), and `lif_neuron`'s `spike` is registered, so `stdp_update` sees post-spikes one edge after pre-spikes.
- `stdp_update.v`: all-ones "never spiked" timestamp reset made `dt = t+1` fall inside the LUT window right after reset; replaced with explicit `pre_seen`/`post_seen` flags.

Now verified: `lif_neuron_tb`, `crossbar_tb`, `crossbar_stdp_tb` all PASS under iverilog; FastAPI endpoints live-tested; React frontend builds. `tests/test_rtl_simulation.py` runs the testbenches when iverilog is present.
Not recovered: the earlier Phase 4 AER router work was lost in an environment reset and is not in this repo.

Follow-ups found the same day by extending the sweep and driving the GUI:
- A 30-seed sweep exposed that the STDP weight clamp floor in RTL was -8 while the Python model clamps to -7 (RTL now -7), and that the golden model did not drain the update queue after the stimulus the way the testbench does (the testbench now zeroes the stimulus during the drain and the golden model steps the same 64 idle cycles). Seed 21 had passed only because its queue happened to be empty.
- Looking at the GUI's generated Verilog showed the Jinja2 template had the same unsigned-ternary bug as the hand-written core **and** never declared `IN_WIDTH`, so the generated module did not even compile. The earlier "output matches the hand-written core" claim was text comparison, not simulation. Fixed, and `tests/test_generated_hdl_equivalence.py` now simulates generated vs hand-written.
- Result after fixes: 40 seeds x 3 testbenches = 120/120 pass; 29 pytest tests pass; browser e2e passes.

## v0.3: flow, synthesis, history, dashboard

- Defined the end-to-end flow and screens first (`docs/FLOW_AND_GUI.md`), then built to it: Flow home, Resource Report, Run History & Compare, Verification dashboard. WIDTH/SHIFT_N/IN_WIDTH are shared across screens.
- Real synthesis via Yosys. Finding: `stdp_update.v` cannot be synthesised as written (see table above); the GUI reports this instead of hiding it.
- Runs now store full traces (existing databases are migrated automatically).
- Browser e2e now covers all seven screens (27 checks).

## v0.4 and v0.5: STDP engine redesign, then exact timing

`stdp_update.v` keeps its work list as flag matrices in flip-flops (`pend_ltp`, `pend_ltd`, one flag per synapse) and a scanner services one synapse per cycle, instead of the original 64-entry queue that took up to 32 writes in one cycle (Yosys could not synthesise that). Verified against the cycle-accurate golden model: 40 seeds x 4 testbenches = 160/160, a directed reset test (`hdl/stdp_reset_tb.v`), and heavy-load tests at about 90% input spike density.

v0.5 made the timing exact. Each input and neuron keeps a small saturating age counter (cycles since it last spiked); when a spike sets a pending flag, the partner's age at that moment is stored with the flag. Servicing later is a table lookup with the stored dt, so a backlog no longer pushes events out of the window. No timestamps, time counter or "never spiked" flags remain.

While measuring this against the ideal (immediate-update) model, with both fed identical scripted spike streams, two more real problems turned up and were fixed:
- **Lost updates:** an LTP and an LTD on the same synapse in consecutive cycles: the second read missed the first write (still in flight) and overwrote it. Fixed with a read-after-write bypass.
- **LTD starvation:** with "all LTP first" priority, LTP flags (refilled by every post spike) kept the scanner busy and LTD was starved, which showed as a one-sided weight drift. LTP and LTD now alternate when both have work.
(The golden model had the alternation backwards at first; the 160-run sweep caught it.)

What is established, and what is not:
- **Exact for isolated events:** when events do not overlap, the hardware-timing model gives the same final weights as the ideal model, 20 of 20 seeds, clamping included (`tests/test_stdp_exact_timing.py`). Because the RTL matches that model across the sweep, the RTL inherits the property; it has not been tested against the ideal model directly.
- **Not exact under load.** The engine services one synapse per cycle. A pre spike creates N_NEURONS updates and a post spike creates N_INPUTS, so it keeps up only while roughly (pre spikes per cycle x N_NEURONS + post spikes per cycle x N_INPUTS) stays below 1. Beyond that, a newer event overwrites an older one still pending (merge), and weight change falls well short of the ideal model. Same scripted spikes, 600 cycles, total weight change ideal vs hardware: 4x4 at 2%: 27 vs 26; 4x4 at 15%: 82 vs 48; 8x8 at 5%: 171 vs 91; 16x16 at 10%: 1110 vs 124.
- **Cost grows with the square of the network:** 4x4 on iCE40 = 367 LUTs, 218 FFs; 8x8 = 1359 LUTs, 748 FFs (9 s); 16x16 does not finish within the 40 s limit.
- Possible follow-ups: several scanner lanes, or per-input/per-neuron flags with a combined update, to remove the N-squared flag state.
