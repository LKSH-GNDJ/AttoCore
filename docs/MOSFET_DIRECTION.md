# MOSFET direction — the transistor the device half never had (MK6 layer)

**Status:** specified here, built in this tree. **Verification level:** device-model, checked against
closed-form long-channel theory and against the existing MOS solver.
**Source:** `docs/TCAD_DIRECTION.md` §8 — *"Still open: 2D MOSFET, transport, calibration"*. This takes
the first two of those, at the smallest honest scale.

## 1. What this is, and what it deliberately is not

`docs/TCAD_DIRECTION.md` §2 says, correctly for v0.6, that 2D/3D simulation and drift-diffusion
transport are **not in scope and not claimed**. This layer goes past that statement, so it has to be
precise about how far.

It is a **gradual-channel (GCA) long-channel MOSFET**: the channel is treated as a 1D problem at every
position along it, the inversion charge is related to the local gate overdrive, and the current is
carried by drift with a constant effective mobility. That gives a transistor with an I-V curve — which
the project has never had, because until now it modelled a capacitor.

It is **not** a 2D Poisson solve, not a hydrodynamic or Monte Carlo transport model, and not valid for
short channels. Explicitly out of validity:

* no lateral field in the Poisson equation (GCA assumes the transverse field dominates);
* no velocity saturation, so the saturation current is the square law, not `W v_sat C_ox V_ov`;
* no DIBL, no GIDL, no subthreshold swing degradation from short-channel effects;
* constant mobility — no field, temperature or Coulomb dependence beyond what is stated;
* no polysilicon depletion, no series resistance, no overlap capacitance.

Every one of those is a real effect in a modern device, and every one of them is *why* a GCA model is a
teaching model. The GUI says so next to the numbers.

## 2. Physics

Charge sheet, long channel, n-channel on p-type silicon. The depletion charge comes from the same
physics as the existing solver:

A 1D capacitor model has no channel implant, so an n⁺ poly gate on p-Si lands at `V_t < 0` (normally
on). Real devices get `V_t ≈ 0.4 V` from an implant this model does not have, so a **flat-band offset of
+0.45 V** stands in for it — stated here and in every payload, rather than buried in a constant.

```
C_ox = ε_ox/t_ox                     φ_F = V_T ln(Na/n_i)
γ    = √(2 q ε_si Na) / C_ox         V_t(V_sb) = V_fb + 2φ_F + γ √(2φ_F + V_sb)
n    = 1 + γ / (2√(2φ_F + V_sb))     (subthreshold ideality)
```

Above threshold (`V_ov = V_gs − V_t`):

```
V_dsat = V_ov
linear      I_d = µ C_ox (W/L) [ V_ov V_ds − V_ds²/2 ]     V_ds < V_dsat
saturation  I_d = ½ µ C_ox (W/L) V_ov²                     V_ds ≥ V_dsat
```

Below threshold, the diffusion current:

```
I_d = µ C_ox (W/L) (n−1) V_T² exp(V_ov/(n V_T)) (1 − exp(−V_ds/V_T))
```

**The join is an interpolation, not physics, and is labelled as such.** A logistic weight over ±2 V_T
blends the two forms so the curve has no step at `V_t`; both asymptotes — the exponential slope and the
square law — are exact, and every check is done in an asymptotic region, not at the corner.

## 3. Checks that must pass (nine)

1. **Threshold** — `V_t` from this model agrees with the existing solver's numeric `V_t` plus the stated
   flat-band offset (a different computation path: this one is closed-form, that one is a numeric `V_g`
   at `ψ_s = 2φ_F`), within 2 %.
2. **Subthreshold slope** — measured from the log `I_d`–`V_gs` curve over four decades below `V_t`, it
   equals `n × 60 mV/decade` within 2 %.
3. **Square law** — in saturation, `I_d(V_gs2)/I_d(V_gs1) = (V_ov2/V_ov1)²` within 2 %.
4. **Linear region** — at `V_ds = 10 mV`, `I_d/V_ds` equals `µC_ox(W/L)V_ov` within 2 %.
5. **Saturation** — beyond `V_dsat`, `I_d` rises by less than 2 % (no channel-length modulation is
   modelled, so it should be flat).
6. **Body effect** — the numeric `dV_t/dV_sb` equals `γ/(2√(2φ_F+V_sb))` within 1 %.
7. **Off/on** — `I_off` at `V_gs = 0` is at least six decades below `I_on`.
8. **Off-state slope** — shifting `V_t` by 60 mV moves `log10 I_off` by `1/n` decades.
9. **The blend behaves** — `I_d` is monotone in `V_gs` and never leaves the interval between the two
   branches it interpolates. (A "no step at the corner" test on `log10 I_d` is not well posed: in
   subthreshold the current legitimately changes by more than a decade between adjacent bias points,
   so the first version of this check flagged physics as a bug.)

## 4. Device → network

The point of having a transistor is that its threshold is what varies. `sigma_Vt` from the variability
module and the trap model's `ΔV_t` both feed `I_on` through the exponential — so the same device spread
that shifted a weight now shifts a current. Reported as an on-current spread, not as a new assumption.

## 5. Short channel — added in MK11

The two effects that made the first version refuse `L < 0.5 µm` are now modelled, and both are checked
against their own limits rather than against a fit.

**Velocity saturation.** Drift velocity saturates at `v_sat`, with critical field `E_c = 2 v_sat/µ`:

```
saturated   I_d = W C_ox v_sat V_ov² / (V_ov + E_c L)
linear      I_d = µ C_ox (W/L) (V_ov V_ds − V_ds²/2) / (1 + V_ds/(E_c L))
```

As `L → ∞` this is the square law; as `L → 0` it is `W C_ox v_sat V_ov`. Check 9 tests the *exponent*
`d(log I_d)/d(log V_ov) = (V_ov + 2E_cL)/(V_ov + E_cL)`, which is 2 in the square-law limit and 1 in the
velocity-saturated one — comparing ratios at two overdrives was the first version of that check and it was
wrong, because at L = 0.1 µm the device sits in the transition, not in either limit.

**DIBL.** `V_t,eff = V_t − η V_ds` with `η = η0 exp(−L/L0)`. This is **phenomenological and stated as
such**: a real η needs 2D electrostatics. Checks 11 and 14 verify `dV_t/dV_ds = −η`, that η vanishes with
length, and that it shows up where it should — as output conductance `g_ds = g_m η` in saturation.

**What changed in the old checks, and why it is not a weakening.** "Saturation is flat" is now evaluated
with DIBL off, because with DIBL on the current is *not* flat and that is physics, not a defect. The square
law and the linear-region conductance are evaluated at L = 10 µm, where they are the limit. A new check
asserts the square law is recovered exactly as `v_sat → ∞` and `η → 0`, so the old behaviour is still
pinned.

**Validity.** `L ≥ 0.1 µm`; below that the model refuses with the reason (2D electrostatics, tunnelling)
instead of extrapolating.

## 6. Short-channel electrostatics — added in MK12

MK11's `η = η0 exp(−L/L0)` had two hand-picked constants. `docs/SHORTCHANNEL.md` derives both from the
natural-length analysis (`λ = √((ε_si/ε_ox)·tox·Xj)`, `η = exp(−L/2λ)`) and reports that the fit matched at
the single length it was tuned at and diverges by 17× at 0.25 µm. The MOSFET now uses the derived form by
default; `dibl_model="fitted"` keeps the old one for comparison.

## 7. Out of scope next

A numerical 2D Poisson solve (field shapes, not just λ), quantum-corrected inversion charge in the current (the ΔV_t from `tcad_sp` can be
applied as a shift, which is not the same thing), source/drain tunnelling, gate leakage, RF and noise, and
calibration against measured I-V.
