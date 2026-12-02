"""
lif_fixed_point_golden.py

Bit-exact integer model of the Phase 1 digital LIF core. This is the
"golden model": its arithmetic must match lif_neuron.v exactly, cycle for
cycle, so it can generate expected outputs for the Verilog testbench
(lif_neuron_tb.v) and catch any RTL bug during co-simulation.

Hardware mapping implemented here (per the PRD):
  - Membrane register: unsigned, WIDTH bits.
  - Decay: multiplier-less right-shift, v <= v - (v >> N)   [N = -log2(beta)]
  - Input: signed weight added/subtracted into the accumulator each cycle.
  - Spike + reset: threshold is pinned to the max value representable in
    WIDTH bits (theta = 2**WIDTH - 1). A membrane update that would exceed
    this range overflows the adder; that overflow bit *is* the spike output,
    and it synchronously forces the register back to 0 the same cycle.
    No comparator, no separate subtract-on-spike step.

Original implementation -- not copied from any third-party codebase.
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class FixedPointLIF:
    width: int = 8          # membrane accumulator bit-width (m)
    shift_n: int = 3         # beta = 2^-shift_n, decay = v >> shift_n

    v: int = field(default=0, init=False)

    def __post_init__(self):
        self.max_val = (1 << self.width) - 1  # theta = 2^m - 1
        self.v = 0

    def reset(self):
        self.v = 0

    def step(self, weighted_input: int) -> tuple[int, int]:
        """One clock cycle.

        weighted_input: signed integer contribution from active synapses this
        cycle (already sign-adjusted for excitatory/inhibitory, as the AND of
        the synapse's type bit and the leak flag would produce in hardware).

        Returns (v_after, spike) where spike in {0, 1}.
        """
        decay = self.v >> self.shift_n
        raw = self.v - decay + weighted_input  # adder output before range check

        if raw > self.max_val or raw < 0:
            # Overflow (or underflow, clamped) -> spike + synchronous reset.
            spike = 1
            self.v = 0
        else:
            spike = 0
            self.v = raw
        return self.v, spike


def generate_test_vectors(path_stub: str = "../hdl/test_vectors", n_cycles: int = 64,
                           width: int = 6, shift_n: int = 2, seed: int = 42,
                           in_width: int = 8, profile: str = "legacy"):
    """Produce two files consumed by the Icarus Verilog testbench:
      - <stub>_in.hex  : one signed weighted-input value per line (hex, 2's complement)
      - <stub>_out.hex : expected spike output per line (0 or 1)
    """
    import random
    random.seed(seed)
    model = FixedPointLIF(width=width, shift_n=shift_n)
    if not (2 <= in_width <= 32 and 1 <= shift_n < width):
        raise ValueError("need 2 <= in_width <= 32 and 1 <= shift_n < width")

    inputs = []
    expected_spikes = []
    for _ in range(n_cycles):
        # Mostly small positive drive with occasional inhibitory (negative) input,
        # bounded so it fits in an 8-bit signed lane (-128..127).
        if profile == "legacy":
            wi = random.choice([0, 1, 2, 3, 5, 8, 13, 21, 21, 34])
        else:
            # "signed": full signed range of the lane, positive and negative, scaled
            # to the neuron so both spiking and quiet stretches occur.
            lim = (1 << (in_width - 1)) - 1
            span = min(lim, max(2, (1 << width) // 3))
            wi = random.choice([0, 0, 1, -1, span, -span, random.randint(-lim, lim), random.randint(-span, span)])
        _, spike = model.step(wi)
        inputs.append(wi)
        expected_spikes.append(spike)

    in_path = f"{path_stub}_in.hex"
    out_path = f"{path_stub}_out.hex"
    with open(in_path, "w", newline="\n") as f:
        for wi in inputs:
            f.write(f"{wi & ((1 << in_width) - 1):0{(in_width + 3) // 4}x}\n")  # in_width-bit two's complement hex
    with open(out_path, "w", newline="\n") as f:
        for s in expected_spikes:
            f.write(f"{s}\n")

    print(f"Wrote {n_cycles} cycles of stimulus to {in_path}")
    print(f"Wrote expected spikes to {out_path}")
    print(f"Total spikes in golden trace: {sum(expected_spikes)}")
    return inputs, expected_spikes


if __name__ == "__main__":
    generate_test_vectors()
