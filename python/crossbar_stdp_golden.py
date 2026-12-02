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

N_PENDING_NOTE = "per-magnitude pending counter scanner, see hdl/stdp_update.v"
MAX_EVENTS = 3          # MK10: saturating count per (synapse, class, magnitude group)


def _add_magnitude(counters: list[int], mag: int) -> None:
    """Record one pending event by the magnitude of the update it will cause (1, 2 or 3)."""
    slot = 0 if mag >= 3 else (1 if mag == 2 else 2)
    counters[slot] = min(MAX_EVENTS, counters[slot] + 1)


def _pop_magnitude(counters: list[int]) -> int:
    """Take the largest pending magnitude (3s first), matching the RTL's drain order."""
    for slot, mag in enumerate((3, 2, 1)):
        if counters[slot] > 0:
            counters[slot] -= 1
            return mag
    return 0
# Must equal the testbench's post-stimulus wait. MK9 raised it from 64: each synapse can now hold up to
# MAX_EVENTS pending events instead of one flag, so a 4x4 engine at high spike density has up to 112
# updates queued at the end of the stimulus, and 64 cycles drained the flags but not the counters.
DRAIN_CYCLES = 256


class HwTimingStdpCrossbar:
    def __init__(self, n_inputs: int, n_neurons: int, width: int, shift_n: int,
                 weights: list[list[int]], lut: dict | None = None, lanes: int = 1):
        if lanes < 1:
            raise ValueError("lanes must be >= 1")
        self.lanes = lanes
        self.cb = Crossbar(n_inputs=n_inputs, n_neurons=n_neurons, width=width,
                            shift_n=shift_n, weights=[row[:] for row in weights])
        self.lut = lut or build_stdp_lut()
        self.n_buckets = self.lut["n_buckets"]

        # v0.5 exact event timing (matches hdl/stdp_update.v): saturating age
        # counters instead of timestamps. Age == n_buckets means "outside the
        # window or never spiked".
        nb = self.n_buckets
        self.age_p = [nb] * n_inputs      # cycles since each input last spiked (spikes <= t-1)
        self.age_p_d = [nb] * n_inputs    # age_p one edge ago (the dt a post event needs)
        self.age_q = [nb] * n_neurons     # cycles since each neuron's last post spike seen
        # Pending-flag scanner state: flag matrices plus the dt stored with each
        # flag at event time. LTP flags drain before LTD flags, each in
        # row-major (neuron, input) order, one per cycle.
        # MK10: pending work is three saturating counters per synapse and class - one per DISTINCT LUT
        # magnitude (3, 2, 1). The LUT never returns anything else, so this captures every pending event's
        # weight change exactly, which a single stored dt could not (MK9 applied a burst with one dt and
        # moved further from the ideal model because of it). Mirrors hdl/stdp_update.v exactly.
        self.pend_ltp = [[[0, 0, 0] for _ in range(n_inputs)] for _ in range(n_neurons)]   # [3s, 2s, 1s]
        self.pend_ltd = [[[0, 0, 0] for _ in range(n_inputs)] for _ in range(n_neurons)]
        self.turn_ltd = [False] * lanes  # per lane: alternate LTP/LTD when both have work (avoids LTD starvation)


        self.prev_post = [0] * n_neurons  # lif_neuron's spike is REGISTERED: stdp_update sees it one edge later
        self._pending_write = [None] * lanes  # per lane: (neuron, input, new_weight) or None, in flight

    def _apply_pending_write(self):
        for pw in self._pending_write:
            if pw is not None:
                n, j, w = pw
                self.cb.weights[n][j] = w
        self._pending_write = [None] * self.lanes

    def step(self, pre_spikes: list[int]) -> list[int]:
        # --- Step 0: commit any write scheduled by the previous cycle's
        # drain phase, BEFORE this cycle's spike computation -- matches
        # crossbar_core.v's write being a normal registered write that's
        # visible to the next cycle's combinational read.
        # (Corrected after the first real iverilog run: the RTL write path is
        # TWO registers deep -- stdp_update's registered weight_we/wdata,
        # then crossbar_core's registered memory write -- so a write
        # scheduled by the drain at edge N reaches the weight array at edge
        # N+1 and is first seen by the neuron datapath at edge N+2. The
        # earlier model applied it at the top of step N+1 (one cycle early).
        # It is committed at the END of each step instead; see Step 5.)

        # --- Step 1: crossbar spike computation, using now-current weights
        post_spikes = self.cb.step(pre_spikes)
        # Found by the first real iverilog run: the neuron's `spike` output
        # is a register, so at clock edge N stdp_update sees the post-spike
        # vector computed at edge N-1 (alongside pre_spikes of edge N). The
        # engine therefore works on `eng_post`, one step behind `post_spikes`
        # (which is what the testbench samples after edge N).
        eng_post = self.prev_post

        # --- Step 2/3: drain ONE pending flag using the OLD flag state and the
        # dt stored at event time, then set flags for this cycle's spikes
        # (set wins over a same-cycle clear and overwrites the stored dt).
        nb = self.n_buckets
        next_ltp = [[list(c) for c in row] for row in self.pend_ltp]
        next_ltd = [[list(c) for c in row] for row in self.pend_ltd]
        new_pending = [None] * self.lanes
        new_turn_ltd = self.turn_ltd[:]
        for lane in range(self.lanes):
            # lane L serves neurons n with n % lanes == L; row-major within the lane
            rows = range(lane, self.cb.n_neurons, self.lanes)
            first_ltp = next(((n, j) for n in rows for j in range(self.cb.n_inputs) if any(self.pend_ltp[n][j])), None)
            first_ltd = next(((n, j) for n in rows for j in range(self.cb.n_inputs) if any(self.pend_ltd[n][j])), None)
            sel = None
            if first_ltp is not None and not (first_ltd is not None and self.turn_ltd[lane]):
                sel = (*first_ltp, True)
            elif first_ltd is not None:
                sel = (*first_ltd, False)
            if sel is None:
                continue
            new_turn_ltd[lane] = sel[2]   # served LTP -> next prefer LTD (RTL: turn_ltd[L] <= sel_ltp)
            n, j, is_ltp = sel
            old_weight = self.cb.weights[n][j]
            pw = self._pending_write[lane]
            if pw is not None and pw[0] == n and pw[1] == j:
                old_weight = pw[2]   # read-after-write bypass: forward this lane's in-flight write
            if is_ltp:
                mag = _pop_magnitude(next_ltp[n][j])
                new_weight = old_weight + mag
            else:
                mag = _pop_magnitude(next_ltd[n][j])
                new_weight = old_weight - mag
            new_pending[lane] = (n, j, max(WEIGHT_MIN, min(WEIGHT_MAX, new_weight)))
        for n in range(self.cb.n_neurons):
            if eng_post[n]:
                for j in range(self.cb.n_inputs):
                    if self.age_p_d[j] < nb:
                        _add_magnitude(next_ltp[n][j], self.lut["ltp"][self.age_p_d[j]])
        for j in range(self.cb.n_inputs):
            if pre_spikes[j]:
                for n in range(self.cb.n_neurons):
                    d = 1 if eng_post[n] else self.age_q[n]
                    if d < nb:
                        _add_magnitude(next_ltd[n][j], self.lut["ltd"][d])

        # --- Step 4: age counters (visible next cycle)
        new_age_p_d = self.age_p[:]
        new_age_p = [1 if pre_spikes[j] else min(self.age_p[j] + 1, nb) for j in range(self.cb.n_inputs)]
        new_age_q = [2 if eng_post[n] else min(self.age_q[n] + 1, nb) for n in range(self.cb.n_neurons)]

        # --- Step 5: commit. The write that was in flight from the
        # PREVIOUS step's drain lands in the weight array now (after this
        # step's reads); this step's drain write becomes the new in-flight.
        self._apply_pending_write()
        self._pending_write = new_pending
        self.pend_ltp, self.pend_ltd = next_ltp, next_ltd
        self.turn_ltd = new_turn_ltd
        self.age_p, self.age_p_d, self.age_q = new_age_p, new_age_p_d, new_age_q
        self.prev_post = post_spikes[:]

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
                           steps=100, p_spike=0.25, seed=21, out_dir="../hdl", drain=DRAIN_CYCLES, lanes=1):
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
                               weights=init_weights, lanes=lanes)
    result = hw.run(trains)
    # The testbench stops driving spikes after `steps` cycles and then waits
    # DRAIN_CYCLES clock edges before checking weights, so queued updates
    # finish. The golden model must do the same or the final weights differ
    # whenever the queue is non-empty at the end of the stimulus (found by
    # the multi-seed sweep; seed 21 happened to end with an empty queue).
    for _ in range(drain):
        hw.step([0] * n_inputs)
    result["final_weights"] = [row[:] for row in hw.cb.weights]

    mask_w = (1 << weight_width) - 1
    mask_in = (1 << n_inputs) - 1
    mask_neu = (1 << n_neurons) - 1

    with open(out_dir / "crossbar_stdp_init_weights.hex", "w", newline="\n") as f:
        for row in init_weights:
            for w in row:
                f.write(f"{w & mask_w:0{(weight_width+3)//4}x}\n")

    with open(out_dir / "crossbar_stdp_pre_spikes.hex", "w", newline="\n") as f:
        for row in trains:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_in:0{max(1,(n_inputs+3)//4)}x}\n")

    with open(out_dir / "crossbar_stdp_expected_post.hex", "w", newline="\n") as f:
        for row in result["spike_history"]:
            val = 0
            for i, s in enumerate(row):
                val |= (s & 1) << i
            f.write(f"{val & mask_neu:0{max(1,(n_neurons+3)//4)}x}\n")

    with open(out_dir / "crossbar_stdp_expected_final_weights.hex", "w", newline="\n") as f:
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
