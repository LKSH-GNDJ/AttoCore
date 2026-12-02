# AttoSpike in ten steps

A guided path from device physics to a spiking chip, for the reader who wants to see the whole chain work and
check the numbers rather than take them on trust. Every figure below is reproduced from the build by
`tests/test_tour.py`, which re-runs each one and fails if it drifts — so if you are reading this and a number
here disagrees with the build, the build is right and this file is stale.

**What you need:** the tree, `pip install .` (four runtime dependencies), and the GUI with `attospike` or
`uvicorn backend.api:app`. Every step is also reachable from the API if you prefer a terminal.

Each step says what to look at, the number to expect, and **what would make it wrong** — which is the part
that turns a demo into evidence.

---

## 0. Get it running

`pip install .` in the tree, then `attospike --help` for the command line, or `uvicorn backend.api:app` and open
the GUI. Both work from an **installed** copy — that is not a formality: until MK33 the `attospike` console script
was never shipped, because `pyproject.toml` declared `packages` but not `py-modules`, so anyone who installed
the product (rather than running from the source tree) got `ModuleNotFoundError: No module named 'cli'`.

*Wrong if:* the console script does not exist after `pip install .`. `tests/test_install_and_serve.py` builds a
virtualenv, installs the tree, runs the CLI and starts a real server to keep that true.

## 1. A capacitor, solved

Open **Device Lab** and leave the defaults (Na = 1e17 cm⁻³, tox = 2 nm).

Expect **Vt = −0.047 V** from the numerical solve, matching the analytic value to four decimals, and **7 of 7
checks** passing. The negative threshold is not a bug: this model has no channel implant, and a real NMOS gets
its +0.4 V from one. Step 6 pins that difference exactly.

*Wrong if:* the numeric and analytic Vt disagree, or a check fails. Both are checked on every run.

## 2. Traps that remember

**Device Lab → trap synapse.** Seven checks, including detailed balance: the steady-state occupancy equals the
Fermi–Dirac value to 1e−16 rather than being assumed.

*Wrong if:* the pulse response decays to the wrong plateau, or the occupancy depends on the time step (it must
not — the step is closed-form, verified across three decades of dt).

## 3. A transistor with short-channel effects

Set **L = 0.15 µm** in the MOSFET card.

Expect **Vt = 0.403 V** and **I_on = 7.4 mA**, with **14 of 14 checks**. Velocity saturation and DIBL are
modelled; below 0.1 µm the model refuses rather than extrapolating.

*Wrong if:* the square law is asserted at short L. It is a *long-channel limit* and is checked at 10 µm, with
a separate check that the old behaviour returns as `v_sat → ∞`.

## 4. Where the short-channel numbers come from

**Device → short channel.** Expect **λ = 17.3 nm**, so 2λ = 34.6 nm — the scale at which a 0.1 µm device leaks
and a 1 µm one does not. **8 of 8 checks**, all identities rather than tolerances.

The table beside it shows the derived η against the one MK11 fitted by hand: they agree at 0.1 µm and diverge
by 17× at 0.25 µm, which is what a fit does when it is tuned at one point.

## 5. Do the three models agree?

**Device → consistency.** The capacitor, the transistor and the short-channel analysis describe one device.

Expect the two thresholds to differ by **exactly the stated 0.45 V flat-band offset** — 0.44999 V here — with
the residual **−9.5e−06 V**. **6 of 6 checks.**

*Wrong if:* the difference is not the offset. The residual is shown to converge under grid refinement, so it
is numerical plus the difference between how each model *defines* Vt — not a disagreement.

## 6. Traps become weights

**Device → accuracy against trap density.** Weights are built from differential pairs of trap devices.

Expect accuracy to climb **48.7 % → 87.5 %** as the trap density goes 1e11 → 3e12 cm⁻², then dip to 82.5 % at
1e13 as the weights saturate at the ±7 rail. **4 of 4 checks.**

This is the counter-intuitive result worth sitting with: in a trap-based synapse, **traps are a resource**.
They set the programmable conductance range, so a thin population leaves the weights below one quantisation
level.

## 7. Which knobs are live

Same tab. Under surface-potential drive (the default) doping and oxide are **inert** at 1 V — every trap is
full. Under gate-voltage drive both are live: the weight spread spans 0.07 → 10.3 across the same nine stacks.

That is the interface, not the device. A real chip is driven by a gate voltage.

## 8. The task

**Benchmark tab.** Four rate-coded spike patterns, nearest-centroid readout, **97.5 %** accuracy on the ideal
chip, falling to **68.8 %** at σ_ln = 1.0. **5 of 5 checks** at the default two or more draws.

The readout is calibrated on the *nominal* chip and tested on the *varied* one, so the number answers "does my
network still work on this chip?" rather than "is this chip consistent with itself?".

## 9. The same thing in Verilog

**Hardware View** and **Verification**. Every RTL module is matched to a golden model over a 40-seed sweep, and
every testbench is shown capable of failing: **23 mutants, 23 caught**. Synthesis and place-and-route are real
Yosys and nextpnr runs with the tool version on the label.

## 10. What is *not* proven

Read **Verification** and `docs/COMPONENTS.md`. Thirty components, each labelled with the level it was
obtained at: `device-model`, `golden-model`, `rtl-simulated`, `synthesised`, `place-and-route`, `formal`,
`heuristic`.

**No measured device ships with AttoSpike.** Every device number is a model checked against closed-form
physics, not against silicon. That is the honest boundary, and step 10 is where you check it rather than
believe it.

## 11. Bring your own table

This is the step that closes the gap step 10 names. AttoSpike ships **no measured data** — but it can fit yours.

**Device Chain → calibration.** Paste a two-column table (Vg, and either capacitance or drain current) into the
box. Then:

* **Fit I-V** recovers mobility, which a C-V table cannot see at all;
* **C-V recovery** and the **I-V study** fit *synthetic* tables whose answers are known, so you can see what the
  fitter is worth before you trust it with yours;
* the **joint fit** (`calibrate_joint`, a job) fits a C-V and an I-V table against one parameter set and needs no
  prior on any of them — 0.0007 dex in Na from clean data.

*Wrong if:* an I-V-only fit reports a tiny residual and parameters that disagree with your C-V estimate. That is
the degeneracy measured in step 9's predecessor: at one drain bias, Na and tox trade off exactly, and a fit that
looks perfect can be 0.375 dex out in Na. The joint fit is the answer, and it is why the two tables belong
together.

## 12. Check the project's own claims

Do not take this document's word for any of it.

* `docs/AUDIT_STATUS.md` — all 22 findings of the founding audit, each with the release that closed it and the
  test that keeps it closed. Generated, so it cannot drift.
* `docs/COMPONENTS.md` — every component and the level it was verified at.
* The block at the end of this file — regenerated from the running API by `tools/tour_numbers.py`.
* `python -m pytest --collect-only -q` — the number of tests, from the suite itself. The README used to state a
  count and was wrong twice; it no longer states one.

*Wrong if:* a document claims something the tree disagrees with. `tests/test_doc_claims.py` compares every
testbench, mutant, design and component count in the current-state documents against the tree, and
`tests/test_tour.py` re-runs every number above.

---

## The numbers, machine-checked

`tests/test_tour.py` re-runs every figure above. The block below is the contract it enforces — endpoint,
JSON path, expected value, tolerance.

```
POST /api/tcad/mos                 vt_numeric              -0.046965   0.001
POST /api/tcad/mosfet              scalars.vt              0.40302     0.001
POST /api/tcad/mosfet              scalars.i_on_a          0.0074439   0.0005
POST /api/tcad/shortchannel        lambda_nm               17.321      0.05
GET  /api/tcad/consistency         overlap.0.vt_difference 0.44999     0.0001
POST /api/benchmark/traps          rows.0.accuracy_mean    0.4875      0.02
POST /api/benchmark/traps          rows.3.accuracy_mean    0.875       0.02
POST /api/benchmark/traps          rows.4.accuracy_mean    0.825       0.02
POST /api/benchmark                ideal_accuracy          0.975       0.02
POST /api/benchmark                rows.6.accuracy_mean    0.6875      0.05
```

If a number here and the build disagree, the build is right: run `python tools/tour_numbers.py` to regenerate
this block.
