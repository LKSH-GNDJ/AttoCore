# Changelog

## 0.10.0

The four limits listed in the 0.9 README (`docs/V10_PLAN.md`, results in `docs/V10_RESULTS.md`).

- Added: `snn_tile.v` (crossbar + STDP + init port) and `snn_chain.v`: STDP tiles joined by multicast `aer_router`s, matched against `backend/core/snn_golden.py` (72 configs). `aer_router` gained an `out_ready` stall input (default behaviour and existing tests unchanged).
- Added: `noc_router.v`, `noc_mesh.v` (XY mesh, per-input FIFOs, valid/ready back-pressure, round-robin arbitration) and `snn_mesh.v` (STDP tiles on the mesh). Python models `backend/core/noc.py` and `snn_golden.py`; per-cycle match over 8 NoC and 6 mesh configs; properties checked in Python: nothing lost, duplicated, misdelivered or reordered, network drains. `/api/noc/simulate`.
- Added: `backend/core/power.py` and `/api/power`: switching-activity power estimate (VCD transition counts x assumed capacitance). Heuristic label; relative numbers only.
- Added: large sweep (`sweep(big=True)`, `/api/verify/sweep` with `big`): LANES 8/12/16, sizes up to 32x32, 20/20 match. Synthesis designs `noc_router`, `noc_mesh`, `snn_tile`.
- Mutants: 7 to 14 (lane-8, chain x2, mesh x4 added), all caught.
- Fixed during the build: the first `noc_router` did not synthesise (Yosys timeout) and was rewritten; the rewrite briefly had a 3-bit round-robin index overflow, caught by the sweep.
- Verified: 40 seeds x 8 testbenches = 320/320; sweep 104/104; big sweep 20/20; 14/14 mutants; full pytest suite; 51 browser checks (prebuilt v0.9 GUI, unchanged source).
- Measured, not as planned: power energy is not monotonic in spike rate; idle reads exactly 0 (clock and leakage not modelled); injector drops did not fall with deeper FIFOs.
- Place-and-route (nextpnr, seed 1): `snn_tile` 39.4 MHz, `aer_router` 37.5 MHz. NoC modules not placed (port count exceeds HX8K I/O pins).
- Not done: place-and-route of the NoC modules, GUI screens for the mesh and power, calibration of the power constants, GitHub Actions run.

## 0.9.0

Remaining items of the v0.8 plan (`docs/V09_PLAN.md`, `docs/AER_DESIGN.md`).

- Added: AER router (`hdl/aer_router.v`, `backend/core/aer.py`): pending flags, round-robin arbiter, multicast table, explicit lost-event counter. Golden-vs-RTL match over 7 configurations x 2 seeds; 2 router mutants caught. Network (AER) screen and `/api/aer/simulate` run a feed-forward chain of crossbar cores in Python.
- Added: `LANES` parameter for `stdp_update` and `crossbar_core` (neuron n served by lane n mod LANES; per-lane scan, write port, read port, bypass, LTP/LTD alternation). LANES=1 has the same port widths and behaviour as before (full regression passes). Lanes 2 and 4 match the golden model over 6 configurations x 2 seeds, including neuron counts not divisible by the lane count; 2 lane mutants caught.
- Measured (`tools/stdp_load_study.py`, golden models): lanes bring the engine closer to the ideal model under load but do not reach it; at 16x16 and 10% density it stays far behind (distance 935 / 924 / 890 for 1 / 2 / 4 lanes).
- Synthesis: 16x16 STDP now completes (5036 LUTs at 1 lane, 51 s; 7843 at 4 lanes, 101 s); the server limit is 120 s. 4x4 LUTs 379 / 433 / 601 for 1 / 2 / 4 lanes. Resource Report gained size, lanes and `aer_router`.
- Fixed: the configuration sweep result lost its tool and version fields after the AER configurations ran (a variable was overwritten).
- Verified: 87 pytest tests, 51 browser checks; 40 seeds x 5 testbenches = 200/200; sweep 62/62; 7/7 mutants caught.
- Not done: router in the STDP crossbar RTL, mesh topologies, flow control, power estimate, real calibration data, GitHub Actions run.

## 0.8.0

Closes the gaps listed in the 0.7.1 manual that could be closed with the tools available (`docs/V08_PLAN.md`).

- Added: optional bearer-token authentication (`ATTOSPIKE_TOKEN`); the GUI prompts once and retries.
- Added: RTL configuration sweep (8 neuron configs, 5 crossbar/STDP sizes up to 8x8) and a mutation check (3 broken RTL variants must be caught), `/api/verify/sweep`; testbenches and golden generators are parameterised.
- Added: place-and-route with nextpnr-ice40 (iCE40 HX8K): post-route Fmax and logic cells, `pnr` option on `/api/synth`, Resource Report section. No power estimate.
- Added: formal properties proved by Yosys induction (`hdl/formal/`, `backend/core/formal.py`, `/api/verify/formal`), each with mutants that must fail.
- Added: C-V fitting tool (`backend/core/calibrate.py`, `/api/tcad/calibrate`, Device Lab card) with parameter spread and warnings. Tested on synthetic data only.
- Added: Verification screen buttons for the sweep and the formal run.
- Fixed: the GUI never sent the place-and-route option to the server (found by the browser test).
- Fixed: with a token set, screens that loaded before the token prompt stayed empty.
- Verified: full suite on Python 3.11 and 3.13 (75 tests); GUI build on Node 20 and 22; 45 browser checks on an open and a token-protected server.
- Still open: multi-lane STDP engine and AER router (v0.9.0), power estimate, real calibration data.

## 0.7.1

Audit release (`docs/AUDIT.md`). No change to the verified RTL or models.

- Fixed: `start_backend.sh` ran a bare `uvicorn` (same cause as the Windows numpy error); all scripts and CI use `python -m uvicorn`.
- Hardened: server listens on 127.0.0.1 by default (`ATTOSPIKE_HOST` overrides); CORS limited to the local Vite origins.
- Fixed: release workflow published the whole changelog as every release's notes; it now publishes the section for the tagged version.
- Fixed: `package-lock.json` version; Flow-screen wording for the device cards; two unused names in tests.
- Docs: README rewritten (verified / not verified); new `docs/RELEASE_MANUAL.md`; build history moved to `docs/AUDIT_LOG.md`; flow and TCAD docs brought up to date.
- Removed (unneeded or unverified): `frontend/` static page and `start_frontend.sh`, `.env.example` (nothing read it), `python/lif_reference.py` and its PNG (needed numpy/matplotlib, never tested), unused optional-dependency comments.

## 0.7.0

- Schrodinger-Poisson inversion layer (`backend/core/tcad_sp.py`, `docs/QUANTUM_DIRECTION.md`): Delta2/Delta4 subbands, hard-wall interface, self-consistent with Poisson. New `/api/tcad/quantum`, Device Lab quantum section (delta-Vt, density profile, C-V overlay, subbands, 12 checks).
- Checks: eigensolver vs infinite and triangular wells (Airy zeros), convergence, Gauss, normalisation, three qualitative trends. Label: device-model.
- Not modelled: hole quantisation, non-parabolicity, oxide penetration, calibration to measurement.

## 0.6.0
- TCAD direction (spec: `docs/TCAD_DIRECTION.md`). New Device Lab: 1D Poisson MOS capacitor solver (potential profile, Qs, quasi-static C-V, Vt) with 7 closed-form checks shown in the GUI. New Variability screen: analytic RDF sigma_Vt, a stated subthreshold link to weight spread, and a crossbar Monte Carlo of output drift.
- New `device-model` label; shared device parameters across the two screens; Flow home now has 8 cards; Verification dashboard lists the device components.
- Limits: Boltzmann statistics, no quantum effects, no fixed charge, not calibrated to measurement; the Vt-to-weight link is an assumption.

## 0.5.0
- STDP timing is now exact per event: age counters stamp each pending flag with the dt at spike time (no timestamps or time counter). Isolated events match the ideal model exactly (20/20 seeds).
- Fixed two engine problems found by comparing against the ideal model: lost updates on back-to-back writes to one synapse (read-after-write bypass) and LTD starvation (LTP/LTD now alternate).
- Verified: 40 seeds x 4 testbenches = 160/160, reset test, heavy-load tests; 44 pytest tests.
- Documented limit: under load the engine merges events and learns less than the ideal model; 16x16 does not synthesise within 40 s. 4x4 iCE40: 367 LUTs, 218 FFs.

## 0.4.0
- `stdp_update.v` redesigned: pending-flag scanner replaces the circular queue. It now synthesises (Yosys: 4x4 iCE40 about 350 LUTs, 193 FFs). Verified 160/160 (40 seeds x 4 testbenches), directed reset test, heavy-load tests.
- Documented finding: the hardware engine learns less than the ideal model because dt is measured at service time; the gap grows with network size. 16x16 does not synthesise within 40 s.
- Resource Report, dashboard and e2e test updated.

## 0.3.0
- Defined the end-to-end flow and screens (`docs/FLOW_AND_GUI.md`); GUI rebuilt to match: Flow home, Neuron Lab, Crossbar & STDP Lab, Hardware View, Resource Report, Run History & Compare, Verification dashboard.
- Golden model vs RTL verification runs in Icarus Verilog across seeds (`/api/verify`, CI, pytest): 120/120 passing.
- Real Yosys synthesis for `lif_neuron` and `crossbar_core` (`/api/synth`). Known: `stdp_update.v` does not synthesise as written.
- Full-trace run persistence; two same-kind runs can be overlaid.
- Bugs found by real simulation and fixed: sign-extension in the LIF datapath and generator template, undeclared `IN_WIDTH` in generated Verilog, STDP clamp floor mismatch, golden-model timing (write latency, registered post-spike, queue drain), never-spiked timestamp sentinel.
- Windows: backend no longer needs numpy; `run.bat`; LF hex files; posix paths for yosys.

## 0.2.0
- First real simulator run; React GUI (Neuron Lab, Crossbar Lab, Hardware View); browser e2e test.

## 0.1.0
- Single-neuron LIF core, crossbar + STDP, FastAPI backend, HDL generator, CI.

Not implemented yet: AER/multicast routing, place-and-route/timing, formal checks.
