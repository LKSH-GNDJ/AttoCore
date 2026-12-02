"""
python/crossbar_golden.py

Generates test vectors for hdl/crossbar_tb.v by driving the same
backend.core.crossbar_sim.Crossbar class the API uses (already
unit-tested), so the RTL testbench is checked against one single source
of truth rather than a second, possibly-drifted reference implementation.

Output files (written to ../hdl/):
  crossbar_weights.hex      N_NEURONS*N_INPUTS lines, WEIGHT_WIDTH-bit hex,
                             row-major (neuron 0 input 0, neuron 0 input 1, ...)
  crossbar_pre_spikes.hex   T lines, N_INPUTS-bit hex (one pre-synaptic
                             spike vector per cycle)
  crossbar_expected_post.hex  T lines, N_NEURONS-bit hex (expected
                             post-synaptic spike vector per cycle)
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core.crossbar_sim import Crossbar, random_poisson_spike_trains


def generate(n_inputs=4, n_neurons=4, width=6, shift_n=2, weight_width=4,
             steps=64, p_spike=0.25, seed=11, out_dir="../hdl"):
    out_dir = Path(out_dir)
    weight_max = (1 << (weight_width - 1)) - 1
    weight_min = -(1 << (weight_width - 1))

    cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width, shift_n=shift_n, seed=seed)
    # Clamp random init weights to the RTL's actual WEIGHT_WIDTH range
    # (backend's default range is -7..7, which fits within a 4-bit signed
    # lane's -8..7, so no clamping is actually needed at width=4, but this
    # keeps the generator correct if weight_width is narrowed later).
    for row in cb.weights:
        for j, w in enumerate(row):
            row[j] = max(weight_min, min(weight_max, w))

    trains = random_poisson_spike_trains(n_inputs, steps, p_spike=p_spike, seed=seed)
    result = cb.run(trains)

    mask_w = (1 << weight_width) - 1
    mask_in = (1 << n_inputs) - 1
    mask_neu = (1 << n_neurons) - 1

    with open(out_dir / "crossbar_weights.hex", "w", newline="\n") as f:
        for row in result["weights"]:
            for w in row:
                f.write(f"{w & mask_w:0{(weight_width+3)//4}x}\n")

    with open(out_dir / "crossbar_pre_spikes.hex", "w", newline="\n") as f:
        for row in trains:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_in:0{max(1,(n_inputs+3)//4)}x}\n")

    with open(out_dir / "crossbar_expected_post.hex", "w", newline="\n") as f:
        for row in result["spike_history"]:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_neu:0{max(1,(n_neurons+3)//4)}x}\n")

    total_spikes = sum(sum(r) for r in result["spike_history"])
    print(f"n_inputs={n_inputs} n_neurons={n_neurons} width={width} shift_n={shift_n} "
          f"weight_width={weight_width} steps={steps}")
    print(f"Total post-synaptic spikes in golden trace: {total_spikes}")
    print(f"Wrote crossbar_weights.hex, crossbar_pre_spikes.hex, crossbar_expected_post.hex to {out_dir}")
    return result


if __name__ == "__main__":
    generate()
