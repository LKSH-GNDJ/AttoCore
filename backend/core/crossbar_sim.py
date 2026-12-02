"""
backend/core/crossbar_sim.py

Phase 2, impact pick #1: a small all-to-all synaptic crossbar connecting
N_INPUTS pre-synaptic sources to N_NEURONS post-synaptic LIF neurons, per
the PRD's "neurosynaptic crossbar topology" section.

Weight precision matches the PRD's stated target: 3-bit magnitude + 1-bit
sign (i.e. signed weights in [-7, 7], stored as 4 bits total).

This is the same fixed-point arithmetic as backend/core/lif_sim.py's
simulate_fixed_point, vectorized across neurons and driven by a per-cycle
binary pre-synaptic spike vector instead of a pre-summed weighted_in.

Original implementation, no third-party code copied.
"""

from __future__ import annotations
import random

WEIGHT_MIN, WEIGHT_MAX = -7, 7  # 3-bit magnitude + 1-bit sign


class Crossbar:
    def __init__(self, n_inputs: int, n_neurons: int, width: int = 6, shift_n: int = 2,
                 weights: list[list[int]] | None = None, seed: int | None = None):
        if shift_n >= width:
            raise ValueError("shift_n must be < width")
        self.n_inputs = n_inputs
        self.n_neurons = n_neurons
        self.width = width
        self.shift_n = shift_n
        self.max_val = (1 << width) - 1

        rng = random.Random(seed)
        if weights is not None:
            if len(weights) != n_neurons or any(len(row) != n_inputs for row in weights):
                raise ValueError("weights must be n_neurons x n_inputs")
            self.weights = [row[:] for row in weights]
        else:
            self.weights = [
                [rng.randint(WEIGHT_MIN, WEIGHT_MAX) for _ in range(n_inputs)]
                for _ in range(n_neurons)
            ]

        self.v = [0] * n_neurons

    def clamp_weights(self):
        for row in self.weights:
            for j, w in enumerate(row):
                row[j] = max(WEIGHT_MIN, min(WEIGHT_MAX, w))

    def step(self, pre_spikes: list[int]) -> list[int]:
        """One clock cycle. pre_spikes: binary vector, length n_inputs.
        Returns the binary post-synaptic spike vector, length n_neurons."""
        if len(pre_spikes) != self.n_inputs:
            raise ValueError(f"expected {self.n_inputs} pre-synaptic inputs, got {len(pre_spikes)}")

        post_spikes = [0] * self.n_neurons
        for i in range(self.n_neurons):
            weighted_in = sum(w for w, s in zip(self.weights[i], pre_spikes) if s)
            v = self.v[i]
            decay = v >> self.shift_n
            raw = v - decay + weighted_in
            if raw > self.max_val or raw < 0:
                post_spikes[i] = 1
                self.v[i] = 0
            else:
                self.v[i] = raw
        return post_spikes

    def run(self, pre_spike_trains: list[list[int]]) -> dict:
        """pre_spike_trains: list of per-cycle pre-synaptic spike vectors
        (T x n_inputs). Returns per-neuron v_trace and spike raster
        (T x n_neurons each)."""
        v_history, spike_history = [], []
        for pre_spikes in pre_spike_trains:
            spikes = self.step(pre_spikes)
            v_history.append(self.v[:])
            spike_history.append(spikes)
        return {
            "v_history": v_history,      # T x n_neurons
            "spike_history": spike_history,  # T x n_neurons
            "weights": [row[:] for row in self.weights],
            "n_inputs": self.n_inputs,
            "n_neurons": self.n_neurons,
        }


def random_poisson_spike_trains(n_inputs: int, steps: int, p_spike: float = 0.15,
                                 seed: int | None = None) -> list[list[int]]:
    """Simple Bernoulli approximation of a Poisson spike train per input
    channel, for demo/test stimulus."""
    rng = random.Random(seed)
    return [[1 if rng.random() < p_spike else 0 for _ in range(n_inputs)] for _ in range(steps)]
