"""
tests/test_stdp_hardware_timing.py

Sanity checks for python/crossbar_stdp_golden.py (the cycle-accurate,
hardware-timing-matched STDP model). Doesn't (and can't, without an actual
RTL simulation) prove hdl/stdp_update.v is correct -- but it does prove
the golden model itself is internally sound, which is the model
hdl/crossbar_stdp_tb.v's test vectors are generated from.
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core.crossbar_sim import Crossbar, random_poisson_spike_trains
from backend.core.stdp import WEIGHT_MIN, WEIGHT_MAX
from python.crossbar_stdp_golden import HwTimingStdpCrossbar


def _make_run(seed=3, n_inputs=6, n_neurons=3, steps=400, p_spike=0.1):
    init_cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=6, shift_n=2, seed=seed)
    weights = [row[:] for row in init_cb.weights]
    trains = random_poisson_spike_trains(n_inputs, steps, p_spike=p_spike, seed=seed)
    hw = HwTimingStdpCrossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=6, shift_n=2, weights=weights)
    return hw.run(trains), weights


def test_weights_stay_within_bounds_throughout():
    result, _ = _make_run()
    for snapshot in result["weight_history"]:
        for row in snapshot:
            for w in row:
                assert WEIGHT_MIN <= w <= WEIGHT_MAX, f"weight {w} out of bounds"


def test_deterministic_given_same_seed():
    result_a, _ = _make_run(seed=7)
    result_b, _ = _make_run(seed=7)
    assert result_a["final_weights"] == result_b["final_weights"]
    assert result_a["spike_history"] == result_b["spike_history"]


def test_weights_actually_change_over_a_long_run():
    result, init_weights = _make_run(steps=400)
    assert result["final_weights"] != init_weights, "STDP should have modified at least one weight"


def test_no_spikes_means_no_weight_changes():
    """With an all-zero input (no spikes ever), nothing should ever be
    enqueued, so weights must stay exactly at their initial values."""
    n_inputs, n_neurons = 4, 4
    init_cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=6, shift_n=2, seed=1)
    weights = [row[:] for row in init_cb.weights]
    trains = [[0] * n_inputs for _ in range(200)]
    hw = HwTimingStdpCrossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=6, shift_n=2, weights=weights)
    result = hw.run(trains)
    assert result["final_weights"] == weights
    assert sum(sum(r) for r in result["spike_history"]) == 0


if __name__ == "__main__":
    test_weights_stay_within_bounds_throughout()
    print("PASS: test_weights_stay_within_bounds_throughout")
    test_deterministic_given_same_seed()
    print("PASS: test_deterministic_given_same_seed")
    test_weights_actually_change_over_a_long_run()
    print("PASS: test_weights_actually_change_over_a_long_run")
    test_no_spikes_means_no_weight_changes()
    print("PASS: test_no_spikes_means_no_weight_changes")
