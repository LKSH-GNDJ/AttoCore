# Short-channel electrostatics — natural length (MK12 layer)

**Status:** specified here, built in this tree. **Verification level:** device-model (analytic scalings).
**Source:** `docs/MOSFET_DIRECTION.md` §6 — *"2D electrostatics"* — and the constant MK11 left fitted.

## 1. What this replaces

MK11 gave the MOSFET `η = η0·exp(−L/L0)` with **η0 = 0.15 and L0 = 0.1 µm, both picked by hand** and
labelled phenomenological. This layer derives both from geometry instead — the same move MK5 made for the
trap synapse, where a stated constant became a computed one.

## 2. The model

The classical natural-length (charge-sharing) analysis. The lateral field in the channel is a 1D
eigenvalue problem with decay length

```
λ = sqrt( (ε_si/ε_ox) · tox · Xj )
```

and the source-side barrier is lowered by

```
ΔVt(L, Vds) = (Vbi + Vds) · exp( −L/(2λ) )
```

Two consequences fall out of the same exponential:

* **roll-off** — at `Vds = 0` a short device already has a lower threshold than a long one;
* **DIBL** — `η(L) = ∂ΔVt/∂Vds = exp(−L/(2λ))`, with **no free parameters**.

At tox = 2 nm, Xj = 50 nm: **λ = 17.3 nm**, so 2λ = 34.6 nm.

## 3. What it says about MK11's fit

| L | η derived | η fitted (MK11) |
|---|---|---|
| 0.10 µm | 0.0558 | 0.0552 |
| 0.15 µm | 0.0132 | 0.0335 |
| 0.25 µm | 0.0007 | 0.0123 |

The fit matched at **exactly the length it was tuned at** and diverges by 2.5× at 0.15 µm and 17× at
0.25 µm — the fit's `L0 = 0.1 µm` is nearly three times the physical `2λ = 34.6 nm`. This is reported as a
check (both the agreement and the disagreement), because a fit that matches one point is exactly what a
fit does. The MOSFET now uses the derived form by default; `dibl_model="fitted"` keeps MK11's available so
the comparison stays reproducible.

## 4. Checks (eight)

1. λ scales as √tox.
2. λ scales as √Xj.
3. η(L) decays with the predicted slope −1/(2λ).
4. η vanishes in the long-channel limit (10 µm → < 1e−9).
5. The derived η matches the MK11 fit at 0.1 µm, the length it was tuned at (within 5 %).
6. …and disagrees by more than 3× at 0.25 µm.
7. Roll-off exists at Vds = 0 and falls with length.
8. `∂(barrier)/∂Vds = η` — DIBL is the drain derivative of the same exponential, not a separate model.

The MOSFET's own 14 checks still pass at every length from 10 µm to 0.1 µm with the derived η.

## 5. What this is not

**It is not a numerical 2D Poisson solve.** It is the analytic natural-length theory: a 1D-per-slice
approximation of the 2D field, valid in the same regime the GCA current model is valid in. A real 2D solve
would give the field shape as well as the decay length, would cost seconds per bias point in pure Python,
and would be the next genuine step if this one is not enough. Everything the model produces here is a
closed form, which is why every check can be an identity rather than a tolerance.

Not modelled either: junction-depth bias dependence (Xj is a constant), gate-length-dependent mobility,
source/drain tunnelling, or gate leakage.

## 6. Out of scope next

A real 2D Poisson solve (field shapes, not just λ), Xj as a function of bias, and calibration against
measured roll-off — which, like everything else here, needs a measured device.
