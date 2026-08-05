"""
python/crossbar_stdp_golden.py

Phase 3: a cycle-accurate Python model of the INTEGRATED hardware --
crossbar_core.v + stdp_update.v wired together -- matching the actual
register-transfer timing, not the simplified immediate-update semantics
backend/core/stdp.py uses (that model applies LTP/LTD the instant a spike
occurs; the hardware defers every update through a one-entry-per-cycle
queue and writes it back with one cycle of latency). Building this was the
whole point of Phase 3: without it, "the hardware and the Python model
don't even try to match in real time" was a permanent excuse not to check
stdp_update.v against anything. This closes that gap.

Timing, one clock edge at a time (matches the two Verilog always blocks
exactly, including which values are read before vs. after this edge):

  1. crossbar_core computes this cycle's post_spikes combinationally from
     pre_spikes and the CURRENT weight matrix (i.e. from before any write
     scheduled by a previous cycle's drain phase -- that write only
     becomes visible starting this cycle, applied at the top of the loop
     body below, before step 1 runs).
  2. stdp_update's enqueue phase queues LTP/LTD candidates from this
     cycle's spikes (subject to the queue-full drop, verified separately
     in tests/test_stdp_queue_mechanics.py).
  3. stdp_update's drain phase pops ONE entry from the OLD queue (state as
     of before this cycle's enqueue), computes dt against the OLD
     timestamp registers, looks up the LUT delta, and reads the OLD
     weight value via the (neuron, input)-matched combinational read port
     -- schedules the updated weight as a write, visible starting NEXT
     cycle.
  4. Timestamp registers for anything that spiked THIS cycle are
     scheduled to update, visible starting NEXT cycle.
  5. All scheduled updates (weight write, queue head/tail, timestamps)
     commit together; t advances.

Original implementation, no third-party code copied.
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core.crossbar_sim import Crossbar
from backend.core.stdp import build_stdp_lut, WEIGHT_MIN, WEIGHT_MAX

QUEUE_DEPTH = 64


class HwTimingStdpCrossbar:
    def __init__(self, n_inputs: int, n_neurons: int, width: int, shift_n: int,
                 weights: list[list[int]], lut: dict | None = None):
        self.cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width,
                            shift_n=shift_n, weights=[row[:] for row in weights])
        self.lut = lut or build_stdp_lut()
        self.n_buckets = self.lut["n_buckets"]

        self.t = 0
        # "Far in the past" sentinel so dt = t - last_spike is always well
        # outside the LUT window (n_buckets) until a real spike occurs.
        # Matches the convention already used correctly in
        # backend/core/stdp.py's StdpCrossbar. An earlier draft of this
        # file used -1, which made dt = t - (-1) = t + 1 -- small enough to
        # fall inside the LUT window within the first few cycles of any
        # run, falsely treating "never fired" as "fired one cycle ago" and
        # triggering spurious weight updates. Caught by re-deriving this
        # value from the existing model instead of picking one fresh.
        self.last_pre = [-10_000] * n_inputs
        self.last_post = [-10_000] * n_neurons

        self.queue = [None] * QUEUE_DEPTH  # each slot: (neuron, input, is_ltp) or None
        self.q_head = 0
        self.q_tail = 0

        self._pending_write = None  # (neuron, input, new_weight) or None, applied at top of next cycle

    def _apply_pending_write(self):
        if self._pending_write is not None:
            n, j, w = self._pending_write
            self.cb.weights[n][j] = w
            self._pending_write = None

    def step(self, pre_spikes: list[int]) -> list[int]:
        # --- Step 0: commit any write scheduled by the previous cycle's
        # drain phase, BEFORE this cycle's spike computation -- matches
        # crossbar_core.v's write being a normal registered write that's
        # visible to the next cycle's combinational read.
        self._apply_pending_write()

        # --- Step 1: crossbar spike computation, using now-current weights
        post_spikes = self.cb.step(pre_spikes)

        # --- Step 2: enqueue phase (blocking next_tail semantics, exactly
        # matching hdl/stdp_update.v and already verified independently in
        # tests/test_stdp_queue_mechanics.py)
        old_head, old_tail = self.q_head, self.q_tail
        next_tail = old_tail
        for n in range(self.cb.n_neurons):
            if post_spikes[n]:
                for j in range(self.cb.n_inputs):
                    if (next_tail + 1) % QUEUE_DEPTH != old_head:
                        self.queue[next_tail] = (n, j, True)
                        next_tail = (next_tail + 1) % QUEUE_DEPTH
        for j in range(self.cb.n_inputs):
            if pre_spikes[j]:
                for n in range(self.cb.n_neurons):
                    if (next_tail + 1) % QUEUE_DEPTH != old_head:
                        self.queue[next_tail] = (n, j, False)
                        next_tail = (next_tail + 1) % QUEUE_DEPTH
        new_tail = next_tail

        # --- Step 3: drain phase, using the OLD queue state (this cycle's
        # enqueues aren't visible to it -- they were written into `queue`
        # with Python assignment above for simplicity, but the head/tail
        # bookkeeping below deliberately uses old_head/old_tail so the
        # *decision* of whether to drain, and what, matches hardware's
        # "this cycle's enqueue isn't drainable until next cycle" timing)
        new_head = old_head
        if old_head != old_tail:
            entry = self.queue[old_head]
            n, j, is_ltp = entry
            if is_ltp:
                dt = self.t - self.last_pre[j]
            else:
                dt = self.t - self.last_post[n]
            bucket = dt if dt < self.n_buckets else 15
            if dt != 0 and dt < self.n_buckets:
                old_weight = self.cb.weights[n][j]
                delta = self.lut["ltp"][bucket] if is_ltp else self.lut["ltd"][bucket]
                new_weight = old_weight + delta if is_ltp else old_weight - delta
                new_weight = max(WEIGHT_MIN, min(WEIGHT_MAX, new_weight))
                self._pending_write = (n, j, new_weight)
            new_head = (old_head + 1) % QUEUE_DEPTH

        # --- Step 4: timestamp update (visible next cycle)
        new_last_pre = self.last_pre[:]
        new_last_post = self.last_post[:]
        for j in range(self.cb.n_inputs):
            if pre_spikes[j]:
                new_last_pre[j] = self.t
        for n in range(self.cb.n_neurons):
            if post_spikes[n]:
                new_last_post[n] = self.t

        # --- Step 5: commit
        self.q_head, self.q_tail = new_head, new_tail
        self.last_pre, self.last_post = new_last_pre, new_last_post
        self.t += 1

        return post_spikes

    def run(self, pre_spike_trains: list[list[int]]) -> dict:
        spike_history = []
        weight_history = []
        for pre in pre_spike_trains:
            spikes = self.step(pre)
            spike_history.append(spikes)
            weight_history.append([row[:] for row in self.cb.weights])
        return {
            "spike_history": spike_history,
            "weight_history": weight_history,
            "final_weights": [row[:] for row in self.cb.weights],
        }


def generate_test_vectors(n_inputs=4, n_neurons=4, width=6, shift_n=2, weight_width=4,
                           steps=100, p_spike=0.25, seed=21, out_dir="../hdl"):
    """Test vectors for hdl/crossbar_stdp_tb.v: initial weights, a
    pre-synaptic spike stimulus, and the expected final weight matrix +
    full post-synaptic spike raster from this golden model."""
    import random
    out_dir = Path(out_dir)
    weight_max = (1 << (weight_width - 1)) - 1
    weight_min = -(1 << (weight_width - 1))

    seed_cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width, shift_n=shift_n, seed=seed)
    for row in seed_cb.weights:
        for j, w in enumerate(row):
            row[j] = max(weight_min, min(weight_max, w))
    init_weights = [row[:] for row in seed_cb.weights]

    rng = random.Random(seed)
    trains = [[1 if rng.random() < p_spike else 0 for _ in range(n_inputs)] for _ in range(steps)]

    hw = HwTimingStdpCrossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width, shift_n=shift_n,
                               weights=init_weights)
    result = hw.run(trains)

    mask_w = (1 << weight_width) - 1
    mask_in = (1 << n_inputs) - 1
    mask_neu = (1 << n_neurons) - 1

    with open(out_dir / "crossbar_stdp_init_weights.hex", "w") as f:
        for row in init_weights:
            for w in row:
                f.write(f"{w & mask_w:0{(weight_width+3)//4}x}\n")

    with open(out_dir / "crossbar_stdp_pre_spikes.hex", "w") as f:
        for row in trains:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_in:0{max(1,(n_inputs+3)//4)}x}\n")

    with open(out_dir / "crossbar_stdp_expected_post.hex", "w") as f:
        for row in result["spike_history"]:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_neu:0{max(1,(n_neurons+3)//4)}x}\n")

    with open(out_dir / "crossbar_stdp_expected_final_weights.hex", "w") as f:
        for row in result["final_weights"]:
            for w in row:
                f.write(f"{w & mask_w:0{(weight_width+3)//4}x}\n")

    total_spikes = sum(sum(r) for r in result["spike_history"])
    weights_changed = init_weights != result["final_weights"]
    print(f"n_inputs={n_inputs} n_neurons={n_neurons} width={width} shift_n={shift_n} steps={steps}")
    print(f"Total post-synaptic spikes: {total_spikes}, weights changed: {weights_changed}")
    print(f"Wrote crossbar_stdp_*.hex vectors to {out_dir}")
    return result


if __name__ == "__main__":
    generate_test_vectors()
