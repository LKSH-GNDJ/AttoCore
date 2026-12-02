# v0.10 plan: router in RTL tiles, mesh and flow control, power estimate, larger sweeps

Written before the code. These are the four limits the v0.9 README listed:

1. The router is not wired into the STDP crossbars in RTL.
2. There is no mesh topology or flow control.
3. There is no power estimate.
4. Lane counts above 4 and RTL sizes above 8x8 are not simulated.

Order of work: 4, 1, 2, 3 (each later item reuses the earlier ones).

## Item 4: lane counts above 4 and sizes above 8x8
No new RTL. Add configurations to the golden-vs-RTL sweep: LANES 8 and 16, sizes 12x12 and 16x16, uneven splits (N_NEURONS not a multiple of LANES), and one non-square size.
**Acceptance.** Every new configuration matches the golden model (spike raster and final weights) over 2 seeds. The simulated cycle counts and wall times are reported. A lane mutant at LANES=8 is caught.
**Stated up front.** Matching the golden model proves the RTL equals the model, not that STDP is exact under load. Sizes above 16x16 are not simulated; larger sizes are limited by the O(N^2) flag state and Yosys time, not by this test.

## Item 1: router wired into the STDP crossbars (RTL)
- `hdl/snn_tile.v`: `crossbar_core` + `stdp_update` (any LANES) with a built-in weight-init write port. This is the unit every later top level uses.
- `hdl/snn_chain.v`: N_TILES tiles in a line. After tile k, an `aer_router` takes that tile's post spikes and drives tile k+1's pre-spike inputs from the packet's destination mask (multicast table). Tile 0 takes external spikes. Parameters: N_TILES, N (inputs = neurons per tile), LANES.
- Golden model: `backend/core/snn_golden.py`, built from `HwTimingStdpCrossbar` and `AerRouter`, with the exact registered-output timing written out (router sees post spikes one edge after the tile registers them; packet drives the next tile on the edge after the router selects it).
- Testbench `hdl/snn_chain_tb.v`: replays vectors, compares every tile's spike raster every cycle, every tile's final weights and every router's drop count.
**Acceptance.** Match over a sweep (2 to 4 tiles, N 3..8, LANES 1/2/4, 2 seeds). Mutants: tile k+1 reading the wrong packet bit; router output not reaching the tile. Both caught.
**Stated up front.** Spikes forwarded by the router that arrive while the router is busy merge and are counted as drops; the chain inherits that loss.

## Item 2: mesh topology and flow control
- `hdl/noc_router.v`: 5-port router (local, N, E, S, W), dimension-order (XY) routing, one single-flit packet per port per cycle, a FIFO of DEPTH on every input, round-robin arbitration per output, valid/ready back-pressure (a packet moves only when the downstream FIFO has space). Packet = {dst_x[4], dst_y[4], line[8]}.
- `hdl/noc_mesh.v`: ROWS x COLS routers with a local inject and eject port per node.
- Standalone verification: `backend/core/noc.py` is a cycle-accurate Python model; `hdl/noc_mesh_tb.v` replays random traffic (including hot-spot traffic that fills the buffers) and compares the ejected stream of every node every cycle.
- Properties checked in Python and by counters in RTL: nothing is lost in the network, nothing is duplicated, packets between the same source/destination pair stay in order, and every packet drains (no deadlock) after injection stops.
- `hdl/snn_mesh.v`: a ROWS x COLS mesh of `snn_tile` nodes. Each node injects through an `aer_router` used as a unicast injector (table value = packet) that now has an `out_ready` stall input, and ejects into its tile as a one-hot pre spike (OR-ed with the external spike input). Golden: `backend/core/snn_golden.py`.
**Acceptance.** 1x1, 1x4, 2x2, 3x3 meshes, DEPTH 2 and 4, 2 seeds, match the Python models cycle by cycle. A hot-spot run shows back-pressure actually occurring (stall counter > 0) with zero packets lost inside the network. Mutants: arbitration pointer stuck, ready ignored (overflow), wrong XY turn. All caught.
**Stated up front.** Back-pressure protects the network, not the spike: when the NoC refuses a packet the injector's pending flag stays set and a newer spike from the same neuron merges into it (counted as a drop). Unicast only on the mesh (multicast stays in the chain). Single flit, no virtual channels, no wormhole. No performance claims beyond the measured latency/throughput in the report. Deadlock freedom for XY on a mesh is the standard result and is checked by simulation here, not proved.

## Item 3: power estimate
Method (all of it stated in the output):
- Switching activity is measured: the RTL testbench is run under Icarus Verilog with a VCD dump; every signal bit transition in the DUT is counted.
- Dynamic energy = transitions x C_BIT x VDD^2 / 2 with C_BIT and VDD as explicit inputs. The defaults (C_BIT = 5 fF per signal bit, VDD = 1.0 V) are **assumed placeholders, not calibrated to any process or to the iCE40**. Power = energy / simulated time at a stated clock frequency.
- Static power is not modelled. Clock-tree and I/O power are not modelled.
- Resource count (LUTs, FFs) from Yosys sits beside it, from the existing synthesis step.
- Output: transitions per module scope, energy per post spike, energy per STDP update, and power at the chosen frequency; a sweep over spike rate and LANES.
**Acceptance.** Transition counts are reproducible (same seed, same count); energy grows monotonically with spike rate on a fixed design; an idle design (no spikes) draws a small fraction of a busy one; a unit test against a hand-built toggling signal (known count) passes.
**Stated up front.** Absolute watts are not predictive. Relative comparisons (rate, lanes, size) are the usable output. It is a `heuristic` label, not `measured`.

## Out of scope
- Place-and-route of the NoC modules as top levels (pin count; see Status).
- Multi-flit packets, virtual channels, adaptive routing, multicast in the mesh.
- Calibrating power against silicon or a vendor tool.
- Pushing to GitHub or running Actions.

## Status after v0.10.0
Measured numbers are in `docs/V10_RESULTS.md`.
- **Item 4: done.** 10 large configurations x 2 seeds, all match the golden model: LANES 8, 12, 16; sizes 12x12, 16x16, 24x24, 32x32 and a non-square 10x13. The runs are non-trivial (32x32, 16 lanes: 1130 post spikes, 617 of 1024 weights changed). A lane-8 mutant is caught. Sizes above 32x32 were not tried.
- **Item 1: done.** `snn_tile` and `snn_chain` match `SnnChain` over 72 configurations (2 to 4 tiles, N 3 to 8, 1/2/4 lanes, 2 seeds). 2 chain mutants caught.
- **Item 2: done.** `noc_router`, `noc_mesh`, `snn_mesh`: 8 NoC and 6 mesh configurations x 2 seeds match. Hot-spot runs show back-pressure (hundreds of blocked router-cycles) with zero FIFO overflows. 4 mesh mutants caught. `aer_router` gained an `out_ready` input (existing tests unchanged). Deadlock freedom is observed (every run drained), not proved.
- **Item 3: done with a different outcome than planned.** The estimate works and is repeatable, but two planned acceptance expectations did not hold: energy is **not** monotonic in spike rate, and idle is exactly zero rather than a small fraction (no clock or leakage is modelled). Reported as measured.
- **Found while building:** the first `noc_router` did not synthesise (Yosys timeout). Rewritten; the sweep then caught an index-overflow bug introduced by the rewrite. Both fixed before release.
- **Place-and-route:** nextpnr became available late in the build. `snn_tile` 4x4 1 lane: 39.4 MHz, 1107 logic cells; `aer_router` 8-to-8: 37.5 MHz (seed 1, estimates). `noc_router`/`noc_mesh` cannot be placed as top levels (80+ bit ports exceed the HX8K I/O pins); a wrapper with a narrow serial port would be needed and was not built.
- **Done in MK7:** place-and-route of the NoC router, via the serial-pad wrapper this line asked for (docs/NOC_PLACEMENT.md): 2293 LUTs, 90.0 MHz on HX8K. A 2x2 mesh behind pads needs about 9200 LUTs against 7680 available, so area is now the limit.
- **Not done:** place-and-route of a full NoC mesh; GUI screens for the mesh and power (API, CLI and tests only); calibration of the power constants; GitHub Actions run.
