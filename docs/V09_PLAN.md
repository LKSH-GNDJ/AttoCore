# v0.9 plan: AER router and STDP lanes

Written before the lanes code. Remaining items from the v0.8 plan (rows 5 and 7).

## AER router (row 7): built, verified before this plan was written
`hdl/aer_router.v`, `backend/core/aer.py`, `docs/AER_DESIGN.md`. Golden-vs-RTL sweep over 7 configurations, 2 mutants caught. Remaining for the release: GUI screen and e2e check, README/manual rows, commit.

## STDP lanes (row 5)

**Problem.** The engine services one synapse per cycle. A pre spike creates N_NEURONS updates and a post spike N_INPUTS, so above roughly one update per cycle newer events overwrite older pending ones (merge) and total weight change falls short of the ideal model. Capacity is the limit, so add capacity.

**Design.** Parameter `LANES` (default 1). Neuron n belongs to lane n mod LANES. Rows of the weight matrix are independent, so lanes never write the same synapse.
- Per lane: its own scan (first pending LTP and first pending LTD among its neurons, row-major), its own `turn_ltd` alternation bit, its own registered write port and combinational read port, its own read-after-write bypass.
- Shared: the pending-flag and stored-dt matrices (each flag belongs to exactly one lane), the age counters, the LUT.
- `crossbar_core` gets the same `LANES` parameter: the write, read-address and read-data ports become LANES-wide vectors. At LANES=1 every port has exactly its old width.
- Golden model (`HwTimingStdpCrossbar`) gets `lanes` with the same structure.

**Acceptance.**
1. LANES=1: the existing 160/160 sweep, the directed reset test, the formal proofs and all current tests pass unchanged.
2. LANES=2 and 4 (and a size where N_NEURONS is not a multiple of LANES): multi-seed golden-vs-RTL match, spike raster and final weights.
3. A lane mutant (e.g. all lanes write lane 0's address) is caught.
4. Under load, the total weight change is measured against the ideal model for LANES=1, 2, 4 on the same scripted spikes; the numbers are reported as measured, not asserted in advance.
5. 16x16 synthesis re-run at a longer time limit; result reported whatever it is.

**Expected and stated up front.** Lanes multiply capacity by LANES; they do not remove merging. Under enough load the engine still falls behind. Flag state still grows with N_INPUTS x N_NEURONS. Lane counts above 4 are not tested.

## Status after v0.9.0
- AER router: built and verified as planned (golden vs RTL 7 configurations x 2 seeds; 2 mutants caught). GUI screen and e2e added.
- STDP lanes: built. Acceptance 1 passed (LANES=1 regression: 87 tests, 200/200 over 40 seeds x 5 testbenches, formal proofs unchanged). 2 passed (6 lane configurations x 2 seeds incl. uneven splits). 3 passed (2 lane mutants caught). 4 measured (numbers in the README; lanes help but the engine still falls behind under heavy load). 5 reported: 16x16 synthesises at a 120 s limit (5036 LUTs at 1 lane, 7843 at 4 lanes, which exceeds the HX8K's 7680 logic cells).
- Not changed by lanes: exactness under load, N^2 flag state.
