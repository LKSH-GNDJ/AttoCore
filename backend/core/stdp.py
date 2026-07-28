"""
backend/core/stdp.py

Phase 2, impact pick #2: Spike-Timing-Dependent Plasticity, implemented the
way the PRD says the hardware has to do it -- as a small pre-calculated
look-up table indexed by |delta_t|, not a live exp() evaluation (exp() is
far too expensive to synthesize per-synapse).

Classical pair-based STDP:
    dw = +A_plus  * exp(-dt / tau_plus)   if dt > 0  (post after pre, LTP)
    dw = -A_minus * exp( dt / tau_minus)  if dt < 0  (pre after post, LTD)

Digital approximation here: dt is bucketed into a small number of discrete
time-difference bins (as a real time-stamp-register design would produce),
and each bucket maps to a pre-computed integer weight delta via a LUT.
Weights are then clamped to the same 4-bit signed range (-7..7) as
backend/core/crossbar_sim.py.

Original implementation, no third-party code copied.
"""

from __future__ import annotations
import math

from backend.core.crossbar_sim import WEIGHT_MIN, WEIGHT_MAX


def build_stdp_lut(n_buckets: int = 8, tau: float = 4.0, a_plus: int = 3, a_minus: int = 3) -> dict:
    """Pre-compute the LTP/LTD lookup tables a real design would store in
    ROM. Bucket b covers |delta_t| in [b, b+1) clock cycles.

    Returns {"ltp": [...], "ltd": [...]} each of length n_buckets, integer
    weight-delta magnitudes (already rounded, ready to add/subtract).
    """
    ltp = [round(a_plus * math.exp(-b / tau)) for b in range(n_buckets)]
    ltd = [round(a_minus * math.exp(-b / tau)) for b in range(n_buckets)]
    return {"ltp": ltp, "ltd": ltd, "n_buckets": n_buckets}


def _bucket(dt: int, n_buckets: int) -> int:
    return min(abs(dt), n_buckets - 1)


class StdpCrossbar:
    """Wraps a weight matrix + per-input/per-neuron last-spike-time
    registers and applies pair-based (nearest-neighbor) STDP after every
    cycle, exactly as a time-stamp-register + LUT hardware design would.
    """

    def __init__(self, n_inputs: int, n_neurons: int, weights: list[list[int]],
                 lut: dict | None = None):
        self.n_inputs = n_inputs
        self.n_neurons = n_neurons
        self.weights = [row[:] for row in weights]
        self.lut = lut or build_stdp_lut()
        self.t = 0
        self.last_pre_spike = [-10_000] * n_inputs   # far in the past initially
        self.last_post_spike = [-10_000] * n_neurons

    def clamp(self, w: int) -> int:
        return max(WEIGHT_MIN, min(WEIGHT_MAX, w))

    def update(self, pre_spikes: list[int], post_spikes: list[int]):
        """Call once per cycle, after the crossbar's normal LIF update has
        produced this cycle's post_spikes. Updates self.weights in place."""
        n_buckets = self.lut["n_buckets"]

        # LTP: any post-neuron that just fired potentiates synapses from
        # any pre-input that fired recently (pre-before-post => causal).
        for i in range(self.n_neurons):
            if post_spikes[i]:
                for j in range(self.n_inputs):
                    dt_pre = self.t - self.last_pre_spike[j]
                    if 0 < dt_pre < n_buckets:
                        delta = self.lut["ltp"][_bucket(dt_pre, n_buckets)]
                        self.weights[i][j] = self.clamp(self.weights[i][j] + delta)

        # LTD: any pre-input that just fired depresses synapses to any
        # post-neuron that fired recently (post-before-pre => anti-causal).
        for j in range(self.n_inputs):
            if pre_spikes[j]:
                for i in range(self.n_neurons):
                    dt_post = self.t - self.last_post_spike[i]
                    if 0 < dt_post < n_buckets:
                        delta = self.lut["ltd"][_bucket(dt_post, n_buckets)]
                        self.weights[i][j] = self.clamp(self.weights[i][j] - delta)

        for j in range(self.n_inputs):
            if pre_spikes[j]:
                self.last_pre_spike[j] = self.t
        for i in range(self.n_neurons):
            if post_spikes[i]:
                self.last_post_spike[i] = self.t

        self.t += 1


def run_crossbar_with_stdp(crossbar, pre_spike_trains: list[list[int]],
                            lut: dict | None = None, record_every: int = 1) -> dict:
    """Drive a Crossbar (backend/core/crossbar_sim.Crossbar) with STDP
    learning enabled. Returns the same shape as Crossbar.run() plus a
    weight_history snapshot every `record_every` cycles, matching the
    PRD's "Synaptic Weight Evolution" visualization.
    """
    stdp = StdpCrossbar(crossbar.n_inputs, crossbar.n_neurons, crossbar.weights, lut=lut)
    crossbar.weights = stdp.weights  # share the same matrix object

    v_history, spike_history, weight_history = [], [], []
    for t, pre_spikes in enumerate(pre_spike_trains):
        post_spikes = crossbar.step(pre_spikes)
        stdp.update(pre_spikes, post_spikes)
        v_history.append(crossbar.v[:])
        spike_history.append(post_spikes)
        if t % record_every == 0:
            weight_history.append([row[:] for row in crossbar.weights])

    return {
        "v_history": v_history,
        "spike_history": spike_history,
        "weight_history": weight_history,
        "final_weights": [row[:] for row in crossbar.weights],
        "n_inputs": crossbar.n_inputs,
        "n_neurons": crossbar.n_neurons,
    }
