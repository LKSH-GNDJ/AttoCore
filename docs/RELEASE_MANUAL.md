# AttoSpike release manual (v0.10.0)

## 1. Install and run

Requirements: Python 3.11 or newer (tested on 3.11 and 3.13; 3.10 not run). Optional: Node 20 or newer to build the GUI (tested on 20 and 22), Icarus Verilog, Yosys and nextpnr-ice40 (verification, synthesis, timing and formal screens, and their tests; without them those screens say so).

**From the release bundle** (GUI prebuilt, no npm needed):
```bash
unzip attospike-v0.8.0.zip && cd attospike
./run.sh            # Windows: run.bat
```
Open http://localhost:8000. `run.bat` creates a `.venv` first. Both scripts call `python -m uvicorn`, so a bare `uvicorn` from another environment is never used.

**From the repository:** same command; it builds the GUI if npm exists, otherwise the API alone runs.

**Network access:** the server listens on 127.0.0.1 only. To expose it, set `ATTOSPIKE_HOST=0.0.0.0` first. `/api/synth` starts Yosys, so do not expose it to an untrusted network.

**Optional API token:** set `ATTOSPIKE_TOKEN=<secret>` before starting. Every `/api` route except `/api/health` then needs `Authorization: Bearer <secret>`; the GUI asks for the token once per browser session (kept in sessionStorage, not on disk). This is one shared secret: no TLS, no rate limiting, no accounts. Put a reverse proxy with TLS in front before using it beyond localhost.

**Developer mode:** `./start_backend.sh` (API, auto-reload) and `cd frontend_react && npm run dev` (GUI on :5173, proxies `/api`).

## 2. Using it

| Screen | Do this | You get | Label |
|---|---|---|---|
| Flow | Read the path; cards show live state | Overview, last verification, run count | mixed |
| Neuron Lab | Set WIDTH, IN_WIDTH, SHIFT_N, input; Run | Fixed-point vs float membrane, spikes, headroom (ACC_WIDTH) | golden-model |
| Crossbar and STDP Lab | Set size, spike probability, seed; Run | Raster, weight heatmap with time slider, STDP table | golden-model |
| Hardware View | Copy generated Verilog; Run verification | Golden vs RTL for 5 seeds, per-testbench result | RTL simulated |
| Resource Report | Pick design (incl. `aer_router`), size (4, 8, 16), STDP lanes (1, 2, 4) and target; tick place-and-route (iCE40) | LUT/FF/cell counts; Fmax and logic-cell use after routing; heuristic shown beside it | synthesised, place-and-route, heuristic |
| Network (AER) | Set cores, neurons, spike probability, fan-out; Run | Spikes per core, packets and lost events per router, first packets (cycle, source, destination mask) | golden-model (router also RTL simulated) |
| Run History | Tick two runs of the same kind | Overlay, CSV export | as stored |
| Device Lab | Set Na, tox, gate; Solve; Solve quantum; paste or load a C-V table and Fit | Vt, bands, C-V, 7 checks; delta-Vt, density, subbands, 12 checks; fitted Na, tox, voltage offset with spread and warnings | device-model |
| Variability | Set W, L, slope; Run | sigma_Vt, weight spread, network drift | device-model (assumption) |
| Verification | Open; Run configuration sweep; Run formal proofs | Tool versions, component status table, last verification; sweep over many widths/sizes with broken-RTL check; induction proofs with broken-RTL check | RTL simulated, formal |

WIDTH, SHIFT_N and IN_WIDTH set in Neuron Lab carry to every later screen. Parameters are validated before any request (SHIFT_N must be less than WIDTH).

**CLI without a server:** `python cli.py simulate --width 6 --shift-n 2 --steps 64` and `python cli.py hdl --width 6 --shift-n 2 --in-width 8 --neurons 16`.

**API:** interactive docs at `/docs`. Endpoints: `/api/health`, `/api/simulate/{float,fixed,compare}`, `/api/hdl/generate`, `/api/crossbar/{simulate,stdp}`, `/api/stdp/lut`, `/api/verify`, `/api/verify/tool`, `/api/verify/{sweep,formal}`, `/api/synth` (with `pnr`), `/api/synth/designs`, `/api/aer/simulate`, `/api/tcad/{mos,quantum,calibrate,variability}`, `/api/runs`, `/api/status`.

Run history is a SQLite file in `data/` (created on first run). Delete it to reset.

## 3. Testing

```bash
python -m pip install -r requirements.txt pytest httpx
python -m pytest tests/ -v            # 87 tests (one third-party deprecation warning from starlette/httpx is harmless); RTL, synthesis, place-and-route and formal tests skip if iverilog / yosys / nextpnr-ice40 are absent
```
Browser test: build the GUI, start the server, then `ATTOSPIKE_URL=http://127.0.0.1:8000 python tests/e2e/run_browser_e2e.py` (needs `pip install playwright` and `playwright install chromium`).

## 4. Cutting a release

1. Update `VERSION`, `CITATION.cff`, `frontend_react/package.json` and `package-lock.json` to the same number, and add a `## X.Y.Z` section to `CHANGELOG.md` (the workflow uses that section as the release notes).
2. Run the tests locally.
3. `git tag vX.Y.Z && git push origin main vX.Y.Z`.
4. The Release workflow checks the tag equals `VERSION`, runs the tests, builds the GUI and publishes `attospike-vX.Y.Z.zip` with the GUI prebuilt.

## 5. What this release has

- Python models of the LIF neuron (float and fixed-point), the crossbar and pair-based STDP, with a cycle-accurate hardware-timing model.
- Three Verilog modules, a Jinja2 neuron generator, and self-checking testbenches.
- Golden-vs-RTL verification: 40 random seeds on the base configuration (11 testbenches), plus a configuration sweep (104/104: neuron WIDTH 4 to 10, SHIFT_N 1 to 3, IN_WIDTH 6 to 12; crossbar and STDP 2x2 up to 8x8; STDP with 2 and 4 lanes; AER router 1 to 24 sources; 7 chain, 8 NoC, 6 mesh configurations), a large sweep (20/20: LANES up to 16, sizes up to 32x32) and a check that twenty-three deliberately broken RTL variants are caught.
- Multi-tile RTL (`docs/V10_PLAN.md`, `docs/V10_RESULTS.md`): `snn_tile`, `snn_chain` (AER routers between STDP tiles), `noc_router` / `noc_mesh` (XY mesh, FIFO back-pressure) and `snn_mesh` (STDP tiles on the mesh), each matched cycle by cycle against a Python golden model.
- Power estimate (`backend/core/power.py`, `/api/power`): measured switching activity from an RTL simulation times an assumed capacitance. A heuristic, labelled as one.
- STDP lanes (`LANES` parameter, `docs/V09_PLAN.md`): lane count 1 is unchanged; 2 and 4 are RTL-simulated against the golden model; capacity gain measured on the golden models with `tools/stdp_load_study.py`.
- AER router (`hdl/aer_router.v`, `docs/AER_DESIGN.md`): one router with a multicast table and an explicit lost-event counter, RTL-simulated standalone; a feed-forward chain of cores in Python (Network screen).
- Formal proofs by induction (Yosys) of two property sets on small configurations, each also failing on broken RTL.
- Yosys resource counts (generic gates, iCE40, ECP5) and nextpnr-ice40 place-and-route Fmax for the iCE40 HX8K.
- 1D MOS Poisson solver, Schrodinger-Poisson inversion layer, analytic sigma_Vt, crossbar Monte Carlo, and a C-V fitting tool.
- SQLite run history with full traces and two-run overlay.
- Input validation on every endpoint; local-only server by default; optional bearer-token authentication.

## 6. What this release does not have

- No GitHub CI result: the workflows have not run on GitHub.
- The power estimate uses an assumed capacitance per net bit (not calibrated), omits static, clock-tree and I/O power and does not count memory arrays; energy is not monotonic in spike rate. Timing exists for iCE40 only, from one device and one seed with no pin constraints; of the v0.10 designs only `snn_tile` (25.2 MHz, 4x4, 1 lane, re-measured at MK78 for the counter engine; the 39.4 MHz quoted before was the flag engine's) and `aer_router` (37.5 MHz, 8-to-8) were placed; `noc_router` and `noc_mesh` exceed the device's I/O pins as top levels, so they have synthesis counts only; no ECP5 timing, no board measurement, no FPGA or ASIC run.
- Formal: only the properties written (LIF equivalence at W=4; STDP weight bounds, address range and no-write-after-reset at 2x2). No proof of full STDP correctness, no other configurations.
- STDP engine: exact for isolated events only. Lanes add capacity but not exactness: events still merge, and at 16x16 and 10% spike density the engine is far behind the ideal model at every tested lane count (L1 distance of final weights 935 / 924 / 890 for 1 / 2 / 4 lanes). Flag state still grows with the square of the network. Synthesis cost (re-measured at MK78 for the counter engine): 4x4 = 3142 / 5562 / 8607 LUTs at 1 / 2 / 4 lanes, 8x8 at 1 lane = 11915; the 7680-cell iCE40 HX8K used for place-and-route cannot hold 8x8, so it was not placed. The 16x16 figures quoted before MK78 belonged to the retired flag engine. Lanes up to 16 and sizes up to 32x32 match the golden model in simulation; only 4x4 and 8x8 (1 lane) were re-synthesised.
- RTL simulation uses random stimulus; sizes above 32x32, widths above 12 and lane counts above 16 are not simulated.
- Device models: no measured data ships, so nothing is calibrated. The fitting tool was tested on synthetic data only. Boltzmann statistics; no fixed charge or polysilicon depletion; quantum solve without non-parabolicity, oxide penetration or hole quantisation. The Vt-to-weight link is an assumption. The sigma_Vt constant is the textbook form, not re-derived.
- Mesh and AER: back-pressure protects packets inside the network, not spikes (the injector still merges and counts them; measured drops did not fall with deeper FIFOs, cause not isolated). Single-flit unicast, XY routing, no virtual channels, no multicast on the mesh, no multi-chip; deadlock freedom observed in simulation, not proved. No timing result for the NoC modules (synthesis counts only; the port count does not fit one HX8K as a top level). No GUI screen for the mesh or power (API and CLI). No correlated-input generator or 2D device solver.
- Authentication is one optional shared token: no TLS, rate limit or accounts. No comparison with the compiled 1D EDR CAD tool (cannot be called from this repo).
- No trademark or patent search; not legal advice.

## 7. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `No module named numpy` / wrong packages | A bare `uvicorn` from another environment. Use `run.sh`/`run.bat` or `python -m uvicorn`. The backend itself needs no numpy |
| Verification or Resource Report says tool unavailable | Install Icarus Verilog / Yosys; the screen is reporting a missing tool, not failing |
| STDP synthesis shows timeout | 16x16 at 1 lane takes about 50 s and at 4 lanes about 100 s here; the limit is 120 s, and slower machines may need more (`TIMEOUT_S` in `backend/core/synth.py`) |
| Blank page at `/` | GUI not built: run `cd frontend_react && npm install && npm run build` |
| Port 8000 busy | Start with `python -m uvicorn backend.api:app --port 8001` |
