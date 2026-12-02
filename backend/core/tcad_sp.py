"""
backend/core/tcad_sp.py

Self-consistent Schrodinger-Poisson for the MOS inversion layer (docs/QUANTUM_DIRECTION.md).
Pure standard library. Effective-mass, hard-wall interface, electrons quantised,
holes classical. Educational solver, checked against analytic limits.
"""
from __future__ import annotations
import math
from functools import lru_cache

from backend.core import tcad_mos as M

HBAR = 1.054571817e-34
M0 = 9.1093837015e-31
HB2_M0 = HBAR ** 2 / M0 / M.Q * 1e18      # hbar^2/m0 in eV nm^2  (about 0.0762)
NC = 2.86e19                              # cm^-3 effective DOS, fixes Ec-EF consistently with n0
X_QM_NM = 40.0                            # quantum region depth (nm)
VALLEYS = [  # (name, degeneracy, m_z, m_2D-DOS) in units of m0
    ("Delta2", 2, 0.916, 0.190),
    ("Delta4", 4, 0.190, math.sqrt(0.916 * 0.190)),
]
N_SUB = 4


# ------------------------------------------------------------ eigen solver
def _tri(x_nm: list[float], V: list[float], m_z: float):
    """Symmetrised tridiagonal (diag d, offdiag e) for unknown nodes 1..n-2
    (phi = 0 at node 0 and node n-1). Returns d, e, hc."""
    c = HB2_M0 / (2.0 * m_z)
    n = len(x_nm)
    d, e, hc = [], [], []
    for i in range(1, n - 1):
        hl, hr = x_nm[i] - x_nm[i - 1], x_nm[i + 1] - x_nm[i]
        h = 0.5 * (hl + hr)
        hc.append(h)
        d.append(c * (1 / hl + 1 / hr) / h + V[i])
    for k in range(len(d) - 1):
        i = k + 1
        hh = x_nm[i + 1] - x_nm[i]
        e.append(-c / (hh * math.sqrt(hc[k] * hc[k + 1])))
    return d, e, hc


def _count_below(d, e, lam):
    cnt, q = 0, 1.0
    for i in range(len(d)):
        q = d[i] - lam - (e[i - 1] ** 2 / q if i > 0 else 0.0)
        if q == 0.0:
            q = 1e-300
        if q < 0:
            cnt += 1
    return cnt


def eigenpairs(x_nm: list[float], V: list[float], m_z: float, k: int):
    """Lowest k eigenpairs. Returns [(E_eV, u)] with u the nodal wavefunction
    (length len(x_nm), zero at both ends) normalised so sum(u^2 * hc) = 1."""
    d, e, hc = _tri(x_nm, V, m_z)
    n = len(d)
    k = min(k, n)
    lo = min(d[i] - (abs(e[i - 1]) if i > 0 else 0) - (abs(e[i]) if i < n - 1 else 0) for i in range(n))
    hi = max(d[i] + (abs(e[i - 1]) if i > 0 else 0) + (abs(e[i]) if i < n - 1 else 0) for i in range(n))
    out = []
    for j in range(k):
        a, b = lo, hi
        for _ in range(60):
            mid = 0.5 * (a + b)
            if _count_below(d, e, mid) > j:
                b = mid
            else:
                a = mid
            if b - a < 1e-9:
                break
        lam = 0.5 * (a + b)
        # inverse iteration on the symmetrised problem
        shift = lam + 1e-7 * max(1.0, abs(lam))
        y = [1.0 + 0.1 * math.sin(7 * i + j) for i in range(n)]
        for _ in range(4):
            aa = [0.0] + e[:]            # sub-diagonal
            bb = [d[i] - shift for i in range(n)]
            cc = e[:] + [0.0]
            y = M._thomas(aa, bb, cc, y)
            nrm = math.sqrt(sum(v * v for v in y)) or 1.0
            y = [v / nrm for v in y]
        u = [0.0] + [y[i] / math.sqrt(hc[i]) for i in range(n)] + [0.0]   # back-transform; sum(u^2 hc)=sum(y^2)=1
        out.append((lam, u, hc))
    return [(E, u) for E, u, _ in out], hc


def density_from_states(x_nm, V, p, ef_rel_eV=0.0):
    """Quantum electron density per node (cm^-3), subband list, sheet density (cm^-2).
    V is the conduction-band edge relative to EF (eV) at each node."""
    n_nodes = len(x_nm)
    n_cm3 = [0.0] * n_nodes
    subs, ns_tot = [], 0.0
    kt = M.VT
    for name, g, mz, md in VALLEYS:
        pairs, hc = eigenpairs(x_nm, V, mz, N_SUB)
        pref = g * md * (M.KB * M.T) / (math.pi * HB2_M0)            # nm^-2, since m0 kT/(pi hbar^2) = kT/(pi*HB2_M0)
        for idx, (E, u) in enumerate(pairs):
            arg = (ef_rel_eV - E) / kt
            occ = math.log1p(math.exp(arg)) if arg < 50 else arg
            n2d_nm2 = pref * occ
            n2d_cm2 = n2d_nm2 * 1e14
            for i in range(1, n_nodes - 1):
                # |u|^2 is per nm; convert to per cm: *1e7. n(x)[cm^-3] = n2D[cm^-2] * |u|^2[cm^-1]
                n_cm3[i] += n2d_cm2 * (u[i] * u[i]) * 1e7
            subs.append({"valley": name, "index": idx + 1, "E_meV": E * 1e3, "n2d_cm2": n2d_cm2})
            ns_tot += n2d_cm2
    return n_cm3, subs, ns_tot


# ------------------------------------------------------------ Poisson with quantum electrons
def _poisson_pc(psis, p, x, psi_old, nq):
    n = len(x)
    psi = psi_old[:]
    psi[0], psi[-1] = psis, 0.0
    nqn = len(nq)
    for _ in range(100):
        a = [0.0] * n; b = [1.0] * n; c = [0.0] * n; d = [0.0] * n
        for i in range(1, n - 1):
            hl, hr = x[i] - x[i - 1], x[i + 1] - x[i]
            hc = 0.5 * (hl + hr)
            ep = math.exp(-psi[i] / M.VT)
            rho = p["p0"] * ep - p["na"]
            drho = -p["p0"] * ep / M.VT
            if i < nqn and nq[i] > 0.0:
                f = math.exp(min(60.0, (psi[i] - psi_old[i]) / M.VT))
                rho -= nq[i] * f
                drho -= nq[i] * f / M.VT
            rho *= M.Q; drho *= M.Q
            a[i] = M.EPS_SI / (hl * hc); c[i] = M.EPS_SI / (hr * hc)
            b[i] = -(a[i] + c[i]) + drho
            d[i] = -(M.EPS_SI * ((psi[i + 1] - psi[i]) / hr - (psi[i] - psi[i - 1]) / hl) / hc + rho)
        dpsi = M._thomas(a, b, c, d)
        step = max(abs(v) for v in dpsi)
        damp = 1.0 if step < 6 * M.VT else 6 * M.VT / step
        psi = [psi[i] + damp * dpsi[i] for i in range(n)]
        if step * damp < 1e-10:
            break
    return psi


def _rho_total(psi, p, nq_full):
    return [M.Q * (p["p0"] * math.exp(-psi[i] / M.VT) - nq_full[i] - p["na"]) for i in range(len(psi))]


def _solve_point(psis, p, x, x_nm, nqn, psi_start, ecb_ef, tol=1e-6, max_iter=60):
    psi = psi_start[:]
    psi[0] = psis
    last = None
    for it in range(max_iter):
        V = [ecb_ef - psi[i] for i in range(nqn)]
        n_cm3, subs, ns = density_from_states(x_nm[:nqn], V, p)
        new = _poisson_pc(psis, p, x, psi, n_cm3)
        resid = max(abs(new[i] - psi[i]) for i in range(len(psi)))
        psi = new
        last = (n_cm3, subs, ns)
        if resid < tol:
            return psi, last, it + 1, resid
    return psi, last, max_iter, resid


def _centroid_nm(x_nm, n):
    tot = sum(n[i] * (x_nm[i + 1] - x_nm[i]) for i in range(len(n) - 1)) or 1.0
    return sum(0.5 * (n[i] * x_nm[i] + n[i + 1] * x_nm[i + 1]) * (x_nm[i + 1] - x_nm[i]) for i in range(len(n) - 1)) / tot


@lru_cache(maxsize=4)   # MK2: each entry holds a full classical + quantum solve; 16 was a memory risk
def _run(na_cm3: float, tox_nm: float, gate: str):
    cl = M.simulate(na_cm3, tox_nm, gate)
    I = cl["_internal"]; p = I["p"]; x = I["x"]; g = I["psis_grid"]; sol = I["sol"]
    phif = p["phif"]
    x_nm = [xi * 1e7 for xi in x]
    nqn = max(24, sum(1 for v in x_nm if v <= X_QM_NM))
    ecb_ef = M.VT * math.log(NC / p["n0"])          # eV, Ec_bulk - EF
    n_pts = len(g)
    k0 = min(range(n_pts), key=lambda j: abs(g[j] - phif))
    qs = list(I["qs"])
    ns_q = [0.0] * n_pts
    ns_c = [0.0] * n_pts
    for k in range(n_pts):  # classical sheet density of electrons
        prof = sol[k]
        ns_c[k] = sum(0.5 * (p["n0"] * math.exp(prof[i] / M.VT) + p["n0"] * math.exp(prof[i + 1] / M.VT)) * (x[i + 1] - x[i])
                      for i in range(nqn - 1))
    iters, resids = [], []
    extra = {}
    guess = sol[k0]
    solq = {}
    for k in range(k0, n_pts):
        psi, (n_cm3, subs, ns), it, resid = _solve_point(g[k], p, x, x_nm, nqn, guess, ecb_ef)
        guess = psi; solq[k] = psi
        qs[k] = M.surface_charge(psi, x)
        ns_q[k] = ns
        iters.append(it); resids.append(resid)
        extra[k] = (n_cm3, subs, psi)
    vg_c = list(cl["vg"])
    vg_q = [p["vfb"] + g[k] - qs[k] / p["cox"] for k in range(n_pts)]
    for k in range(k0):
        vg_q[k] = vg_c[k]
    cs = [0.0] * n_pts
    for k in range(n_pts):
        k_a, k_b = max(0, k - 1), min(n_pts - 1, k + 1)
        cs[k] = -(qs[k_b] - qs[k_a]) / (g[k_b] - g[k_a])
    c_q = [p["cox"] * c / (p["cox"] + c) / p["cox"] for c in cs]
    return {"cl": cl, "p": p, "x": x, "x_nm": x_nm, "nqn": nqn, "g": g, "k0": k0, "qs_q": qs,
            "vg_q": vg_q, "vg_c": vg_c, "c_q": c_q, "c_c": cl["c_over_cox"], "ns_q": ns_q, "ns_c": ns_c,
            "extra": extra, "iters": iters, "resids": resids, "solq": solq, "sol_c": sol}


# ------------------------------------------------------------ self-tests of the eigen solver
@lru_cache(maxsize=1)
def _selftests_cached() -> tuple:
    return tuple(selftests_uncached())


def selftests() -> list[dict]:
    """The eigensolver checks. Cached (MK2): these are two eigen-solves on 400- and 1500-node grids and
    were being redone inside every /api/tcad/quantum call. Returned as fresh dicts so a caller can
    annotate them without touching the cache."""
    return [dict(o) for o in _selftests_cached()]


def selftests_uncached() -> list[dict]:
    out = []
    # infinite square well: L = 5 nm, uniform grid, V = 0
    L, n = 5.0, 400
    xs = [L * i / n for i in range(n + 1)]
    pairs, _ = eigenpairs(xs, [0.0] * (n + 1), 1.0, 3)
    for j, (E, _) in enumerate(pairs):
        ana = HB2_M0 / 2 * (math.pi * (j + 1) / L) ** 2
        out.append({"name": f"Eigensolver vs infinite well, n={j+1}", "numeric": E, "analytic": ana,
                    "value": abs(E - ana) / ana, "limit": 0.005, "unit": "rel. error (eV)"})
    # triangular well: V = F x, hard wall at 0, far wall at 30 nm
    F = 0.4                       # eV/nm  (= 4 MV/cm)
    n = 1500; xs = [30.0 * i / n for i in range(n + 1)]
    pairs, _ = eigenpairs(xs, [F * v for v in xs], 1.0, 3)
    for j, (E, _) in enumerate(pairs):
        a = (2.33811, 4.08795, 5.52056)[j]
        ana = (HB2_M0 / 2) ** (1 / 3) * F ** (2 / 3) * a
        out.append({"name": f"Eigensolver vs triangular well (Airy zero), n={j+1}", "numeric": E, "analytic": ana,
                    "value": abs(E - ana) / ana, "limit": 0.01, "unit": "rel. error (eV)"})
    for o in out:
        o["pass"] = bool(o["value"] <= o["limit"])
    return out


def _interp_vg_at(ns_target, ns, vg, k0):
    for k in range(k0, len(ns) - 1):
        if ns[k] <= ns_target <= ns[k + 1] and ns[k] > 0:
            f = (math.log(ns_target) - math.log(ns[k])) / (math.log(ns[k + 1]) - math.log(ns[k]))
            return vg[k] + f * (vg[k + 1] - vg[k])
    return None


def _validity(na_cm3: float) -> dict:
    """Where the quantum comparison means something (MK2). At Na = 1e14 the depletion width is over
    300 nm and the classical centroid is already far from the interface, so the 'quantum centroid is
    further out' trend check compares two numbers that are both ~16 nm. The check stays visible; this
    says why it can fail at the low-doping end of the allowed range."""
    warnings = []
    if na_cm3 < 1e15:
        warnings.append(
            "Na below 1e15 cm^-3: the depletion width exceeds 300 nm, so the classical and quantum centroids "
            "are both far from the interface and the 'centroid further out' trend check is not meaningful. "
            "The quantum solve itself still converges.")
    return {"na_range_cm3": [1e15, 1e19], "in_range": not warnings, "warnings": warnings}


def simulate(na_cm3: float, tox_nm: float, gate: str = "npoly", psis_view: float | None = None) -> dict:
    r = _run(float(na_cm3), float(tox_nm), gate)
    p, g, k0 = r["p"], r["g"], r["k0"]
    phif = p["phif"]
    n_pts = len(g)
    kt = min(range(n_pts), key=lambda j: abs(g[j] - 2 * phif))
    ns_th = r["ns_c"][kt]
    vg_q_th = _interp_vg_at(ns_th, r["ns_q"], r["vg_q"], k0)
    vt_c = r["cl"]["vt_numeric"]
    dvt = (vg_q_th - r["vg_c"][kt]) if vg_q_th is not None else None
    view = min(max(psis_view if psis_view is not None else 2 * phif + 0.1, g[k0]), g[-1])
    kv = min(range(k0, n_pts), key=lambda j: abs(g[j] - view))
    n_cm3, subs, psi_q = r["extra"][kv]
    x_nm, nqn = r["x_nm"], r["nqn"]
    n_cl = [p["n0"] * math.exp(r["sol_c"][kv][i] / M.VT) for i in range(nqn)]
    kS = n_pts - 1   # strongest inversion point
    # --- checks
    checks = selftests()
    checks.append({"name": "Self-consistency converged at every quantum bias point", "numeric": max(r["resids"]),
                   "analytic": 1e-6, "value": max(r["resids"]), "limit": 1e-6, "unit": "max residual (V)",
                   "pass": bool(max(r["resids"]) < 1e-6)})
    nq_full = list(r["extra"][kS][0]) + [0.0] * (len(r["x"]) - nqn)
    rho = _rho_total(r["extra"][kS][2], p, nq_full)
    ic = sum(0.5 * (rho[i] + rho[i + 1]) * (r["x"][i + 1] - r["x"][i]) for i in range(len(rho) - 1))
    checks.append({"name": "Gauss at strongest inversion: integral of rho = surface-field charge", "numeric": ic,
                   "analytic": r["qs_q"][kS], "value": abs(ic - r["qs_q"][kS]) / abs(r["qs_q"][kS]), "limit": 0.02,
                   "unit": "rel. error", "pass": bool(abs(ic - r["qs_q"][kS]) / abs(r["qs_q"][kS]) <= 0.02)})
    n_int = sum(0.5 * (n_cm3[i] + n_cm3[i + 1]) * (r["x"][i + 1] - r["x"][i]) for i in range(nqn - 1))
    ns_sub = sum(s["n2d_cm2"] for s in subs)
    checks.append({"name": "Wavefunction normalisation: integral of n_q = sum of subband sheet densities", "numeric": n_int,
                   "analytic": ns_sub, "value": abs(n_int - ns_sub) / ns_sub, "limit": 0.01, "unit": "rel. error",
                   "pass": bool(abs(n_int - ns_sub) / ns_sub <= 0.01)})
    c_cl_s, c_q_s = r["c_c"][kS], r["c_q"][kS]
    cen_q, cen_c = _centroid_nm(x_nm[:nqn], n_cm3), _centroid_nm(x_nm[:nqn], n_cl)
    for name, ok, num, ref in [
        ("Trend: Vt shift is positive (quantum Vt above classical)", dvt is not None and dvt > 0, dvt, 0.0),
        ("Trend: inversion capacitance below classical at strong inversion", c_q_s < c_cl_s, c_q_s, c_cl_s),
        ("Trend: electron centroid further from the interface than classical", cen_q > cen_c, cen_q, cen_c)]:
        checks.append({"name": name, "numeric": num, "analytic": ref, "value": 0.0 if ok else 1.0, "limit": 0.5,
                       "unit": "qualitative", "pass": bool(ok)})
    return {
        "params": {**{k: p[k] for k in ("na", "tox_nm", "gate", "phif", "vfb")}},
        "psis": g, "vg_classical": r["vg_c"], "vg_quantum": r["vg_q"],
        "c_classical": r["c_c"], "c_quantum": r["c_q"],
        "ninv_classical_cm2": r["ns_c"], "ninv_quantum_cm2": r["ns_q"],
        "vt_classical": vt_c, "delta_vt_V": dvt, "threshold_ninv_cm2": ns_th,
        "profile": {"psis": g[kv], "x_nm": x_nm[:nqn], "n_quantum": n_cm3, "n_classical": n_cl,
                    "centroid_quantum_nm": cen_q, "centroid_classical_nm": cen_c, "subbands": subs},
        "validity": _validity(p["na"]),
        "sp_iterations": {"max": max(r["iters"]), "mean": sum(r["iters"]) / len(r["iters"])},
        "checks": checks, "verification": "device-model",
        "note": ("Effective-mass Schrodinger-Poisson, electrons quantised (Delta2/Delta4, 4 subbands each), hard-wall interface, "
                 "holes classical, no non-parabolicity, 300 K. Checked against analytic well limits; not calibrated to measurement."),
    }
