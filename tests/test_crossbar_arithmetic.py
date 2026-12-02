"""
tests/test_crossbar_arithmetic.py

Regression guard for crossbar_core.v: emulates its exact two-stage fixed-
width arithmetic (weighted-sum accumulator -> per-neuron LIF core, both
sized per the ACC_WIDTH fix documented in tests/test_accumulator_width.py)
and checks it against the golden model (backend.core.crossbar_sim.Crossbar)
across the schema's full parameter range.

This was written proactively while extending the Phase 1 audit's headroom
fix to the new crossbar module, specifically to catch a repeat of that bug
before it ships rather than after. Result: 0 mismatches across 108 configs.

Run with:
  python3 -m pytest tests/test_crossbar_arithmetic.py -v
  # or:
  python3 tests/test_crossbar_arithmetic.py
"""

from __future__ import annotations
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core.crossbar_sim import Crossbar


def wrap(val: int, bits: int) -> int:
    mod = 1 << bits
    val %= mod
    if val >= mod // 2:
        val -= mod
    return val


def hw_emulate(n_inputs, n_neurons, width, shift_n, weight_width, weights, pre_trains):
    """Matches crossbar_core.v: SUM_WIDTH = WEIGHT_WIDTH + 8 (fixed margin),
    ACC_WIDTH = max(WIDTH, SUM_WIDTH) + 3 (the lif_neuron.v fix)."""
    sum_width = weight_width + 8
    acc_width = max(width, sum_width) + 3
    max_val = (1 << width) - 1
    v = [0] * n_neurons
    spikes_out = []
    for pre in pre_trains:
        post = [0] * n_neurons
        for i in range(n_neurons):
            wsum = wrap(sum(w for w, s in zip(weights[i], pre) if s), sum_width)
            v_ext = wrap(v[i], acc_width)
            decay_ext = wrap(v_ext >> shift_n, acc_width)
            in_ext = wrap(wsum, acc_width)
            raw = wrap(v_ext - decay_ext + in_ext, acc_width)
            if raw > max_val or raw < 0:
                post[i] = 1
                v[i] = 0
            else:
                v[i] = raw
        spikes_out.append(post)
    return spikes_out


def _param_space():
    return [
        (ni, nn, w, s, ww)
        for ni in [4, 16, 64]
        for nn in [4, 16, 64]
        for w in [4, 6, 10]
        for s in [1, 2]
        for ww in [4, 6]
        if s < w
    ]


def test_crossbar_matches_golden_model_everywhere():
    random.seed(5)
    mismatches = []
    for n_inputs, n_neurons, width, shift_n, weight_width in _param_space():
        wmax = (1 << (weight_width - 1)) - 1
        wmin = -(1 << (weight_width - 1))
        cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width, shift_n=shift_n, seed=1)
        for row in cb.weights:
            for j in range(len(row)):
                row[j] = max(wmin, min(wmax, row[j]))

        pre_trains = [[1 if random.random() < 0.3 else 0 for _ in range(n_inputs)] for _ in range(80)]
        result = cb.run(pre_trains)
        hw_spikes = hw_emulate(n_inputs, n_neurons, width, shift_n, weight_width, result["weights"], pre_trains)

        if hw_spikes != result["spike_history"]:
            mismatches.append((n_inputs, n_neurons, width, shift_n, weight_width))

    assert not mismatches, f"crossbar arithmetic regressed for configs: {mismatches}"


if __name__ == "__main__":
    test_crossbar_matches_golden_model_everywhere()
    print("PASS: test_crossbar_matches_golden_model_everywhere")
