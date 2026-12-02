"""
backend/core/inputs.py

MK8 layer: correlated population input (docs/INPUTS.md).

docs/FLOW_AND_GUI.md section 4 lists the correlated-input generator as out of scope "so their absence is
a decision, not an omission". This is that decision reversed. Until now every stimulus in the project was
independent Bernoulli per channel (crossbar_sim.random_poisson_spike_trains), which is the one input
model a real population never has: neurons share a drive.

The generator is the exchangeable Bernoulli model, chosen because its correlation coefficient is EXACT,
not fitted:

    with probability rho  : all inputs take the same draw, Bernoulli(p)
    otherwise             : each input draws independently, Bernoulli(p)

    marginal rate        P(x_j = 1)      = p
    joint                P(x_j x_k = 1)  = rho*p + (1-rho)*p^2
    correlation          (joint - p^2)/(p(1-p)) = rho

So rho is not a knob that "roughly" correlates the inputs: it is the pairwise correlation coefficient,
which is what makes it checkable (see run_checks). rho = 0 reproduces the independent generator's
distribution exactly, and rho = 1 makes every input identical.
"""
from __future__ import annotations
import math
import random

from backend.core.crossbar_sim import Crossbar


def correlated_trains(n_inputs: int, steps: int, p_spike: float = 0.15, rho: float = 0.0,
                      seed: int | None = None) -> list[list[int]]:
    """T x n_inputs spike trains with pairwise correlation coefficient exactly rho.

    rho = 0 gives the same distribution as random_poisson_spike_trains (independent channels), so an
    existing call can be swapped for this one without changing what it means.
    """
    if not (0.0 <= rho <= 1.0):
        raise ValueError("rho must be in [0, 1]")
    if not (0.0 <= p_spike <= 1.0):
        raise ValueError("p_spike must be in [0, 1]")
    if n_inputs < 1 or steps < 1:
        raise ValueError("n_inputs and steps must be >= 1")
    rng = random.Random(seed)
    out: list[list[int]] = []
    for _ in range(steps):
        if rng.random() < rho:                       # common drive: every input takes the same draw
            v = 1 if rng.random() < p_spike else 0
            out.append([v] * n_inputs)
        else:                                        # independent part
            out.append([1 if rng.random() < p_spike else 0 for _ in range(n_inputs)])
    return out


def measured(trains: list[list[int]]) -> dict:
    """Empirical rate and mean pairwise correlation, from the trains themselves."""
    steps = len(trains)
    n = len(trains[0]) if steps else 0
    rate = sum(sum(r) for r in trains) / (steps * n) if steps and n else 0.0
    if n < 2 or steps < 2:
        return {"rate": rate, "corr": None, "pairs": 0}
    # joint probability over all pairs, pooled
    joint = 0
    pairs = 0
    for j in range(n):
        for k in range(j + 1, n):
            joint += sum(1 for t in trains if t[j] and t[k])
            pairs += 1
    joint_p = joint / (pairs * steps) if pairs else 0.0
    var = rate * (1.0 - rate)
    corr = (joint_p - rate * rate) / var if var > 0 else 0.0
    return {"rate": rate, "corr": corr, "pairs": pairs}


def corr_stderr(rho: float, steps: int, n_inputs: int) -> float:
    """Sampling error of the measured correlation: about sqrt((1-rho^2)/steps) for a single pair, and
    a factor sqrt(2/(n(n-1))) smaller once the pairs are pooled."""
    if steps < 2:
        return 1.0
    pairs = max(1, n_inputs * (n_inputs - 1) // 2)
    return math.sqrt(max(1e-12, 1.0 - rho * rho) / steps) * math.sqrt(2.0 / (n_inputs * max(1, n_inputs - 1)) if n_inputs > 1 else 1.0) * math.sqrt(pairs) / math.sqrt(pairs)


# ---------------------------------------------------------------- network effect
def network_effect(n_inputs: int = 8, n_neurons: int = 4, steps: int = 600, p_spike: float = 0.2,
                   rho: float = 0.0, width: int = 6, shift_n: int = 2, seed: int = 0,
                   w_bias: int = 3) -> dict:
    """Run the same crossbar on correlated input and report how the output changes.

    The interesting quantity is not the mean spike count - correlation does not change the mean input
    rate - but the variance: a shared drive makes the post-synaptic population fire in bursts, so the
    Fano factor of the per-cycle spike count rises even though the average stays put.
    """
    # Weights are drawn as usual and then biased positive (clamped to the 4-bit range). That is a stated
    # choice, and a necessary one: with a zero-mean weight matrix, "all inputs fire together" delivers a
    # net input of about zero, so fully correlated input produces no spikes at all - a property of the
    # weights, not of the correlation. The bias makes the population excitatory-dominated, which is the
    # regime where a shared drive is supposed to matter.
    base = Crossbar(n_inputs, n_neurons, width, shift_n, seed=seed)
    from backend.core.crossbar_sim import WEIGHT_MIN, WEIGHT_MAX
    w = [[max(WEIGHT_MIN, min(WEIGHT_MAX, x + w_bias)) for x in row] for row in base.weights]
    cb = Crossbar(n_inputs, n_neurons, width, shift_n, weights=w)
    trains = correlated_trains(n_inputs, steps, p_spike=p_spike, rho=rho, seed=seed + 1)
    res = cb.run(trains)
    per_cycle = [sum(row) for row in res["spike_history"]]
    total = sum(per_cycle)
    mean = total / len(per_cycle) if per_cycle else 0.0
    var = sum((c - mean) ** 2 for c in per_cycle) / len(per_cycle) if per_cycle else 0.0
    # bursts: cycles where every neuron that fires, fires together
    active = [c for c in per_cycle if c > 0]
    burst = (sum(active) / len(active)) if active else 0.0
    return {"rho": rho, "input_rate": measured(trains)["rate"], "total_post_spikes": total,
            "mean_per_cycle": mean, "fano": (var / mean) if mean > 0 else None,
            "active_cycles": len(active), "mean_burst_size": burst, "w_bias": w_bias}


def run_checks(n_inputs: int = 8, steps: int = 4000, p_spike: float = 0.2, seed: int = 0) -> list[dict]:
    """The seven checks of docs/INPUTS.md section 4."""
    out = []

    # 1 marginal rate
    t0 = correlated_trains(n_inputs, steps, p_spike, 0.0, seed)
    m0 = measured(t0)
    err1 = abs(m0["rate"] - p_spike)
    tol1 = 4 * math.sqrt(max(1e-12, p_spike * (1 - p_spike)) / (steps * n_inputs))
    out.append({"name": "Marginal spike rate equals p_spike", "numeric": m0["rate"], "analytic": p_spike,
                "value": err1, "limit": tol1, "unit": "abs. error (4 sigma)",
                "pass": bool(err1 <= tol1)})

    # 2 pairwise correlation equals rho, for three values
    for rho in (0.2, 0.5, 0.9):
        tr = correlated_trains(n_inputs, steps, p_spike, rho, seed + 1)
        m = measured(tr)
        se = math.sqrt(max(1e-12, (1 - rho * rho)) / steps)
        err = abs(m["corr"] - rho)
        out.append({"name": f"Pairwise correlation equals rho = {rho}", "numeric": m["corr"], "analytic": rho,
                    "value": err, "limit": 4 * se, "unit": "abs. error (4 sigma)",
                    "pass": bool(err <= 4 * se)})

    # 3 rho = 1 makes every input identical
    same = correlated_trains(n_inputs, steps // 4, p_spike, 1.0, seed + 2)
    identical = all(len(set(row)) <= 1 for row in same)
    out.append({"name": "rho = 1 gives identical channels", "numeric": float(identical), "analytic": 1.0,
                "value": 0.0 if identical else 1.0, "limit": 0.5, "unit": "boolean", "pass": bool(identical)})

    # 4 rho = 0 is independent: correlation indistinguishable from zero
    m = measured(t0)
    se0 = math.sqrt(max(1e-12, 1.0) / steps)
    out.append({"name": "rho = 0 is independent (correlation within noise of 0)", "numeric": m["corr"],
                "analytic": 0.0, "value": abs(m["corr"]), "limit": 4 * se0, "unit": "abs. error (4 sigma)",
                "pass": bool(abs(m["corr"]) <= 4 * se0)})

    # 5 monotone in rho
    measured_corr = [measured(correlated_trains(n_inputs, 2000, p_spike, r, seed + 3))["corr"]
                     for r in (0.0, 0.3, 0.6, 0.9)]
    mono = all(b > a for a, b in zip(measured_corr, measured_corr[1:]))
    out.append({"name": "Measured correlation increases with rho", "numeric": measured_corr[-1],
                "analytic": measured_corr[0], "value": 0.0 if mono else 1.0, "limit": 0.5,
                "unit": "boolean", "pass": bool(mono)})

    # 6 the network effect: correlation does not change the mean rate, but it clusters the output
    lo = network_effect(n_inputs=8, n_neurons=4, steps=800, p_spike=0.2, rho=0.0, seed=seed)
    hi = network_effect(n_inputs=8, n_neurons=4, steps=800, p_spike=0.2, rho=0.9, seed=seed)
    out.append({"name": "Correlated input raises output burstiness (Fano factor)", "numeric": hi["fano"],
                "analytic": lo["fano"], "value": 0.0 if (hi["fano"] or 0) > (lo["fano"] or 0) else 1.0,
                "limit": 0.5, "unit": "qualitative",
                "pass": bool((hi["fano"] or 0) > (lo["fano"] or 0))})

    # 7 deterministic for a seed
    a = correlated_trains(4, 50, 0.3, 0.5, 7)
    b = correlated_trains(4, 50, 0.3, 0.5, 7)
    out.append({"name": "Same seed, same trains", "numeric": float(a == b), "analytic": 1.0,
                "value": 0.0 if a == b else 1.0, "limit": 0.5, "unit": "boolean", "pass": bool(a == b)})
    return out


def public(n_inputs: int = 8, steps: int = 2000, p_spike: float = 0.2, rho: float = 0.5,
           n_neurons: int = 4, seed: int = 0) -> dict:
    """Trains, measured statistics, the network comparison and the checks."""
    trains = correlated_trains(n_inputs, steps, p_spike, rho, seed)
    m = measured(trains)
    sweep = [network_effect(n_inputs, n_neurons, min(steps, 800), p_spike, r, seed=seed)
             for r in (0.0, 0.25, 0.5, 0.75, 1.0)]
    return {
        "params": {"n_inputs": n_inputs, "steps": steps, "p_spike": p_spike, "rho": rho,
                   "n_neurons": n_neurons, "seed": seed},
        "measured": m,
        "analytic": {"rate": p_spike, "corr": rho,
                     "stderr": math.sqrt(max(1e-12, (1 - rho * rho)) / steps)},
        "raster": [[i for i, v in enumerate(row) if v] for row in trains[:120]],
        "sweep": sweep,
        "checks": run_checks(n_inputs, min(steps, 4000), p_spike, seed),
        "verification": "golden-model",
        "note": ("Exchangeable Bernoulli input: with probability rho every channel takes the same draw, "
                 "otherwise the channels draw independently. That makes rho the exact pairwise correlation "
                 "coefficient, not a tuning knob, and leaves the marginal rate at p_spike. The network "
                 "effect is variance, not mean: a shared drive makes the population fire in bursts."),
        "source": "docs/INPUTS.md (FLOW_AND_GUI section 4, 'correlated-input generator')",
    }
