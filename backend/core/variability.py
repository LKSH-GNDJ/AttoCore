"""
backend/core/variability.py

Device-to-network link (docs/TCAD_DIRECTION.md section 6). sigma_Vt from the
analytic RDF estimate becomes a multiplicative weight spread through a STATED
subthreshold assumption (conductance ~ exp((Vg-Vt)/(n kT/q))), then a Monte
Carlo run through the crossbar measures how far network behaviour drifts.
"""
from __future__ import annotations
import math
import random

from backend.core.crossbar_sim import Crossbar, random_poisson_spike_trains, WEIGHT_MIN, WEIGHT_MAX
from backend.core.tcad_mos import sigma_vt, VT


def sigma_ln_weight(sigma_vt_v: float, slope_n: float) -> float:
    return sigma_vt_v / (slope_n * VT)


def perturb_weights(weights: list[list[int]], sigma_ln: float, rng: random.Random) -> list[list[int]]:
    """Multiplicative lognormal spread on |w|, sign preserved, re-quantised to
    the 4-bit weight range."""
    out = []
    for row in weights:
        r = []
        for w in row:
            f = math.exp(rng.gauss(0.0, sigma_ln))
            r.append(max(WEIGHT_MIN, min(WEIGHT_MAX, int(round(w * f)))))
        out.append(r)
    return out


def monte_carlo(sigma_vt_values_v: list[float], slope_n: float = 1.3, n_inputs: int = 8, n_neurons: int = 4,
                steps: int = 200, p_spike: float = 0.15, width: int = 6, shift_n: int = 2,
                draws: int = 20, seed: int = 0) -> dict:
    base_cb = Crossbar(n_inputs, n_neurons, width, shift_n, seed=seed)
    w0 = [r[:] for r in base_cb.weights]
    trains = random_poisson_spike_trains(n_inputs, steps, p_spike=p_spike, seed=seed)
    ref = Crossbar(n_inputs, n_neurons, width, shift_n, weights=w0).run(trains)["spike_history"]
    ref_count = sum(map(sum, ref))
    points = []
    for sv in sigma_vt_values_v:
        sl = sigma_ln_weight(sv, slope_n)
        rng = random.Random(seed * 1000 + int(sv * 1e6))
        cdev, mism = [], []
        for _ in range(draws):
            wp = perturb_weights(w0, sl, rng)
            hist = Crossbar(n_inputs, n_neurons, width, shift_n, weights=wp).run(trains)["spike_history"]
            cdev.append(abs(sum(map(sum, hist)) - ref_count) / max(1, ref_count))
            diff = sum(a != b for ra, rb in zip(ref, hist) for a, b in zip(ra, rb))
            mism.append(diff / (steps * n_neurons))
        mean = lambda v: sum(v) / len(v)
        std = lambda v: math.sqrt(sum((x - mean(v)) ** 2 for x in v) / len(v))
        points.append({"sigma_vt_mV": sv * 1e3, "sigma_ln_weight": sl,
                       "count_dev_mean": mean(cdev), "count_dev_std": std(cdev),
                       "mismatch_mean": mean(mism), "mismatch_std": std(mism)})
    return {"reference_spikes": ref_count, "draws": draws, "points": points,
            "verification": "device-model",
            "assumption": ("Link assumption (not derived): subthreshold synapse, conductance ~ exp((Vg-Vt)/(n kT/q)), "
                           f"so ln-weight sigma = sigma_Vt/(n kT/q) with n={slope_n}. Weights are then re-quantised to 4 bits.")}


def device_sweep(na: float, tox_nm: float, w_nm: float, l_nm: float, slope_n: float, max_sigma_mV: float,
                 n_points: int = 8, **mc) -> dict:
    dev = sigma_vt(na, tox_nm, w_nm, l_nm)
    vals = [max_sigma_mV * k / (n_points - 1) * 1e-3 for k in range(n_points)]
    res = monte_carlo(vals, slope_n=slope_n, **mc)
    res["device"] = {**dev, "sigma_vt_mV": dev["sigma_vt_V"] * 1e3,
                     "sigma_ln_weight": sigma_ln_weight(dev["sigma_vt_V"], slope_n)}
    return res
