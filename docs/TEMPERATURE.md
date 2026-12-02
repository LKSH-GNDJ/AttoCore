# Temperature in the device models

**Layer:** MK43 · **PRD:** R35 · **Status:** implemented, checked

## Why this exists

`t_k` was a parameter that *looked* supported: it is validated (200–500 K), it is in the schema, and it flows
into the MOSFET's `phif`. Measured before touching anything:

| T | Vt |
|---|---|
| 300 K | 0.403 V |
| 400 K | 0.696 V |

**+2.93 mV/K.** Real silicon is **≈ −2 mV/K**: threshold falls as temperature rises. The model had the sign
backwards, and no test could see it because no test swept temperature.

The cause is one frozen constant. `φf = kT·ln(Na/ni)`, and `ni` was pinned at its 300 K value (`NI = 1.0e10`).
Intrinsic carrier density grows roughly as `T^1.5·exp(−Eg/2kT)` — a factor of ~340 between 300 and 400 K — so
with `ni` frozen, `kT` rises and `φf` rises with it, and Vt follows. With `ni(T)` real, `ln(Na/ni)` falls faster
than `kT` rises, `φf` falls, and Vt falls. The physics was never missing; a constant was.

This is the same defect class as `nt_cm2` (MK22): a parameter that is validated and inert.

**A second defect surfaced once the first was fixed.** The Poisson solver used the module-level `VT = k·300` in
its charge-density term and its damping while receiving 400 K's `ni` — a mixed state. The closed-form Vt and the
numerical solver then disagreed by **4.8 %** at 400 K, though they had agreed exactly at 300 K, which is why
nobody noticed. The thermal voltage now comes from the parameter block, and the two paths agree to **0.00 %** at
every temperature.

## What is modelled

* **Intrinsic carrier density** — `ni(T) = ni₃₀₀ · (T/300)^1.5 · exp(−Eg/(2k)·(1/T − 1/300))`, with the
  Varshni bandgap `Eg(T) = 1.16 − 4.73e-4·T²/(T + 636)` eV. Anchored to the model's stated `ni = 1.0e10` at
  300 K, so nothing at 300 K changes.
* **Fermi potential** — `φf = kT·ln(Na/ni(T))`, which now falls with T.
* **Mobility** — `μ(T) = μ₃₀₀ · (T/300)^−1.5`. The exponent is **stated**, not fitted: phonon scattering gives
  −1.5 to −2.4 depending on the dominant mechanism and doping, and −1.5 is the acoustic-phonon value.
* **Saturation velocity** — `v_sat(T) = v_sat,₃₀₀ · (T/300)^−0.5`, also stated.
* **Subthreshold swing** — `S = 60·(T/300)` mV/dec, reported as `swing_mv_dec`. This is the thermal limit for an
  ideal body-factor-1 device and is a *check*, not a model: the simulated swing must not beat it.

## What is still not modelled, and says so

* **No gate leakage.** Direct tunnelling needs a barrier height and an effective mass; guessing them would put a
  number in the output that nobody can check. Stated as absent rather than approximated.
* **No reliability physics.** BTI and hot-carrier degradation are time- and stress-history models; nothing here
  has a stress history.
* **No self-heating.** The temperature is an input, not a consequence of the dissipated power.

## The checks

| check | expected | tolerance |
|---|---|---|
| Vt temperature coefficient, 300→400 K | **−0.51 mV/K** | −2.5 … −0.2 mV/K |
| subthreshold swing at 350 K | 70 mV/dec | ±6 mV/dec |
| `ni(400 K) / ni(300 K)` | ≈ 340 | 250 … 450 |
| every 300 K number | unchanged from MK42 | exact |

The last one is the important one: adding temperature must not move a single existing result.

### Why −0.5 mV/K and not the −2 mV/K usually quoted

The −2 mV/K figure in the literature is a **constant-current** threshold: it is read at a fixed drain current
below threshold, where the subthreshold swing — itself proportional to `T` — amplifies the temperature
dependence. This model reports the **extrapolated** threshold, `Vt = VFB + 2φf + γ√(2φf)`, with an ideal body
factor (`n ≈ 1.06`). For that definition:

* `2φf` contributes **−1.14 mV/K** (φf falls from 0.4167 V to 0.3595 V over 100 K);
* `VFB = −(Eg/2 + φf)` contributes **+0.71 mV/K**, because the bandgap narrows;
* the depletion term subtracts a little more.

Net **−0.51 mV/K**, and it is internally consistent. The check asserts the sign and the magnitude *for this
definition*; the doc says which definition is in use rather than quoting a number the model does not compute.

## Deliberately not done

A temperature *sweep* endpoint. The parameter reaches the API and the GUI; a sweep is a loop over a parameter
that already exists, and the checks above are what make the loop meaningful.
