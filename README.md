# Neuromorphic Core -- Interactive Educational Simulator

A full-stack take on Phase 1: the single-neuron LIF core now sits behind a
FastAPI backend with two frontend options, structured similarly to a
typical FastAPI + React project layout (backend/, frontend/, frontend_react/,
data/, logs/, requirements.txt, start scripts).

```
neuromorphic-core/
├── backend/
│   ├── api.py                FastAPI routes (simulate, HDL generation, health)
│   ├── core/
│   │   ├── lif_sim.py         LIF math -- float + fixed-point, reused/adapted from Phase 1
│   │   └── hdl_generator.py   Jinja2-based dynamic Verilog generation (the PRD's "HDL dump" feature)
│   ├── models/schemas.py      Pydantic v2 request/response schemas
│   └── templates/lif_neuron.v.j2   Parameterized Verilog template
├── frontend/                 Zero-build static UI (vanilla JS + Chart.js CDN) -- no npm needed
│   └── index.html
├── frontend_react/           Recommended UI (Vite + React + recharts)
│   ├── package.json, vite.config.js, index.html
│   └── src/{App.jsx, main.jsx, api/client.js, components/}
├── hdl/                      Phase 1's static reference core + testbench (see hdl/README notes below)
├── python/                   Phase 1's standalone CLI scripts (plots, golden-model vector generation)
├── data/, logs/              Empty, gitignored (created for you to use later -- e.g. simulation history)
├── cli.py                    Command-line entry point, no web server required
├── requirements.txt, .env.example, .gitignore, LICENSE
├── start_backend.sh, start_frontend.sh, frontend_react/start_react.sh
```

## What's actually verified vs. not (read this before trusting anything)

This was built in a sandbox with **no network access**, so nothing that
needs `pip install fastapi` or `npm install` could be executed end-to-end
here. Here's the honest breakdown:

| Piece | Status |
|---|---|
| `backend/core/lif_sim.py` (float + fixed-point math) | **Ran directly**, smoke-tested with plain Python |
| `backend/core/hdl_generator.py` + Jinja2 template | **Ran directly**, output inspected and matches Phase 1's hand-written `hdl/lif_neuron.v` |
| `cli.py` (`simulate` and `hdl` subcommands) | **Ran directly**, both work end-to-end |
| `backend/api.py` (FastAPI routes) | Written against standard FastAPI/Pydantic v2 patterns, syntax-checked, **not live-tested** (no `fastapi`/`uvicorn` installed, no network to install them) |
| `frontend/index.html` (static) | Written and reviewed, **not opened in a browser against a running backend** here |
| `frontend_react/*` | Written and reviewed, **`npm install` not run**, so dependency resolution / build hasn't been verified |
| `hdl/lif_neuron.v` + testbench | Same as Phase 1: hand-verified against the golden model's arithmetic, not simulator-verified (no `iverilog` available) |

Run `pip install -r requirements.txt` and `./start_backend.sh`, then either
`./start_frontend.sh` (static, instant) or `cd frontend_react && ./start_react.sh`
(needs npm), and please flag anything that doesn't wire up -- that's the
fastest way to close the gap between "written carefully" and "verified."

## Running it

```bash
# 1. Backend
pip install -r requirements.txt
./start_backend.sh                 # http://localhost:8000, docs at /docs

# 2a. Static frontend (no build step)
./start_frontend.sh                # http://localhost:5500

# 2b. OR the React frontend (recommended once npm-verified)
cd frontend_react && ./start_react.sh   # http://localhost:5173

# Or skip the web stack entirely:
python3 cli.py simulate --width 6 --shift-n 2 --steps 64
python3 cli.py hdl --width 6 --shift-n 2 --in-width 8 --neurons 16
```

## What's new vs. Phase 1

- **API layer**: `/api/simulate/float`, `/api/simulate/fixed`,
  `/api/hdl/generate`, `/api/health`.
- **Dynamic HDL generation**: `backend/core/hdl_generator.py` renders
  `backend/templates/lif_neuron.v.j2` via Jinja2 as parameters change --
  this is the PRD's "as a researcher manipulates network parameters, the
  software dynamically writes a complete Verilog project" feature, scoped
  to the single-neuron core.
- **Heuristic resource/power estimate** (`estimate_hardware_metrics`):
  explicitly labeled as a rough heuristic, not real synthesis output. The
  PRD's "immediate hardware feedback" goal really wants a live Vivado
  (or open-source `yosys`) call here -- see Suggested Phase 3 below.
- **Two frontends**, same pattern as before: a static one that always
  works with zero install, and a React one that's nicer to extend.

## Citations (concepts only, no code copied)

- Frenkel, C. et al., "ODIN: A Bit-Parallel, Multiplier-Less Digital
  Neuromorphic Core," IEEE Trans. Biomedical Circuits and Systems, 2019.
  ODIN's HDL is under the Solderpad Hardware License; docs under CC-BY 4.0.
  No ODIN source files are included here.
- Furber, S. et al., the SpiNNaker project (Univ. of Manchester) --
  conceptual inspiration for AER/multicast routing (not yet implemented).

## Licensing summary

- **This repo's original code**: MIT (see `LICENSE`).
- **numpy, matplotlib**: BSD.
- **fastapi, pydantic, jinja2**: MIT / BSD-3-Clause.
- **uvicorn**: BSD-3-Clause.
- **react, react-dom, vite**: MIT.
- **recharts**: MIT.
- **Chart.js** (loaded via CDN in the static frontend): MIT.
- **PyTorch / snnTorch / Norse** (optional, later phases): BSD / MIT /
  LGPL-3.0 respectively -- Norse's copyleft only matters if you statically
  bundle it into closed-source software.
- Not legal advice; have an actual lawyer review this before any
  commercial FPGA deployment, especially regarding ODIN/SpiNNaker-adjacent
  patent landscape.

## Audit log

A debug/audit pass on this codebase found and fixed one real hardware bug:

**Accumulator headroom bug (fixed).** `ACC_WIDTH` was originally sized as
`WIDTH + 2`, independent of `IN_WIDTH`. Since the GUI lets `IN_WIDTH` go up
to 16 bits while `WIDTH` can be as low as 4, the intermediate sum in
`lif_neuron.v` could exceed what `ACC_WIDTH` bits can represent, and the
wire would silently wrap around in two's complement instead of correctly
triggering overflow -> spike. This produced wrong (usually missed) spikes
with no error, warning, or visible symptom for small test values -- exactly
the kind of bug that survives a demo and breaks later. Found by emulating
the RTL's exact fixed-width arithmetic in Python and diffing it against the
golden model across the full parameter space: **33 of 105 tested
`(width, shift_n, in_width)` combinations disagreed.**

Fix: `ACC_WIDTH = max(WIDTH, IN_WIDTH) + 3`, applied to both
`hdl/lif_neuron.v` and `backend/templates/lif_neuron.v.j2`. Re-verified: 0
mismatches across the same 105 configs x 500 cycles each. This check is now
a permanent regression test: `tests/test_accumulator_width.py`.

Also fixed while auditing: an unused `ValidationError` import in
`backend/api.py`; a missing `shift_n < width` validator on `HdlRequest`
(present on `SimulateFixedRequest` but not the other schema, causing
inconsistent 422 vs. 400 behavior for the same class of bad input); the
GUI sliders could independently select `shift_n >= width`, a combination
the backend always rejected -- both frontends now clamp `shift_n`'s max to
`width - 1` live as you drag the width slider; and the heuristic
resource/power estimator was still sized off the old (buggy) `WIDTH + 2`
formula, understating LUT/FF cost for exactly the configs that had the bug.

What the audit did **not** cover, because it still can't run in this
sandbox (no network): actually simulating `hdl/lif_neuron_tb.v` with
Icarus Verilog, or running the FastAPI app / npm build end-to-end. The
Python-side arithmetic (which is what actually had the bug) is now
covered by a real, reproducible test; the untested pieces are still
listed honestly in the table above.

## Suggested Phase 3

- Replace `estimate_hardware_metrics`'s heuristic with a real synthesis
  call (open-source `yosys` is easiest to integrate without a Xilinx
  license; Vivado if you have one installed locally).
- Multi-neuron crossbar + SRAM-backed weight matrix, STDP, AER routing --
  same roadmap as Phase 1's README, now with API endpoints to match.
- Persist simulation runs to `data/` (SQLite, matching the gitignore
  pattern already set up) so the GUI can show history/comparisons.
