"""
backend/core/tcad_mos.py

TCAD-lite: 1D Poisson solver for a p-type MOS capacitor, plus an analytic
random-dopant-fluctuation sigma_Vt estimate. Pure standard library.

Scope (see docs/TCAD_DIRECTION.md): Boltzmann statistics, full ionisation,
300 K, no quantum confinement, no interface traps, zero fixed charge.
Educational solver, checked against closed-form theory; NOT a replacement
for Sentaurus/Silvaco-class tools.

Units: lengths cm internally for physics; API takes nm. Potentials in V.
"""
from __future__ import annotations
import math
from functools import lru_cache

Q = 1.602176634e-19          # C
KB = 8.617333262e-5          # eV/K
T = 300.0
VT = KB * T                  # thermal voltage, V
NI = 1.0e10                  # cm^-3 (stated assumption)
EPS0 = 8.8541878128e-14      # F/cm
EPS_SI = 11.7 * EPS0
EPS_OX = 3.9 * EPS0
EG = 1.12                    # eV


# ---------------------------------------------------------------- MK43 (PRD R35): temperature
# `ni` used to be the frozen constant NI at every temperature. Intrinsic carrier density grows as
# T^1.5 exp(-Eg/2kT) - a factor of ~340 from 300 K to 400 K - so with it frozen, phif rose with T and Vt rose
# with it: +2.93 mV/K, the wrong sign. Real silicon falls ~2 mV/K.
T_REF = 300.0


def eg_at(t_k: float) -> float:
    """Varshni bandgap, eV, anchored so that Eg(300 K) is exactly the model's stated EG = 1.12 eV.

    Anchoring matters: an unanchored Varshni form gives 1.1145 eV at 300 K, which moved Vt by 2.8 mV and broke
    the rule that adding temperature must not change a single 300 K result.
    """
    alpha, beta = 4.73e-4, 636.0
    eg0 = EG + alpha * T_REF * T_REF / (T_REF + beta)      # so Eg(300) == EG exactly
    return eg0 - alpha * t_k * t_k / (t_k + beta)


def ni_at(t_k: float) -> float:
    """Intrinsic carrier density, cm^-3, anchored to NI at 300 K so nothing at 300 K changes."""
    if t_k == T_REF:
        return NI
    return NI * (t_k / T_REF) ** 1.5 * math.exp(-(eg_at(t_k) / (2 * KB)) * (1.0 / t_k - 1.0 / T_REF))


def params(na_cm3: float, tox_nm: float, gate: str = "npoly", t_k: float = 300.0) -> dict:
    if not (1e14 <= na_cm3 <= 1e19):
        raise ValueError("Na must be between 1e14 and 1e19 cm^-3")
    if not (0.5 <= tox_nm <= 20):
        raise ValueError("tox must be between 0.5 and 20 nm")
    if gate not in ("npoly", "midgap"):
        raise ValueError("gate must be 'npoly' or 'midgap'")
    ni = ni_at(t_k)
    kt = KB * t_k
    p0 = na_cm3 / 2 + math.sqrt(na_cm3 ** 2 / 4 + ni ** 2)
    n0 = ni ** 2 / p0
    phif = kt * math.log(p0 / ni)
    cox = EPS_OX / (tox_nm * 1e-7)                       # F/cm^2
    eg = eg_at(t_k)
    phims = -(eg / 2 + phif) if gate == "npoly" else -phif
    return {"na": na_cm3, "p0": p0, "n0": n0, "phif": phif, "cox": cox, "tox_nm": tox_nm,
            "gate": gate, "vfb": phims, "t_k": t_k, "ni": ni, "eg": eg}


def _grid(na: float, phif: float, n: int = 240) -> list[float]:
    """Graded grid (cm) from the interface to several max-depletion widths."""
    wdmax = math.sqrt(4 * EPS_SI * phif / (Q * na))
    depth = 8.0 * wdmax
    h0 = min(wdmax / 400.0, 0.2e-7)
    # geometric growth ratio r such that sum h0*r^k over n steps = depth
    lo, hi = 1.0 + 1e-9, 1.5
    for _ in range(80):
        r = (lo + hi) / 2
        s = h0 * (r ** n - 1) / (r - 1)
        lo, hi = (r, hi) if s < depth else (lo, r)
    x = [0.0]
    h = h0
    for _ in range(n):
        x.append(x[-1] + h)
        h *= r
    return x


def _thomas(a, b, c, d):
    n = len(d)
    cp, dp = [0.0] * n, [0.0] * n
    cp[0], dp[0] = c[0] / b[0], d[0] / b[0]
    for i in range(1, n):
        m = b[i] - a[i] * cp[i - 1]
        cp[i] = c[i] / m if i < n - 1 else 0.0
        dp[i] = (d[i] - a[i] * dp[i - 1]) / m
    x = [0.0] * n
    x[-1] = dp[-1]
    for i in range(n - 2, -1, -1):
        x[i] = dp[i] - cp[i] * x[i + 1]
    return x


def _rho(psi: float, p: dict) -> tuple[float, float]:
    """charge density (C/cm^3) and d rho / d psi.

    MK43: the thermal voltage comes from the parameter block, not from the module constant. With the constant,
    a 400 K solve used 400 K's ni in a 300 K Poisson equation - a mixed state that disagreed with the
    closed-form Vt by 4.8 %. At 300 K kt == VT, so nothing at 300 K moves.
    """
    kt = KB * p.get("t_k", T_REF)
    ep = math.exp(-psi / kt) if psi > -80 * kt else math.exp(80)
    en = math.exp(psi / kt) if psi < 80 * kt else math.exp(80)
    rho = Q * (p["p0"] * ep - p["n0"] * en - p["na"])   # neutral bulk: p0 - n0 - Na = 0
    drho = Q * (-p["p0"] * ep - p["n0"] * en) / kt
    return rho, drho


def solve_profile(psis: float, p: dict, x: list[float], guess: list[float] | None = None) -> list[float]:
    """Newton solve of Poisson on the graded grid. psi(0)=psis, psi(end)=0."""
    n = len(x)
    psi = guess[:] if guess else [psis * math.exp(-xi / (0.3 * x[-1] / 8)) for xi in x]
    psi[0], psi[-1] = psis, 0.0
    for _ in range(200):
        a = [0.0] * n; b = [1.0] * n; c = [0.0] * n; d = [0.0] * n
        for i in range(1, n - 1):
            hl, hr = x[i] - x[i - 1], x[i + 1] - x[i]
            hc = 0.5 * (hl + hr)
            rho, drho = _rho(psi[i], p)
            # eps*[(psi_{i+1}-psi_i)/hr - (psi_i-psi_{i-1})/hl]/hc + rho = 0
            a[i] = EPS_SI / (hl * hc)
            c[i] = EPS_SI / (hr * hc)
            b[i] = -(EPS_SI / (hl * hc) + EPS_SI / (hr * hc)) + drho
            res = EPS_SI * ((psi[i + 1] - psi[i]) / hr - (psi[i] - psi[i - 1]) / hl) / hc + rho
            d[i] = -res
        dpsi = _thomas(a, b, c, d)
        step = max(abs(v) for v in dpsi)
        kt = KB * p.get("t_k", T_REF)          # MK43: same thermal voltage as _rho
        damp = 1.0 if step < 6 * kt else 6 * kt / step
        psi = [psi[i] + damp * dpsi[i] for i in range(n)]
        if step * damp < 1e-10:
            break
    else:
        raise RuntimeError("Poisson Newton did not converge")
    return psi


def surface_charge(psi: list[float], x: list[float]) -> float:
    """Qs (C/cm^2) from Gauss at the surface: Qs = -eps_si * E(0), E = -dpsi/dx.
    Uses a second-order one-sided difference."""
    h1, h2 = x[1] - x[0], x[2] - x[1]
    d0 = (-(2 * h1 + h2) / (h1 * (h1 + h2))) * psi[0] + ((h1 + h2) / (h1 * h2)) * psi[1] - (h1 / (h2 * (h1 + h2))) * psi[2]
    efield = -d0
    return -EPS_SI * efield


def integrated_charge(psi: list[float], p: dict, x: list[float]) -> float:
    """Trapezoid integral of rho over the Si (C/cm^2)."""
    tot = 0.0
    for i in range(len(x) - 1):
        r0, _ = _rho(psi[i], p); r1, _ = _rho(psi[i + 1], p)
        tot += 0.5 * (r0 + r1) * (x[i + 1] - x[i])
    return tot


# MK2: the solve is cached, because it is the expensive part and psis_view only selects which
# already-solved profile to display. Before MK2 every drag of the Device Lab profile slider
# re-solved the whole bias sweep (and public() re-ran the 480-cell grid-convergence solve on top).
@lru_cache(maxsize=8)
def _solve(na_cm3: float, tox_nm: float, gate: str, n_grid: int, t_k: float = 300.0) -> dict:
    p = params(na_cm3, tox_nm, gate, t_k=t_k)
    phif = p["phif"]
    x = _grid(p["na"], phif, n_grid)
    # MK2: the bias window starts at -0.8 V instead of -0.35 V. With a 0.5 nm oxide the old window
    # did not reach accumulation, so the "C/Cox -> 1 in accumulation" check failed at tox = 0.5 nm
    # even though the solver was right (C/Cox = 0.889 at -0.35 V). The check was bias-limited.
    lo, hi, step = -0.8, 2 * phif + 0.25, 0.01
    n_pts = int(round((hi - lo) / step)) + 1
    grid_psis = [lo + k * step for k in range(n_pts)]
    start = min(range(n_pts), key=lambda k: abs(grid_psis[k]))
    sol = {}
    guess = None
    for k in range(start, n_pts):
        guess = solve_profile(grid_psis[k], p, x, guess); sol[k] = guess
    guess = sol[start]
    for k in range(start - 1, -1, -1):
        guess = solve_profile(grid_psis[k], p, x, guess); sol[k] = guess
    qs = [surface_charge(sol[k], x) for k in range(n_pts)]
    vg = [p["vfb"] + grid_psis[k] - qs[k] / p["cox"] for k in range(n_pts)]
    cs = [0.0] * n_pts
    for k in range(n_pts):
        k0, k1 = max(0, k - 1), min(n_pts - 1, k + 1)
        cs[k] = -(qs[k1] - qs[k0]) / (grid_psis[k1] - grid_psis[k0])
    ctot = [p["cox"] * c / (p["cox"] + c) for c in cs]
    target = 2 * phif
    k = min(range(n_pts), key=lambda j: abs(grid_psis[j] - target))
    if grid_psis[k] > target:
        k -= 1
    f = (target - grid_psis[k]) / (grid_psis[k + 1] - grid_psis[k])
    vt_num = vg[k] + f * (vg[k + 1] - vg[k])
    vt_ana = p["vfb"] + 2 * phif + math.sqrt(2 * Q * EPS_SI * p["na"] * 2 * phif) / p["cox"]
    return {"p": p, "x": x, "grid": grid_psis, "sol": sol, "qs": qs, "vg": vg, "cs": cs, "ctot": ctot,
            "vt_num": vt_num, "vt_ana": vt_ana,
            "wdmax_nm": math.sqrt(4 * EPS_SI * phif / (Q * p["na"])) * 1e7}


def simulate(na_cm3: float, tox_nm: float, gate: str = "npoly", n_grid: int = 240,
             psis_view: float | None = None, t_k: float = 300.0) -> dict:
    r = _solve(float(na_cm3), float(tox_nm), gate, int(n_grid), float(t_k))
    p, grid, sol = r["p"], r["grid"], r["sol"]
    n_pts = len(grid)
    view = (2 * p["phif"]) if psis_view is None else psis_view
    kv = min(range(n_pts), key=lambda j: abs(grid[j] - view))
    return {
        "params": {**p, "phif": p["phif"], "wdmax_nm": r["wdmax_nm"]},
        "psis": list(grid),
        "vg": list(r["vg"]),
        "qs_uC_cm2": [q * 1e6 for q in r["qs"]],
        "c_over_cox": [c / p["cox"] for c in r["ctot"]],
        "vt_numeric": r["vt_num"], "vt_analytic": r["vt_ana"],
        "profile": {"psis": grid[kv], "x_nm": [xi * 1e7 for xi in r["x"]], "psi": sol[kv]},
        "_internal": {"p": p, "x": r["x"], "sol": sol, "psis_grid": grid, "qs": r["qs"], "cs": r["cs"]},
    }


def validity(na_cm3: float, tox_nm: float, gate: str = "npoly") -> dict:
    """Where this model is trustworthy, and a plain-language warning when the request is outside it.
    MK2: the API accepts Na down to 1e14, but at that doping the device is nearly intrinsic and the
    depletion approximation behind two of the checks stops holding. The checks still run and still
    fail - this just says why, instead of leaving a red row with no explanation."""
    warnings = []
    if na_cm3 < 1e15:
        warnings.append(
            "Na below 1e15 cm^-3: the device is close to intrinsic, so the depletion approximation used by "
            "the '|Qs| at psi_s = phiF' and 'C/Cox minimum' checks no longer describes it. A failing row here "
            "is the model reporting its own limit, not a solver failure.")
    return {"na_range_cm3": [1e15, 1e19], "tox_range_nm": [0.5, 20.0],
            "in_range": not warnings, "warnings": warnings}


def run_checks(res: dict) -> list[dict]:
    """The six checks from docs/TCAD_DIRECTION.md section 5."""
    p, x, sol, g, qs = (res["_internal"][k] for k in ("p", "x", "sol", "psis_grid", "qs"))
    phif = p["phif"]
    out = []
    def idx(v): return min(range(len(g)), key=lambda j: abs(g[j] - v))
    # 1 Gauss
    k = idx(phif)
    ic = integrated_charge(sol[k], p, x)
    out.append({"name": "Gauss: integral of rho = -eps*E(0)", "numeric": ic, "analytic": qs[k],
                "value": abs(ic - qs[k]) / abs(qs[k]), "limit": 0.02, "unit": "rel. error"})
    # 2 depletion approximation at psi_s = phiF
    ana = math.sqrt(2 * Q * EPS_SI * p["na"] * g[k])
    out.append({"name": "Depletion approx. |Qs| at psi_s = phiF", "numeric": abs(qs[k]), "analytic": ana,
                "value": abs(abs(qs[k]) - ana) / ana, "limit": 0.05, "unit": "rel. error"})
    # 3 depletion width at psi_s = 2 phiF (psi falls to 1 kT/q)
    k2 = idx(2 * phif); psi = sol[k2]
    w = next((x[i - 1] + (x[i] - x[i - 1]) * (psi[i - 1] - VT) / (psi[i - 1] - psi[i]) for i in range(1, len(x)) if psi[i] <= VT), x[-1])
    wa = math.sqrt(4 * EPS_SI * phif / (Q * p["na"]))
    out.append({"name": "Max depletion width (psi = kT/q edge)", "numeric": w * 1e7, "analytic": wa * 1e7,
                "value": abs(w - wa) / wa, "limit": 0.15, "unit": "rel. error (nm)"})
    # 4 Vt
    out.append({"name": "Threshold voltage vs analytic", "numeric": res["vt_numeric"], "analytic": res["vt_analytic"],
                "value": abs(res["vt_numeric"] - res["vt_analytic"]) / abs(res["vt_analytic"]), "limit": 0.05, "unit": "rel. error (V)"})
    # 5 C-V limits
    c = res["c_over_cox"]
    wd = math.sqrt(4 * EPS_SI * phif / (Q * p["na"]))
    cmin_ana = 1.0 / (1.0 + p["cox"] * wd / EPS_SI)
    cmin_num = min(c)
    out.append({"name": "C/Cox minimum vs depletion-theory minimum", "numeric": cmin_num, "analytic": cmin_ana,
                "value": abs(cmin_num - cmin_ana) / cmin_ana, "limit": 0.15, "unit": "rel. error"})
    out.append({"name": "C/Cox -> 1 in accumulation", "numeric": c[0], "analytic": 1.0,
                "value": abs(c[0] - 1.0), "limit": 0.1, "unit": "abs. error"})
    for o in out:
        o["pass"] = bool(o["value"] <= o["limit"])
    return out


def public(res: dict, with_checks: bool = True) -> dict:
    out = {k: v for k, v in res.items() if k != "_internal"}
    pr = res["params"]
    out["validity"] = validity(pr["na"], pr["tox_nm"], pr["gate"])
    if with_checks:
        checks = run_checks(res)
        gc = _grid_convergence_cached(pr["na"], pr["tox_nm"], pr["gate"])
        checks.append({"name": "Grid convergence: Vt, 240 vs 480 cells", "numeric": gc["vt_240"], "analytic": gc["vt_480"],
                       "value": gc["rel_change"], "limit": 0.005, "unit": "rel. change", "pass": bool(gc["rel_change"] <= 0.005)})
        out["checks"] = checks
    out["verification"] = "device-model"
    out["note"] = ("1D Poisson, Boltzmann statistics, no quantum effects, ni=1e10 cm^-3, 300 K. "
                   "Checked against closed-form theory; not calibrated to measurement.")
    return out


@lru_cache(maxsize=8)
def _grid_convergence_cached(na_cm3: float, tox_nm: float, gate: str) -> dict:
    """Cached: public() asks for this on every request and it costs two full 480-cell solves."""
    return grid_convergence(na_cm3, tox_nm, gate)


def grid_convergence(na_cm3: float, tox_nm: float, gate: str = "npoly") -> dict:
    a = simulate(na_cm3, tox_nm, gate, n_grid=240)["vt_numeric"]
    b = simulate(na_cm3, tox_nm, gate, n_grid=480)["vt_numeric"]
    return {"vt_240": a, "vt_480": b, "rel_change": abs(a - b) / abs(b)}


# ---------------------------------------------------------------- variability
def sigma_vt(na_cm3: float, tox_nm: float, w_nm: float, l_nm: float, gate: str = "npoly") -> dict:
    """Random-dopant-fluctuation sigma_Vt, Taur & Ning textbook form (analytic):
    sigma_Vt = (q tox / eps_ox) * sqrt(Na * Wdep / (3 W L))."""
    if w_nm <= 0 or l_nm <= 0:
        raise ValueError("W and L must be positive")
    p = params(na_cm3, tox_nm, gate)
    wdep = math.sqrt(4 * EPS_SI * p["phif"] / (Q * na_cm3))      # cm
    area = (w_nm * 1e-7) * (l_nm * 1e-7)                          # cm^2
    s = (Q * tox_nm * 1e-7 / EPS_OX) * math.sqrt(na_cm3 * wdep / (3 * area))
    return {"sigma_vt_V": s, "wdep_nm": wdep * 1e7}
