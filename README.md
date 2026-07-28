# Neuromorphic Core - Interactive Educational Simulator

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

## Citations (concepts only, no code copied)

- Frenkel, C. et al., "ODIN: A Bit-Parallel, Multiplier-Less Digital
  Neuromorphic Core," IEEE Trans. Biomedical Circuits and Systems, 2019.
  ODIN's HDL is under the Solderpad Hardware License; docs under CC-BY 4.0.
  No ODIN source files are included here.
- Furber, S. et al., the SpiNNaker project (Univ. of Manchester) --
  conceptual inspiration for AER/multicast routing (not yet implemented).
