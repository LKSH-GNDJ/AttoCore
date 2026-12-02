# Trap-based synapse — design spec (MK5 layer)

**Status:** specified here, built in this tree. **Verification level:** device-model (rate equations
checked against closed-form limits), plus a network Monte Carlo that replaces an assumption with the
model. **Source:** `docs/TCAD_DIRECTION.md` §8 — *"Still open: 2D MOSFET, transport, trap-based synapse
physics, calibration against measured C-V"* — the only item on that list that can be built and checked
without measurement data.

## 1. What was assumed before, and why this replaces it

`docs/TCAD_DIRECTION.md` §6 links device variability to the network with an **assumption, stated as
one**: a subthreshold synapse has conductance ∝ exp((Vg − Vt)/(n kT/q)), so a threshold shift scales a
weight by exp(−ΔVt/(n Vt)). That is a plausible shape, not a physical model: it has no time in it, so
it cannot say anything about what happens after a *pulse* — which is the whole point of a synaptic
device.

This layer adds the physics that assumption skipped: **interface traps with finite capture and emission
times**. Now a weight has a history. Pulse the gate and the occupancy climbs toward a steady state;
stop and it decays; the time constant is set by the trap, not by a fitted slope factor.

## 2. Model

A single trap level at energy `E_t` below the conduction band, areal density `N_t`, capture
cross-section `σ`, thermal velocity `v_th`. The occupied fraction `f` obeys the two-state balance

```
df/dt = k_c (1 − f) − k_e f
```

with

```
k_c = σ v_th n_s          capture   (n_s = electrons at the interface)
k_e = σ v_th n_1          emission  (n_1 = N_c exp(−(E_c − E_t)/kT))
```

`n_s` comes from the **existing MOS solve**: the surface potential at the applied gate bias gives
`n_s = n_0 exp(ψ_s/V_T)`. So the trap model sits directly on top of `tcad_mos`, which is what makes it
part of the same chain rather than a second toy.

Steady state and time constant, both exact:

```
f∞ = k_c/(k_c + k_e)        τ = 1/(k_c + k_e)
```

and the segment solution used everywhere (no ODE solver, no step-size error):

```
f(t + Δt) = f∞ + (f(t) − f∞) exp(−Δt/τ)
```

Conductance reads out as `G/G₀ = 1 + α f`, with `α` a stated read-out gain. The sign convention (traps
*raise* the conductance) is a choice, written down rather than hidden.

**Detailed balance is built in, not assumed:** with `n_s` and `n_1` as above, `f∞ = n_s/(n_s + n_1)`
is exactly the Fermi–Dirac occupancy `1/(1 + exp((E_t − E_F)/kT))`. That is check 2 below, and it is
what makes the model physical rather than a curve.

## 3. Pulse train, and why it is driven by surface potential

A synaptic write: high bias for `t_pulse`, low bias for `t_gap`, repeated `n` times, then a decay
phase. Each segment is one closed-form step. Reported per pulse: occupancy, conductance, and the
resulting weight after quantisation to the crossbar's 4-bit signed range.

The bias is a **surface potential**, not a gate voltage, for two reasons. The MOS solver is
parameterised by `ψ_s`, so driving it that way needs no inversion of `Vg(ψ_s)` — the gate voltage is
reported alongside, taken from the same solve, so the number can be checked against the C-V curve in
the Device Lab. And the operating point matters: at strong inversion (`ψ_s ≈ 0.9 V`) the direct capture
rate gives a **sub-nanosecond** time constant, which is physically correct and useless as a synapse.
The model therefore defaults to weak inversion (`ψ_s = 0.66 V`, `τ ≈ 0.6 µs` with `σ = 1e-15 cm²`),
which is where a synaptic trap actually lives, and says so instead of fitting a constant to hide it.

## 4. Checks that must pass (and are shown in the GUI)

1. **Bounded:** `0 ≤ f ≤ 1` at every step of every pulse train.
2. **Detailed balance:** the steady state equals the Fermi–Dirac occupancy computed independently from
   `E_t`, `E_F` and `T`, to 1e−9.
3. **Closed form vs integration:** the segment solution matches a fine-step RK4 integration of the same
   ODE to 1e−6 (closed form against numerics, not against itself).
4. **Time constant:** a decay from `f₀` to `f∞` measured from the curve matches `1/(k_c + k_e)` to 1 %.
5. **Saturation:** after many pulses the occupancy is within 1e−3 of `f∞`.
6. **Temperature:** for a trap above the Fermi level, raising `T` lowers the steady-state occupancy —
   the emission term wins. A trend, checked for sign, not for a value.
7. **Scale invariance:** multiplying `σ v_th` by any factor leaves `f∞` unchanged (it sets the speed,
   not the endpoint).

## 5. Device → network

The existing variability Monte Carlo is kept, and a second source is added: weights drawn from the
**trap model** (spread in `E_t` and `N_t` across synapses, which is what device variability physically
is) instead of from a fitted `σ_Vt` slope. Same crossbar, same stimulus, so the two spreads can be
compared directly — and the GUI says which is which.

What this does **not** do: it does not calibrate anything (no measured data ships), it does not model
trap dispersion or a distribution of time constants (one level per synapse), and it does not attempt
2D effects or transport. Those stay in `docs/TCAD_DIRECTION.md` §8 as open.
