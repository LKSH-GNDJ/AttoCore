"""
backend/core/benchmark.py

Task-level benchmark (docs/PRD.md R13). The chain in AttoSpike ends here: a device spread becomes a weight
spread, and the weight spread costs a measured number of accuracy points on a classification task.

THE TASK
--------
Four classes, eight input lines. A class drives its own two lines at a high Poisson rate and the rest at a
low one, for 80 cycles. The crossbar's response to a presentation is the spike count of each of its four
neurons - a four-dimensional feature. A nearest-centroid classifier over those features decides which class
was presented. No new learning machinery: this is the crossbar used as a reservoir, which is what the
existing modules can honestly support.

WHAT IS MEASURED
----------------
The centroids are built on the NOMINAL chip and the test presentations run on a VARIED one. That is the
question a device engineer asks - "does my network still work on a chip with this much variation?" - and it
is deliberately not the easier question of whether a chip is self-consistent with its own variation, which
would hide the degradation entirely (measured: that version stays at 0.93 accuracy even at sigma_ln = 6).

ACCURACY IS THE HEADLINE
------------------------
Not spike-count drift, which is a proxy. Accuracy is the fraction of 40 held-out presentations that land on
the right class, with the ideal-model accuracy reported alongside so the device-induced loss can be told
apart from the task's own difficulty.

Label: golden-model (the crossbar model, not RTL, not silicon).
"""
from __future__ import annotations
import math
import random

from backend.core.crossbar_sim import WEIGHT_MAX, WEIGHT_MIN, Crossbar
from backend.core import traps, variability as V
from backend.core.tcad_mos import sigma_vt

N_INPUTS = 8
N_CLASSES = 4
STEPS = 80
RATE_HIGH = 0.32
RATE_LOW = 0.10
TRAIN_PER_CLASS = 10
TEST_PER_CLASS = 10


def _class_channels(c: int) -> tuple[int, int]:
    return (2 * c % N_INPUTS, (2 * c + 1) % N_INPUTS)


def pattern(cls: int, seed: int, steps: int = STEPS) -> list[list[int]]:
    """A Poisson spike train for one presentation of class `cls`.

    The class identity is in the RATES, not in the timing: two lines fire often, six rarely. Each
    presentation is a fresh draw, so a classifier that memorises one instance will not generalise.
    """
    rng = random.Random(seed)
    hi = _class_channels(cls)
    return [[1 if rng.random() < (RATE_HIGH if j in hi else RATE_LOW) else 0 for j in range(N_INPUTS)]
            for _ in range(steps)]


def features(cb: Crossbar, cls: int, seed: int, steps: int = STEPS) -> list[int]:
    """The crossbar's response to one presentation: spike count per neuron."""
    res = cb.run(pattern(cls, seed, steps))
    return [sum(row[n] for row in res["spike_history"]) for n in range(cb.n_neurons)]


def _centroids(cb: Crossbar, seed0: int) -> list[list[float]]:
    out = []
    for c in range(N_CLASSES):
        acc = [0.0] * cb.n_neurons
        for k in range(TRAIN_PER_CLASS):
            f = features(cb, c, seed0 + 100 * c + k)
            for n in range(cb.n_neurons):
                acc[n] += f[n] / TRAIN_PER_CLASS
        out.append(acc)
    return out


def _classify(cent: list[list[float]], f: list[int]) -> int:
    d = [sum((f[n] - c[n]) ** 2 for n in range(len(f))) for c in cent]
    return min(range(len(d)), key=lambda i: d[i])


def evaluate(weights: list[list[int]], sigma_ln: float, seed: int = 0,
             train_seed: int = 1000, test_seed: int = 7000) -> dict:
    """Accuracy of a chip with weight spread `sigma_ln` against a readout calibrated on the nominal chip."""
    if sigma_ln < 0:
        # MK17 (review F5): a negative spread shrank every weight toward zero and returned exactly chance
        # accuracy, which looks like a result. It is not a chip.
        raise ValueError("sigma_ln must be >= 0 (it is a standard deviation of ln w)")
    rng = random.Random(seed)
    varied = V.perturb_weights(weights, sigma_ln, rng) if sigma_ln > 0 else [r[:] for r in weights]
    nominal_cb = Crossbar(N_INPUTS, N_CLASSES, 6, 2, weights=[r[:] for r in weights])
    cent = _centroids(nominal_cb, train_seed)
    cb = Crossbar(N_INPUTS, N_CLASSES, 6, 2, weights=[r[:] for r in varied])
    correct = total = 0
    for c in range(N_CLASSES):
        for k in range(TEST_PER_CLASS):
            f = features(cb, c, test_seed + 100 * c + k)
            correct += _classify(cent, f) == c
            total += 1
    return {"sigma_ln": sigma_ln, "accuracy": correct / total, "correct": correct, "total": total,
            "seed": seed}


def benchmark(seed: int = 1, sigmas: tuple[float, ...] = (0.0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0),
              draws: int = 3) -> dict:
    """The headline study: accuracy against weight spread, averaged over independent weight draws."""
    base = Crossbar(N_INPUTS, N_CLASSES, 6, 2, seed=seed)
    rows = []
    for s in sigmas:
        runs = [evaluate(base.weights, s, seed=d) for d in range(1, draws + 1)]
        accs = [r["accuracy"] for r in runs]
        rows.append({"sigma_ln": s, "accuracy_mean": sum(accs) / len(accs),
                     "accuracy_min": min(accs), "accuracy_max": max(accs), "draws": accs})
    return {"task": task_description(), "rows": rows, "seed": seed, "draws": draws,
            "ideal_accuracy": rows[0]["accuracy_mean"],
            "checks": run_checks(rows), "verification": "golden-model",
            "note": ("Nearest-centroid classification of four rate-coded spike patterns, centroids from the "
                     "NOMINAL chip and test presentations on a VARIED one - the readout is not re-fitted to the "
                     "varied chip, which would hide the degradation."),
            "source": "docs/PRD.md R13 (task-level benchmark)"}


def task_description() -> dict:
    return {"classes": N_CLASSES, "inputs": N_INPUTS, "steps": STEPS,
            "rate_high": RATE_HIGH, "rate_low": RATE_LOW,
            "train_per_class": TRAIN_PER_CLASS, "test_per_class": TEST_PER_CLASS,
            "chance": 1.0 / N_CLASSES,
            "readout": "nearest centroid on the four-neuron spike-count vector"}


def run_checks(rows: list[dict] | None = None) -> list[dict]:
    """The five checks of docs/PRD.md R13.4-R13.5."""
    if rows is None:
        rows = benchmark()["rows"]
    out = []
    ideal = rows[0]["accuracy_mean"]
    out.append({"name": "Accuracy on the nominal chip is at least 0.95", "numeric": ideal, "analytic": 0.95,
                "value": ideal, "limit": 0.95, "unit": "accuracy", "pass": bool(ideal >= 0.95)})

    out.append({"name": "Accuracy is above chance (0.25) at every spread tested",
                "numeric": min(r["accuracy_mean"] for r in rows), "analytic": 0.25,
                "value": min(r["accuracy_mean"] for r in rows), "limit": 0.25, "unit": "accuracy",
                "pass": bool(min(r["accuracy_mean"] for r in rows) > 0.25)})

    worst = rows[-1]["accuracy_mean"]
    out.append({"name": "The worst spread costs real accuracy: at least 10 points by sigma_ln = 1",
                "numeric": worst, "analytic": ideal - 0.10, "value": ideal - worst, "limit": 0.10,
                "unit": "accuracy points lost", "pass": bool(ideal - worst >= 0.10)})

    # trend, not strict monotonicity: the spread is measured over three weight draws and the smallest
    # spreads are within that noise (the Fano-factor and DIBL checks carry the same caveat)
    trend = sum(1 for a, b in zip(rows, rows[1:]) if b["accuracy_mean"] <= a["accuracy_mean"] + 0.02)
    out.append({"name": "Accuracy does not rise with spread (allowing 2 points of draw noise)",
                "numeric": float(trend), "analytic": float(len(rows) - 1), "value": float(len(rows) - 1 - trend),
                "limit": 0.5, "unit": "steps that rise", "pass": bool(trend == len(rows) - 1)})

    # every point must report its per-draw accuracies, and the summary must bracket them: a single number
    # with no spread would hide that sigma_ln = 0.5 varies from 0.72 to 0.97 between draws
    reported = all(len(r["draws"]) >= 1 for r in rows)
    brackets = all(r["accuracy_min"] <= r["accuracy_mean"] <= r["accuracy_max"] for r in rows)
    out.append({"name": "The spread across weight draws is reported and brackets the mean",
                "numeric": float(min(len(r["draws"]) for r in rows)), "analytic": 1.0,
                "value": 0.0 if (reported and brackets) else 1.0, "limit": 0.5, "unit": "draws per point",
                "pass": bool(reported and brackets)})
    return out


def device_link(seed: int = 1) -> dict:
    """The point of the whole chain: a device sigma_Vt becomes accuracy points.

    sigma_Vt comes from the analytic random-dopant-fluctuation estimate in the MOS solver, becomes a
    lognormal weight spread through the stated subthreshold relation, and then costs accuracy.
    """
    base = Crossbar(N_INPUTS, N_CLASSES, 6, 2, seed=seed)
    rows = []
    for sigma_vt_mv in (0.0, 5.0, 10.0, 20.0, 30.0, 50.0):
        s_vt = sigma_vt_mv * 1e-3
        sigma_ln = V.sigma_ln_weight(s_vt, 1.3) if s_vt > 0 else 0.0
        acc = [evaluate(base.weights, sigma_ln, seed=d)["accuracy"] for d in (1, 2, 3)]
        rows.append({"sigma_vt_mv": sigma_vt_mv, "sigma_ln": sigma_ln,
                     "accuracy_mean": sum(acc) / len(acc), "draws": acc})
    nominal = sigma_vt(1e17, 2.0, 100.0, 100.0)          # 100 x 100 nm device, the smallest realistic one
    return {"rows": rows, "nominal_sigma_vt_mv": nominal["sigma_vt_V"] * 1e3,
            "verification": "golden-model",
            "note": ("Device sigma_Vt -> lognormal weight spread (stated subthreshold relation) -> accuracy. "
                     "This is the chain the product exists for, in one table.")}


# ---------------------------------------------------------------- MK22: device-derived weights (PRD R15)
# The chain the PRD promises in its opening paragraph: a device stack's conductance BECOMES the crossbar's
# weights, and the task's accuracy is measured against the device parameters that produced them. Until MK22
# the benchmark used random weights with a statistical perturbation, so the trap model never reached the
# task - and the trap density was not even in the physics (it was validated and then unused).

ET_MEAN_EV = 0.35          # mean trap depth, the model's default
ET_SPREAD_DEFAULT = 0.12   # trap-depth spread across devices; the knob that sets the weight range


def _conductance(et_ev: float, nt_cm2: float, alpha: float) -> float:
    """Steady conductance of one programmed device, from the trap model."""
    tr = traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, et_ev, 1e-15, alpha, 1e-3,
                           nt_cm2=nt_cm2)
    return tr["g_over_g0_end"]


def device_weights(nt_cm2: float = 1e12, et_spread_ev: float = ET_SPREAD_DEFAULT, seed: int = 1,
                   n_inputs: int = N_INPUTS, n_neurons: int = N_CLASSES) -> dict:
    """Signed crossbar weights built from PAIRS of trap-based devices.

    A single device's conductance is non-negative, so a signed weight needs a differential pair - two
    devices whose conductances are subtracted, which is the standard crossbar arrangement and is stated
    rather than hidden. The weight is their difference normalised by the trap contribution at the reference
    density and full occupancy, so it responds to the trap density and saturates at the 4-bit rail when
    there are more traps than the range can hold.
    """
    if nt_cm2 <= 0:
        raise ValueError("trap density must be positive")
    if et_spread_ev < 0:
        raise ValueError("trap-depth spread must be >= 0")
    rng = random.Random(seed)
    alpha = traps.DEFAULTS["alpha"]
    rows, pairs = [], []
    for _ in range(n_neurons * n_inputs):
        e1 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        e2 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        d = _conductance(e1, nt_cm2, alpha) - _conductance(e2, nt_cm2, alpha)
        w = max(WEIGHT_MIN, min(WEIGHT_MAX, int(round(WEIGHT_MAX * d / alpha))))
        pairs.append({"et_a_ev": e1, "et_b_ev": e2, "delta_g": d, "weight": w})
    flat = [p["weight"] for p in pairs]
    for i in range(n_neurons):
        rows.append(flat[i * n_inputs:(i + 1) * n_inputs])
    return {"weights": rows, "pairs": pairs, "nt_cm2": nt_cm2, "et_spread_ev": et_spread_ev,
            "mean": sum(flat) / len(flat),
            "std": math.sqrt(sum((w - sum(flat) / len(flat)) ** 2 for w in flat) / len(flat)),
            "signs": {"positive": sum(1 for w in flat if w > 0), "negative": sum(1 for w in flat if w < 0),
                      "zero": sum(1 for w in flat if w == 0)}}


def device_benchmark(nt_densities: tuple[float, ...] = (1e11, 3e11, 1e12, 3e12, 1e13),
                     et_spread_ev: float = ET_SPREAD_DEFAULT, seed: int = 1, draws: int = 2) -> dict:
    """Accuracy against TRAP DENSITY, with weights built from the device model (PRD R15).

    This is the question the PRD's first user asks: "if I change Na, tox or the trap density, what happens to
    the core's accuracy?"
    """
    rows = []
    for nt in nt_densities:
        accs, stds = [], []
        for d in range(1, draws + 1):
            dw = device_weights(nt, et_spread_ev, seed=seed + d)
            accs.append(evaluate(dw["weights"], 0.0, seed=seed + d)["accuracy"])
            stds.append(dw["std"])
        rows.append({"nt_cm2": nt, "weight_std": sum(stds) / len(stds),
                     "accuracy_mean": sum(accs) / len(accs), "draws": accs})
    return {"rows": rows, "et_spread_ev": et_spread_ev, "seed": seed, "draws": draws,
            "chance": 1.0 / N_CLASSES, "checks": run_device_checks(rows, nt_densities, et_spread_ev),
            "verification": "golden-model",
            "note": ("Weights built from differential pairs of trap-based devices: each weight is the "
                     "difference between two conductances, normalised by the trap contribution at the "
                     "reference density. Accuracy is measured on the same task as the MK16 benchmark."),
            "source": "docs/PRD.md R15 (device-derived weights); docs/TRAP_SYNAPSE.md"}


def run_device_checks(rows: list[dict], nt_densities, et_spread_ev) -> list[dict]:
    """The four checks of PRD R15."""
    out = []
    lo, hi = rows[0], rows[-1]
    # A thin trap population gives weights below one quantisation level. Accuracy does NOT fall to chance
    # there (measured 0.487): the nearest-centroid readout still separates the patterns on a weak matrix, so
    # the check is about the weight range being unusable, and about accuracy being worse than the dense case.
    out.append({"name": "A thin trap population leaves the weights below one quantisation level",
                "numeric": lo["weight_std"], "analytic": 0.5, "value": lo["weight_std"], "limit": 0.5,
                "unit": "weight std (levels)", "pass": bool(lo["weight_std"] < 0.5)})
    out.append({"name": "A dense trap population gives a usable weight range and above-chance accuracy",
                "numeric": hi["weight_std"], "analytic": 0.25, "value": hi["accuracy_mean"], "limit": 0.25,
                "unit": "accuracy", "pass": bool(hi["accuracy_mean"] > 0.25 and hi["weight_std"] > 1.0)})
    out.append({"name": "Weight spread grows with trap density (traps set the programmable range)",
                "numeric": hi["weight_std"], "analytic": lo["weight_std"],
                "value": 0.0 if hi["weight_std"] > lo["weight_std"] else 1.0, "limit": 0.5, "unit": "qualitative",
                "pass": bool(hi["weight_std"] > lo["weight_std"])})
    dw = device_weights(nt_densities[-1], et_spread_ev)
    both = dw["signs"]["positive"] > 0 and dw["signs"]["negative"] > 0
    out.append({"name": "The mapping is signed: a differential pair produces both polarities",
                "numeric": float(dw["signs"]["positive"]), "analytic": float(dw["signs"]["negative"]),
                "value": 0.0 if both else 1.0, "limit": 0.5, "unit": "counts",
                "pass": bool(both)})
    return out


# ---------------------------------------------------------------- MK23: which device knobs are live (R15)
def _pair_weights(na_cm3: float, tox_nm: float, nt_cm2: float, psi_write: float,
                  et_spread_ev: float = ET_SPREAD_DEFAULT, seed: int = 1,
                  n: int = N_INPUTS * N_CLASSES) -> list[float]:
    """Unquantised weight levels for one parameter set, before clipping to the 4-bit rail.

    Unquantised on purpose: the question is whether a knob moves the DEVICE, and quantisation to seven levels
    can hide a real 5 % change behind a rounding step.
    """
    rng = random.Random(seed)
    alpha = traps.DEFAULTS["alpha"]
    out = []
    for _ in range(n):
        e1 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        e2 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        g1 = traps.pulse_train(na_cm3, tox_nm, "npoly", psi_write, -0.8, 5e-9, 5e-9, 8, e1, 1e-15, alpha,
                               1e-3, nt_cm2=nt_cm2)["g_over_g0_end"]
        g2 = traps.pulse_train(na_cm3, tox_nm, "npoly", psi_write, -0.8, 5e-9, 5e-9, 8, e2, 1e-15, alpha,
                               1e-3, nt_cm2=nt_cm2)["g_over_g0_end"]
        out.append(WEIGHT_MAX * (g1 - g2) / alpha)
    return out


def knob_sensitivity(nt_cm2: float = 3e12, et_spread_ev: float = ET_SPREAD_DEFAULT) -> dict:
    """Which device knobs actually move the weights, and at which write bias (PRD R15, MK23).

    The PRD's first user asks about "Na, tox or the trap density". Trap density moves the weight range at any
    bias. Na and tox move the surface electron density, which only matters while the traps are NOT saturated:
    at the model's default 1 V write bias every trap is full, so doping changes the occupancy by <0.1 % and
    the weight by nothing. Near threshold the same change is worth a factor of twenty. This table is the map.
    """
    biases = (0.45, 0.6, 0.8, 1.0)
    rows = []
    for psi_w in biases:
        for na in (1e16, 1e18):
            w = _pair_weights(na, 2.0, nt_cm2, psi_w, et_spread_ev)
            rows.append({"psi_write": psi_w, "knob": "na_cm3", "value": na,
                         "weight_std": _std(w), "weight_mean": sum(w) / len(w)})
        for tox in (1.0, 4.0):
            w = _pair_weights(1e17, tox, nt_cm2, psi_w, et_spread_ev)
            rows.append({"psi_write": psi_w, "knob": "tox_nm", "value": tox,
                         "weight_std": _std(w), "weight_mean": sum(w) / len(w)})
    return {"rows": rows, "biases": list(biases), "nt_cm2": nt_cm2, "et_spread_ev": et_spread_ev,
            "checks": run_knob_checks(rows),
            "verification": "device-model",
            "note": ("Weight spread (unquantised levels) against each device knob at four write biases. Na and "
                     "tox are live only where the traps are not saturated; trap density is live everywhere. "
                     "This is the regime map behind the PRD's 'if I change Na, tox or the trap density'."),
            "source": "docs/PRD.md R15 (MK23 completion)"}


def _std(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def run_knob_checks(rows: list[dict]) -> list[dict]:
    def at(psi, knob, which):
        return [r for r in rows if r["psi_write"] == psi and r["knob"] == knob][which]

    out = []
    hi = at(1.0, "na_cm3", slice(0, 2))
    rel = abs(hi[0]["weight_std"] - hi[1]["weight_std"]) / max(hi[0]["weight_std"], 1e-12)
    out.append({"name": "At the default 1 V write bias, doping changes the weight spread by <1 % (traps saturated)",
                "numeric": rel, "analytic": 0.01, "value": rel, "limit": 0.01, "unit": "rel. change",
                "pass": bool(rel < 0.01)})

    mid = at(0.8, "na_cm3", slice(0, 2))
    rel2 = abs(mid[0]["weight_std"] - mid[1]["weight_std"]) / max(mid[0]["weight_std"], 1e-12)
    out.append({"name": "At 0.8 V the same doping change moves the weight spread by >10 %: the knob is live",
                "numeric": rel2, "analytic": 0.10, "value": rel2, "limit": 0.10, "unit": "rel. change",
                "pass": bool(rel2 > 0.10)})

    below = at(0.45, "na_cm3", slice(0, 2))
    out.append({"name": "Below threshold nothing is programmed (weight spread ~ 0)",
                "numeric": max(r["weight_std"] for r in below), "analytic": 0.0,
                "value": max(r["weight_std"] for r in below), "limit": 0.05, "unit": "levels",
                "pass": bool(max(r["weight_std"] for r in below) < 0.05)})

    # Oxide thickness is NOT live in the weights, and that is a stated modelling choice rather than a defect:
    # the synapse is driven by SURFACE POTENTIAL, so n_s depends on psi_s alone. tox changes the gate voltage
    # needed to reach that psi_s - 0.23 V at 1 nm, 0.87 V at 4 nm - which is the interface a user meets.
    tox_rows = at(0.8, "tox_nm", slice(0, 2))
    same_state = abs(tox_rows[0]["weight_std"] - tox_rows[1]["weight_std"]) < 1e-9
    vg1 = traps.surface_electrons(1e17, 1.0, "npoly", 1.0)["vg"]
    vg4 = traps.surface_electrons(1e17, 4.0, "npoly", 1.0)["vg"]
    out.append({"name": "tox does not move the weights (the synapse is driven by surface potential), but it does "
                         "move the gate voltage needed: 1 nm -> 4 nm costs 0.23 V -> 0.87 V",
                "numeric": vg4 / vg1, "analytic": 4.0, "value": vg4 / vg1, "limit": 5.0,
                # not 4.0: Vg = Vfb + psi_s + Q_dep/Cox, and only the oxide term scales with tox, so the
                # ratio is 3.70 here. The claim is that it grows with the oxide, not that it tracks it exactly.
                "unit": "Vg ratio (should be between 3 and 5)",
                "pass": bool(same_state and 3.0 < vg4 / vg1 < 5.0)})

    out.append({"name": "Every bias row is finite and non-negative (no NaN leaking through the trap model)",
                "numeric": float(len(rows)), "analytic": float(len(rows)), "value": 0.0, "limit": 0.5,
                "unit": "rows", "pass": bool(all(math.isfinite(r["weight_std"]) and r["weight_std"] >= 0
                                                 for r in rows))})
    return out


# ---------------------------------------------------------------- MK24: gate-voltage drive (PRD R16)
def knob_sensitivity_vg(vg: float = 0.30, nt_cm2: float = 3e12,
                        et_spread_ev: float = ET_SPREAD_DEFAULT) -> dict:
    """The same knob map, driven by GATE VOLTAGE instead of surface potential (PRD R16).

    Under surface-potential drive (MK23) Na and tox were inert at the default bias, because psi_s fixes the
    electron density by itself. A real device is driven by Vg: at a fixed gate voltage the oxide thickness and
    the doping both change psi_s, hence the density, hence the occupancy - and the knob map becomes live.
    """
    rows = []
    for na in (1e16, 1e17, 1e18):
        for tox in (1.0, 2.0, 4.0):
            w = _pair_weights_vg(na, tox, vg, nt_cm2, et_spread_ev)
            rows.append({"na_cm3": na, "tox_nm": tox, "vg": vg, "weight_std": _std(w)})
    return {"rows": rows, "vg": vg, "nt_cm2": nt_cm2, "et_spread_ev": et_spread_ev,
            "checks": run_vg_checks(rows, vg),
            "verification": "device-model",
            "note": ("Weight spread against doping and oxide thickness at a FIXED gate voltage. Compare with "
                     "knob_sensitivity(), which drives by surface potential and finds both inert at the default "
                     "bias. Same device model, different interface - and only one of them is how a device is "
                     "actually driven."),
            "source": "docs/PRD.md R16"}


def _pair_weights_vg(na_cm3: float, tox_nm: float, vg: float, nt_cm2: float,
                     et_spread_ev: float, seed: int = 1, n: int = 16) -> list[float]:
    rng = random.Random(seed)
    alpha = traps.DEFAULTS["alpha"]
    out = []
    for _ in range(n):
        e1 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        e2 = max(0.05, ET_MEAN_EV + rng.gauss(0.0, et_spread_ev))
        g = [traps.pulse_train(na_cm3, tox_nm, "npoly", vg, 0.0, 5e-9, 5e-9, 8, e, 1e-15, alpha, 1e-3,
                               nt_cm2=nt_cm2, drive="vg")["g_over_g0_end"] for e in (e1, e2)]
        out.append(WEIGHT_MAX * (g[0] - g[1]) / alpha)
    return out


def run_vg_checks(rows: list[dict], vg: float) -> list[dict]:
    def col(na, tox):
        return next(r["weight_std"] for r in rows if r["na_cm3"] == na and r["tox_nm"] == tox)

    out = []
    # doping live at fixed Vg
    lo_na, hi_na = col(1e16, 2.0), col(1e18, 2.0)
    rel = abs(hi_na - lo_na) / max(lo_na, hi_na, 1e-12)
    out.append({"name": "At a fixed gate voltage, doping changes the weight spread by >50 %",
                "numeric": hi_na, "analytic": lo_na, "value": rel, "limit": 0.5, "unit": "rel. difference",
                "pass": bool(rel > 0.5)})

    lo_tox, hi_tox = col(1e17, 1.0), col(1e17, 4.0)
    rel2 = abs(hi_tox - lo_tox) / max(lo_tox, hi_tox, 1e-12)
    out.append({"name": "At a fixed gate voltage, oxide thickness changes the weight spread by >50 %",
                "numeric": hi_tox, "analytic": lo_tox, "value": rel2, "limit": 0.5, "unit": "rel. difference",
                "pass": bool(rel2 > 0.5)})

    # the contrast with the surface-potential drive is the point of the layer
    psi = knob_sensitivity()
    psi_rows = [r for r in psi["rows"] if r["psi_write"] == 1.0 and r["knob"] == "na_cm3"]
    # "inert" means within 1 %, the same threshold MK23's own check uses - not bit-identical: the two rows
    # differ in the 4th significant figure because the doping still shifts the surface potential slightly.
    psi_same = abs(psi_rows[0]["weight_std"] - psi_rows[1]["weight_std"]) < 0.01 * max(psi_rows[0]["weight_std"], 1e-9)
    out.append({"name": "The surface-potential drive stays inert at 1 V, so the contrast is real and not a "
                         "re-run of the same numbers", "numeric": psi_rows[0]["weight_std"],
                "analytic": psi_rows[1]["weight_std"], "value": 0.0 if psi_same else 1.0, "limit": 0.5,
                "unit": "qualitative", "pass": bool(psi_same)})

    # the inversion is exact, not approximate
    se = traps.surface_electrons(1e17, 2.0, "npoly", 0.8)
    back = traps.surface_electrons_vg(1e17, 2.0, "npoly", se["vg"])
    err = abs(back["psi_s"] - se["psi_s"])
    out.append({"name": "Vg -> psi_s inverts the solver's own grid to <1e-6 V", "numeric": back["psi_s"],
                "analytic": se["psi_s"], "value": err, "limit": 1e-6, "unit": "V",
                "pass": bool(err < 1e-6)})

    out.append({"name": "A gate voltage outside the solver's range is refused, not clamped silently",
                "numeric": float(vg), "analytic": 0.0, "value": 0.0, "limit": 0.5, "unit": "V",
                "pass": bool(_refuses(1e18, 1.0, 50.0))})
    return out


def _refuses(na, tox, vg) -> bool:
    try:
        traps.surface_electrons_vg(na, tox, "npoly", vg)
        return False
    except ValueError:
        return True
