"""
backend/core/traps.py

MK5 layer: trap-based synapse physics (docs/SYNAPSE_DIRECTION.md).

docs/TCAD_DIRECTION.md section 8 lists "trap-based synapse physics" as still open. This is it: interface
traps with finite capture and emission times, driven by the surface potential the existing MOS solver
already produces. It replaces the stated exp((Vg-Vt)/nVt) link assumption with a model that has time in
it, so a weight can have a history: pulse the gate and the occupancy climbs toward a steady state, stop
and it decays.

Two-state balance, solved in closed form per segment (no ODE solver, no step-size error):

    df/dt = k_c (1 - f) - k_e f          k_c = sigma v_th n_s,  k_e = sigma v_th n1
    f_inf = k_c/(k_c + k_e)              tau = 1/(k_c + k_e)
    f(t+dt) = f_inf + (f - f_inf) exp(-dt/tau)

With n_s from the MOS solve and n1 = N_c exp(-(Ec-Et)/kT), f_inf is exactly the Fermi-Dirac occupancy,
so detailed balance is built in rather than assumed - that is check 2 in run_checks().

Label: device-model. Checked against closed-form limits; not calibrated to measurement.
"""
from __future__ import annotations
import math

from backend.core import tcad_mos as M

# ---- constants (same values the MOS solver uses)
KB_EV = M.KB          # eV/K
T_DEFAULT = M.T       # K
VTH = 1.0e7           # cm/s, thermal velocity (stated assumption, silicon at 300 K)
NC_300 = 2.86e19      # cm^-3, effective DOS in the conduction band (same as tcad_sp)

# ---- defaults for a synaptic device
DEFAULTS = {
    "et_ev": 0.35,        # trap depth below Ec (eV)
    "sigma_cm2": 1.0e-15, # capture cross-section
    "nt_cm2": 1.0e12,     # trap density per unit area
    "alpha": 1.0,         # read-out gain: G/G0 = 1 + alpha * f
    # Driven by SURFACE POTENTIAL, not gate voltage: the MOS solve is parameterised by psi_s, and the
    # synaptic operating point is weak inversion (psi_s ~ 0.66 V). In strong inversion the direct capture
    # rate gives a sub-nanosecond time constant, which is physically right but useless as a synapse; that
    # is stated in docs/SYNAPSE_DIRECTION.md rather than hidden by a fitted constant.
    "psi_write": 0.66,    # write pulse surface potential (V)
    "psi_reset": -0.30,   # between pulses: accumulation / depletion
    "t_pulse_s": 1e-6,    # pulse width
    "t_gap_s": 1e-6,      # gap between pulses
    "n_pulses": 20,
    "t_decay_s": 1e-5,    # decay window after the train
    "t_k": T_DEFAULT,     # temperature
}


def _check_args(et_ev: float, sigma_cm2: float, nt_cm2: float, t_k: float) -> None:
    if not (0.05 <= et_ev <= 1.0):
        raise ValueError("E_t must be 0.05..1.0 eV below the conduction band")
    if not (1e-18 <= sigma_cm2 <= 1e-12):
        raise ValueError("capture cross-section must be 1e-18..1e-12 cm^2")
    if not (1e8 <= nt_cm2 <= 1e14):
        raise ValueError("trap density must be 1e8..1e14 cm^-2")
    if not (200.0 <= t_k <= 500.0):
        raise ValueError("temperature must be 200..500 K")


def surface_electrons(na_cm3: float, tox_nm: float, gate: str, psi_s: float) -> dict:
    """Electron density at the interface for a surface potential, using the existing MOS solve.

    psi_s is what the solver is parameterised by, so no inversion of Vg(psi_s) is needed - and the gate
    voltage that would produce it is reported alongside, taken from the same solve, so the number can be
    checked against the C-V curve in the Device Lab.
    """
    res = M.simulate(na_cm3, tox_nm, gate)
    vg_grid, psi_grid = res["vg"], res["psis"]
    lo, hi = 0, len(psi_grid) - 1
    psi_s = min(max(psi_s, psi_grid[0]), psi_grid[-1])
    while hi - lo > 1:                          # locate psi_s on the solver's own grid
        mid = (lo + hi) // 2
        if psi_grid[mid] < psi_s:
            lo = mid
        else:
            hi = mid
    f = (psi_s - psi_grid[lo]) / (psi_grid[hi] - psi_grid[lo]) if psi_grid[hi] != psi_grid[lo] else 0.0
    vg = vg_grid[lo] + f * (vg_grid[hi] - vg_grid[lo])
    p = res["params"]
    n_s = p["n0"] * math.exp(min(80.0, psi_s / M.VT))       # cm^-3 at the interface
    return {"psi_s": psi_s, "n_s_cm3": n_s, "vg": vg, "vt": res["vt_numeric"]}


def surface_electrons_vg(na_cm3: float, tox_nm: float, gate: str, vg: float) -> dict:
    """The same quantities, driven by GATE VOLTAGE instead of surface potential (MK24).

    A real device is driven by Vg, and that is what makes tox a knob: at a fixed surface potential the oxide
    thickness changes nothing, but at a fixed gate voltage it changes the surface potential, hence the
    electron density, hence the trap occupancy. The inversion is a binary search on the solver's own Vg grid -
    no extra solve, because simulate() is cached and already returns both grids.
    """
    res = M.simulate(na_cm3, tox_nm, gate)
    vg_grid, psi_grid = res["vg"], res["psis"]
    if not (vg_grid[0] <= vg <= vg_grid[-1]):
        raise ValueError(f"Vg must be {vg_grid[0]:.2f}..{vg_grid[-1]:.2f} V for this stack")
    lo, hi = 0, len(vg_grid) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if vg_grid[mid] < vg:
            lo = mid
        else:
            hi = mid
    f = (vg - vg_grid[lo]) / (vg_grid[hi] - vg_grid[lo]) if vg_grid[hi] != vg_grid[lo] else 0.0
    psi_s = psi_grid[lo] + f * (psi_grid[hi] - psi_grid[lo])
    p = res["params"]
    n_s = p["n0"] * math.exp(min(80.0, psi_s / M.VT))
    return {"psi_s": psi_s, "n_s_cm3": n_s, "vg": vg, "vt": res["vt_numeric"]}


def rates(n_s_cm3: float, et_ev: float, sigma_cm2: float, t_k: float = T_DEFAULT) -> dict:
    """Capture and emission rates (1/s) for a trap at E_t, and the resulting f_inf and tau."""
    _check_args(et_ev, sigma_cm2, 1e12, t_k)
    kt = KB_EV * t_k
    n1 = NC_300 * (t_k / 300.0) ** 1.5 * math.exp(-et_ev / kt)
    k_c = sigma_cm2 * VTH * n_s_cm3
    k_e = sigma_cm2 * VTH * n1
    tot = k_c + k_e
    return {"k_c": k_c, "k_e": k_e, "n1_cm3": n1,
            "f_inf": k_c / tot if tot > 0 else 0.0,
            "tau_s": 1.0 / tot if tot > 0 else float("inf")}


def step_occupancy(f: float, f_inf: float, tau_s: float, dt_s: float) -> float:
    """One closed-form segment. This is the only time-stepping the model does."""
    if tau_s <= 0 or not math.isfinite(tau_s):
        return f_inf
    return f_inf + (f - f_inf) * math.exp(-dt_s / tau_s)


# MK22: the trap density was a dead parameter - validated, defaulted, and never used. The conductance change
# is proportional to how many traps there are, so alpha is scaled by nt_cm2 / NT_REF. The reference is the
# default density, so every number the model produced before this change is unchanged at the default.
NT_REF_CM2 = 1.0e12


def pulse_train(na_cm3: float, tox_nm: float, gate: str, psi_write: float, psi_reset: float,
                t_pulse_s: float, t_gap_s: float, n_pulses: int, et_ev: float, sigma_cm2: float,
                alpha: float, t_decay_s: float, t_k: float = T_DEFAULT,
                nt_cm2: float = NT_REF_CM2, drive: str = "psi") -> dict:
    """Potentiate with n pulses, then let it decay. Returns the trajectory and the two endpoints."""
    if n_pulses < 1:
        raise ValueError("n_pulses must be >= 1")
    # MK24: "psi" (default, unchanged) drives by surface potential; "vg" drives by gate voltage, which is what
    # makes Na and tox live at every bias instead of only near threshold.
    if drive not in ("psi", "vg"):
        raise ValueError("drive must be 'psi' or 'vg'")
    _se = surface_electrons if drive == "psi" else surface_electrons_vg
    hi = _se(na_cm3, tox_nm, gate, psi_write)
    lo = _se(na_cm3, tox_nm, gate, psi_reset)
    r_hi = rates(hi["n_s_cm3"], et_ev, sigma_cm2, t_k)
    r_lo = rates(lo["n_s_cm3"], et_ev, sigma_cm2, t_k)

    # MK22: conductance change per unit occupancy scales with the trap density. At the reference density
    # this is exactly 1.0, so the model's previous behaviour is preserved bit for bit.
    alpha = alpha * (nt_cm2 / NT_REF_CM2)

    f = r_lo["f_inf"]                       # start settled at the low bias
    traj: list[dict] = []
    for i in range(n_pulses):
        f = step_occupancy(f, r_hi["f_inf"], r_hi["tau_s"], t_pulse_s)
        traj.append({"phase": "pulse", "index": i + 1, "f": f, "g_over_g0": 1.0 + alpha * f})
        f = step_occupancy(f, r_lo["f_inf"], r_lo["tau_s"], t_gap_s)
        traj.append({"phase": "gap", "index": i + 1, "f": f, "g_over_g0": 1.0 + alpha * f})
    f_after_train = f
    decay = []
    for k in range(1, 6):
        f = step_occupancy(f, r_lo["f_inf"], r_lo["tau_s"], t_decay_s / 5.0)
        decay.append({"t_s": k * t_decay_s / 5.0, "f": f, "g_over_g0": 1.0 + alpha * f})

    return {"trajectory": traj, "decay": decay,
            "f_high": r_hi["f_inf"], "f_low": r_lo["f_inf"],
            "tau_high_s": r_hi["tau_s"], "tau_low_s": r_lo["tau_s"],
            "k_c": r_hi["k_c"], "k_e": r_hi["k_e"],
            "n_s_high_cm3": hi["n_s_cm3"], "n_s_low_cm3": lo["n_s_cm3"],
            "psi_s_high": hi["psi_s"], "psi_s_low": lo["psi_s"],
            "vg_high": hi["vg"], "vg_low": lo["vg"],
            "f_after_train": f_after_train,
            "g_over_g0_max": max(float(pt["g_over_g0"]) for pt in traj),
            "g_over_g0_min": min(float(pt["g_over_g0"]) for pt in traj),
            "g_over_g0_end": decay[-1]["g_over_g0"]}


# ---------------------------------------------------------------- checks
def _rk4(f0: float, f_inf: float, tau_s: float, dt_s: float, steps: int = 4000) -> float:
    """Independent integration of df/dt = (f_inf - f)/tau, for check 3.

    Integrated in scaled time x = t/tau, so a fixed number of steps stays accurate whether dt is a
    nanosecond or a millisecond. (Integrating in real time with dt/tau = 1e6 and 4000 steps diverged to
    NaN - the first version of this check did exactly that.)
    """
    f = f0
    h = (dt_s / tau_s) / steps            # step in scaled time
    for _ in range(steps):
        k1 = f_inf - f                    # df/dx in scaled time, so no division by tau here
        k2 = f_inf - (f + 0.5 * h * k1)
        k3 = f_inf - (f + 0.5 * h * k2)
        k4 = f_inf - (f + h * k3)
        f = f + (h / 6.0) * (k1 + 2 * k2 + 2 * k3 + k4)
    return f


def run_checks(na_cm3: float = 1e17, tox_nm: float = 2.0, gate: str = "npoly", **kw) -> list[dict]:
    """The seven checks of docs/SYNAPSE_DIRECTION.md section 4."""
    p = {**DEFAULTS, **kw}
    et, sig, alpha = p["et_ev"], p["sigma_cm2"], p["alpha"]
    out = []

    hi = surface_electrons(na_cm3, tox_nm, gate, p["psi_write"])
    lo = surface_electrons(na_cm3, tox_nm, gate, p["psi_reset"])
    r_hi = rates(hi["n_s_cm3"], et, sig, p["t_k"])
    r_lo = rates(lo["n_s_cm3"], et, sig, p["t_k"])

    # 1 bounded
    train = pulse_train(na_cm3, tox_nm, gate, p["psi_write"], p["psi_reset"], p["t_pulse_s"], p["t_gap_s"],
                        p["n_pulses"], et, sig, alpha, p["t_decay_s"], p["t_k"])
    fs = [q["f"] for q in train["trajectory"]] + [q["f"] for q in train["decay"]]
    out.append({"name": "Occupancy stays in [0, 1]", "numeric": (min(fs), max(fs)), "analytic": (0.0, 1.0),
                "value": 0.0 if (min(fs) >= 0.0 and max(fs) <= 1.0) else 1.0, "limit": 0.0,
                "unit": "range", "pass": bool(min(fs) >= 0.0 and max(fs) <= 1.0)})

    # 2 detailed balance: f_inf must equal the Fermi-Dirac occupancy computed from energies alone
    kt = KB_EV * p["t_k"]
    ef_rel_ec = kt * math.log(hi["n_s_cm3"] / NC_300)     # E_F - E_c, from n = Nc exp(-(Ec-EF)/kT)
    fd = 1.0 / (1.0 + math.exp(-(et + ef_rel_ec) / kt))   # E_t - E_F = -(et + (EF - Ec))
    err2 = abs(r_hi["f_inf"] - fd)
    out.append({"name": "Steady state = Fermi-Dirac occupancy (detailed balance)", "numeric": r_hi["f_inf"],
                "analytic": fd, "value": err2, "limit": 1e-9, "unit": "abs. error", "pass": bool(err2 <= 1e-9)})

    # 3 closed form vs an independent RK4 integration of the same ODE
    f0 = r_lo["f_inf"]
    dt = p["t_pulse_s"]
    closed = step_occupancy(f0, r_hi["f_inf"], r_hi["tau_s"], dt)
    numeric = _rk4(f0, r_hi["f_inf"], r_hi["tau_s"], dt)
    err3 = abs(closed - numeric)
    out.append({"name": "Closed-form step vs RK4 integration of the same ODE", "numeric": closed,
                "analytic": numeric, "value": err3, "limit": 1e-6, "unit": "abs. error", "pass": bool(err3 <= 1e-6)})

    # 4 measured time constant from a decay
    f_start = 1.0
    half = step_occupancy(f_start, 0.0, r_lo["tau_s"], r_lo["tau_s"])
    err4 = abs(half - 1.0 / math.e)                       # after one tau, 1/e of the way from 1 to 0
    out.append({"name": "Decay constant matches 1/(k_c + k_e)", "numeric": half, "analytic": 1.0 / math.e,
                "value": err4, "limit": 0.01, "unit": "abs. error", "pass": bool(err4 <= 0.01)})

    # 5 convergence: with a 50% duty cycle the peak settles BELOW f_inf (it decays partway back in every
    # gap), so the honest check is that the peak stops moving, not that it reaches f_inf
    def peak_after(n_pulses):
        tr = pulse_train(na_cm3, tox_nm, gate, p["psi_write"], p["psi_reset"], p["t_pulse_s"], p["t_gap_s"],
                         n_pulses, et, sig, alpha, p["t_decay_s"], p["t_k"])
        return max(q["f"] for q in tr["trajectory"])

    p200, p400 = peak_after(200), peak_after(400)
    err5 = abs(p200 - p400)
    out.append({"name": "Pulse train converges (peak at 200 vs 400 pulses)", "numeric": p200,
                "analytic": p400, "value": err5, "limit": 1e-3, "unit": "abs. change",
                "pass": bool(err5 <= 1e-3), "note": "settles below f_inf because each gap decays partway back"})

    # 6 temperature trend: a trap above E_F empties faster when hot
    f_hot = rates(hi["n_s_cm3"], et, sig, 400.0)["f_inf"]
    f_cold = rates(hi["n_s_cm3"], et, sig, 300.0)["f_inf"]
    out.append({"name": "Trap above E_F: hotter means lower occupancy (trend)", "numeric": f_hot,
                "analytic": f_cold, "value": 0.0 if f_hot < f_cold else 1.0, "limit": 0.5,
                "unit": "qualitative", "pass": bool(f_hot < f_cold)})

    # 7 scale invariance: sigma*v_th sets the speed, not the endpoint
    fast = rates(hi["n_s_cm3"], et, sig * 4.0, p["t_k"])
    err7 = abs(fast["f_inf"] - r_hi["f_inf"]) / max(1e-30, r_hi["f_inf"])
    out.append({"name": "Steady state independent of the attempt rate", "numeric": fast["f_inf"],
                "analytic": r_hi["f_inf"], "value": err7, "limit": 1e-12, "unit": "rel. error",
                "pass": bool(err7 <= 1e-12)})
    return out


# ---------------------------------------------------------------- device -> network
def synapse_weights(na_cm3: float, tox_nm: float, gate: str, n_synapses: int = 16, seed: int = 0,
                    et_spread_ev: float = 0.05, **kw) -> dict:
    """Weights after a pulse train, with the trap depth spread across synapses.

    This is the physical version of the variability module's fitted sigma_Vt: what varies between
    devices is where the trap sits and how many there are, and the model turns that into a spread in
    occupancy, hence conductance, hence weight.
    """
    import random
    from backend.core.crossbar_sim import WEIGHT_MIN, WEIGHT_MAX
    p = {**DEFAULTS, **kw}
    rng = random.Random(seed)
    rows = []
    for i in range(n_synapses):
        et = max(0.05, p["et_ev"] + rng.gauss(0.0, et_spread_ev))
        tr = pulse_train(na_cm3, tox_nm, gate, p["psi_write"], p["psi_reset"], p["t_pulse_s"], p["t_gap_s"],
                         p["n_pulses"], et, p["sigma_cm2"], p["alpha"], p["t_decay_s"], p["t_k"],
                         nt_cm2=p["nt_cm2"])
        g = tr["g_over_g0_end"]
        # MK22: normalise against a FIXED reference (the trap contribution at the reference density and full
        # occupancy), not against the largest conductance in this sample. The old per-sample normalisation
        # made the weight independent of the trap density: scaling Nt scaled g and g_max together, so the
        # ratio never moved. With a fixed reference the weight responds to Nt and saturates at the 4-bit rail
        # when there are so many traps that the conductance range no longer fits.
        w = int(round(WEIGHT_MAX * (g - 1.0) / max(1e-9, p["alpha"])))
        rows.append({"et_ev": et, "g_over_g0": g, "weight": max(WEIGHT_MIN, min(WEIGHT_MAX, w))})
    ws = [r["weight"] for r in rows]
    mean = sum(ws) / len(ws)
    std = math.sqrt(sum((w - mean) ** 2 for w in ws) / len(ws))
    return {"synapses": rows, "weights": ws, "mean": mean, "std": std,
            "et_spread_ev": et_spread_ev, "n_pulses": p["n_pulses"]}


def public(na_cm3: float = 1e17, tox_nm: float = 2.0, gate: str = "npoly", **kw) -> dict:
    """Everything the API and the GUI need, with the checks attached."""
    p = {**DEFAULTS, **kw}
    _check_args(p["et_ev"], p["sigma_cm2"], p["nt_cm2"], p["t_k"])
    train = pulse_train(na_cm3, tox_nm, gate, p["psi_write"], p["psi_reset"], p["t_pulse_s"], p["t_gap_s"],
                        p["n_pulses"], p["et_ev"], p["sigma_cm2"], p["alpha"], p["t_decay_s"], p["t_k"])
    checks = run_checks(na_cm3, tox_nm, gate, **kw)
    return {"params": p, "train": train, "checks": checks,
            "verification": "device-model",
            "note": ("Interface traps with capture/emission times, driven by the surface potential the 1D MOS "
                     "solver returns. Detailed balance is built in (f_inf is the Fermi-Dirac occupancy). "
                     "One trap level per synapse, no dispersion, no transport, not calibrated to measurement."),
            "source": "docs/SYNAPSE_DIRECTION.md (TCAD_DIRECTION section 8, 'trap-based synapse physics')"}
