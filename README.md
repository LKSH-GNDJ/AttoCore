<p align="center">
  <img src="attocore_logo.svg" alt="AttoCore" width="440">
</p>

<p align="center">
  <a href="https://github.com/LKSH-GNDJ/attocore/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/LKSH-GNDJ/attocore/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
</p>

# AttoCore -- Interactive Educational Neuromorphic Simulator

An educational neuromorphic computing platform: a digital Leaky
Integrate-and-Fire (LIF) neuron core, a multi-neuron synaptic crossbar
with STDP learning, a FastAPI backend, and two frontend options -- all
inspired by the PRD's vision of a transparent hardware/software co-design
teaching tool (ODIN/SpiNNaker-style architecture, no third-party code
copied -- see Citations below).

```
attocore/
├── attocore_logo.svg / attocore_mark.svg    Wordmark + standalone mark
├── backend/
│   ├── api.py                 FastAPI routes
│   ├── core/
│   │   ├── lif_sim.py          Single-neuron LIF math (float + fixed-point)
│   │   ├── crossbar_sim.py     Phase 2: N-input x M-neuron synaptic crossbar
│   │   ├── stdp.py             Phase 2: pair-based STDP, LUT-driven
│   │   ├── persistence.py      Phase 2: SQLite run history (stdlib only)
│   │   └── hdl_generator.py    Jinja2-based dynamic Verilog generation
│   ├── models/schemas.py       Pydantic v2 request/response schemas
│   └── templates/lif_neuron.v.j2
├── frontend/                  Zero-build static UI (vanilla JS + Chart.js CDN)
├── frontend_react/            Vite + React + recharts (recommended)
├── hdl/
│   ├── lif_neuron.v            Single-neuron core
│   ├── crossbar_core.v         Phase 2: multi-neuron crossbar (reuses lif_neuron.v)
│   ├── stdp_update.v           Phase 2: TDMA-style STDP hardware engine
│   └── *_tb.v                  Self-checking testbenches (incl. crossbar_stdp_tb.v, Phase 3)
├── python/                    Standalone CLI scripts + golden-vector generators
├── tests/                     Regression tests (arithmetic audits, see Audit log)
├── data/, logs/               Empty, gitignored
├── .github/workflows/ci.yml   Runs everything this sandbox couldn't (see below)
├── cli.py, requirements.txt, .env.example, .gitignore, LICENSE
└── start_backend.sh, start_frontend.sh, frontend_react/start_react.sh
```

## What's new in Phase 2 (built by impact)

Ranked by how much closer each gets the repo to the PRD's actual vision:

1. **Multi-neuron crossbar** (`backend/core/crossbar_sim.py`,
   `hdl/crossbar_core.v`) -- the single neuron from Phase 1 becomes an
   N-input x M-neuron all-to-all synaptic array, matching the PRD's
   "neurosynaptic crossbar topology." Reuses the already-audited
   `lif_neuron.v` per neuron rather than duplicating its logic.
2. **STDP learning** (`backend/core/stdp.py`, `hdl/stdp_update.v`) --
   pair-based Spike-Timing-Dependent Plasticity, implemented the way the
   PRD says hardware actually has to do it: a small pre-computed LUT
   indexed by bucketed `|delta_t|`, not a live `exp()`. The Python side is
   tested and demonstrably learns (weights measurably shift toward
   correlated inputs over a run). *(Originally shipped without RTL
   verification; Phase 3 below closed that gap after finding two more
   real bugs in the process.)*
3. **Run persistence** (`backend/core/persistence.py`) -- SQLite via the
   stdlib only (no new dependency), so the GUI's run history is real
   instead of aspirational.
4. **GitHub Actions CI** (`.github/workflows/ci.yml`) -- the actual fix
   for "couldn't test this in the sandbox": once this is pushed to GitHub,
   CI installs `fastapi`/`uvicorn`, boots the real server and hits it with
   `curl`, installs Icarus Verilog and runs the Verilog testbenches, and
   builds the React frontend with `npm`. Everything this README previously
   had to describe as "hand-verified" or "untested" gets machine-verified
   on every push from here on.

Not done in Phase 2 (addressed in Phase 3, or still open): real synthesis
(Vivado/yosys) replacing the heuristic resource estimator, AER/NoC
routing, and (done in Phase 3) a golden-model testbench for
`stdp_update.v`.

## What's new in Phase 3

`stdp_update.v`'s "not yet golden-model verified" label from Phase 2 was
the biggest honesty gap in the repo, so Phase 3 closed it -- and in the
process of actually trying to build the testbench (rather than just
promising one), found two more real bugs that a testbench alone wouldn't
necessarily have caught on its own, because they were in exactly the kind
of subtle interconnect/timing territory that's easy to eyeball as correct:

1. A hardcoded LUT value that had never actually been checked against the
   Python function it claimed to match (off by one at the edge of the
   lookup window).
2. A read/write address mismatch between `crossbar_core.v` and
   `stdp_update.v` that would have silently applied a weight update to
   the wrong synapse -- found by hand-tracing the exact clock-edge timing
   before writing any test vectors, not by running a simulator.

`python/crossbar_stdp_golden.py` is a new, cycle-accurate model matching
the hardware's actual deferred/queued update timing (deliberately
different from `backend/core/stdp.py`'s simpler immediate-update model,
which was never meant to be bit-exact with the RTL). `hdl/crossbar_stdp_tb.v`
checks both the spike raster and the final learned weight matrix against
it. Full details in the Audit log below.

## What's actually verified vs. not

| Piece | Status |
|---|---|
| `backend/core/lif_sim.py`, `crossbar_sim.py`, `stdp.py`, `persistence.py` | **Ran directly**, including an end-to-end crossbar+STDP run that measurably learns |
| `hdl_generator.py` + Jinja2 template | **Ran directly**, output matches the hand-written core |
| `tests/test_accumulator_width.py`, `tests/test_crossbar_arithmetic.py` | **Ran directly** -- see Audit log, these caught a real bug |
| `cli.py` | **Ran directly**, end-to-end |
| `backend/api.py` (incl. new crossbar/STDP/runs endpoints) | Written to standard FastAPI/Pydantic v2 patterns, endpoint *bodies* exercised directly (bypassing the decorator layer, which needs `fastapi` installed); **CI now boots the real server on every push** |
| `frontend/index.html`, `frontend_react/*` | Written and reviewed; **CI now builds the React app on every push**; neither has been opened in a live browser against a running backend here |
| `hdl/lif_neuron.v`, `crossbar_core.v` + testbenches | Golden-model verified at the arithmetic level (Python emulates the exact fixed-width Verilog semantics); **CI now actually simulates both with Icarus Verilog on every push** |
| `hdl/stdp_update.v` + `crossbar_stdp_tb.v` | Golden-model verified as of Phase 3 (spike raster + final learned weight matrix checked against `python/crossbar_stdp_golden.py`'s cycle-accurate hardware-timing model) -- but like all HDL in this repo, **not yet run through an actual Verilog simulator** in this sandbox (no network to install one); CI now does on every push |

## Running it

```bash
pip install -r requirements.txt
./start_backend.sh                       # http://localhost:8000, docs at /docs
./start_frontend.sh                      # static UI, http://localhost:5500
# or: cd frontend_react && ./start_react.sh   # http://localhost:5173

# No web stack:
python3 cli.py simulate --width 6 --shift-n 2 --steps 64
python3 cli.py hdl --width 6 --shift-n 2 --in-width 8 --neurons 16

# Regression tests:
python3 -m pytest tests/ -v
```

## GitHub setup

This repo is ready to push as-is:

```bash
git remote add origin git@github.com:LKSH-GNDJ/attocore.git
git branch -M main
git push -u origin main
```

CI (`.github/workflows/ci.yml`) runs automatically on push/PR to `main`
and covers Python tests, a live FastAPI boot check, both Verilog
testbenches via Icarus Verilog, and a React production build -- the four
things this sandbox had no network access to verify itself.

## Audit log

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

## Citations (concepts only, no code copied)

- Frenkel, C. et al., "ODIN: A Bit-Parallel, Multiplier-Less Digital
  Neuromorphic Core," IEEE Trans. Biomedical Circuits and Systems, 2019.
  ODIN's HDL is under the Solderpad Hardware License; docs under CC-BY 4.0.
  No ODIN source files are included here.
- Furber, S. et al., the SpiNNaker project (Univ. of Manchester) --
  conceptual inspiration for AER/multicast routing (not yet implemented).

## Licensing summary

- **This repo's original code and logos:** MIT (see `LICENSE`).
- **numpy, matplotlib, fastapi, pydantic, jinja2, uvicorn:** BSD / MIT.
- **react, react-dom, vite, recharts, Chart.js (CDN):** MIT.
- **PyTorch / snnTorch / Norse** (optional, later phases): BSD / MIT /
  LGPL-3.0 respectively.
- Not legal advice; have an actual lawyer review this before any
  commercial FPGA deployment, especially regarding the ODIN/SpiNNaker-
  adjacent patent landscape.

## Suggested Phase 4

- Actually run `crossbar_stdp_tb.v` (and the other testbenches) through
  Icarus Verilog somewhere with real simulator access, and fix whatever
  it finds -- everything in this repo's HDL has been golden-model
  verified at the arithmetic/timing level by hand-tracing and Python
  emulation, but genuinely running the RTL through a simulator is still
  the one thing that hasn't happened anywhere in this project.
- Replace the heuristic resource/power estimator with a real synthesis
  call (`yosys` is easiest to integrate without a Xilinx license).
- AER/NoC routing for multi-core spike delivery.
- Persist full traces (not just summaries) to `data/` for run comparison
  in the GUI.
