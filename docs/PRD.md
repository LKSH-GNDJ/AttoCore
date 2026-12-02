# AttoSpike — Product Requirements Document

**Product:** AttoSpike, a TCAD neuromorphic core simulator
**Version:** MK16 (this PRD supersedes the plan documents it consolidates)
**Status:** requirements R1–R12 implemented; R13 (task-level benchmark) is what this release adds.

---

## 1. What the product is

AttoSpike simulates a **neuromorphic core from the transistor up**: a device stack (doping, oxide, traps,
quantum confinement) produces a threshold, a conductance and its variability; those become the weights of a
spiking crossbar; the crossbar and its STDP engine become RTL; the RTL becomes a placed FPGA design; and the
network runs a task whose accuracy is measured against the device parameters that produced it.

The product claim is narrow and testable: **every number in the chain is traceable to the physics or the
silicon that produced it, and the loss of accuracy between them is measured rather than asserted.**

## 2. Who it is for

| User | Job |
|---|---|
| Device engineer | "If I change Na, tox or the trap density, what happens to the core's accuracy?" |
| Digital designer | "Does my Verilog do what the model says, and what does it cost on an FPGA?" |
| Student | "Show me, end to end, how device physics becomes a spiking chip — with the numbers checked." |
| Reviewer | "Prove the claims: which are simulated, which are synthesised, which are heuristic." |

## 3. The chain the product implements

```
 device stack          synapse              crossbar + STDP        RTL + FPGA          task
 ─────────────         ────────             ───────────────        ───────────         ────
 1-D MOS solve    →    trap occupancy  →    4-bit weights,    →    Verilog,        →   pattern
 quantum subbands      → conductance        LIF neurons,           synthesis,          discrimination
 short-channel η       → weight             pending-event          place-and-route,    accuracy
 variability σVt                              counters               formal
```

Each arrow is a module with its own checks; the last arrow is a **measured accuracy number**, which is what
this release adds.

## 4. Requirements

### R1 — Device layer
The MOS capacitor must be solved from Poisson's equation and checked against closed-form theory: Vt,
depletion charge, depletion width, C-V limits and grid convergence. **Implemented:** `tcad_mos` (7 checks).
**Acceptance:** all checks pass on the four test stacks; Vt numeric vs analytic within 5 %.

### R2 — Quantum layer
Inversion-layer quantisation must be solved self-consistently (Schrödinger–Poisson) and checked against
analytic well solutions and expected trends. **Implemented:** `tcad_sp` (12 checks).

### R3 — Trap-based synapse
Interface traps with finite capture/emission times must produce occupancy, conductance and a pulse
response, with **detailed balance built in** rather than assumed. **Implemented:** `traps` (7 checks);
steady state equals the Fermi–Dirac occupancy to 1e-16.

### R4 — Transistor
A gradual-channel MOSFET with velocity saturation and DIBL, checked against closed-form limits, with
`L < 0.1 µm` refused rather than extrapolated. **Implemented:** `mosfet` (14 checks); DIBL from the
natural-length analysis (`shortchannel`, 8 checks), not fitted.

### R5 — Variability link
A device spread must become a weight spread through a **stated** mechanism, and its effect on the network
must be measured. **Implemented:** `variability` (σ_Vt → ln-weight → Monte Carlo).

### R6 — Digital core
A digital LIF neuron, a signed-weight crossbar and a time-multiplexed STDP engine, each matched
cycle-accurately to a Python model. **Implemented:** `lif_neuron.v`, `crossbar_core.v`, `stdp_update.v`.

### R7 — Network
AER routing, an XY mesh with flow control, and multi-chip links, all matched to golden models.
**Implemented:** `aer_router.v`, `noc_router.v`, `noc_mesh.v`, `serial_link.v`, `multichip_chain.v`.

### R8 — Hardware reality
Synthesis, place-and-route and formal verification must be real tool runs with the tool and version
labelled. **Implemented:** Yosys, nextpnr, `yosys sat -tempinduct`; 10 synthesisable designs, 8 placeable — and
**enforced by `tests/test_reproducibility.py`**, which runs a real synthesis on the smallest design and
asserts the result carries the tool, its version and cell counts, and that every design names files that
exist.

### R9 — Verification discipline
Every RTL module must be matched to a golden model over a seed sweep, and every testbench must be shown to
be capable of failing (mutation). **Implemented:** 11 testbenches, **23 mutants** (one per module since
MK20), 40 seeds — and **enforced by `tests/test_rtl_conformance.py`**, which fails if a module has no mutant,
if a mutant names a testbench that does not exist, or if a module is reachable by no testbench directly or
through the module that instantiates it.

### R10 — Honesty labelling
Every number carries the level at which it was obtained: `device-model`, `golden-model`, `rtl-simulated`,
`synthesised`, `place-and-route`, `formal`, `heuristic`, and `not-implemented` for anything honestly absent.
No unlabelled number appears in the GUI. **Implemented:** `COMPONENT_STATUS`, `VerifyChip`, and the README
table — **and since MK19 enforced by `tests/test_prd_conformance.py`**, because a promise checked by hand is
a promise that decays.

### R11 — Calibration path
The tool must be able to fit a measured C-V or I-V table, and the fitter's own reliability must be
quantified. **Implemented:** `calibrate` (C-V), `fit_iv` (I-V), recovery studies (7 + 6 checks).

### R12 — Reproducibility
Every run must be reproducible from a seed; every testbench vector must be regenerable; the whole suite must
pass on a machine with only the documented dependencies. **Implemented:** seeded everywhere, `pytest`, CI — and **enforced by `tests/test_reproducibility.py`**,
which regenerates all nine checked-in vectors and compares them **byte-for-byte** with what the golden
generators produce, so a stale vector (the MK9 failure) is a test failure rather than a debugging session.

### R13 — Task-level benchmark *(this release)*
**The chain must end in a measured task, not in a proxy.** The product must:

* **R13.1** define a small classification task over spike patterns that the crossbar solves without new
  learning machinery;
* **R13.2** report **accuracy** — the fraction of presentations classified correctly — as the headline
  number, not spike-count drift;
* **R13.3** sweep a **device parameter** (σ_Vt → σ_ln of the weights) and report accuracy versus it, with the
  readout calibrated on the nominal chip and tested on the varied one, because that is the question a device
  engineer actually asks;
* **R13.4** report the accuracy of the **ideal** model alongside, so the device-induced loss is separable
  from the task's own difficulty;
* **R13.5** be deterministic from a seed and cost under a few seconds so it can run in the GUI and the tests.

**Acceptance:** accuracy at σ = 0 ≥ 0.95; a monotone-in-trend decrease with σ; accuracy at σ_ln = 1.0
reported with its spread across weight draws; the whole benchmark under 5 s.
**Implemented:** `backend/core/benchmark.py`, `tests/test_benchmark.py`, `/api/benchmark`, GUI tab
**Benchmark**.

### R14 — Joint calibration *(this release)*
R11 says the tool must fit a measured C-V **or** I-V table. Either alone leaves something unidentified, and
the project measured both gaps: C-V contains no mobility at all, and Id-Vg at one drain bias cannot separate
Na from tox (0.375 dex, `docs/CALIBRATION_RECOVERY.md` §9). The product must therefore:

* **R14.1** fit a C-V **and** an Id-Vg table against **one** parameter set — Na, tox, flat-band offset and
  mobility — with no prior on any of them;
* **R14.2** report both residuals (relative for C-V, decades for I-V) so a user can see which table the fit
  is following;
* **R14.3** recover all four parameters on at least two device stacks with no initial guess beyond a coarse
  scan of the capacitance residual;
* **R14.4** survive 1 % noise on both tables within 0.05 dex in Na and 5 % in mobility;
* **R14.5** be available as a job, since it costs about 85 s.

**Acceptance:** the four parameters recovered on two stacks; the I-V-alone control still fails by >0.2 dex;
under 400 model evaluations. **Implemented:** `calibrate.fit_joint`, `public_joint`, job `calibrate_joint`.

### R15 — Device-derived weights, end to end *(this release)*
§1 promises that the device stack's conductance **becomes** the crossbar's weights and that accuracy is
measured against the device parameters that produced it, and §2's first user asks *"if I change Na, tox or
the trap density, what happens to the core's accuracy?"* Until MK22 neither was true: the benchmark used
random weights with a statistical perturbation, so the trap model never reached the task — and the trap
density was not in the physics at all (validated, defaulted, unused). The product must:

* **R15.1** make the trap density a live parameter: conductance change proportional to `Nt`, normalised at a
  reference density so every earlier number is unchanged;
* **R15.2** build signed weights from the device model — a differential pair per synapse, since a single
  device's conductance is non-negative — normalised against a fixed reference so the weight range responds to
  the trap density instead of being invariant to it;
* **R15.3** report **accuracy against trap density**, answering the PRD's stated question with a number;
* **R15.4** keep the weights inside the 4-bit range and the mapping deterministic.

**Acceptance:** weight spread grows with trap density; a dense population gives above-chance accuracy; the
mapping produces both polarities; a thin population leaves the weights below one quantisation level.
* **R15.5** answer the question for **all three** knobs it names — Na, tox and the trap density — including
  the regime in which each is live, rather than reporting one and staying quiet about the others.

**Implemented:** `traps.pulse_train(nt_cm2=…)`, `benchmark.device_weights`, `benchmark.device_benchmark`,
`benchmark.knob_sensitivity`, `/api/benchmark/traps`, `/api/benchmark/knobs`, `tests/test_device_weights.py`.

**What R15.5 found (MK23):** the trap density is live at every bias. **Doping is live only while the traps are
not saturated** — at the model's default 1 V write bias a 100× change in Na moves the weight spread by 0.0 %,
while at 0.8 V the same change is worth 33 %. And **oxide thickness is not a weight knob at all**: the synapse
is driven by surface potential, so tox changes the gate voltage needed (0.23 V at 1 nm, 0.87 V at 4 nm) and
leaves the occupancy identical. All three statements are checks, not prose.

### R16 — Gate-voltage drive *(this release)*
R15 answered the PRD's knob question as far as the model's interface allowed: under **surface-potential**
drive, doping and oxide thickness are inert at the default bias, because `psi_s` fixes the electron density
by itself. That is a property of the interface, not of the device — a real device is driven by a **gate
voltage**, and at a fixed gate voltage both knobs are live. The product must:

* **R16.1** offer gate-voltage drive as an alternative to surface-potential drive, inverting the solver's own
  Vg grid rather than solving again;
* **R16.2** keep surface-potential drive as the default, unchanged, so no earlier number moves;
* **R16.3** show both knobs live at a fixed gate voltage, and keep the surface-potential contrast as a check
  so the two interfaces cannot silently converge;
* **R16.4** refuse a gate voltage outside the solver's range instead of clamping it.

**Acceptance:** Vg → psi_s inverts to <1e−6 V; doping and oxide each change the weight spread by >50 % at
fixed Vg; the default path is bit-identical to before. **Implemented:** `traps.surface_electrons_vg`,
`traps.pulse_train(drive="vg")`, `benchmark.knob_sensitivity_vg`, `/api/benchmark/knobs/vg`.

### R17 — Cross-model consistency *(this release)*
AttoSpike contains three descriptions of the same device, written independently: the numerical capacitor solve
(`tcad_mos`), the analytic transistor (`mosfet`) and the natural-length short-channel analysis
(`shortchannel`). Two models of one device that never cross-check each other is a real risk — a divergence
would surface as an unexplained number in the GUI rather than as a failed test. The product must:

* **R17.1** state where the models overlap and report both values side by side;
* **R17.2** pin the one place they are *meant* to differ — the stated flat-band offset standing in for the
  channel implant — exactly, so a real divergence cannot hide behind a documented one;
* **R17.3** show that any residual is numerical by refining the solver grid, rather than asserting a tolerance
  and leaving the reason unstated.

**Acceptance:** the two thresholds differ by the stated offset within 1 mV on every stack; the residual falls
under grid refinement and converges to tens of microvolts; Fermi potential and oxide capacitance agree
exactly; the long-channel assumption holds at 1 µm. **Implemented:** `backend/core/consistency.py`,
`/api/tcad/consistency`, `tests/test_consistency.py`.

### R18 — Every number is reachable from a screen *(this release)*
R10 says no unlabelled number appears in the GUI. It never said every number appears in the GUI, and that gap
had grown to fourteen endpoints with no caller: MK12's short-channel analysis, MK13's recovery study, MK15's
I-V fit, MK18's joint fit and MK22–MK25's device chain were all API-only. A device engineer using the product
could not reach eight releases of work. The product must:

* **R18.1** give every number-producing endpoint a screen, with an explicit exemption list for plumbing
  (health, jobs, run storage) so adding an exemption is a deliberate act;
* **R18.2** show the checks behind every number on that screen, not just the number;
* **R18.3** give the user one place to paste their own measured table, since calibration is the one input the
  product cannot supply;
* **R18.4** keep the exemption list honest — an exemption for a route that no longer exists must fail.

**Acceptance:** the coverage test passes; every endpoint the new tab calls answers on its defaults and returns
a `checks` array; the internal list contains no stale entries. **Implemented:** GUI tab **Device Chain**,
`tests/test_gui_coverage.py`.

### R19 — A reproducible way to run the suite *(this release)*
R12 says the whole suite must pass on a machine with only the documented dependencies. It does not say how to
run it when it no longer fits one command, and the answer had become a `-k` expression and a list of files to
ignore, retyped from memory every time. The product must:

* **R19.1** define the shards in the repository — `slow` for tests that do real numerical work or drive a tool,
  `gated` for those that only run when explicitly asked — with the markers registered in `pyproject.toml`;
* **R19.2** ship a runner (`tools/suite.sh`) that executes the shards in order and stops at the first failure;
* **R19.3** have CI run the shards **separately**, so a failure is attributed to one and each can be time-boxed;
* **R19.4** prove the shards partition the suite exactly — no test in two shards, none in none — and state the
  measured times rather than implying the fast shard is quick.

**Acceptance:** fast + slow + gated = the whole suite; every `gated` test is also `slow`; the runner exists and
CI calls the shards. **Implemented:** `pyproject.toml` markers, `tools/suite.sh`, `tests/test_suite_shards.py`,
`.github/workflows/ci.yml`.

**Measured on a 2-core pod:** fast 367 tests ≈ 6 min, slow 41 ≈ 5 min, gated 2 ≈ 3 min. The fast shard is the
majority of the *tests* but not of the *time* — the wall clock is a long tail of medium tests, not a few big
ones.

### R20 — Every test must be runnable and attributable *(this release)*
A test that cannot finish inside a normal budget is not a test, and a test that runs twenty simulations in one
assertion cannot tell you which one broke. The 32×32 / 16-lane configuration had been reported as "not re-run"
in twelve consecutive releases for exactly this reason — filed rather than fixed. The product must:

* **R20.1** allow a single configuration to be run on its own (`sweep(only=[...])`), so a heavy sweep can be
  split without weakening it;
* **R20.2** make each heavy configuration its own test, so a failure names the configuration;
* **R20.3** verify every configuration at least once — no "not re-run" in the report.

**Acceptance:** all ten BIG_CONFIGS pass individually; the largest (32×32, 16 lanes) completes in under 200 s.
**Implemented:** `rtl_verify.sweep(only=…)`, `tests/test_v10.py::test_big_config_matches_golden`.

### R21 — A guided path for the student user *(this release)*
§2 lists four users. Three have a dedicated artifact — the device engineer has the knob maps, the digital
designer has the verification screens, the reviewer has the labelled component list. **The student had a
README and a Flow tab**, and nothing that walks the chain in order or says what the numbers should be.

* **R21.1** a ten-step path from a solved capacitor to a task score, each step naming what to look at, the
  number to expect, and **what would make it wrong**;
* **R21.2** every number in it machine-checked against the build, so the document cannot teach something stale
  with the appearance of evidence;
* **R21.3** the path ends by stating what is *not* proven — the labelled boundary, not a claim.

**Acceptance:** ten steps; at least four state what would make them wrong; every quoted number regenerates
from the API within its tolerance; the honesty step is present; the README links it. **Implemented:**
`docs/TOUR.md`, `tools/tour_numbers.py`, `tests/test_tour.py`.

**And it caught a wrong number the day it was written:** the tour claimed 87.5 % accuracy at σ_ln = 1.0 when
the build gives 68.8 % — 87.5 % is the trap-density table, a different measurement entirely. Also fixed here:
the benchmark accepted `draws=1`, which cannot measure a spread and failed two of its own checks on seed noise.

### R22 — The screens are executed, not just their endpoints *(this release)*
No React component had ever been run in this project. There is no browser in the build environment, so every
claim about a screen rested on the API returning the right JSON — a different question from whether the
component can *display* it. A renamed field, a null, or an array arriving as an object all throw inside JSX,
and none of them appear in an API test. The product must:

* **R22.1** mount each new screen with the API stubbed by payloads captured from the **real** endpoints;
* **R22.2** click the button a user would click and assert that numbers from those payloads reach the DOM;
* **R22.3** state what the harness cannot see — no layout, no CSS, no network, and chart contents invisible to
  jsdom — rather than implying it is a browser test;
* **R22.4** skip, not fail, when `node_modules` is absent, so a fresh checkout is not broken by a frontend test.

**Acceptance:** the screens mount, call the API, and show at least six checked values; the run reports what it
looked for; the limitation is documented in the harness. **Implemented:** `frontend_react/render_check.cjs`,
`tests/test_gui_render.py`.

### R23 — Every tab is executed *(this release)*
R22 mounted the two newest screens. The other twelve had been through up to eight releases of API changes and
had never been run — and the first execution found a shipped crash.

* **R23.1** mount **all fourteen** tabs, not a sample;
* **R23.2** keep the harness's tab list tied to the exports, so a new screen cannot be added without being
  mounted;
* **R23.3** treat a screen that renders nothing as a failure, except where an explicit first state (the
  loading placeholder) is the intended output.

**Acceptance:** every exported tab mounts without throwing; the harness mounts exactly the exported set; at
least sixteen checked values in the run. **Implemented:** `frontend_react/render_check.cjs`,
`frontend_react/components_entry.jsx`, `tests/test_gui_render.py`.

**What it found immediately:** `Network.jsx` contained `{dest, line}` inside JSX text — a JSX *expression*
evaluating two variables that do not exist, which threw `ReferenceError: dest is not defined` the moment the
AER tab was opened. The tab had been broken since the multi-chip card was written in MK4, and twenty-nine
releases of API tests could not see it because the API was fine.

### R24 — Every tab's primary action is executed *(this release)*
R23 mounted every tab but never **clicked** any of them — and a tab's content only appears after a click, which
is exactly where the MK31 crash lived. The product must:

* **R24.1** press the primary action of every tab with the API stubbed by payloads from the real endpoints;
* **R24.2** judge the outcome by what the tab **reports**, not by how much text it produced — a screen that
  shrinks from 448 to 445 characters can still be working, and one that grows can be showing garbage;
* **R24.3** fail if a screen prints `undefined` to the user, which is a defect no exception would raise;
* **R24.4** treat a *stated* limitation ("iverilog is not installed") as a valid outcome, distinguishable from
  a silent failure by whether the message names a reason.

**Acceptance:** thirteen click paths across ten tabs, all reporting; no screen prints `undefined`; the fixture
set covers every endpoint the frontend calls. **Implemented:** `frontend_react/render_check.cjs`,
`tests/test_gui_render.py`.

**What it found:** the Power tab told the user **"undefined pJ/cycle-equivalent"** whenever `iverilog` is not on
the server's PATH — the default for anyone who has not installed the EDA tools. The payload carries no energy
field in that case and the status line interpolated it anyway. It now says which tool is missing.

### R25 — The product runs the way a user installs it *(this release)*
Every test up to MK32 ran from the source tree, in-process, through `TestClient`. None exercised the path a
user actually takes: `pip install .`, then `attospike`, then a browser against a real socket.

* **R25.1** the documented console script must exist and work **after an install**, not only from a checkout;
* **R25.2** the CLI must run a simulation from the installed package;
* **R25.3** a real `uvicorn` server must answer on a socket, serve the built GUI, accept a POST, and reject
  an unknown field over the wire with 422;
* **R25.4** the packaging declarations that make this work are themselves checked, cheaply, in the fast shard.

**Acceptance:** `pip install .` into a fresh virtualenv produces a working `attospike`; the server answers on a
real port and serves `index.html`. **Implemented:** `pyproject.toml` (`py-modules`), `cli.py`,
`tests/test_install_and_serve.py`.

**What it found:** the documented `attospike` command had **never worked** on an install. `pyproject.toml`
declared `packages` but not `py-modules`, so `cli.py` was never shipped and the entry point died with
`ModuleNotFoundError: No module named 'cli'`. Anyone who installed the product rather than running from the
source tree got a broken command; nobody who worked in the tree could see it.

### R26 — The cost budget is measured *(this release)*
The non-functional section says "interactive endpoints under a few seconds; anything longer is a job". That
sentence had never been measured once in twenty-five releases.

* **R26.1** time every API route on its defaults and fail the ones over budget;
* **R26.2** give table-building endpoints a stated, larger cold budget and check that a **repeat** call is
  fast, so a cache is proved rather than assumed;
* **R26.3** keep a written list of endpoints that are slow by design, so an exemption is a deliberate act;
* **R26.4** make the slow work reachable as a job, and have the GUI use the job.

**Acceptance:** every route measured; nothing over its budget; a repeat consistency call under 1 s; the
`calibrate_recover` job exists. **Implemented:** `tests/test_endpoint_budget.py`, `jobs.register("calibrate_recover")`,
the Device Chain card, `consistency._residual_at` (cached).

**What it found:**
* `/api/tcad/calibrate/recover` took **50 s synchronously** — a browser request that simply hangs, while a job
  op for the same work already existed. It is now a job, and the GUI card submits it.
* `/api/tcad/consistency` took 5.8 s on **every** call, because the convergence proof re-solved a 960-point
  grid for a number that cannot change. Cached: 8.0 s cold, **0.01 s warm**.
* `/api/verify/sweep` took **108 s** with the EDA tools on PATH — the same defect as the recovery, and the
  `verify_sweep` job already existed. The other verification endpoints are 9–11 s: they build a full report,
  which is their entire purpose, so they carry the stated report budget rather than the interactive one.

**The budget is environment-dependent, and that is recorded:** without yosys/iverilog the verification
endpoints return "unavailable" instantly and look cheap. Measuring both states is what makes the result
trustworthy — the first run of this test passed for the wrong reason.

### R27 — Determinism, checked *(this release)*
"Same seed, same numbers, in every module" had been taken on trust for twenty-five releases. The product must:

* **R27.1** compare every computation against itself and fail on any difference;
* **R27.2** repeat the comparison **across processes** with different `PYTHONHASHSEED`, which is where
  dict-ordering and set-iteration bugs appear;
* **R27.3** check the whole chain (device → weights → accuracy) and the golden-vector generators, not just the
  endpoints;
* **R27.4** prove the other half of the claim too — a different seed must give different numbers, so
  determinism cannot be achieved by ignoring the seed;
* **R27.5** keep the list of volatile response fields explicit and justified.

**Acceptance:** every computation repeats within and across processes; the chain repeats from a seed; the
generators are byte-reproducible; a seed change changes the numbers. **Implemented:** `tests/test_determinism.py`.

**What it found:** the computations are deterministic everywhere — and two responses are *not* byte-identical,
because they carry `run_id`, a database row id. That is not a physics bug but it made "same input, same
response" untrue, and the check now states the invariant precisely instead of vaguely: everything repeats
except the persistence handle.

### R28 — The founding audit stays closed *(this release)*
`AttoSpike_Audit_Report.md` is the document the project grew out of: findings B1–B12, fixed in MK2. Until now **no
test named any of them**, so nothing could tell you whether a fix had quietly regressed — the fixes were real
and then forgotten by name.

* **R28.1** one regression test per finding, written to fail if the bug returns;
* **R28.2** behavioural where the bug was behavioural, source-level where the contract *is* the source (a
  Verilog default, a guard clause), and say which;
* **R28.3** keep the tests honest about *what* they check — a live tree always contains `__pycache__`, so B11
  checks what makes artefacts unshippable rather than what makes them present.

**Acceptance:** fourteen tests, all passing, one or more per finding. **Implemented:**
`tests/test_audit_regressions.py`.

**What writing them found:** the `.gitignore` did not exclude `.pytest_cache/` — the very directory B11 found
shipped — and **B12's drift had recurred**: the README claimed 270 tests where there were 410. A hand-maintained
count always drifts, so the README no longer states one.

### R29 — The audit's status stays current *(this release)*
R28 closed the audit's twelve **bugs** by name. Its ten **gaps** (G1–G10) were left, and by MK37 the document
was actively misleading: G10 still said "no multi-chip/CDC links" four releases after MK3/MK4 built them, and
"the STDP engine still falls behind the ideal model" two releases after MK9/MK10 fixed it. A non-goal that
becomes a goal is the most misleading kind of stale document.

* **R29.1** keep the audit as written — it records what was true in v0.10.0, and rewriting it would make the
  release notes unreadable;
* **R29.2** publish a **generated status** for every finding: where it stands, which release closed it, and
  which test keeps it closed;
* **R29.3** fail when the status and the code disagree, when a "fixed" finding has no enforcing test, or when a
  partly-closed item is rounded up to closed;
* **R29.4** give the one decaying finding (G10) its own table, claim by claim, saying what is still true.

**Acceptance:** 22 findings and 7 non-goals listed; every enforcing test exists; no bug is left open; G4 and G8
are stated as partly closed rather than rounded up. **Implemented:** `tools/audit_status.py`,
`docs/AUDIT_STATUS.md`, `tests/test_audit_status.py`.

### R30 — A coverage baseline, and what it does not prove *(this release)*
Audit G8 said "no lint, type or coverage job". Ruff arrived in MK2; coverage never did, and MK37 left G8 listed
as partly closed. The product must:

* **R30.1** publish a measured baseline with its **method** attached, because a coverage number without its
  selection cannot be compared with anything;
* **R30.2** enforce a floor in the repository, not in someone's memory;
* **R30.3** fail when a module is missing from the baseline — a new module with no row has no floor;
* **R30.4** keep the *unclosed* half of the gap stated as unclosed.

**Acceptance:** every `backend/core` module appears; the documented total is the arithmetic of the rows; the
floor is declared in `pyproject.toml` and enforced by `tools/coverage.sh`; the document still says there is no
`mypy`. **Implemented:** `tools/coverage.sh`, `docs/COVERAGE.md`, `tests/test_coverage_floor.py`.

**Measured (fast shard): 63 % of 3064 statements.** The selection matters and is stated: the slow tests are
exactly what covers `tcad_sp` (12 % here, **98 %** once its own slow tests run), `formal`, `jobs` and
`rtl_verify`, so a fast-only number understates them badly.

### R31 — A long endpoint hands off instead of blocking *(this release)*
R26 measured the cost budget and moved two endpoints to jobs. Two remained: `/api/synth` (up to 120 s) and
`/api/verify/sweep` (108 s with the tools installed). Both already *had* jobs, and both still held the
connection when called directly — so the PRD's rule was satisfied for the GUI and violated for everyone else.

* **R31.1** submit the work as a job and wait at most a sync budget (`ATTOSPIKE_SYNC_BUDGET_S`, default 8 s);
* **R31.2** return **200 with the result** if it finished in time, **202 with a job id** if not — the caller is
  never hung;
* **R31.3** make the client follow a 202 transparently, so no screen has to know the difference;
* **R31.4** remove both from the slow-by-design list, which is now empty.

**Acceptance:** `verify/sweep` answers within the budget with a job id; `synth` still returns its result when
it is quick; the client follows the hand-off; the exemption list is empty. **Implemented:** `_run_or_hand_off`
in `backend/api.py`, `post()` in `api/client.js`, `tests/test_endpoint_budget.py`.

### R32 — Type checking runs, and its debt is written down *(this release)*
The second half of audit G8, left open by MK38. "Add mypy" is either a badge or a bug hunt, and the difference
is what it finds on the first run.

* **R32.1** run mypy over `backend/` in CI, clean;
* **R32.2** record the modules it does not check in `pyproject.toml` with a reason each, and fail if that list
  grows quietly;
* **R32.3** keep the two real defects the first run found fixed, with a test that says why they are there.

**Acceptance:** mypy exits 0 on 30 modules; the override list matches the documented debt exactly; CI runs it.
**Implemented:** `[tool.mypy]` in `pyproject.toml`, `tests/test_type_check.py`, the CI step.

**What it found — two real defects, not annotations:**
* `rtl_verify._load` called `module_from_spec(spec)` and `spec.loader.exec_module(...)` with no guard, and
  `importlib` returns `None` when a file is missing. A missing golden model would have raised
  `AttributeError: 'NoneType'` instead of naming the file.
* `jobs.get()` was annotated `-> dict` while returning `None` for an unknown id, and `submit()` passed that
  straight through to its own `-> dict` signature. Both now say what they do.

### R33 — The documents' numbers are checked *(this release)*
Five documents were stale when this was measured: the README claimed `8 testbenches` where there are 11 and
`14 mutants` where there are 23; the release manual repeated both; the STDP fidelity document said `19 mutants`;
and the PRD's own §8 release list stopped at **MK18**, twenty-two releases behind. Every one of those numbers was
true when written.

This is the fifth time the same failure has been found (MK19's labels, MK37's audit, MK38's and MK40's coverage
document), so this release generalises the check instead of fixing the instances:

* **R33.1** every testbench, mutant, design and component count in a *current-state* document is compared with
  the tree, and a disagreement fails;
* **R33.2** historical documents (the plan files, the audit log) are exempt by name — they record what was true
  then, and rewriting them would make the history unreadable;
* **R33.3** per-component and quoted-historical claims are exempt individually, so an exemption is a deliberate
  act rather than a silent skip;
* **R33.4** the PRD's release list must reach the current `VERSION`.

**Acceptance:** all five checks pass; the exemptions are listed; the release list reaches the current release.
**Implemented:** `tests/test_doc_claims.py`, and the corrections to `README.md`,
`docs/RELEASE_MANUAL.md`, `docs/STDP_FIDELITY.md`, `docs/PRD.md`.

### R34 — The guided path covers what a user now meets *(this release)*
The tour (R21) was written at MK29. Twelve releases later it still described a product that had no install step,
no job hand-off and no way to fit your own data — so it ended at "what is not proven" without saying how a reader
could close that gap themselves.

* **R34.1** a **step 0**: install, the console script, and a real server — with the failure that was real
  (the `attospike` script that never shipped before MK33) named as what to watch for;
* **R34.2** a step for **bringing your own table**: where the calibration card is, what each button does, and the
  degeneracy that makes an I-V-only fit look perfect while being wrong;
* **R34.3** a step for **checking the project's own claims** — the audit status, the component list, the number
  block, and `pytest --collect-only` — because a document that tells you to trust it has failed at its job;
* **R34.4** keep every number machine-checked, as before.

**Acceptance:** thirteen steps; the new ones name the commands they depend on; the number block still
regenerates. **Implemented:** `docs/TOUR.md`, `tests/test_tour.py`.

### R35 — Temperature is a real knob *(this release)*
`t_k` was validated (200–500 K), present in the schema, and flowing into `phif` — and physically wrong above and
below 300 K. Measured before any change: **Vt = 0.403 V at 300 K, 0.696 V at 400 K, +2.93 mV/K**. Real silicon
falls.

* **R35.1** `ni(T)` with the Varshni bandgap, anchored so `ni(300) = 1.0e10` and `Eg(300) = 1.12 eV` exactly;
* **R35.2** mobility `∝ T^−1.5` and saturation velocity `∝ T^−0.5`, with the exponents **stated** as
  acoustic-phonon values rather than fitted;
* **R35.3** the subthreshold swing reported as `60·T/300` mV/dec — the thermal limit, a check rather than a model;
* **R35.4** the thermal voltage in the Poisson solver taken from the parameter block, so the closed form and the
  numerical solver agree at every temperature;
* **R35.5** every 300 K number unchanged, to the last digit.

**Acceptance:** Vt falls with T (−0.51 mV/K) and monotonically across 200–500 K; `ni(400)/ni(300) ≈ 303`;
swing at 350 K = 70 mV/dec; closed form vs solver 0.00 % at 250–400 K; Vt at 300 K still 0.403 V.
**Implemented:** `backend/core/tcad_mos.py`, `backend/core/mosfet.py`, `MosfetRequest.t_k`,
`docs/TEMPERATURE.md`, `tests/test_temperature.py`, a temperature slider on the transistor sweep.

**Not modelled, and said so:** gate leakage, reliability (BTI, hot carriers), self-heating.

### R36 — The whole power budget, as a breakdown *(this release)*
The model reported switching energy and stated in its own assumptions that static, clock-tree and I/O power and
the memory arrays were not modelled. At low activity a real budget is dominated by the clock tree and leakage, so
the number could be right while the picture was wrong.

* **R36.1** five terms — switching (measured from the VCD), memory, clock, I/O, static — each with the constant
  that produced it, and the counts beside it;
* **R36.2** each term in **both** units: energy per cycle, and power. The first version reported only the former
  and was wrong, because leakage "per cycle" falls as frequency rises;
* **R36.3** scope the I/O to the on-chip pad by default, because a package pin is 10× larger and would swamp a
  core estimate;
* **R36.4** charge the arrays only for writes that happen, not one write per bit per cycle;
* **R36.5** assert the **shape** of every term, never an absolute value — the constants are not tied to a process.

**Acceptance:** static power identical at 10 and 100 MHz; clock ∝ f and ∝ n_ff; I/O ∝ n_io; memory linear in
bits and zero when idle; terms sum to the total in both units; switching share 0 at idle and > 0.9 at full
activity. **Implemented:** `power.breakdown`, `power.measure`, the Power tab, `tests/test_power_breakdown.py`,
`docs/POWER.md`.

### R37 — Deadlock freedom, proved *(this release)*
The project's own documentation said *"deadlock freedom is observed, not proved"* — the weakest sentence in it,
because a deadlock is exactly the event an observation misses.

* **R37.1** state the theorem and its premises, not just the conclusion: dimension-order XY routing, single flit,
  finite buffers with back-pressure, no adaptive choice;
* **R37.2** check each premise **against this implementation**, mechanically, rather than assuming it;
* **R37.3** expose the routing decision as a pure function of (node, destination) so the premise can be checked
  directly instead of inferred from a simulation;
* **R37.4** run the classic trigger — fill every buffer, then require progress — on several meshes and depths;
* **R37.5** say what is still not proved: livelock (stated, bounded by construction), faults, and formal
  equivalence of the Verilog.

**Acceptance:** routing is X-then-Y for every (src, dst) pair on five mesh shapes; every hop sequence is
monotone; a packet is one flit; nothing is dropped or reordered; a saturated 2×2, 3×3 and 2×3 all drain.
**Implemented:** `docs/NOC_DEADLOCK.md`, `Noc.next_port`, `tests/test_noc_deadlock.py`.

### R38 — The RTL edges are guarded, and the claim about them is true *(this release)*
My own list of gaps said the large configurations were *"only exercised through the large sweep, not as standing
tests"*. **That was wrong** — MK28 parametrised each of them. What was genuinely missing is that nothing guarded
them, nothing recorded why they are slow, and one user-visible string still claimed the opposite.

* **R38.1** every large configuration stays a parametrised standing test, derived from `BIG_CONFIGS`;
* **R38.2** the `slow` marker is asserted, so the choice of *where* they run cannot silently become *whether*;
* **R38.3** the hardest cases — 32×32/16 lanes and the non-square 10×13 — cannot be deleted without failing a
  fast test;
* **R38.4** the measured runtimes are recorded, including what was **not** re-measured;
* **R38.5** no component status served to the GUI may claim the large configurations are unverified.

**Acceptance:** six guard tests; the 32×32/16-lane configuration measured at **179 s** and passing;
`backend/api.py`'s evidence string corrected. **Implemented:** `docs/RTL_EDGES.md`, `tests/test_rtl_edges.py`.

### R39 — The type-checking debt shrinks *(this release)*
MK40 closed audit G8 with mypy running clean on the modules it checks and **ten** modules listed as debt. A debt
list that never shrinks is a permanent exemption wearing a comment.

* **R39.1** measure each debt module's real error count, by bypassing the override — the override applies to the
  file being checked, so a naive count reports zero for everything;
* **R39.2** annotate the modules that are shallow, and remove them from the list;
* **R39.3** keep the modules that need a typing pass, with the reason, and **pin the count** so the list can
  neither grow quietly nor be rewritten in place;
* **R39.4** keep any real defect the annotation exposes, with a test that names it.

**Acceptance:** the debt list drops from ten modules to eight; mypy clean on 30 modules; the guard/use defect in
`synth` fixed and tested. **Implemented:** `backend/core/traps.py`, `backend/core/synth.py`,
`pyproject.toml`, `tests/test_type_check.py`.

**What it found:** `synth` guarded nextpnr's availability with one call (`pnr_info()["available"]`) and then used
a *different* call's result (`pnr_tool()`) in the argument list. If the two ever disagreed, `subprocess.run`
would have received `None` and raised `TypeError` instead of reporting an unavailable tool.

**What it did not do, and says so:** `aer`'s remaining errors are an inference puzzle in a list-of-lists the
compiler cannot follow; the code runs and its tests pass. Rather than guess at annotations until the errors
disappear, the module stays on the list.

### R40 — The Python tests are tested *(this release)*
The non-functional section says *"every check can fail"*. That was enforced for the Verilog by 23 mutants and
never once for the Python, so forty releases of backend tests were trusted rather than tested.

* **R40.1** a mutation harness: a deliberate semantic change to a backend function, with the tests that must fail;
* **R40.2** a **control** that must survive, so a harness that reports everything as caught cannot look perfect;
* **R40.3** mutants that target this project's own recent fixes — the temperature sign, the leakage scaling, the
  guard/use mismatch — because a fix whose test cannot fail is a fix nobody is protecting;
* **R40.4** the tree is restored in a `finally` and verified by hash, or the harness raises;
* **R40.5** the mutants' targets must exist and be unique, or the mutant is silently skipped and is not a check.

**Acceptance:** eleven of eleven Python mutants caught, 1/1 control survived, spanning seven modules; five guard tests in the fast
shard; the full run in the slow shard. **Implemented:** `tools/mutants_py.py`, `tests/test_python_mutants.py`,
`docs/MUTANTS_PY.md`.

### R41 — The mutants reach the API, and three holes closed *(this release)*
R40 built the harness and pointed it at the physics. The API layer and the fitters — the surfaces a user actually
touches — had no mutants at all.

* **R41.1** extend the mutant set to the schema bounds, the API's error mapping, the benchmark's draw seeding and
  the calibration fitters;
* **R41.2** when a mutant survives, treat it as a **hole in the suite** and close it, rather than deleting the
  mutant;
* **R41.3** check declared bounds **at the boundary**: just inside must be accepted, just outside must be a 422;
* **R41.4** pin the numbers a "nothing changed" test is about, to the last digit, when a tolerance would let a
  small change through.

**Acceptance:** twenty mutants, all caught, spanning nine modules; the three survivors found and closed.
**Implemented:** `tools/mutants_py.py`, `tests/test_schema_bounds.py`, `tests/test_temperature.py`,
`tests/test_noc_deadlock.py`.

**What it found:** the declared range of `MosRequest.na_cm3` was **decoration** — tightening it to 1e18 or
loosening it to 1e13 both passed the entire suite; "nothing moves at 300 K" allowed 1 mV of slack, so a 0.01 %
change in `ni` survived; and no test checked that a non-local FIFO stops at its declared depth.

### R42 — The table a user's spreadsheet produces *(this release)*
The whole project is waiting on a measured table, so a parser that rejects the file a user's spreadsheet exports
is the most expensive bug in it. `parse_table` was hardened in MK17 for size, non-finite values, duplicates,
negatives and minimum rows — but never checked against the *shape* of a real export.

* **R42.1** probe the parser with the formats people actually paste, and only change what breaks;
* **R42.2** support the locale export: semicolon separators with comma decimals, which is unambiguous;
* **R42.3** every rejection must say what is wrong, because a rejection that does not is what wastes an afternoon;
* **R42.4** a mutant guards the new branch.

**Acceptance:** seventeen tests over ten accepted formats and five rejections; the decimal-comma branch guarded
by M20. **Implemented:** `calibrate.parse_table`, `tests/test_table_formats.py`.

**What the probe found:** everything common already worked — CSV, TSV, space, semicolon, CRLF, blank lines,
comments, quoted fields, extra columns, unit headers, negative gate voltages. One did not: an Excel export under
an EU or Indian locale writes `0,2;1,2e-9`, and that failed with **"gate voltages must be distinct"**, which
tells the user nothing about the actual problem.

### R43 — The client and the API agree *(this release)*
R18 checked that every endpoint has a screen. Nothing checked the other direction — that every call the client
makes still reaches a real route. A renamed endpoint would leave a tab calling a 404 that appears only when a
user clicks, which is exactly the class of failure R23/R24 found by executing the screens.

* **R43.1** every path the client builds must exist in the API, with template parameters normalised;
* **R43.2** the check must be provably able to fail — a renamed route is applied as a mutant and must be caught;
* **R43.3** the check must not be vacuous: it asserts how many calls it found and names some of them;
* **R43.4** the OpenAPI schema is served, non-empty, and entirely under `/api`.

**Acceptance:** four tests; the route-rename mutant (M21) caught; ≥30 client calls parsed. **Implemented:**
`tests/test_client_routes.py`.

### R44 — Paste a table and fit it, executed *(this release)*
R23 mounted every tab and R24 clicked every primary action — but **not** the calibration card, which is the one
journey the whole project exists for: a user brings their own measured table and gets their device's parameters
back. It had never been executed once.

* **R44.1** type a real table into the textarea the way a user does — through the native setter plus an input
  event, because setting `.value` does not notify React;
* **R44.2** click **Fit I-V** and require the fit's numbers to appear, not merely that nothing threw;
* **R44.3** the response is a **real** fit, produced by the live endpoint from a real table, not a hand-written
  stub;
* **R44.4** the button must not be disabled with a valid table pasted in.

**Acceptance:** the harness reports the fit's Na, tox and mobility; `tests/test_gui_render.py` asserts it.
**Implemented:** `frontend_react/render_check.cjs`, `tests/test_gui_render.py`.

**What it found:** the harness's stub had no mapping for `/api/tcad/calibrate/iv`, so the first run showed the
card producing *nothing* — the component was fine and the fixture was missing. Two further runs were lost to my
own mistakes: a wrong payload key (`table` instead of `csv`) and a route entry added in the wrong place.

### R45 — How good must the table be? *(this release)*
Every calibration number in this project comes from data the model itself generated — circular by construction.
That cannot be fixed without a measurement, but the question underneath it can be answered: **which measurement
errors matter, which the fit absorbs, and what does a small residual prove?**

* **R45.1** measure the propagation of six error kinds into the recovered parameters: a gate-voltage offset, a
  current-gain error, a wrong drain bias, three noise levels, missing low-voltage points, and a wrong oxide;
* **R45.2** report each as parameter error **and** residual, so the residual can be judged against the truth;
* **R45.3** say plainly that this is not a validation — every table is generated by the model that fits it;
* **R45.4** make it reachable from the calibration card, because it is the card's own caveat.

**Acceptance:** ten rows measured; the four properties asserted (offset absorbed, gain → mobility, noise
monotone with Na the robust one, wrong oxide dangerous); the endpoint and the card's button both serve it.
**Implemented:** `calibrate.error_budget`, `/api/tcad/calibrate/budget`, the Device Chain card,
`docs/ERROR_BUDGET.md`, `tests/test_error_budget.py`.

**What it found:** a 10 % error in the oxide thickness biases **Na by 0.1 dex (26 %) and mobility by 11 %**, while
the residual stays at **0.0018** — indistinguishable from a clean fit. A small residual is not a certificate.

### R46 — What the table determines *(this release)*
R45 measured that a wrong oxide gives a perfect-looking fit. The obvious follow-on — can the fit **detect** it —
has an honest answer, measured here: **no**. The residual profile in Na is almost identical with the right and the
wrong tox. The fit is confidently wrong, not visibly uncertain.

So report the two things that are knowable:

* **R46.1** how sharply this table pins Na, by profiling the residual with Na pinned and the rest re-optimised;
* **R46.2** how far the user's own oxide uncertainty moves Na and mobility, by repeating the fit across it;
* **R46.3** when the second exceeds the first, say **which one is limiting** and what to do about it;
* **R46.4** state the thing that cannot be done — a wrong oxide is invisible in the residual — in the payload,
  not only in a document.

**Acceptance:** seven tests; a 2 % oxide uncertainty leaves the table as the limit and a 10 % one makes the oxide
the limit; the band has the physical sign; the profile is peaked. **Implemented:** `calibrate.identifiability`,
`/api/tcad/calibrate/identify`, `docs/IDENTIFIABILITY.md`, `tests/test_identifiability.py`.

### R47 — The advice is tested, and corrected *(this release)*
R45 and R46 both ended with the same recommendation: *"fit a C-V table together with the I-V one."* It was
stated, never tested. Testing it found a crash and a correction.

* **R47.1** a table generator must not crash on a device the model cannot fully reach — thin oxides are the
  common case, not an edge case;
* **R47.2** when points are unreachable, the table says how many and why, and refuses clearly if too few remain;
* **R47.3** the joint fit's actual behaviour against a wrong C-V table is measured, not assumed;
* **R47.4** where the measurement contradicts the advice, **the advice is corrected in every document that
  gives it**.

**Acceptance:** a 1.5 nm oxide generates a usable table with a stated skip count; the joint fit is shown to
inherit a wrong C-V table rather than correct it; both documents carry the qualification and name this release.
**Implemented:** `calibrate.synthetic_table`, `tests/test_joint_advice.py`, `docs/ERROR_BUDGET.md`,
`docs/IDENTIFIABILITY.md`.

**What it found:**
* `synthetic_table` raised `TypeError: unsupported format string passed to NoneType.__format__` for **any oxide
  below ~1.9 nm**, because the model cannot reach the highest biases and the generator formatted the `None`. The
  recovery study and the joint fit both call it.
* **The joint fit does not rescue a wrong C-V table.** Given a C-V curve from a 1.8 nm device it returns
  tox = 1.798 and Na 0.1 dex off — exactly the I-V-only error. It removes the need for a *prior* on tox; it
  cannot remove *error* in the measurement.

### R48 — The C-V fit across the oxide range *(this release)*
R47 fixed a generator that crashed for every oxide below ~1.9 nm. **Why did it survive fifty releases?** Because
every recovery study in the project used `tox = 2.0 nm`. Nothing exercised the thin end — where a modern device
lives — so nothing noticed.

* **R48.1** the generator must produce a usable table at every oxide in the allowed range;
* **R48.2** the **fit** must recover the oxide across that range, measured, not assumed;
* **R48.3** the recovery study gains an **oxide axis**, so a study can cover more than one device;
* **R48.4** the default stays at one oxide, because each fit costs 35–50 s and a default must stay cheap.

**Acceptance:** six fast tests plus five slow ones at 1.5, 1.8, 2.0, 3.0 and 5.0 nm; the fit recovers tox to
<2 % and Na to <0.02 dex at every one. **Implemented:** `calibrate.recovery_study`, `tests/test_oxide_range.py`.

**What it found:** the **fit was never broken** — at 1.5 nm it recovers tox to 0.00 % and Na to 0.0015 dex. Only
the generator was. That distinction matters: the bug was in the tooling that *creates test data*, not in the
physics, which is exactly the kind of defect a project is least likely to notice.

### R49 — Which ranges the tests actually visit *(this release)*
MK56 found that every recovery study used one oxide thickness. That is a general failure mode, so this measures it
generally: record the arguments the tests pass to the core entry points, and compare them with the range the
schemas declare.

* **R49.1** instrument the entry points and record the values actually used, rather than reading the tests;
* **R49.2** read the declared ranges **from the pydantic models**, never from a hand-typed table;
* **R49.3** report parameters visited exactly once, as the places a whole class of defect can hide;
* **R49.4** act on the worst finding by testing the ends of the range.

**Acceptance:** `docs/PARAM_COVERAGE.md` generated; the device model checked at tox 0.5–20 nm and Na 1e15–1e19;
eleven tests. **Implemented:** `tools/param_coverage.py`, `tests/test_param_extremes.py`.

**What it found:** `mosfet.params` was exercised over **tox 1 … 5 nm** against a declared **0.5 … 20**, and Na
only to **7.2e17** against a declared 1e19 — MK56's shape of hole, in a second place. Measured at the extremes,
**the model is sound** (17/17 checks at 0.5 nm and 20 nm), so this release locks the ends in rather than fixing
anything. Eight parameters are visited exactly once and are listed.

**And a mistake of my own, one level up:** the first version of the report carried a hand-typed table of declared
ranges and got `mosfet.params.na_cm3` wrong (1e14 where the model refuses below 1e15) — the same drift the report
exists to catch. The ranges are now read from `model_fields`.

### R50 — Out-of-range values must be rejected or justified *(this release)*
R49's report showed three parameters visited **outside** their declared range. Investigating each is the point of
building the instrument — and the answer was reassuring, which is worth recording as clearly as a defect would be.

* **R50.1** record whether the call **raised**, so a rejection test is distinguishable from an acceptance;
* **R50.2** require a written justification for any value the model *accepts* while outside its schema;
* **R50.3** fail the report when an unjustified acceptance appears;
* **R50.4** check that the one justified exception is genuinely a limit test and not a hole — the API must still
  bound it.

**Acceptance:** the report shows no unjustified out-of-range values; `v_sat = 1e13` is justified by check 10 and
the API still returns 422 for it; thirteen tests. **Implemented:** `tools/param_coverage.py`,
`tests/test_param_extremes.py`.

**What it found:** no defect. The out-of-range values are rejection tests (`Na = 1e12` expecting 422, `L = 0.05`
expecting `ValueError`) and one deliberate limit (`v_sat → ∞` in check 10). The API bounds `v_sat` at 5e7
correctly; only the model accepts more, because one of its own checks needs to.

### R51 — The NoC across its buffer-depth range *(this release)*
R49's report showed `Noc.depth` exercised over **2 … 4** against a declared **2 … 15**. Buffer depth is not
cosmetic in a mesh — it sets how much back-pressure a node can absorb — so the top of the range is worth visiting
rather than assuming.

* **R51.1** the mesh must be lossless at every depth, not only at the three that were tested;
* **R51.2** the deadlock argument must hold at the top of the range as well;
* **R51.3** where a measurement shows a parameter is **not** a performance knob, say so with the number.

**Acceptance:** ten tests over depths 2–15; the coverage report shows the full range visited.
**Implemented:** `tests/test_noc_depth.py`, `docs/PARAM_COVERAGE.md`.

**What it found:** the network is correct at every depth — no loss, duplication, misordering or reordering, and it
drains. And beyond depth ~8 it **saturates**: `injected` and `latency` are identical at 8 and at 15, because the
limit is the injection rate, not storage. A reader could otherwise treat depth as a performance knob; the number
says it is not one for this traffic.

### R52 — The API's response shapes are a contract *(this release)*
Every endpoint returns a plain dict — no `response_model` — so nothing stops a refactor from dropping a key the GUI
reads. The failure is silent until a user clicks the tab that reads it: the same class MK31 and MK32 had to
*execute* the screens to find.

* **R52.1** record the keys each endpoint returns, **one level deep**, because several nest their payload and a
  top-level-only contract for `{"point": {...}}` says almost nothing;
* **R52.2** fail when a recorded key disappears, and report additions without failing — values change
  legitimately, keys are the contract;
* **R52.3** skip only what genuinely cannot be recorded here (endpoints whose keys depend on whether the EDA
  tools are installed), and keep the GUI's own endpoints in the snapshot;
* **R52.4** prove the guard can fail: a dropped key is a mutant that must be caught.

**Acceptance:** 37 endpoints recorded; the guard catches a dropped nested key; the dropped-key mutant (M22) is
caught. **Implemented:** `tools/api_shape.py`, `data/api_shape.json`, `tests/test_api_shape.py`.

**What it found:** nothing broken — but the guard itself was wrong twice before it worked. It skipped `/api/power`
even though the GUI uses it, and it recorded only top-level keys, so the power contract was `["point"]`, which
would have caught almost nothing.

### R53 — Every tab against a failing backend *(this release)*
The render harness has only ever stubbed **success**. A user with a flaky connection, an offline laptop, or a
proxy returning an HTML error page is the case nobody had executed — and the case where a screen most easily dies
silently.

* **R53.1** three failure modes: a 500, a thrown fetch, and a response that is not JSON;
* **R53.2** the tab's action is **clicked**, not merely mounted, so the failing fetch actually happens;
* **R53.3** a tab must report on one of two channels — the shared status bar (`setStatus`) or its own on-screen
  error element — and the check must accept either;
* **R53.4** the harness exits non-zero when a tab neither renders nor reports.

**Acceptance:** all fourteen tabs survive all three modes; four tests. **Implemented:** `frontend_react/failcheck.cjs`,
`tests/test_gui_failure.py`.

**What it found:** no product defect — every tab survives and reports. What it found was **two wrong detectors of
my own**, both the same mistake: looking at `textContent` for words like "error" or "failed". A raw exception
message ("network down") carries no such word and is a perfectly good report; `RunHistory` renders into a
`.status.err` element and never touches `setStatus` at all. What matters is the **channel**, not the vocabulary.

### R54 — The documentation has a map *(this release)*
Thirty-four documents in `docs/` and no index. A reader arriving there cannot tell a current specification from a
measurement from a record of what was true in v0.10.0 — which is a real cost for a project whose argument is that
claims come with evidence.

* **R54.1** every document carries one line saying what it is for, and sits in a reading-order group;
* **R54.2** the index is **generated**, so it cannot drift from the directory;
* **R54.3** a document with no entry fails a test, and so does a group naming a document that no longer exists;
* **R54.4** the groups are a reading order, not a hierarchy — stated, so nobody mistakes `INDEX.md` for a spec.

**Acceptance:** 34 documents described and grouped; five tests; the generator's own `--check` agrees.
**Implemented:** `tools/docs_index.py`, `docs/INDEX.md`, `tests/test_docs_index.py`.

**What it found:** `V10_RESULTS.md` — a real document, with real measured numbers, that I had not listed. The
generator caught it on its first run, which is the behaviour wanted from a map.

### R55 — The documents' references resolve *(this release)*
A document citing `docs/X.md` or `tests/test_y.py` is making a checkable claim about the tree. Rename a file and
the claim becomes false silently — the same decay as the stale counts, in the place nobody looks: the pointer
rather than the number.

* **R55.1** every markdown link and every backticked tree path in the documentation must resolve;
* **R55.2** historical references are exempted **individually, with a reason**, so an exemption is a deliberate
  act;
* **R55.3** an exemption for something that now resolves is itself a failure — stale exemptions hide future breaks;
* **R55.4** the scanner must be proved to find references, so it cannot pass by matching nothing;
* **R55.5** a path a document **writes about** is not a reference to it — placeholders and corrected names are
  listed with a reason, and the same notion is shared with the PRD's requirement-to-test check.

**Acceptance:** five tests; five broken references found, three fixed and two exempted.
**Implemented:** `tools/link_check.py`, `tests/test_links.py`.

**What it found, on the first scan:** `README.md` and `MK2_CHANGELOG.md` cited `docs/TRAP_SYNAPSE.md`, renamed to
`SYNAPSE_DIRECTION.md` — and **my own generated `PARAM_COVERAGE.md` cited `tests/test_param_coverage.py`**, which
does not exist, because I named the guard `test_param_extremes.py` two releases earlier. The other two breaks are
historical: the audit log records the test that existed then, and the changelog describes a directory that was a
*bug* and must not exist.

### R56 — The CSV the export buttons produce *(this release)*
Three buttons write files — "Export CSV", "Export overlay CSV", "Download .v" — and the CSV writer behind two of
them had never been executed. Probing it found three real defects in a shared, exported helper.

* **R56.1** a value containing a comma, a quote or a newline must not change the number of columns or rows;
* **R56.2** a row whose keys differ from the first row must not be silently dropped;
* **R56.3** the fix is RFC 4180 escaping, and the tests parse the output with a real CSV reader rather than
  counting commas in the raw string;
* **R56.4** a shared helper must be reachable from a test — the entry point now exports it.

**Acceptance:** six tests, parsing the output rather than pattern-matching it. **Implemented:**
`toCsv` in `NeuronLab.jsx`, `components_entry.jsx`, `tests/test_csv_export.py`.

**What it found:** `"a,b"` produced **three fields** instead of two; a quote or newline broke the file; and
`[{a:1},{b:2}]` produced `"a\n1\n"` — the second row's data **silently gone**. The current callers pass numeric
rows, so none of it bit yet; that is luck, not safety, in a helper whose name promises CSV.

### R57 — The export buttons, end to end *(this release)*
R56 fixed the CSV two of them write. This covers the other half: the `download` helper itself, and whether the
buttons are available at the right times.

* **R57.1** a download creates exactly one blob, dispatches one click, and **revokes** the object URL — a session
  that exports fifty runs must not hold fifty blobs;
* **R57.2** the filename and the content are what was asked for, byte for byte — a `.v` download is the artefact a
  user takes to a synthesiser;
* **R57.3** an empty export is a legitimate result and must not throw;
* **R57.4** each button is **disabled until it has something to export**: a button that silently does nothing is
  worse than one that is visibly unavailable;
* **R57.5** the two properties that need a real browser are **stated as unchecked**, not implied by a green tick.

**Acceptance:** four tests. **Implemented:** `tests/test_download.py`.

**What it found:** the helper is correct — one blob, one click, revoked, right name and content. Two things remain
unverifiable without a browser and are recorded as such: the anchor is never appended to the document (older
Firefox required this for a detached `click()`), and the object URL is revoked immediately after the click (a
known race in some browsers).

**And a mistake of my own while cleaning up:** deleting probe scripts by pattern also deleted
`frontend_react/failcheck.cjs`, the failure-mode harness R53 depends on. The package would have shipped a test
whose harness was missing, failing only on a machine with `node_modules` installed. Every harness a test names is
now asserted to exist, and the generated bundle is asserted **not** to be committed.

### R58 — The machinery, inventoried *(this release)*
Nineteen test files here do not test the product — they test the project's own claims. Five of the last six
releases found their defect **in that machinery** rather than in the physics, which makes it the thing most worth
an inventory.

* **R58.1** every guard records what claim it protects and **how the guard itself is checked**;
* **R58.2** `proved` is an **explicit field**, not something inferred from the wording of a description — my first
  attempt keyword-matched the prose and failed on its own text;
* **R58.3** the one guard with no proof (determinism) is listed as unproved, in the document and in the data, and
  the two must agree;
* **R58.4** a guard that no longer exists fails the inventory.

**Acceptance:** nineteen guards inventoried; five tests; one guard honestly marked unproved.
**Implemented:** `tools/checks_inventory.py`, `docs/CHECKS.md`, `tests/test_checks_inventory.py`.

**What it shows:** eighteen guards are proved — each records a failure it has actually had, from a wrong number in
the tour to a deleted harness. One, `test_determinism.py`, has no negative control: the cross-process comparison is
expensive to break deliberately. That is now stated rather than assumed.

### R59 — The last unproved guard, proved *(this release)*
R58's inventory listed exactly one guard with no negative control: `test_determinism.py`. This closes it.

* **R59.1** a mutant makes a seeded RNG unseeded, so the same call produces different numbers twice;
* **R59.2** the guard must catch it — which required a **fast, focused case**, because the whole-file test calls
  38 endpoints twice and the mutant run timed out before it could fail;
* **R59.3** the fast case also asserts the other direction: a different seed must give a different matrix, or
  determinism could be achieved by ignoring the seed;
* **R59.4** the inventory's `proved` flag flips, and the document states plainly that nothing is unproved — and
  that the claim decays.

**Acceptance:** M23 caught by `test_the_crossbar_weights_repeat_for_a_seed`; the inventory shows no unproved guard.
**Implemented:** `tests/test_determinism.py`, `tools/mutants_py.py` (M23), `tools/checks_inventory.py`.

**What it found:** the guard was unproved *because it was slow*. Breaking it deliberately meant waiting for the
38-endpoint path, which timed out — so nobody had. A guard that takes minutes to run is a guard that will not be
tested; the fast case is what made the proof possible.

### R60 — The cost of a guard is part of its record *(this release)*
R59 found that the determinism guard was unproved **because it was slow**. Cost decides whether a guard is ever
validated by breaking it, so the cost belongs in the record.

* **R60.1** every guard's runtime is measured and recorded;
* **R60.2** anything over 30 s is flagged as **expensive to validate**, with the consequence spelled out: its
  mutant must target a fast subset;
* **R60.3** a guard with no recorded cost fails the inventory;
* **R60.4** the worst offender gets a **fast case** a mutant can be pointed at, so its proof stays cheap.

**Acceptance:** nineteen costs recorded; two guards flagged (200 s and 133 s); a fast API-shape case added.
**Implemented:** `tools/checks_inventory.py`, `docs/CHECKS.md`, `tests/test_api_shape.py`.

**What it found:** `test_api_shape.py` costs **133 s** and `test_endpoint_budget.py` **200 s** — both in the same
class as determinism was, expensive enough that breaking them deliberately is a chore. The API-shape guard now has
a millisecond-scale case (`mosfet` returns `scalars.vt`) so its mechanism can be proved without the whole file.

### R61 — The expensive guard made cheap *(this release)*
R60 flagged `test_endpoint_budget.py` at 200 s. Recording a cost is not the same as paying it, so this reduces it —
and finds a cost that no duration report shows.

* **R61.1** the report endpoints leave the fast fixture; the interactive ones keep it;
* **R61.2** the whole-sweep test moves to the slow shard, because its cost is the sum of every endpoint and is
  inherent;
* **R61.3** no test may **call** a 50 s endpoint to prove it is slow — the structural facts are asserted instead;
* **R61.4** no test may leave a long job running, because the process waits for it at exit;
* **R61.5** the recorded cost is **wall time**, not pytest's reported time.

**Acceptance:** 200 s → **32 s wall**; the hand-off is still tested, with a cheap job and a lowered sync budget.
**Implemented:** `tests/test_endpoint_budget.py`, `tools/checks_inventory.py`.

**What it found:** pytest reported **39 s** while the process took **163 s**. The difference was a test that
started a 108 s job and never waited for it — the process lingers at exit until the pool drains, and **no
`--durations` report can see that**. The hand-off test now forces the same code path with a six-second job.

### R62 — A regression I introduced, and the guard that caught it *(this release)*
Running the whole fast shard for the first time since MK54 found **two failures**: `/api/tcad/calibrate/identify`,
added in MK54, had **no screen**. R18 requires every number-producing endpoint to be reachable from the GUI, and
that requirement's own test was failing.

* **R62.1** the identifiability result gets a screen: a button on the calibration card, next to the other two;
* **R62.2** the harness **executes** it, so the screen is run rather than merely referenced;
* **R62.3** the test stub behaves like a response — a missing `.text()` turned an HTTP 404 into
  `res.text is not a function`, which is a worse error than the one it was hiding;
* **R62.4** the fast shard is run after a release that adds an endpoint, which is the practice that failed here.

**Acceptance:** `test_gui_coverage` passes; the harness has a step that renders "pins Na to 0.15 dex".
**Implemented:** `DeviceChain.jsx`, `client.js`, `render_check.cjs`, `tests/test_gui_render.py`.

**What it found:** my own regression, live for sixteen releases. The guard worked perfectly — it was never run.
That is the same lesson as MK67's slow guard, from the other side: a guard you do not run is a guard you do not
have.

**And running the whole shard found a second one, older still:** the API-shape guard required
`last_verify.status` from `/api/status`, but `last_verify` is **null until a verification has run**. The snapshot
was recorded in a working tree that had one, so the guard passed here and would fail on any fresh checkout — the
same fault as the link checker reading `data/runs.db` in MK63, in a different guard. A nested contract now applies
only when its parent is present.

### R63 — Shipping without a full suite run must be visible *(this release)*
MK70 found two failures that had been live for sixteen releases: one test file had not been run, and one guard only
passed because of local state. "The suite is green" is a claim, and this project's discipline is that claims carry
evidence.

* **R63.1** each shard records its own outcome — passed, failed, skipped, and when;
* **R63.2** the record is a **shipped document** (`docs/SUITE_STATUS.md`), not runtime state, because MK63 and
  MK70b both found checks that passed locally and failed on a fresh checkout for reading `data/`;
* **R63.3** a test fails when `VERSION` moves past the recorded run;
* **R63.4** a recorded run with failures is still recorded — a red run is visible, not merely absent;
* **R63.5** the recorder is the same code that runs the shard, so the two cannot drift.

**Acceptance:** five tests; the fast shard recorded for MK71 (515 passed), and the **slow shard stated as not
run** rather than given a number that was not measured.
**Implemented:** `tools/suite_status.py`, `tools/run_shard.py`, `tools/suite.sh`, `docs/SUITE_STATUS.md`,
`tests/test_suite_record.py`.

**What it changed:** MK71 broke an existing guard — `test_suite_shards.py` asserted the exact command line in
`suite.sh`, which moved behind the recorder. The guard was right to fail and now checks the markers instead.

### R64 — A partial run is recorded as partial *(this release)*
R63 records a shard's outcome, but a shard can be **run in part**: the slow shard is 63 tests and several take
minutes. Recording "27 passed" as though it were the shard would be the same lie as recording a number that was
never measured.

* **R64.1** a shard records how many tests it **has**, as well as how many ran;
* **R64.2** a partial run is displayed as `27 of 63` and called out in words, not just numbered;
* **R64.3** the fast shard, run in full, shows no "of" — a complete run must not look partial either;
* **R64.4** the remainder is stated as *not run against this version*.

**Acceptance:** six tests; the slow shard recorded as `27 of 63`. **Implemented:** `tools/suite_status.py`,
`tools/run_shard.py`, `docs/SUITE_STATUS.md`, `tests/test_suite_record.py`.

**What it found:** my first attempt at R63 recorded "slow: 65 passed" without running it, and my second recorded
the fast shard as partial because deselected tests were not counted. Both were caught by reading the document
rather than the code — which is the argument for generating the document at all.

### R65 — Stale mutants are decay, and the suite must catch it *(this release)*
Running the gated mutation shard found **two mutants that no longer applied**: M14 and M22 both reported `stale -
the original text was not found`. The mutant suite caught it, which is the guard working — but neither had been
noticed because the gated shard had not run.

* **R65.1** a mutant must target text that exists, and the suite fails when it does not;
* **R65.2** a mutant must be pointed at a test **fast enough to run it** — M22 still targeted the 133 s shape
  check that MK68 added a fast case for and never repointed;
* **R65.3** a conditional field is not a contract: `energy_per_post_spike_pj` appears only when there are
  post-spikes, so M22 now targets `avg_power_uw`, which is always present;
* **R65.4** an ambiguous target is a failed mutant: M14 matched 23 identical `raise HTTPException(422)` lines and
  now carries a unique two-line context.

**Acceptance:** 23/23 mutants caught, control survives; slow shard at 36 of 63.
**Implemented:** `tools/mutants_py.py`, `tests/test_api_shape.py`.

**What it found:** two mutants had silently stopped testing anything. The suite reported them as stale rather than
passing them, which is the difference between a suite that decays and one that complains.

### R66 — The slow shard, complete *(this release)*
R64 recorded 36 of 63 slow tests. This runs the other 27.

* **R66.1** every slow test runs and passes against this tree;
* **R66.2** the record states **how** it ran — in batches, because the shard takes about 25 minutes and no single
  session fits it;
* **R66.3** "run in batches" is distinguished from "partially run": the first is a property of the runner, the
  second of the coverage, and conflating them would misreport both.

**Acceptance:** 63 of 63 slow tests green, recorded as batched. **Implemented:** `docs/SUITE_STATUS.md`,
`tools/suite_status.py`.

**What it found:** nothing broken. Every configuration passes — the twelve big RTL sizes from 8×8 to 32×32/16 lanes
(209.7 s for the largest), the full 23-mutant suite, the nine calibration-recovery tests, the five-oxide sweep. That
is worth stating after a run of releases that each found a defect: **the physics and the RTL are sound, and the
last four defects were all in the apparatus that measures them.**

### R67 — A shard that ran nothing is not green *(this release)*
Running the gated shard exposed a hole in the record: **without `ATTOSPIKE_SLOW=1` it reports `2 skipped` and exits
0**. A shard recorded with zero passed and everything skipped would look green while doing nothing.

* **R67.1** a recorded shard must have passed at least one test — zero is a failure, not a clean sheet;
* **R67.2** the gated shard's environment flag is asserted in both places it must appear: the test that gates on
  it, and `suite.sh` that sets it;
* **R67.3** all three shards are now recorded against one version.

**Acceptance:** nine tests in `test_suite_record.py`; **580 passed, 0 failed** across fast (515), slow (63, batched)
and gated (2). **Implemented:** `tests/test_suite_record.py`, `docs/SUITE_STATUS.md`.

**What it found:** the skip was silent and the exit code was 0 — the same shape as a guard that is never run, one
level further out. A suite that reports success for work it did not do is worse than one that reports failure.

### R68 — Two more modules off the mypy debt list *(this release)*
R32 (audit G8) left eight modules whose typing was recorded as debt rather than done. MK47 took two off; this takes
two more, and the smaller debts were not the trivial ones.

* **R68.1** `mosfet`'s payload is heterogeneous — scalars at the top, dicts below — so `dict[str, float]` was wrong;
* **R68.2** `aer` had a **shadowed loop variable**: `for r, t in zip(routers, tables)` used `t` for a routing table,
  and the cycle loop below uses `t` for the cycle index;
* **R68.3** the debt list shrinks and its cap moves down with it (8 → 6);
* **R68.4** behaviour is unchanged, and the model's own tests say so.

**Acceptance:** `aer` and `mosfet` at zero mypy errors and off the list; six modules remain; 31 tests pass.
**Implemented:** `backend/core/aer.py`, `backend/core/mosfet.py`, `pyproject.toml`, `tests/test_type_check.py`.

**What it found:** the shadowed variable. It worked, because the second loop rebinds `t` — but a name carrying two
meanings in one scope is a trap for the next edit, and mypy found it while being asked a question about types.
That is now twice (MK47's `synth`, this release's `aer`) that annotating a module turned up a defect rather than a
nicety.

### R69 — Mutation testing must prove it put the tree back *(this release)*
MK76 found a mutant **applied in the shipped tree**. `backend/api.py` read

```python
code = 500
raise HTTPException(status_code=code, detail=err)
```

directly beneath a comment saying a validation failure inside the job must reach the caller as **422, not 500**.
That is exactly M14's mutation, live for at least three releases: `/api/synth` returned **500** for an unknown
design name instead of 422.

* **R69.1** the runner compares the file's hash before and after, and stops the run on a mismatch;
* **R69.2** a test asserts no mutant's replacement text is present in the tree;
* **R69.3** a test asserts every mutant's original text still exists — a stale mutant is either drift or an
  un-restored mutation, and both need a human;
* **R69.4** the behaviour M14 protects is asserted directly, because it shipped broken.

**Acceptance:** four guards in `tests/test_mutants_restore.py`; 23/23 mutants caught; the tree verified clean.
**Implemented:** `tools/mutants_py.py`, `backend/api.py`, `tests/test_mutants_restore.py`.

**Why it stayed invisible:** the mutant reported `stale` — the line it looked for had been replaced *by the mutant
itself*. Corruption and ordinary drift produced the same message, and MK73 recorded "two stale mutants" as if they
were the same kind of thing.

### R70 — A fixed defect is written down, with evidence *(this release)*
R69 fixed a mutant that had been left in the shipped tree. A defect that is fixed and forgotten teaches nothing.

* **R70.1** the incident names **which delivered releases carried it**, determined by reading `api.py` out of each
  archive rather than by recollection;
* **R70.2** it records the three reasons the checks missed it, because those are the transferable part;
* **R70.3** each affected release carries a verdict, not just a number;
* **R70.4** the document is indexed, so it can be found.

**Acceptance:** five tests; `docs/INCIDENT_M14.md` in the index.
**Implemented:** `docs/INCIDENT_M14.md`, `tests/test_incident_record.py`.

**What it established:** the corruption was introduced in **MK72** and carried by MK72, MK73, MK74 and MK75.
MK70 and MK71 are clean; MK76 was built but never delivered; MK77 fixes it. That is the table a user needs to know
which archive to distrust.

### R71 — A test in the fast shard that no session can finish *(this release)*
The live audit found the reason the fast shard has only ever been run in fragments:
`test_every_computation_is_deterministic_within_a_process` **alone** exceeds five minutes. It calls all 47 endpoints
twice.

* **R71.1** a test whose cost exceeds the session belongs in the slow shard, not the fast one;
* **R71.2** the six cheap determinism tests stay fast — they complete in about 20 s together;
* **R71.3** the fast shard is now completable end to end, which is what makes "the whole suite was run" possible.

**Acceptance:** fast shard **551 passed, 27 skipped, 0 failed** across seven invocations; `test_determinism.py`
completes in 20 s instead of over five minutes. **Implemented:** `tests/test_determinism.py`,
`docs/SUITE_STATUS.md`.

**Why it matters:** MK70 found a test file that had never run. The cause was here — a five-minute test marked fast
made the shard too slow to run whole, so it was run in pieces, and pieces miss things.

## 5. Non-functional requirements

* **Determinism.** Same seed, same numbers, in every module — **enforced since MK35** by
  `tests/test_determinism.py`, which compares every computation against itself within a process and across
  two processes with different `PYTHONHASHSEED`, and checks the whole device → weights → accuracy chain and the
  golden-vector generators. The one volatile field in a response is `run_id`, the persistence handle; every
  other field repeats exactly.
* **Cost.** Interactive endpoints under a few seconds; anything longer is a job — **enforced since MK34** by
  `tests/test_endpoint_budget.py`.
* **No fabricated data.** Synthetic data is always labelled synthetic; no measured device ships.
* **Every check can fail.** A check that cannot fail is a defect (this is why mutants exist).

## 6. Non-goals

2D/3D device simulation, full drift-diffusion, calibrated process models, ASIC/ECP5 timing closure, a
multi-chip network with adaptive routing, on-chip learning with a real dataset, and anything requiring a
measured device that the user has not supplied.

## 7. Verification strategy

Four instruments, all already in place: closed-form checks for models, golden models for RTL, real tool runs
for hardware, and mutation for the testbenches themselves. R13 adds a fifth: **a task score**, which is the
only one that measures what a user cares about end to end.

## 8. What each release built

Releases MK2–MK15 are documented in `MK2_CHANGELOG.md`; from MK16 the PRD itself records what each one added.
The list below is checked against `VERSION` by `tests/test_doc_claims.py`, so it cannot stop early again.

* **MK16 — R13**, the task benchmark: the chain now ends in an accuracy number (97.5 % ideal, 69.2 % at
  σ_ln = 1.0, 3.3 points lost to random dopant fluctuation alone).
* **MK17** — the MK16 review's nine findings, each with a test that failed first.
* **MK18 — R14**, the joint calibration: the two gaps measured in MK15 (no mobility from C-V; no Na/tox
  separation from I-V) are closed by fitting both tables together.
* **MK19 — R10 enforced**: the verification labels became machine-checked, after finding the multi-chip link
  still labelled "not-implemented" four releases after it was built.
* **MK20 — R9 enforced**: four RTL modules had no mutant at all; all four now do, and the coverage is checked.
* **MK21 — R12/R8 enforced**: every testbench vector regenerates byte-for-byte, and a real synthesis run must
  label its tool and version.
* **MK22 — R15**: device-derived weights. The trap density was a dead parameter; it now sets the programmable
  range, and accuracy climbs 48.7 % → 87.5 % with it.
* **MK23 — R15 completed**: which knobs are live. Doping and oxide are inert under surface-potential drive at
  1 V, and the map says so.
* **MK24 — R16**: gate-voltage drive, which makes both knobs live (weight spread 0.07 → 10.3 across the same
  nine stacks).
* **MK25 — R17**: the three device models cross-checked against each other; they differ by exactly the stated
  0.45 V flat-band offset and nothing else.
* **MK26 — R18**: every number reachable from a screen — fourteen endpoints had no caller.
* **MK27 — R19**: the suite sharded in the repository rather than in a shell history.
* **MK28 — R20**: the 32×32 lane test that had been "not re-run" for twelve releases; it passes in 195 s.
* **MK29 — R21**: a guided tour whose numbers are machine-checked (and one of them was wrong).
* **MK30 — R22**: the screens executed for the first time, under jsdom.
* **MK31 — R23**: all fourteen tabs mounted; the AER tab had been crashing since MK4.
* **MK32 — R24**: every tab's primary action clicked; the Power tab printed "undefined pJ/cycle".
* **MK33 — R25**: the install path — `attospike` had never worked on an installed copy.
* **MK34 — R26**: the cost budget measured; a 50 s synchronous endpoint became a job.
* **MK35 — R27**: determinism checked, within and across processes.
* **MK36 — R28**: the audit's B1–B12 kept closed by name.
* **MK37 — R29**: the audit's gaps given a status that stays current.
* **MK38 — R30**: a coverage baseline, honestly scoped.
* **MK39 — R31**: the last two blocking endpoints hand off to jobs.
* **MK40 — R32**: type checking, and the two real defects it found.
* **MK41 — R33**: the documents' numbers checked against the tree — five documents were stale, and the release
  list above was twenty-two releases behind.
* **MK42 — R34**: the guided tour extended to what a user now meets — install, bringing your own table, and
  checking the project's own claims.
* **MK79 — R71**: a five-minute test was marked fast, which is why the fast shard was never run whole.
* **MK78 — R70**: the M14 incident written down — four delivered releases carried it, MK72 through MK75.
* **MK77 — R69**: a mutant found applied in the shipped tree — mutation testing must prove it restored the source.
* **MK76 — R68**: `aer` and `mosfet` off the mypy debt list — and a shadowed loop variable found on the way.
* **MK75 — R67**: a shard that ran nothing is not green — the gated shard skips silently without its flag.
* **MK74 — R66**: the slow shard complete — 63 of 63 green, run in batches, and nothing broken.
* **MK73 — R65**: two stale mutants found by running the gated shard — decay that only the suite itself could
  report.
* **MK72 — R64**: a partial run recorded as partial — 27 of 63 slow tests run, and the remainder stated as not run.
* **MK71 — R63**: shipping without a full suite run is now visible — each shard records its outcome into a
  shipped document, and a version bump past the record fails.
* **MK70 — R62**: a regression of mine found by the R18 guard — an endpoint with no screen, live for sixteen
  releases because the fast shard had not been run in full.
* **MK69 — R61**: the expensive guard made cheap — 200 s → 32 s, and a hidden 110 s found that no duration
  report shows.
* **MK68 — R60**: the cost of each guard recorded, two flagged as expensive to validate, and a fast case added
  for the worst.
* **MK67 — R59**: the last unproved guard proved — and the reason it was unproved was that it was slow.
* **MK66 — R58**: the machinery inventoried — nineteen guards, what each protects, and the one with no proof.
* **MK65 — R57**: the export buttons end to end — the helper is correct, and two browser-only risks are stated.
* **MK64 — R56**: the CSV export fixed — three real defects in a shared helper nobody had executed.
* **MK63 — R55**: the documents' references checked — five broken pointers, three of them real, one mine.
* **MK62 — R54**: the documentation indexed and grouped, generated so it cannot fall behind.
* **MK61 — R53**: every tab against a failing backend — all survive and report, and the harness can now see it.
* **MK60 — R52**: the API's response shapes recorded as a contract, one level deep, with a mutant proving the
  guard can fail.
* **MK59 — R51**: the NoC across its buffer-depth range — correct everywhere, and depth beyond 8 buys nothing.
* **MK58 — R50**: out-of-range values must be rejected or justified — and the answer, this time, was no defect.
* **MK57 — R49**: which ranges the tests actually visit — and the ends of the device model's range, locked in.
* **MK56 — R48**: the C-V fit across the oxide range, and an oxide axis in the recovery study — because every
  earlier study measured one device, which is why the thin end went untested.
* **MK55 — R47**: the advice tested — a crash for every oxide below 1.9 nm, and a correction: the joint fit
  removes the prior, not the error.
* **MK54 — R46**: what a table determines — the profile width, the oxide-uncertainty band, and which one limits
  the fit.
* **MK53 — R45**: the fitter's error budget — which measurement errors matter, and the one that hides behind a
  small residual.
* **MK52 — R44**: pasting a table and fitting it, executed end to end for the first time.
* **MK51 — R43**: the client and the API checked against each other in both directions, with a renamed route
  proved to be caught.
* **MK50 — R42**: the table formats a user's spreadsheet produces — decimal commas now parse, and every
  rejection says what is wrong.
* **MK49 — R41**: the mutants extended to the API and the fitters — and the three holes they found, closed.
* **MK48 — R40**: the Python tests tested by mutation — eleven of eleven caught, with a control that must survive.
* **MK47 — R39**: the type-checking debt shrunk from ten modules to eight, and the annotation of `synth` found a
  guard that checked one call and used another.
* **MK46 — R38**: the RTL edges guarded — and a correction: they were already standing tests, so the claim in
  my own gap list was wrong.
* **MK45 — R37**: deadlock freedom proved for the stated assumptions, with every premise machine-checked —
  replacing the project's weakest sentence.
* **MK44 — R36**: the whole power budget as five terms, each with its constant and both units — after finding
  that the first version charged leakage per cycle and the arrays full price with the clock stopped.
* **MK43 — R35**: temperature made real — the threshold had the wrong sign (+2.93 mV/K), and the solver held a
  300 K thermal voltage while being handed 400 K's carrier density.
