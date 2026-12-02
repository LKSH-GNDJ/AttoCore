# AttoSpike toward TCAD: definition (v0.6)

## 1. Why
AttoSpike verifies the digital side (model, RTL, synthesis). The open question for a device-to-system story is the layer underneath: what do device physics and device variability do to the network? v0.6 adds a small, honest device layer and one explicit link to the network.

## 2. What "TCAD" means here (and what it does not)
**In scope: TCAD-lite.** A self-contained 1D Poisson solver for a MOS capacitor, plus an analytic variability model, plus a Monte Carlo link into the crossbar. Every result is checked against closed-form theory and labelled.

**Not in scope, and not claimed:** 2D/3D device simulation, drift-diffusion transport, quantum confinement in the classical Device Lab solve (added later as a separate option, see QUANTUM_DIRECTION.md), interface traps, polysilicon depletion, calibrated process models, or any comparison with Sentaurus/Silvaco. This is an educational solver, not a replacement for those tools.

## 3. Flow (extends docs/FLOW_AND_GUI.md)
```
 A DEVICE ──► B VARIABILITY ──► 1 EXPLORE ... 6 COMPARE   (existing digital flow)
 MOS C-V,     sigma_Vt ──► weight spread ──► crossbar
 Vt, bands    Monte Carlo accuracy
```
| Step | Question | Backend | Label |
|---|---|---|---|
| A Device | What are the bands, charge, C-V and Vt of this MOS stack? | `/api/tcad/mos` | device-model |
| B Variability | If Vt varies by sigma, how far does network behaviour drift? | `/api/tcad/variability` | device-model (assumption-based link) |

## 4. Physics and numerics (A)
- p-type Si (acceptors Na, fully ionised), Boltzmann statistics, 300 K, ni = 1.0e10 cm^-3, Si eps_r 11.7, SiO2 eps_r 3.9, Eg 1.12 eV.
- Unknown is psi(x) in Si, relative to the neutral bulk. Poisson: d2psi/dx2 = -rho/eps_si, rho = q(p - n - Na), p = p0 exp(-psi/Vt), n = n0 exp(psi/Vt).
- Finite volume on a graded grid (fine at the interface), Newton with damping and continuation in surface potential psi_s. Sweeping psi_s (not Vg) keeps the strongly nonlinear inversion regime stable.
- Gate: Vg = Vfb + psi_s - Qs/Cox, with Vfb = phi_ms (zero fixed charge). Gate types: n+ poly (phi_ms = -(Eg/2 + phiF)) and midgap (phi_ms = -phiF).
- Quasi-static C-V: C = Cox*Cs/(Cox+Cs), Cs = -dQs/dpsi_s.
- Threshold: numeric Vt = Vg at psi_s = 2 phiF (the standard definition).

## 5. Checks that must pass (tests, shown in the GUI)
1. **Gauss:** integral of rho over Si equals -eps_si * E(0).
2. **Depletion approximation:** at psi_s = phiF, |Qs| within 5% of sqrt(2 q eps_si Na psi_s).
3. **Max depletion width:** the width where psi falls to 1 kT/q matches sqrt(4 eps_si phiF/(q Na)) within 15% at psi_s = 2 phiF (the profile has an exponential tail; the criterion is stated, not tuned).
4. **Vt:** numeric within 5% of Vt = Vfb + 2phiF + sqrt(2 q eps_si Na (2phiF))/Cox.
5. **C-V limits:** C/Cox -> 1 in accumulation; minimum of C/Cox within 15% of the analytic depletion minimum.
6. **Grid convergence:** doubling the grid changes Vt by under 0.5%.

## 6. Variability link (B)
- sigma_Vt from the standard random-dopant-fluctuation estimate (Taur and Ning textbook form): sigma_Vt = (q tox/eps_ox) * sqrt(Na * Wdep / (3 W L)), Wdep = max depletion width. Analytic, not a TCAD result. W and L are device width/length in nm.
- Link assumption (stated, not derived): a subthreshold synaptic device has conductance proportional to exp((Vg - Vt)/(n kT/q)), so a Vt shift dVt scales a weight by exp(-dVt/(n Vt)). Hence ln-weight has sigma = sigma_Vt/(n kT/q), with slope factor n (default 1.3).
- Monte Carlo: perturb each crossbar weight multiplicatively, re-quantise to the 4-bit range, rerun the same stimulus, report spike-count deviation and the fraction of (cycle, neuron) outputs that differ from the unperturbed run, versus sigma_Vt.
- Only valid for subthreshold-style synapses; the GUI says so.

## 6b. As built (v0.6)
All seven checks pass on the four test stacks. Measured: Vt numeric vs analytic within 0.04% (shared physics, so expected), max-depletion-width error about 8-10%, depletion-approximation charge error about 3-4%, C-V minimum error about 9-12%, grid change (240 vs 480 cells) under 0.005%. sigma_Vt for a 100 x 50 nm device at Na = 1e17, tox = 2 nm is 7.7 mV (analytic). Check 2 in section 5 is a consistency check rather than an independent one; see README.

## 7. Screens
- **Device Lab:** inputs Na, tox, gate type, surface-potential slider. Plots: potential profile psi(x) with depletion edge, Qs vs psi_s, C-V. Panel: numeric vs analytic Vt and the six checks with pass/fail. Chip: device-model.
- **Variability:** inputs Na, tox, W, L, slope factor, sweep range. Shows sigma_Vt, sigma of ln-weight, accuracy-vs-sigma plot. Chip: device-model, with the assumption text visible.

## 8. Out of scope next
Done in v0.7.0: Schrodinger-Poisson (docs/QUANTUM_DIRECTION.md). Done in MK5: **trap-based synapse physics** (docs/SYNAPSE_DIRECTION.md) - capture/emission times, detailed balance against Fermi-Dirac, and a device-to-weight link that has time in it, replacing the stated assumption in section 6. Done in MK6: **a MOSFET I-V model** (docs/MOSFET_DIRECTION.md) - gradual-channel long channel, square law and subthreshold, nine closed-form checks; this is not 2D electrostatics and not full drift-diffusion, and says so. Done in MK11: velocity saturation and DIBL, so the MOSFET models down to 0.1 um (docs/MOSFET_DIRECTION.md section 5). Done in MK13: a **recovery study** for the fitting tool (docs/CALIBRATION_RECOVERY.md) - it recovers known parameters to 0.0001 dex with noiseless data and 0.08 dex at 1-5 % noise, which validates the optimiser and its uncertainty estimate. Still open, and needing measured data: calibration against a real C-V or I-V table. Also open: 2D electrostatics, tunnelling.
