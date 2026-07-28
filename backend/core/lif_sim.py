"""
backend/core/lif_sim.py

Simulation core used by the API. This is the same math validated in
Phase 1 (python/lif_reference.py, python/lif_fixed_point_golden.py),
refactored into importable functions with no plotting/CLI side effects
so the FastAPI layer can call it directly.

Dependencies: numpy only (BSD licensed).
"""

from __future__ import annotations
import numpy as np


def nearest_power_of_two_beta(beta: float) -> tuple[float, int]:
    """Round a desired beta in (0,1) to the nearest hardware-representable
    beta = 2**-n. Returns (beta_quantized, n)."""
    if not (0.0 < beta < 1.0):
        raise ValueError("beta must be in (0, 1)")
    n = round(-np.log2(beta))
    n = max(n, 1)
    return 2.0 ** (-n), n


def simulate_float(u: list[float], beta: float, theta: float = 1.0) -> dict:
    """Floating-point reference LIF simulation over an input current trace."""
    v = 0.0
    v_trace, s_trace = [], []
    for u_t in u:
        v = beta * v + (1 - beta) * u_t
        spike = 1 if v > theta else 0
        if spike:
            v = 0.0
        v_trace.append(v)
        s_trace.append(spike)
    return {"v_trace": v_trace, "spikes": s_trace, "spike_count": sum(s_trace)}


def simulate_fixed_point(weighted_inputs: list[int], width: int, shift_n: int) -> dict:
    """Bit-exact integer LIF simulation, matching hdl/lif_neuron.v:
    v <= v - (v >> shift_n) + weighted_in, overflow -> spike + reset to 0.
    theta is implicit = 2**width - 1.
    """
    max_val = (1 << width) - 1
    v = 0
    v_trace, s_trace = [], []
    for wi in weighted_inputs:
        decay = v >> shift_n
        raw = v - decay + wi
        if raw > max_val or raw < 0:
            spike = 1
            v = 0
        else:
            spike = 0
            v = raw
        v_trace.append(v)
        s_trace.append(spike)
    return {
        "v_trace": v_trace,
        "spikes": s_trace,
        "spike_count": sum(s_trace),
        "max_val": max_val,
    }


def estimate_hardware_metrics(width: int, shift_n: int, in_width: int, n_neurons: int = 1) -> dict:
    """Heuristic, back-of-envelope resource/power estimate for the GUI's
    real-time feedback panel.

    IMPORTANT: this is NOT a substitute for actual synthesis (e.g. Xilinx
    Vivado). It's a rough, documented heuristic so the educational GUI has
    something to show live as parameters change, matching the PRD's
    "immediate hardware feedback" goal. Swap this out for a real synthesis
    call (see README "Suggested Phase 3") once you wire up a toolchain.
    """
    # Very rough per-neuron cost model, sized to match the actual RTL's
    # ACC_WIDTH = max(width, in_width) + 3 (see hdl/lif_neuron.v):
    #  - accumulator register + adder: ~ ACC_WIDTH flip-flops/LUTs
    #  - shifter is free (wiring only, no logic) since shift_n is a compile-time constant
    #  - input register: in_width flip-flops
    acc_width = max(width, in_width) + 3
    ff_per_neuron = acc_width + in_width
    lut_per_neuron = acc_width * 2  # adder + overflow compare, rough multiplier
    bram_kb_per_neuron = 0  # single neuron has no SRAM weight table yet (Phase 2 adds this)

    total_ff = ff_per_neuron * n_neurons
    total_lut = lut_per_neuron * n_neurons
    # crude power model: ~1uW per LUT-equivalent at low spike rates, scales with neuron count
    est_power_uw = round(total_lut * 0.02 + total_ff * 0.01, 2)

    return {
        "neurons": n_neurons,
        "estimated_flip_flops": total_ff,
        "estimated_luts": total_lut,
        "estimated_bram_kb": bram_kb_per_neuron * n_neurons,
        "estimated_power_uw": est_power_uw,
        "note": "Heuristic estimate, not from real synthesis. See README.",
    }
