"""
backend/core/calibrate.py

Fit the classical MOS model (tcad_mos) to a C-V table the user supplies: free parameters are
log10(Na), tox and a gate-voltage offset dv (flatband shift: work-function error and fixed charge lumped
together). Bounded Nelder-Mead from several starts, then a Gauss-Newton estimate of the parameter spread.

This is a FITTING TOOL. No measured data ships with AttoSpike, so nothing here is calibrated until the user
supplies data. The result is only as good as the data and the physics behind the model (Boltzmann statistics,
quasi-static, no fixed-charge distribution, no polysilicon depletion, no quantum effects).
"""
from __future__ import annotations
import math
import csv
import io

from backend.core import tcad_mos as M

MAX_ROWS = 2000
BOUNDS = {"log_na": (15.0, 18.7), "tox_nm": (0.8, 12.0), "dv": (-1.0, 1.0)}
N_GRID_FIT = 100
MAX_EVALS = 140


def parse_table(text: str) -> tuple[list[float], list[float]]:
    """Two numeric columns: gate voltage (V), capacitance. Header line optional. Comma, semicolon, tab or space."""
    if len(text) > 400_000:
        raise ValueError("table too large (limit 400 kB)")
    vg, c = [], []
    for line in io.StringIO(text):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # MK50: a spreadsheet exported under an EU/Indian locale writes `;` separators and `,` decimals -
        # "0,2;1,2e-9". That used to fail with "gate voltages must be distinct", which tells the user nothing.
        # A semicolon-separated line whose fields contain commas is unambiguous, so it is read as decimal-comma.
        fields = line.split(";")
        if len(fields) >= 2 and any("," in f for f in fields):
            fields = [f.replace(",", ".") for f in fields]
            parts = [p.strip() for p in fields if p.strip() != ""]
        else:
            parts = [p for p in next(csv.reader([line.replace(";", ",").replace("\t", ",").replace(" ", ",")])) if p != ""]
        try:
            a, b = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            if not vg:
                continue          # header row
            raise ValueError(f"cannot read line: {line[:60]!r}")
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError("non-finite value in table")
        vg.append(a); c.append(b)
        if len(vg) > MAX_ROWS:
            raise ValueError(f"too many rows (limit {MAX_ROWS})")
    if len(vg) < 8:
        raise ValueError("need at least 8 data points")
    if len(set(vg)) < len(vg):
        raise ValueError("gate voltages must be distinct")
    if any(x < 0 for x in c):
        # MK17 (review F8): the check used to live in fit() only, so any other consumer of the parser
        # inherited the gap. A negative capacitance or current is not physical.
        raise ValueError("negative value in the table: capacitance and drain current must be non-negative")
    return vg, c


def _model_curve(log_na: float, tox: float, gate: str, n_grid: int):
    r = M.simulate(10 ** log_na, tox, gate, n_grid=n_grid)
    pairs = sorted(zip(r["vg"], r["c_over_cox"]))
    return [p[0] for p in pairs], [p[1] for p in pairs], r["params"]["cox"]


def _interp(xs, ys, x):
    if x < xs[0] or x > xs[-1]:
        return None
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x: lo = mid
        else: hi = mid
    t = (x - xs[lo]) / (xs[hi] - xs[lo]) if xs[hi] != xs[lo] else 0.0
    return ys[lo] + t * (ys[hi] - ys[lo])


def _predict(theta, vg, gate, units, n_grid):
    log_na, tox, dv = theta
    xs, ys, cox = _model_curve(log_na, tox, gate, n_grid)
    scale = cox * 1e6 if units == "uF_cm2" else 1.0
    out = []
    for v in vg:
        y = _interp(xs, ys, v - dv)
        out.append(None if y is None else y * scale)
    return out


def _loss(theta, vg, c, gate, units, n_grid):
    pred = _predict(theta, vg, gate, units, n_grid)
    cmax = max(abs(x) for x in c)
    used = [(p, d) for p, d in zip(pred, c) if p is not None]
    if len(used) < 0.5 * len(c):
        return 1e3 + (len(c) - len(used)), len(used)
    rss = sum(((p - d) / cmax) ** 2 for p, d in used)
    # points the model cannot reach are penalised so the fit cannot hide them by shifting dv
    rss += (len(c) - len(used)) * 0.25
    return math.sqrt(rss / len(c)), len(used)


def _clip(theta):
    keys = ("log_na", "tox_nm", "dv")
    return [min(max(t, BOUNDS[k][0]), BOUNDS[k][1]) for t, k in zip(theta, keys)]


def _nelder_mead(f, x0, step, max_evals):
    n = len(x0)
    pts = [x0[:]] + [[x0[j] + (step[j] if j == i else 0.0) for j in range(n)] for i in range(n)]
    vals = [f(p) for p in pts]
    evals = len(pts)
    while evals < max_evals:
        order = sorted(range(n + 1), key=lambda i: vals[i])
        pts = [pts[i] for i in order]; vals = [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) < 1e-7:
            break
        cen = [sum(p[j] for p in pts[:-1]) / n for j in range(n)]
        def at(t): return [cen[j] + t * (pts[-1][j] - cen[j]) for j in range(n)]
        xr = at(-1.0); fr = f(xr); evals += 1
        if fr < vals[0]:
            xe = at(-2.0); fe = f(xe); evals += 1
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = at(0.5 if fr >= vals[-1] else -0.5); fc = f(xc); evals += 1
            if fc < min(fr, vals[-1]):
                pts[-1], vals[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    pts[i] = [pts[0][j] + 0.5 * (pts[i][j] - pts[0][j]) for j in range(n)]
                    vals[i] = f(pts[i]); evals += 1
    i = min(range(n + 1), key=lambda k: vals[k])
    return pts[i], vals[i], evals


def _inv3(a):
    d = (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1]) - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
         + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    if abs(d) < 1e-300:
        return None
    c = [[a[1][1] * a[2][2] - a[1][2] * a[2][1], a[0][2] * a[2][1] - a[0][1] * a[2][2], a[0][1] * a[1][2] - a[0][2] * a[1][1]],
         [a[1][2] * a[2][0] - a[1][0] * a[2][2], a[0][0] * a[2][2] - a[0][2] * a[2][0], a[0][2] * a[1][0] - a[0][0] * a[1][2]],
         [a[1][0] * a[2][1] - a[1][1] * a[2][0], a[0][1] * a[2][0] - a[0][0] * a[2][1], a[0][0] * a[1][1] - a[0][1] * a[1][0]]]
    return [[c[i][j] / d for j in range(3)] for i in range(3)]


def _spread(theta, vg, c, gate, units, rms):
    """Gauss-Newton standard errors from a finite-difference Jacobian of the relative residuals."""
    cmax = max(abs(x) for x in c)
    base = _predict(theta, vg, gate, units, N_GRID_FIT)
    idx = [i for i, p in enumerate(base) if p is not None]
    steps = [0.02, 0.02, 0.005]
    cols = []
    for k in range(3):
        t = list(theta); t[k] += steps[k]
        pr = _predict(t, vg, gate, units, N_GRID_FIT)
        if any(pr[i] is None for i in idx):
            return None
        cols.append([(pr[i] - base[i]) / cmax / steps[k] for i in idx])
    jtj = [[sum(cols[a][i] * cols[b][i] for i in range(len(idx))) for b in range(3)] for a in range(3)]
    inv = _inv3(jtj)
    if inv is None or any(inv[i][i] < 0 for i in range(3)):
        return None
    sigma2 = (rms ** 2) * len(c) / max(1, len(idx) - 3)
    return [math.sqrt(inv[i][i] * sigma2) for i in range(3)]


def fit(text: str, units: str = "uF_cm2", gate: str = "npoly") -> dict:
    if units not in ("uF_cm2", "c_over_cox"):
        raise ValueError("units must be 'uF_cm2' or 'c_over_cox'")
    if gate not in ("npoly", "midgap"):
        raise ValueError("gate must be 'npoly' or 'midgap'")
    vg, c = parse_table(text)
    if any(x < 0 for x in c):
        raise ValueError("capacitance values must be non-negative")
    f = lambda th: _loss(_clip(th), vg, c, gate, units, N_GRID_FIT)[0] + 0.5 * sum(
        max(0.0, BOUNDS[k][0] - t, t - BOUNDS[k][1]) for t, k in zip(th, ("log_na", "tox_nm", "dv")))
    # MK14: the starts are always all run, with the budget split between them. MK13 exited after the first
    # start whose loss fell below 0.02, which with noisy data accepted a mediocre local minimum: the recovery
    # study measured a 1 %-noise residual of 0.079 against 0.038 at 5 % noise, i.e. the noisier table got the
    # better fit. Splitting the same total budget removes the bias without tripling the cost.
    starts = [[16.5, 2.0, 0.0], [17.5, 4.0, 0.2], [17.0, 1.2, -0.2]]
    per_start = max(40, MAX_EVALS // len(starts))
    best = None; total = 0
    for s in starts:
        th, val, ev = _nelder_mead(f, s, [0.4, 0.5, 0.1], per_start)
        total += ev
        if best is None or val < best[1]:
            best = (th, val)
    # Polish from the best point, with a step small enough that it refines rather than explores, and accept
    # it only if the loss improves by a real margin. Splitting the budget between starts costs exactness on
    # clean data and this buys it back. Without the margin the polish could slide along the Na/dv ridge for a
    # negligible gain in loss and a worse answer in Na - the recovery study caught that.
    th, val, ev = _nelder_mead(f, best[0], [0.005, 0.005, 0.001], max(30, MAX_EVALS // 4))
    total += ev
    if val < best[1] * (1.0 - 1e-3):
        best = (th, val)
    theta = _clip(best[0])
    rms, used = _loss(theta, vg, c, gate, units, 240)
    se = _spread(theta, vg, c, gate, units, rms)
    keys = ("log_na", "tox_nm", "dv")
    hits = [k for t, k in zip(theta, keys) if min(t - BOUNDS[k][0], BOUNDS[k][1] - t) < 1e-3 * (BOUNDS[k][1] - BOUNDS[k][0])]
    warnings = []
    if hits:
        warnings.append(f"parameter(s) at their bound: {', '.join(hits)}. The model may not describe this device.")
    if used < len(vg):
        warnings.append(f"{len(vg) - used} of {len(vg)} points lie outside the voltage range the model can reach.")
    if se is None:
        warnings.append("parameter spread could not be estimated (parameters not separately identifiable from this data).")
    if units == "c_over_cox":
        warnings.append("with C/Cox only, oxide thickness is identified weakly (through the voltage scale alone).")
    if rms > 0.05:
        warnings.append(f"residual {rms:.3f} (relative to the largest C) is large: the physics in the model probably "
                        "differs from the device (fixed charge, polysilicon depletion, quantum effects, frequency).")
    pred = _predict(theta, vg, gate, units, 240)
    return {
        "params": {"na_cm3": 10 ** theta[0], "log10_na": theta[0], "tox_nm": theta[1], "dv_V": theta[2]},
        "std_err": None if se is None else {"log10_na": se[0], "tox_nm": se[1], "dv_V": se[2]},
        "rms_rel": rms, "points": len(vg), "points_used": used, "bounds": BOUNDS, "bound_hits": hits,
        "evaluations": total, "units": units, "gate": gate, "warnings": warnings,
        "data": {"vg": vg, "c": c}, "fit": {"vg": vg, "c": pred},
        "verification": "device-model",
        "note": "Least-squares fit of the classical 1D MOS model to the supplied table. Not a calibration unless the data are "
                "measurements of the device in question; no measured data ships with AttoSpike.",
    }


# ---------------------------------------------------------------- MK13: recovery study
def synthetic_table(na_cm3: float, tox_nm: float, dv_v: float, gate: str = "npoly",
                    v_lo: float = -2.0, v_hi: float = 1.5, n: int = 40, noise_pct: float = 0.0,
                    seed: int = 0) -> str:
    """A C-V table generated by the same model at KNOWN parameters, optionally with noise.

    This is ground truth for testing the fitter, not a device measurement: it says nothing about whether
    the physics is right, only whether the optimiser can find the parameters that generated the data.
    """
    import random
    rng = random.Random(seed)
    lines = ["vg,c"]
    skipped = 0
    for i in range(n):
        vg = v_lo + (v_hi - v_lo) * i / (n - 1)
        c = _predict([math.log10(na_cm3), tox_nm, dv_v], [vg], gate, "uF_cm2", N_GRID_FIT)[0]
        if c is None:
            # MK55: the model cannot reach some biases - a thin oxide's accumulation edge falls outside the
            # evaluated window. `_loss` already copes with unreachable points; this generator formatted them and
            # died with a TypeError naming neither the cause nor the cure. Thin oxides are the COMMON case for a
            # modern device, so this was not an edge case.
            skipped += 1
            continue
        if noise_pct > 0:
            c *= 1.0 + rng.gauss(0.0, noise_pct / 100.0)
        lines.append(f"{vg:.4f},{c:.9f}")
    if len(lines) - 1 < 8:
        raise ValueError(f"only {len(lines) - 1} of {n} points are reachable at tox = {tox_nm} nm "
                         f"(the model's window ends before {v_hi} V); use a narrower voltage range")
    if skipped:
        lines.insert(0, f"# {skipped} of {n} points skipped: the model cannot reach them at tox = {tox_nm} nm")
    return "\n".join(lines) + "\n"


def recover(na_cm3: float = 1e17, tox_nm: float = 2.0, dv_v: float = 0.0, noise_pct: float = 0.0,
            seed: int = 0, gate: str = "npoly", units: str = "uF_cm2") -> dict:
    """Fit a synthetic table generated at known parameters and report how close it lands."""
    text = synthetic_table(na_cm3, tox_nm, dv_v, gate, noise_pct=noise_pct, seed=seed)
    res = fit(text, units=units, gate=gate)
    got = res["params"]
    d_na = got["log10_na"] - math.log10(na_cm3)
    d_tox = (got["tox_nm"] - tox_nm) / tox_nm
    d_dv = got["dv_V"] - dv_v
    se = res["std_err"] or {}
    # does the fitter's own uncertainty cover the error it actually made? 1 = yes
    covered = {
        "log10_na": bool(se.get("log10_na") is not None and abs(d_na) <= 3.0 * se["log10_na"] + 1e-6),
        "tox_nm": bool(se.get("tox_nm") is not None and abs(got["tox_nm"] - tox_nm) <= 3.0 * se["tox_nm"] + 1e-6),
        "dv_V": bool(se.get("dv_V") is not None and abs(d_dv) <= 3.0 * se["dv_V"] + 1e-6),
    }
    return {"truth": {"na_cm3": na_cm3, "tox_nm": tox_nm, "dv_v": dv_v},
            "fitted": {"na_cm3": got["na_cm3"], "tox_nm": got["tox_nm"], "dv_V": got["dv_V"]},
            "error": {"log10_na_dex": d_na, "tox_rel": d_tox, "dv_V": d_dv},
            "std_err": res["std_err"], "covered_by_3sigma": covered,
            "rms_rel": res["rms_rel"], "noise_pct": noise_pct, "seed": seed,
            "warnings": res["warnings"], "evaluations": res["evaluations"]}


def recovery_study(noise_levels=(0.0, 1.0, 5.0), seeds=(1,), oxides=(2.0,), **kw) -> dict:
    """How well does the fitter recover known parameters as the data get noisier, and at which oxide?

    Sized to the cost: one fit takes about 35-50 s (119 evaluations of a 100-point solve each), so the default
    study is three fits. Widen the levels deliberately, not by accident.

    MK56: the oxide is now an axis, defaulting to the single value the study always used. Every recovery run in
    this project before MK56 was at 2.0 nm, which is exactly why a generator that could not produce a table
    below 1.9 nm went unnoticed for fifty releases - the thin end was never measured.
    """
    rows = []
    for nl in noise_levels:
        runs = [recover(noise_pct=nl, seed=s, tox_nm=tox, **kw) for tox in oxides for s in seeds]
        rows.append({
            "noise_pct": nl,
            "oxides_nm": list(oxides),
            "max_abs_dex": max(abs(r["error"]["log10_na_dex"]) for r in runs),
            "max_abs_tox_rel": max(abs(r["error"]["tox_rel"]) for r in runs),
            "max_abs_dv": max(abs(r["error"]["dv_V"]) for r in runs),
            "rms_rel": sum(r["rms_rel"] for r in runs) / len(runs),
            "covered": sum(1 for r in runs for v in r["covered_by_3sigma"].values() if v) / (3 * len(runs)),
            "seconds": None,
        })
    return {"rows": rows, "seeds": list(seeds), "params": kw}


def _four_fits(**kw) -> dict:
    """The four fits the checks and the study share. One fit is ~35 s, so this is the whole budget."""
    return {"r0": recover(noise_pct=0.0, seed=1, **kw),
            "r1": recover(na_cm3=5e17, tox_nm=3.5, dv_v=0.15, noise_pct=0.0, seed=2, **kw),
            "r2": recover(noise_pct=1.0, seed=3, **kw),
            "r3": recover(noise_pct=5.0, seed=3, **kw)}


def run_checks(**kw) -> list[dict]:
    """The six checks of docs/CALIBRATION_RECOVERY.md section 4.

    Four fits, about two and a half minutes: the fitter is the expensive part, and the study is sized to
    that rather than pretending otherwise.
    """
    f = _four_fits(**kw)
    return _checks_from(f)


def _checks_from(f: dict) -> list[dict]:
    out = []
    r0 = f["r0"]

    # 1 exact recovery with no noise
    e1 = abs(r0["error"]["log10_na_dex"])
    out.append({"name": "Noiseless recovery: log10(Na) within 0.01 dex", "numeric": r0["fitted"]["na_cm3"],
                "analytic": r0["truth"]["na_cm3"], "value": e1, "limit": 0.01, "unit": "dex",
                "pass": bool(e1 <= 0.01)})

    # 2 exact recovery: tox
    e2 = abs(r0["error"]["tox_rel"])
    out.append({"name": "Noiseless recovery: tox within 2 %", "numeric": r0["fitted"]["tox_nm"],
                "analytic": r0["truth"]["tox_nm"], "value": e2, "limit": 0.02, "unit": "rel. error",
                "pass": bool(e2 <= 0.02)})

    # 3 a different device is recovered too (not tuned to one stack)
    r1 = f["r1"]
    e3 = max(abs(r1["error"]["log10_na_dex"]), abs(r1["error"]["tox_rel"]) * 10)
    out.append({"name": "Noiseless recovery on a different stack (Na 5e17, tox 3.5 nm)",
                "numeric": r1["fitted"]["na_cm3"], "analytic": r1["truth"]["na_cm3"], "value": e3,
                "limit": 0.02, "unit": "worst of dex / 10x rel", "pass": bool(e3 <= 0.02)})

    # 4 at 1 % noise the parameters are still recovered inside a stated band
    r2 = f["r2"]
    e4 = max(abs(r2["error"]["log10_na_dex"]), abs(r2["error"]["tox_rel"]) * 10)
    out.append({"name": "1 % noise: recovered within 0.15 dex and 15 % in tox", "numeric": r2["fitted"]["na_cm3"],
                "analytic": r2["truth"]["na_cm3"], "value": e4, "limit": 0.15, "unit": "worst of dex / 10x rel",
                "pass": bool(e4 <= 0.15)})

    # 5 the same bound holds at 5 % noise. NOT a monotonicity claim: with one seed per level the errors
    # were 0.076 dex at 1 % and 0.070 dex at 5 %, i.e. the noisier table happened to land closer. Asserting
    # "error grows with noise" here would have been a test of the seed - the same mistake the Fano factor
    # check in MK8 documents.
    r3 = f["r3"]
    e5 = max(abs(r3["error"]["log10_na_dex"]), abs(r3["error"]["tox_rel"]) * 10)
    out.append({"name": "5 % noise: still recovered within 0.15 dex and 15 % in tox", "numeric": e5,
                "analytic": 0.15, "value": e5, "limit": 0.15, "unit": "worst of dex / 10x rel",
                "pass": bool(e5 <= 0.15)})

    # 6b MK14 regression: the residual at 1 % noise must be near the noise, not 8x it. The MK13 early exit
    # accepted a local minimum with rms 0.079 here, against 0.038 at 5 % - a noisier table getting a better
    # fit, which is how the defect was found.
    out.append({"name": "1 % noise: residual is near the noise, not 8x it (MK13 regression)", "numeric": r2["rms_rel"],
                "analytic": 0.01, "value": r2["rms_rel"], "limit": 0.02, "unit": "rms / max(C)",
                "pass": bool(r2["rms_rel"] <= 0.02)})

    # 6 the reported 3-sigma band covers the error actually made
    cov = sum(1 for r in (r2, r3) for v in r["covered_by_3sigma"].values() if v) / 6.0
    out.append({"name": "Reported 3-sigma band covers the actual error (>= 80 % of cases)", "numeric": cov,
                "analytic": 0.8, "value": 0.0 if cov >= 0.8 else 1.0, "limit": 0.5, "unit": "fraction",
                "pass": bool(cov >= 0.8)})
    return out


def public(**kw) -> dict:
    """One set of four fits, used for both the table and the checks (~2.5 minutes)."""
    f = _four_fits(**kw)
    study = [{"noise_pct": r["noise_pct"],
              "max_abs_dex": abs(r["error"]["log10_na_dex"]),
              "max_abs_tox_rel": abs(r["error"]["tox_rel"]),
              "max_abs_dv": abs(r["error"]["dv_V"]),
              "rms_rel": r["rms_rel"],
              "truth": r["truth"], "fitted": r["fitted"],
              "std_err": r["std_err"], "covered_by_3sigma": r["covered_by_3sigma"]}
             for r in (f["r0"], f["r2"], f["r3"])]
    return {"study": {"rows": study}, "checks": _checks_from(f),
            "verification": "device-model",
            "note": ("Recovery study for the fitting tool: a C-V table is generated by the SAME model at known "
                     "parameters, optionally with noise, and the fitter has to find them again. This validates the "
                     "optimiser and its uncertainty estimate - NOT the physics, and not a calibration. It is the "
                     "test to run before trusting a fit to measured data."),
            "source": "docs/CALIBRATION_RECOVERY.md (TCAD_DIRECTION section 8, 'calibration against measured C-V')"}


# ---------------------------------------------------------------- MK15: I-V fitting
# C-V sees (Na, tox, a flat-band offset) and nothing else: mobility is not in the capacitance model at all.
# I-V sees mobility, and sees the threshold through the exponential, so it identifies more - and it costs
# almost nothing, because the MOSFET model is closed form rather than a 1D solve per evaluation.

IV_BOUNDS = {"log_na": (15.5, 18.5), "tox_nm": (0.8, 8.0), "log_mu": (1.7, 3.0), "dv": (-1.0, 1.0)}
IV_STARTS = [[17.0, 2.0, 2.6, 0.0], [16.5, 3.5, 2.3, 0.2], [17.5, 1.5, 2.8, -0.2]]


def _iv_model(theta, vg, vds, gate, w_um, l_um):
    """log10(Id) from the MOSFET model at (log10 Na, tox, log10 mu, dv)."""
    from backend.core import mosfet
    na, tox, mu, dv = 10 ** theta[0], theta[1], 10 ** theta[2], theta[3]
    try:
        d = mosfet.params(na_cm3=na, tox_nm=tox, gate=gate, w_um=w_um, l_um=l_um,
                          mu_cm2_vs=mu, vfb_offset_v=0.45 + dv)
    except ValueError:
        return [None] * len(vg)
    return [mosfet.id_of(d, v, vds) for v in vg]


def _iv_loss(theta, vg, ids, vds, gate, w_um, l_um):
    pred = _iv_model(theta, vg, vds, gate, w_um, l_um)
    if any(p is None or p <= 0 for p in pred):
        return 1e3, 0
    # fit in log space: Id spans ten decades and a linear residual would be dominated by the on-state
    tot = 0.0
    for p, m in zip(pred, ids):
        tot += (math.log10(max(p, 1e-300)) - math.log10(max(m, 1e-300))) ** 2
    return math.sqrt(tot / len(vg)), len(vg)


def _iv_clip(theta):
    keys = ("log_na", "tox_nm", "log_mu", "dv")
    return [min(max(t, IV_BOUNDS[k][0]), IV_BOUNDS[k][1]) for t, k in zip(theta, keys)]


def fit_iv(text: str, vds: float = 1.0, gate: str = "npoly", w_um: float = 10.0, l_um: float = 1.0,
           tox_nm: float | None = 2.0, na_cm3: float | None = None) -> dict:
    """Fit (Na, mobility, flat-band offset) to an Id-Vg table, with tox fixed by default.

    tox_nm = None frees the oxide thickness as well, and the fit then degrades badly: one Id-Vg curve at one
    drain bias cannot separate Na, tox and mobility, and the recovery study measured it (0.64 dex in Na,
    35 % in mobility). That is a property of the data, not of the optimiser, so the default fixes tox to
    what a C-V fit already knows and frees only what the current actually identifies.
    """
    vg, ids = parse_table(text)
    if any(x <= 0 for x in ids):
        raise ValueError("drain currents must be positive (fit in log space)")
    if gate not in ("npoly", "midgap"):
        raise ValueError("gate must be 'npoly' or 'midgap'")
    keys = ("log_na", "tox_nm", "log_mu", "dv")
    fixed = {}
    if tox_nm is not None:
        fixed["tox_nm"] = float(tox_nm)
    if na_cm3 is not None:
        fixed["log_na"] = math.log10(na_cm3)
    free = [k for k in keys if k not in fixed]

    def expand(thn):                      # the free parameters in, all four out
        v = dict(fixed)
        v.update(dict(zip(free, thn)))
        return [v[k] for k in keys]

    def shrink(th4):
        return [t for t, k in zip(th4, keys) if k not in fixed]

    f = lambda th3: _iv_loss(_iv_clip(expand(th3)), vg, ids, vds, gate, w_um, l_um)[0] + 0.5 * sum(
        max(0.0, IV_BOUNDS[k][0] - t, t - IV_BOUNDS[k][1]) for t, k in zip(expand(th3), keys))

    best = None
    total = 0
    for s0 in IV_STARTS:
        start = shrink(s0)
        th, val, ev = _nelder_mead(f, start, [0.3, 0.2, 0.1, 0.05][:len(start)], 160)
        total += ev
        if best is None or val < best[1]:
            best = (th, val)
    th, val, ev = _nelder_mead(f, best[0], [0.01] * len(best[0]), 60)
    total += ev
    if val < best[1] * (1.0 - 1e-3):
        best = (th, val)
    theta = _iv_clip(expand(best[0]))
    rms, used = _iv_loss(theta, vg, ids, vds, gate, w_um, l_um)
    hits = [k for t, k in zip(theta, keys) if min(t - IV_BOUNDS[k][0], IV_BOUNDS[k][1] - t) < 1e-3 * (IV_BOUNDS[k][1] - IV_BOUNDS[k][0])]
    return {"params": {"na_cm3": 10 ** theta[0], "log10_na": theta[0], "tox_nm": theta[1],
                       "mu_cm2_vs": 10 ** theta[2], "log10_mu": theta[2], "dv_V": theta[3]},
            "rms_dex": rms, "points": len(vg), "bound_hits": hits, "evaluations": total,
            "vds": vds, "gate": gate, "w_um": w_um, "l_um": l_um,
            "tox_fixed_nm": fixed.get("tox_nm"), "na_fixed": "log_na" in fixed,
            "verification": "device-model",
            "note": ("Least-squares fit of the gradual-channel MOSFET to an Id-Vg table, in log space. Unlike the "
                     "C-V fit this identifies mobility, which the capacitance model does not contain at all. "
                     "Not a calibration unless the data are measurements.")}


# ---------------------------------------------------------------- MK54 (PRD R46): what the data pins down
def identifiability(text: str, vds: float = 1.0, tox_nm: float = 2.0, tox_uncertainty_pct: float = 10.0,
                    gate: str = "npoly", n_scan: int = 5) -> dict:
    """What this table determines, and what it merely inherits from the tox you supplied.

    MK53 measured that a 10 % error in the oxide biases Na by ~0.1 dex while the residual stays tiny. The obvious
    next question is whether the fit can DETECT that. Measured: **it cannot.** The residual profile in Na is
    almost identical with the right and the wrong tox - the fit is confidently wrong, not visibly uncertain.

    So this reports the two things that are actually knowable:

      * **the profile width** - how sharply THIS table pins Na, with tox held where the user put it;
      * **the tox band** - how far Na and mobility move when tox moves across the user's own stated uncertainty.

    If the tox band dominates the profile width, the answer is "your oxide uncertainty is what limits this fit",
    which is actionable: measure the oxide, or fit both tables together.
    """
    lo = tox_nm * (1.0 - tox_uncertainty_pct / 100.0)
    hi = tox_nm * (1.0 + tox_uncertainty_pct / 100.0)
    if lo <= 0.4:
        raise ValueError("the oxide uncertainty reaches below 0.4 nm; give a smaller uncertainty")
    centre = fit_iv(text, vds=vds, tox_nm=tox_nm, gate=gate)
    at_lo = fit_iv(text, vds=vds, tox_nm=lo, gate=gate)
    at_hi = fit_iv(text, vds=vds, tox_nm=hi, gate=gate)

    na_c = math.log10(centre["params"]["na_cm3"])
    mu_c = centre["params"]["mu_cm2_vs"]
    na_lo, na_hi = math.log10(at_lo["params"]["na_cm3"]), math.log10(at_hi["params"]["na_cm3"])
    mu_lo, mu_hi = at_lo["params"]["mu_cm2_vs"], at_hi["params"]["mu_cm2_vs"]
    tox_band_dex = max(abs(na_hi - na_c), abs(na_c - na_lo))

    # the profile width: pin Na away from the fitted value and re-optimise the rest
    profile = []
    for k in range(n_scan):
        d = -0.15 + 0.30 * k / (n_scan - 1)
        r = fit_iv(text, vds=vds, tox_nm=tox_nm, gate=gate, na_cm3=10 ** (na_c + d))
        profile.append({"offset_dex": round(d, 3), "rms_dex": round(r["rms_dex"], 5)})
    base_rms = centre["rms_dex"]
    # the SMALLEST half-width at which the residual doubles: a crude but honest statement of the pinning.
    # (Taking the first match walks the offsets largest-first, which reports the widest instead of the narrowest.)
    over = [abs(p["offset_dex"]) for p in profile if p["rms_dex"] > 2 * base_rms]
    doubling = min(over) if over else 0.15

    dominated = tox_band_dex > doubling
    return {
        "tox_nm": tox_nm, "tox_uncertainty_pct": tox_uncertainty_pct,
        "fit": {"na_cm3": centre["params"]["na_cm3"], "mu_cm2_vs": mu_c,
                "rms_dex": base_rms, "dv_v": centre["params"].get("dv_v")},
        # named by the tox direction, not by the sign of the effect: a thinner oxide drives Na up
        "tox_band": {"na_dex_at_thin_oxide": round(na_lo - na_c, 4),
                     "na_dex_at_thick_oxide": round(na_hi - na_c, 4),
                     "mu_pct_at_thin_oxide": round(100 * (mu_lo / mu_c - 1), 2),
                     "mu_pct_at_thick_oxide": round(100 * (mu_hi / mu_c - 1), 2)},
        "profile": profile,
        "profile_half_width_dex": round(doubling, 3),
        "limited_by": "oxide uncertainty" if dominated else "this table",
        "verdict": (f"Na = 10^{na_c:.2f} cm^-3. Your oxide uncertainty of {tox_uncertainty_pct:.0f} % moves it "
                    f"by up to {tox_band_dex:.2f} dex, which is more than the {doubling:.2f} dex this table pins "
                    f"it to - so the oxide is what limits this fit. Measure it, or fit a C-V table with this one."
                    if dominated else
                    f"Na = 10^{na_c:.2f} cm^-3, pinned to about {doubling:.2f} dex by this table; your oxide "
                    f"uncertainty moves it less than that."),
        "not_detectable": ("A wrong oxide cannot be seen in the residual: the profile in Na is almost identical "
                           "with the right and the wrong tox, so the fit is confidently wrong rather than "
                           "visibly uncertain."),
        "verification": "heuristic", "source": "docs/IDENTIFIABILITY.md",
    }


# ---------------------------------------------------------------- MK53 (PRD R45): the error budget
def error_budget(na_cm3: float = 1e17, tox_nm: float = 2.0, mu_cm2_vs: float = 400.0,
                 n: int = 30, seed: int = 1) -> dict:
    """How each kind of measurement error propagates into the recovered parameters.

    This does NOT validate the model - every table here is generated by the same model that fits it, so a clean
    fit is circular by construction. What it does answer is the question a user with a real table actually has:
    **how good does my measurement have to be, and what does a small residual prove?** (Answer: not much - see
    the oxide row.)
    """
    truth = dict(na_cm3=na_cm3, tox_nm=tox_nm, mu_cm2_vs=mu_cm2_vs)
    base = synthetic_iv(**truth, n=n)
    rows = [ln.split(",") for ln in base.strip().splitlines()[1:]]

    def measure(name: str, table: str, fit_tox: float = tox_nm, vds: float = 1.0, note: str = "") -> dict:
        r = fit_iv(table, vds=vds, tox_nm=fit_tox)
        p = r["params"]
        return {"case": name, "na_dex": round(math.log10(p["na_cm3"] / na_cm3), 4),
                "mu_pct": round(100.0 * (p["mu_cm2_vs"] / mu_cm2_vs - 1.0), 2),
                "rms_dex": round(r["rms_dex"], 5), "note": note}

    out = [measure("clean", base, note="the same model generated it: this row is a consistency check, not a "
                                       "validation")]
    out.append(measure("gate-voltage offset +10 mV",
                       "vg,id\n" + "\n".join(f"{float(v) + 0.01:.4f},{i}" for v, i in rows),
                       note="absorbed by the fit's own flat-band offset: a constant offset is not an error it "
                            "can see"))
    out.append(measure("drain current gain +1 %",
                       "vg,id\n" + "\n".join(f"{v},{float(i) * 1.01:.6e}" for v, i in rows),
                       note="goes straight into mobility, which is a scale; Na comes from the shape and barely "
                            "moves"))
    out.append(measure("drain bias wrong by 10 % (1.1 V assumed)", base, vds=1.1,
                       note="weak in saturation, where Id depends on Vds only through DIBL"))
    for nz in (0.5, 1.0, 2.0):
        out.append(measure(f"current noise {nz} %", synthetic_iv(**truth, n=n, noise_pct=nz, seed=seed),
                           note="degrades gracefully: Na is far more robust than mobility"))
    out.append(measure("lowest eight points missing", "vg,id\n" + "\n".join(f"{v},{i}" for v, i in rows[8:]),
                       note="the subthreshold tail is not where Na is decided"))
    for factor in (0.9, 1.1):
        out.append(measure(f"oxide told {tox_nm * factor:.1f} nm (true {tox_nm})", base, fit_tox=tox_nm * factor,
                           note="THE DANGEROUS ONE: Na and mobility are both wrong and the residual cannot tell "
                                "you - it stays as small as the clean fit"))
    return {"truth": truth, "rows": out, "n_points": n,
            "headline": ("A small residual does not mean a good fit. A 10 % error in the oxide thickness - the "
                         "number a C-V fit supplies - biases Na by about 0.1 dex and mobility by 11 %, while the "
                         "residual stays as small as the clean case."),
            "source": "docs/ERROR_BUDGET.md", "verification": "heuristic"}


def synthetic_iv(na_cm3: float, tox_nm: float, mu_cm2_vs: float, dv_v: float = 0.0, vds: float = 1.0,
                 gate: str = "npoly", n: int = 30, noise_pct: float = 0.0, seed: int = 0) -> str:
    """An Id-Vg table from the model at KNOWN parameters, optionally with multiplicative noise."""
    import random
    rng = random.Random(seed)
    theta = [math.log10(na_cm3), tox_nm, math.log10(mu_cm2_vs), dv_v]
    vgs = [-0.4 + 2.2 * i / (n - 1) for i in range(n)]
    ids = _iv_model(theta, vgs, vds, gate, 10.0, 1.0)
    lines = ["vg,id"]
    for v, i in zip(vgs, ids):
        if i is None or i <= 0:
            continue
        if noise_pct > 0:
            i *= 1.0 + rng.gauss(0.0, noise_pct / 100.0)
        # no floor: the model reaches 1e-20 A in deep subthreshold, and clamping at 1e-18 flattened the
        # first decades of the curve and wrecked the first version of this fit (rms 0.21 dex at the truth)
        lines.append(f"{v:.4f},{i:.6e}")
    return "\n".join(lines) + "\n"


def recover_iv(na_cm3: float = 1e17, tox_nm: float = 2.0, mu_cm2_vs: float = 400.0, dv_v: float = 0.0,
               noise_pct: float = 0.0, seed: int = 0, fit_tox_nm: float | None = 2.0,
               fit_na_cm3: float | None = None, **kw) -> dict:
    """Generate at the truth, then fit. fit_tox_nm / fit_na_cm3 are what the FITTER is told, which is how
    the degeneracy is measured: hand it the right tox and it recovers; hand it the wrong one and it still
    fits the curve perfectly with the wrong parameters."""
    text = synthetic_iv(na_cm3, tox_nm, mu_cm2_vs, dv_v, noise_pct=noise_pct, seed=seed, **kw)
    res = fit_iv(text, tox_nm=fit_tox_nm, na_cm3=fit_na_cm3, **kw)
    got = res["params"]
    return {"truth": {"na_cm3": na_cm3, "tox_nm": tox_nm, "mu_cm2_vs": mu_cm2_vs, "dv_v": dv_v},
            "fitted": {"na_cm3": got["na_cm3"], "tox_nm": got["tox_nm"], "mu_cm2_vs": got["mu_cm2_vs"], "dv_V": got["dv_V"]},
            "error": {"log10_na_dex": got["log10_na"] - math.log10(na_cm3),
                      "tox_rel": (got["tox_nm"] - tox_nm) / tox_nm,
                      "mu_rel": (got["mu_cm2_vs"] - mu_cm2_vs) / mu_cm2_vs,
                      "dv_V": got["dv_V"] - dv_v},
            "rms_dex": res["rms_dex"], "noise_pct": noise_pct, "evaluations": res["evaluations"],
            "bound_hits": res["bound_hits"]}


def run_checks_iv() -> list[dict]:
    """The six I-V checks of docs/CALIBRATION_RECOVERY.md section 9."""
    out = []
    r0 = recover_iv(noise_pct=0.0, seed=1)

    e1 = max(abs(r0["error"]["log10_na_dex"]) / 0.02, abs(r0["error"]["mu_rel"]) / 0.02)
    out.append({"name": "I-V noiseless (tox known): Na within 0.02 dex and mobility within 2 %",
                "numeric": r0["fitted"]["mu_cm2_vs"], "analytic": r0["truth"]["mu_cm2_vs"], "value": e1,
                "limit": 1.0, "unit": "worst error / limit", "pass": bool(e1 <= 1.0)})

    r1 = recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=3.0)
    e2 = max(abs(r1["error"]["log10_na_dex"]) / 0.03, abs(r1["error"]["mu_rel"]) / 0.03)
    out.append({"name": "I-V noiseless on a different stack (Na 3e17, tox 3 nm, mu 250)",
                "numeric": r1["fitted"]["mu_cm2_vs"], "analytic": r1["truth"]["mu_cm2_vs"], "value": e2,
                "limit": 1.0, "unit": "worst error / limit", "pass": bool(e2 <= 1.0)})

    # the workflow the project recommends: C-V pins Na and tox, then I-V adds mobility
    r2 = recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=3.0, fit_na_cm3=3e17)
    e3 = abs(r2["error"]["mu_rel"])
    out.append({"name": "Na and tox taken from C-V: mobility recovered within 1 %", "numeric": r2["fitted"]["mu_cm2_vs"],
                "analytic": r2["truth"]["mu_cm2_vs"], "value": e3, "limit": 0.01, "unit": "rel. error",
                "pass": bool(e3 <= 0.01)})

    # the degeneracy, measured rather than assumed: give the fitter the wrong tox and it still fits the curve
    r3 = recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=2.0)
    degenerate = (r3["rms_dex"] < 0.01) and (abs(r3["error"]["log10_na_dex"]) > 0.2)
    out.append({"name": "Id-Vg alone cannot separate Na from tox: wrong tox still fits (rms < 0.01) with Na off > 0.2 dex",
                "numeric": r3["rms_dex"], "analytic": abs(r3["error"]["log10_na_dex"]), "value": 0.0 if degenerate else 1.0,
                "limit": 0.5, "unit": "rms dex / Na error dex", "pass": bool(degenerate)})

    r4 = recover_iv(noise_pct=1.0, seed=3)
    e5 = max(abs(r4["error"]["log10_na_dex"]) / 0.05, abs(r4["error"]["mu_rel"]) / 0.05)
    out.append({"name": "I-V with 1 % noise: within 0.05 dex and 5 % in mobility", "numeric": r4["fitted"]["mu_cm2_vs"],
                "analytic": r4["truth"]["mu_cm2_vs"], "value": e5, "limit": 1.0, "unit": "worst error / limit",
                "pass": bool(e5 <= 1.0)})

    out.append({"name": "An I-V fit is closed form: under 2000 evaluations (the C-V fit is ~175)", "numeric": float(r0["evaluations"]),
                "analytic": 2000.0, "value": 0.0, "limit": 0.5, "unit": "evaluations",
                "pass": bool(r0["evaluations"] < 2000)})
    return out


def public_iv() -> dict:
    """The I-V side of the recovery study, with the degeneracy case visible in the table."""
    cases = [("tox known", recover_iv(noise_pct=0.0, seed=1)),
             ("different stack, tox known", recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=3.0)),
             ("Na and tox from C-V", recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=3.0, fit_na_cm3=3e17)),
             ("WRONG tox (2 nm for a 3 nm oxide)", recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=2.0)),
             ("1 % noise", recover_iv(noise_pct=1.0, seed=3))]
    return {"rows": [{"case": tag, **{k: r[k] for k in ("truth", "fitted", "error", "rms_dex")}} for tag, r in cases],
            "checks": run_checks_iv(), "verification": "device-model",
            "note": ("Fits an Id-Vg table with the gradual-channel MOSFET. Unlike the C-V fit this identifies "
                     "MOBILITY, which the capacitance model does not contain. It cannot, however, separate Na from "
                     "tox on its own: hand the fitter a wrong oxide thickness and it still reproduces the curve to "
                     "0.003 dex with Na off by 0.38 dex - which is why the recommended order is C-V first, then I-V."),
            "source": "docs/CALIBRATION_RECOVERY.md section 9 (TCAD_DIRECTION section 8, 'calibration')"}


# ---------------------------------------------------------------- MK18: joint C-V + I-V fit (PRD R14)
# MK15 measured the limitation this removes: an Id-Vg curve at one drain bias cannot separate Na from tox
# (a 1 nm error in tox still fitted to 0.003 dex while Na was 0.375 dex wrong). The capacitance curve sees
# Na and tox through the depletion charge and is blind to mobility; the current sees mobility and is blind
# to which of Na/tox set the threshold. Fitting them together is the only way to get all four.

JOINT_STARTS = [[17.0, 2.0, 0.0, 2.6], [16.5, 3.5, 0.2, 2.3], [17.5, 1.5, -0.2, 2.8]]


def _joint_loss(theta, cv, iv, gate, units, w_um, l_um, vds, n_grid):
    """C-V relative RMS plus I-V log-dex RMS. Both terms are already dimensionless and of order the noise,
    so they are summed with equal weight rather than tuned against each other."""
    vg_c, c_c = cv
    vg_i, ids_i = iv
    lcv, used_cv = _loss(_clip(theta[:3]), vg_c, c_c, gate, units, n_grid)
    # _iv_model takes (log_na, tox, log_mu, dv) while the joint vector is (log_na, tox, dv, log_mu):
    # passing it straight through read mu = 10^dv = 1 cm^2/Vs, the model refused, and the I-V term sat at
    # its 1e3 penalty - so the fit was driven by C-V alone while looking like a joint fit (rms_iv = 1000 was
    # the tell).
    liv, used_iv = _iv_loss([theta[0], theta[1], theta[3], theta[2]], vg_i, ids_i, vds, gate, w_um, l_um)
    if used_cv == 0 or used_iv == 0:
        return 1e3, 0
    return lcv + liv, used_cv + used_iv


def _joint_clip(theta):
    t = _clip(theta[:3]) + [theta[3]]
    t[3] = min(max(t[3], IV_BOUNDS["log_mu"][0]), IV_BOUNDS["log_mu"][1])
    return t


def fit_joint(cv_text: str, iv_text: str, units: str = "uF_cm2", gate: str = "npoly",
              w_um: float = 10.0, l_um: float = 1.0, vds: float = 1.0, n_grid: int = 100) -> dict:
    """Fit (Na, tox, flat-band offset, mobility) to a C-V table AND an Id-Vg table at once (PRD R14).

    n_grid defaults to 100, the same grid the C-V model uses everywhere else. A cheaper 48-point grid was
    tried first and biased the answer: the model's own curve differs by about 2 % between the two grids, so
    the fit chased a discretisation artefact and stopped 0.022 dex from a solution it should have hit
    exactly. The search costs about 65 s at 100 points; correctness first.
    """
    if units not in ("uF_cm2", "c_over_cox"):
        raise ValueError("units must be 'uF_cm2' or 'c_over_cox'")
    if gate not in ("npoly", "midgap"):
        raise ValueError("gate must be 'npoly' or 'midgap'")
    cv = parse_table(cv_text)
    iv = parse_table(iv_text)
    if any(x <= 0 for x in iv[1]):
        raise ValueError("drain currents must be positive (the fit is in log space)")

    f = lambda th: _joint_loss(_joint_clip(th), cv, iv, gate, units, w_um, l_um, vds, n_grid)[0] + 0.5 * sum(
        max(0.0, IV_BOUNDS[k][0] - t, t - IV_BOUNDS[k][1])
        for t, k in zip(_joint_clip(th), ("log_na", "tox_nm", "dv", "log_mu")))
    # MK18: seed the search with a coarse scan of the C-V residual, which is what identifies Na and tox.
    # Fixed starts alone were not enough - a stack away from them (Na 3e17, tox 3 nm) stopped in a basin
    # with a 12 % capacitance residual while the exact solution existed, which is non-convergence and not a
    # model mismatch. 25 cheap solves buy a reliable basin for 4 s.
    seed_pts, total = [], 0
    for i in range(5):
        for j in range(5):
            th0 = [16.0 + 0.5 * i, 1.0 + 1.0 * j, 0.0, 2.6]
            v = _loss(_clip(th0[:3]), cv[0], cv[1], gate, units, n_grid)[0]
            seed_pts.append((v, th0))
            total += 1
    seed_pts.sort(key=lambda t: t[0])
    # One long refinement from the best scan point beats two short ones: Nelder-Mead in four dimensions
    # needs ~200 evaluations to converge, and 70 from each of two starts left a 2 % residual on a stack
    # where the exact solution existed (residual at the truth: 2.3e-5).
    th, val, ev = _nelder_mead(f, seed_pts[0][1], [0.3, 0.4, 0.1, 0.2], 220)
    total += ev
    best = (th, val)
    # the same discipline as the C-V fit since MK14: no early exit, and a fine polish accepted only on a real
    # improvement so it cannot slide along the Na/tox ridge for a negligible gain
    th, val, ev = _nelder_mead(f, best[0], [0.005, 0.005, 0.001, 0.005], 40)
    total += ev
    if val < best[1] * (1.0 - 1e-3):
        best = (th, val)
    theta = _joint_clip(best[0])

    rms_cv, _ = _loss(theta[:3], cv[0], cv[1], gate, units, 240)      # judged on the fine grid
    rms_iv, _ = _iv_loss([theta[0], theta[1], theta[3], theta[2]], iv[0], iv[1], vds, gate, w_um, l_um)
    keys = ("log_na", "tox_nm", "dv", "log_mu")
    hits = [k for t, k in zip(theta, keys)
            if min(t - IV_BOUNDS[k][0], IV_BOUNDS[k][1] - t) < 1e-3 * (IV_BOUNDS[k][1] - IV_BOUNDS[k][0])]
    return {"params": {"na_cm3": 10 ** theta[0], "log10_na": theta[0], "tox_nm": theta[1],
                       "dv_V": theta[2], "mu_cm2_vs": 10 ** theta[3], "log10_mu": theta[3]},
            "rms_cv_rel": rms_cv, "rms_iv_dex": rms_iv, "bound_hits": hits, "evaluations": total,
            "points": {"cv": len(cv[0]), "iv": len(iv[0])}, "n_grid_search": n_grid,
            "verification": "device-model",
            "note": ("Joint least-squares fit of the C-V and Id-Vg tables against one parameter set. This is the "
                     "only combination that identifies Na, tox, the flat-band offset AND mobility: C-V cannot see "
                     "mobility, and I-V alone cannot separate Na from tox (measured in MK15 at 0.375 dex).")}


def recover_joint(na_cm3: float = 1e17, tox_nm: float = 2.0, mu_cm2_vs: float = 400.0, dv_v: float = 0.0,
                  noise_pct: float = 0.0, seed: int = 0, **kw) -> dict:
    """Generate both tables at known parameters, fit them jointly, report the error."""
    cv_text = synthetic_table(na_cm3, tox_nm, dv_v, noise_pct=noise_pct, seed=seed)
    iv_text = synthetic_iv(na_cm3, tox_nm, mu_cm2_vs, dv_v, noise_pct=noise_pct, seed=seed + 500, **kw)
    res = fit_joint(cv_text, iv_text, **kw)
    got = res["params"]
    return {"truth": {"na_cm3": na_cm3, "tox_nm": tox_nm, "mu_cm2_vs": mu_cm2_vs, "dv_v": dv_v},
            "fitted": {"na_cm3": got["na_cm3"], "tox_nm": got["tox_nm"], "mu_cm2_vs": got["mu_cm2_vs"], "dv_V": got["dv_V"]},
            "error": {"log10_na_dex": got["log10_na"] - math.log10(na_cm3),
                      "tox_rel": (got["tox_nm"] - tox_nm) / tox_nm,
                      "mu_rel": (got["mu_cm2_vs"] - mu_cm2_vs) / mu_cm2_vs,
                      "dv_V": got["dv_V"] - dv_v},
            "rms_cv_rel": res["rms_cv_rel"], "rms_iv_dex": res["rms_iv_dex"],
            "evaluations": res["evaluations"], "bound_hits": res["bound_hits"], "noise_pct": noise_pct}


def run_checks_joint() -> list[dict]:
    """The five checks of PRD R14. Three joint fits, about four minutes: this is a job, not an endpoint."""
    out = []
    r0 = recover_joint(noise_pct=0.0, seed=1)
    e1 = max(abs(r0["error"]["log10_na_dex"]) / 0.02, abs(r0["error"]["tox_rel"]) / 0.02,
             abs(r0["error"]["mu_rel"]) / 0.02)
    out.append({"name": "Joint fit, noiseless: Na, tox and mobility all within their bounds",
                "numeric": r0["fitted"]["na_cm3"], "analytic": r0["truth"]["na_cm3"], "value": e1,
                "limit": 1.0, "unit": "worst error / limit", "pass": bool(e1 <= 1.0)})

    r1 = recover_joint(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2)
    e2 = max(abs(r1["error"]["log10_na_dex"]) / 0.02, abs(r1["error"]["tox_rel"]) / 0.02,
             abs(r1["error"]["mu_rel"]) / 0.02)
    out.append({"name": "Joint fit on a second stack (Na 3e17, tox 3 nm, mu 250), no prior on tox",
                "numeric": r1["fitted"]["na_cm3"], "analytic": r1["truth"]["na_cm3"], "value": e2,
                "limit": 1.0, "unit": "worst error / limit", "pass": bool(e2 <= 1.0)})

    # the control: what I-V alone does with the same wrong tox that MK15 measured
    control = recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=2.0)
    out.append({"name": "Control: I-V alone with a 1 nm-wrong tox is still off by >0.2 dex in Na",
                "numeric": control["rms_dex"], "analytic": abs(control["error"]["log10_na_dex"]),
                "value": 0.0 if abs(control["error"]["log10_na_dex"]) > 0.2 else 1.0, "limit": 0.5,
                "unit": "rms dex / Na error dex", "pass": bool(abs(control["error"]["log10_na_dex"]) > 0.2)})

    r2 = recover_joint(noise_pct=1.0, seed=3)
    e4 = max(abs(r2["error"]["log10_na_dex"]) / 0.05, abs(r2["error"]["tox_rel"]) / 0.05,
             abs(r2["error"]["mu_rel"]) / 0.05)
    out.append({"name": "Joint fit with 1 % noise on both tables: within 0.05 dex and 5 %",
                "numeric": r2["fitted"]["na_cm3"], "analytic": r2["truth"]["na_cm3"], "value": e4,
                "limit": 1.0, "unit": "worst error / limit", "pass": bool(e4 <= 1.0)})

    out.append({"name": "Cost is bounded: under 400 evaluations of the pair of models",
                "numeric": float(max(r0["evaluations"], r1["evaluations"], r2["evaluations"])),
                "analytic": 400.0, "value": 0.0, "limit": 0.5, "unit": "evaluations",
                "pass": bool(max(r0["evaluations"], r1["evaluations"], r2["evaluations"]) < 400)})
    return out


def public_joint() -> dict:
    """The joint-fit table plus the checks. About four minutes; run it as a job."""
    cases = [("default stack", recover_joint(noise_pct=0.0, seed=1)),
             ("second stack, no tox prior", recover_joint(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2)),
             ("1 % noise on both tables", recover_joint(noise_pct=1.0, seed=3))]
    return {"rows": [{"case": tag, **{k: r[k] for k in ("truth", "fitted", "error", "rms_cv_rel", "rms_iv_dex")}}
                     for tag, r in cases],
            "checks": run_checks_joint(), "verification": "device-model",
            "note": ("Joint fit of a C-V and an Id-Vg table against one parameter set. This is the only "
                     "combination that identifies Na, tox, the flat-band offset and mobility together: C-V "
                     "cannot see mobility, and Id-Vg alone cannot separate Na from tox (0.375 dex in MK15)."),
            "source": "docs/PRD.md R14"}
