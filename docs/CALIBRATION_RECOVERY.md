# Calibration recovery — does the fitter work? (MK13 layer)

**Status:** specified here, built in this tree. **Verification level:** device-model (fitter validation).
**Source:** `docs/TCAD_DIRECTION.md` §8 — *"calibration against measured C-V"* — the last item on every
list, and the one that needs data nobody has shipped.

## 1. Why this instead of a calibration

A calibration needs a measured C-V table. There is none, and inventing one would be the one thing this
project has refused to do at every layer. What *can* be built without data is the thing that has to work
**before** you hand a table over: a check that the fitting tool recovers parameters it was given, and that
the uncertainties it reports are honest.

So this is a **recovery study**: generate a C-V table from the model at known parameters, optionally add
noise, fit it, and see how close the answer lands.

**What it proves:** the optimiser finds the right basin, the bounds and penalties do not bias it, and the
reported spread is meaningful.
**What it does not prove:** anything about the physics. The ground truth comes from the same model, so this
is a self-consistency test — the same category as check 2 in `docs/TCAD_DIRECTION.md` §5, which the project
already flags as "a consistency check rather than an independent one".

## 2. Method

```
truth (Na, tox, dv)  ──►  C-V table, 40 points, ±noise  ──►  fit  ──►  recovered (Na, tox, dv)
                                                                    │
                                             error, and whether the reported 3σ band covers it
```

Noise is multiplicative Gaussian on `C`, seeded, so a run is reproducible.

## 3. Measured

| noise | Na error | tox error | rms residual |
|---|---|---|---|
| 0 % | **0.0001 dex** | 0.000 % | 6e−5 |
| 1 % | 0.076 dex | 0.24 % | 0.079 |
| 5 % | 0.070 dex | 0.63 % | 0.038 |

The noiseless case recovers the parameters essentially exactly, on two different stacks. At 1–5 % noise the
parameters come back within 0.08 dex and 0.7 % in tox — well inside what a real fit could use.

**Two things that did not behave, and are reported rather than smoothed:**

1. **The error is not monotone in noise.** 0.076 dex at 1 % against 0.070 dex at 5 %: with one seed per
   level, the noisier table happened to land closer. The check asserts a *capability bound* at each level
   instead of "error grows with noise", because the latter would be a test of the seed — the same mistake
   the Fano-factor check in MK8 documents.
2. **The residual at 1 % noise (0.079) is larger than at 5 % (0.038).** That is not sampling noise: the
   fitter exits the multi-start search early when the first start reaches a loss below 0.02, and with a
   1 % table a mediocre local minimum clears that bar. It is a real weakness of the early-exit heuristic,
   visible only because the recovery study measures the residual as well as the parameters.

   **Fixed in MK14 — see §8.**

## 4. Checks (seven since MK14)

1. Noiseless recovery of `log10(Na)` within 0.01 dex.
2. Noiseless recovery of `tox` within 2 %.
3. Noiseless recovery on a *different* stack (Na 5e17, tox 3.5 nm, dv 0.15 V).
4. At 1 % noise: within 0.15 dex and 15 % in tox.
5. At 5 % noise: the same bound.
6. The reported 3σ band covers the actual error in at least 80 % of cases.

## 5. Cost, and why the study is a job

One fit takes about **35 s** (119 evaluations, each a 100-point 1-D solve). The six checks need four fits,
about three minutes, so `/api/tcad/calibrate/recovery` is registered as a **job** (`calibrate_recovery`),
not a synchronous endpoint; a single recovery (`POST /api/tcad/calibrate/recover`) is ~36 s and is fine
interactively.

## 6. What this is not

Not a calibration. Not a validation of the MOS physics. Not a test of whether a real device's C-V is
described by Boltzmann statistics with no interface states — that is exactly what a measured table would
tell you, and why this document ends where it does.

## 8. MK14: the early exit is gone

The defect in §3.2 was fixed by removing the early exit and splitting the same evaluation budget across all
three starts, then polishing from the best point with a step small enough to refine rather than explore.
Accepting the polish only on a real improvement (0.1 %) matters: without that margin the optimiser slides
along the Na/dv ridge for a negligible gain in loss and a worse answer in Na, which the study caught while
the fix was being made.

| noise | MK13 | MK14 |
|---|---|---|
| 0 % — Na error | 0.0001 dex | 0.0009 dex |
| 0 % — residual | 6e−5 | 8e−5 |
| 1 % — Na error | 0.076 dex | **0.021 dex** |
| 1 % — residual | 0.079 | **0.0079** |
| 5 % — Na error | 0.070 dex | 0.068 dex |
| cost per fit | 36 s | 48 s |

The headline is the 1 % row: the residual fell from eight times the injected noise to roughly the noise
itself, which is what a fit that found the right basin looks like. The clean case gives up a little
exactness (0.0001 → 0.0009 dex, still 0.2 % in Na) because the budget is now shared three ways; the polish
buys most of it back. That is a deliberate trade and it is measured, not assumed.

A seventh check now guards the regression: at 1 % noise the residual must stay below 0.02, where MK13
produced 0.079.

## 7. Out of scope next

The early-exit fix (§3.2); fitting I-V as well as C-V (the MOSFET now produces I-V, so the machinery is
there); and — the only thing that would move this from "checked against itself" to "checked against a
device" — a measured table.

---

# 9. MK15: fitting I-V as well as C-V

**Why.** `docs/CALIBRATION_RECOVERY.md` §7 named it, and it earns its place for one reason: **mobility is not
in the capacitance model at all**. A C-V table can pin `Na`, `tox` and a flat-band offset; it can say nothing
about how fast the carriers move. An Id-Vg table can.

**The forward model** is the gradual-channel MOSFET (`backend/core/mosfet.py`), fitted in log space because
`Id` spans ten decades and a linear residual would be dominated by the on-state. Free parameters are `Na`,
mobility and the flat-band offset; **`tox` is fixed by default** to whatever a C-V fit already knows.

**Measured** (five cases, 1.3 s total — the MOSFET is closed form, so this costs a fraction of a second
where one C-V fit costs 48 s):

| case | Na error | mobility error | rms |
|---|---|---|---|
| tox known | 0.0002 dex | 0.01 % | 0.0003 |
| different stack, tox known | 0.0000 dex | 0.01 % | 0.0003 |
| Na and tox from C-V | 0.0000 dex | **0.01 %** | 0.0003 |
| **wrong tox** (2 nm for a 3 nm oxide) | **0.375 dex** | **35 %** | 0.0031 |
| 1 % noise | 0.0022 dex | 0.7 % | 0.0033 |

**The fourth row is the point.** Hand the fitter an oxide thickness that is 1 nm wrong and it still
reproduces the curve to 0.003 dex — a *perfect* fit — while `Na` is off by 0.375 dex and mobility by 35 %.
Id-Vg at a single drain bias cannot separate `Na` from `tox`: both move the threshold and the subthreshold
slope, and one curve does not contain enough information to tell them apart. This is not an optimiser
failure; it is a property of the data, and the check asserts it so nobody "fixes" the fitter into reporting
confidence it does not have.

**Hence the recommended order**, which the GUI and the docs now state: fit **C-V first** for `Na` and `tox`,
then **I-V** for mobility. Either alone leaves something unidentifiable.

**Six checks:** noiseless recovery of `Na` and mobility on two stacks, mobility to 1 % with `Na`/`tox` taken
from C-V, the degeneracy above (measured, not asserted from theory), 1 % noise, and the cost.

**Deliberately not done:** a joint fit over both tables at once (the machinery is now there and the
degeneracy case says it would be worth it), fitting Id-Vd as a second curve (which would break the
degeneracy without needing C-V at all), and the calibration itself, which needs measured data.

---

# 10. MK18: the joint fit (PRD R14)

**Why.** §9 left two gaps, both measured: C-V contains no mobility at all, and Id-Vg at one drain bias
cannot separate Na from tox — give the I-V fit a 1 nm-wrong oxide and it still matches the curve to 0.003 dex
while Na is off by 0.375 dex. Each table alone leaves something unidentified. Fitting them **against one
parameter set** closes both.

**What was built.** `calibrate.fit_joint(cv_text, iv_text, ...)`: one vector `(log10 Na, tox, dv, log10 mu)`,
a loss that is the C-V relative RMS plus the I-V log-decade RMS (both already dimensionless, summed with
equal weight rather than tuned against each other), seeded by a coarse 5×5 scan of the capacitance residual,
then one long Nelder-Mead refinement and the fine polish MK14 introduced.

**Measured** (three fits, ~85 s each):

| case | Na error | tox error | mobility error | rms C-V | rms I-V |
|---|---|---|---|---|---|
| default stack | **0.0007 dex** | 0.01 % | 0.13 % | 1.6e-4 | 4.6e-4 |
| second stack, no tox prior | **0.00004 dex** | 0.00 % | 0.006 % | 4.8e-5 | 3.1e-4 |
| 1 % noise on both tables | 0.0036 dex | 0.12 % | 0.29 % | 8.1e-3 | 4.4e-3 |

**The control is in the check set**: with the same wrong tox, I-V alone still lands 0.375 dex from Na. The
joint fit is not better because the optimiser is better — it is better because the data now contains the
information.

**Three things the build got wrong first, all caught by the residuals rather than by reading:**

1. **The parameter order.** `_iv_model` takes `(log_na, tox, log_mu, dv)` and the joint vector is
   `(log_na, tox, dv, log_mu)`. Passing it straight through read mobility as `10^dv = 1 cm²/Vs`, the MOSFET
   refused, and the I-V term sat at its 1e3 penalty — so the "joint" fit was driven by C-V alone while
   reporting perfect parameters. `rms_iv = 1000` was the tell.
2. **Fixed starts are not enough.** A stack away from them (Na 3e17, tox 3 nm) stopped in a basin with a
   **12 %** capacitance residual while the exact solution existed — non-convergence, not model mismatch. A
   25-point coarse scan of the C-V residual (4 s) seeds the right basin reliably.
3. **Two short refinements lose to one long one.** Nelder-Mead in four dimensions needs ~200 evaluations;
   70 from each of two starts still left a 2 % residual. One run of 220 evaluations from the best scan point
   converges to 4e-5.

**A hypothesis that was wrong, and how it was ruled out.** The 2 % residual looked like a grid artefact
(the search used a 48-point solve against the generator's 100). Measuring the residual *at the true
parameters* — 2.3e-5 — showed the model could match the data exactly, so the grid was not the cause and the
optimiser was. The grid was still raised to 100 for consistency, but the fix that mattered was the seeding.

**Deliberately not done:** fitting Id-Vd as a second current curve (which would break the degeneracy without
C-V at all), a joint fit that weights the two tables by their measured noise, and the calibration itself,
which still needs measured data.
