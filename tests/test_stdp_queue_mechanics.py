"""
tests/test_stdp_queue_mechanics.py

Regression guard for hdl/stdp_update.v's pending-update queue. This does
NOT verify the STDP math itself (that would need a true RTL simulation --
see the honesty note at the top of stdp_update.v) but it does verify the
queue's pointer arithmetic, which had two real, confirmed bugs found while
extending the Phase 1/2 audit to this file:

1. First-draft bug: 7-bit pointers (for a "disambiguation bit" circular
   buffer pattern) were used directly as array indices into a 64-entry
   array, out of range for pointer values 64-127.

2. Attempted fix that was itself wrong: masking the array index to 6 bits
   while *keeping* the 7-bit pointer's full-check formula mixed two
   incompatible circular-buffer patterns. The full check never tripped
   until the pointers were 127 apart, so the queue would silently accept
   far more items than its 64 physical slots, colliding on indices.
   Caught here (36 collisions in a 100-item single-cycle burst) before
   it shipped as "fixed."

3. Separately: the enqueue loop can add multiple entries in a single
   clock cycle (the normal case -- multiple neurons/inputs can spike
   simultaneously). Computing each entry's slot from `q_tail` itself
   would collide, since q_tail only updates via non-blocking assignment
   (i.e. doesn't change until the next clock edge). Fixed with a
   `next_tail` blocking scratch variable that advances immediately
   within the same cycle.

Final design: 6-bit pointers, exactly matching QUEUE_DEPTH=64 (the
simpler "waste one slot" pattern -- 63 usable slots, pointer IS the
array index, no separate masking). This test emulates that exact pointer
arithmetic and checks for collisions, out-of-range access, and correct
enqueue/drop/drain conservation under both an oversized single-cycle
burst and 5000 cycles of randomized concurrent bursts + draining.

Run with:
  python3 -m pytest tests/test_stdp_queue_mechanics.py -v
  # or:
  python3 tests/test_stdp_queue_mechanics.py
"""

from __future__ import annotations
import random

QUEUE_DEPTH = 64


class QueueEmulator:
    """Mirrors hdl/stdp_update.v's queue exactly: 6-bit q_head/q_tail,
    a blocking `next_tail` scratch pointer during the enqueue phase, and
    the pointer value used directly (unmasked) as the array index."""

    def __init__(self):
        self.storage = [None] * QUEUE_DEPTH
        self.q_head = 0
        self.q_tail = 0
        self.collisions = 0
        self.out_of_range = 0

    def cycle(self, enqueue_items: list, dequeue: bool = True):
        next_tail = self.q_tail
        written_slots_this_cycle = []
        dropped = 0
        for item in enqueue_items:
            if (next_tail + 1) % QUEUE_DEPTH != self.q_head:
                idx = next_tail
                if not (0 <= idx < QUEUE_DEPTH):
                    self.out_of_range += 1
                if idx in written_slots_this_cycle:
                    self.collisions += 1
                written_slots_this_cycle.append(idx)
                self.storage[idx] = item
                next_tail = (next_tail + 1) % QUEUE_DEPTH
            else:
                dropped += 1
        self.q_tail = next_tail

        drained = None
        if dequeue and self.q_head != self.q_tail:
            drained = self.storage[self.q_head]
            self.q_head = (self.q_head + 1) % QUEUE_DEPTH
        return drained, dropped


def test_oversized_single_cycle_burst_drops_correctly():
    qe = QueueEmulator()
    items = [f"pair_{i}" for i in range(100)]
    _, dropped = qe.cycle(items, dequeue=False)
    assert dropped == 100 - (QUEUE_DEPTH - 1), "should drop exactly the excess over 63 usable slots"
    assert qe.collisions == 0
    assert qe.out_of_range == 0


def test_randomized_concurrent_bursts_conserve_and_dont_collide():
    qe = QueueEmulator()
    random.seed(0)
    total_enqueued = total_dropped = total_drained = 0
    for cycle in range(5000):
        burst_size = random.choice([0, 0, 1, 2, 5, 10, 20])
        items = [f"c{cycle}_i{i}" for i in range(burst_size)]
        drained, dropped = qe.cycle(items, dequeue=True)
        total_enqueued += burst_size
        total_dropped += dropped
        if drained is not None:
            total_drained += 1

    still_queued = (qe.q_tail - qe.q_head) % QUEUE_DEPTH
    assert (total_enqueued - total_dropped) == (total_drained + still_queued), "conservation violated"
    assert qe.collisions == 0
    assert qe.out_of_range == 0


if __name__ == "__main__":
    test_oversized_single_cycle_burst_drops_correctly()
    print("PASS: test_oversized_single_cycle_burst_drops_correctly")
    test_randomized_concurrent_bursts_conserve_and_dont_collide()
    print("PASS: test_randomized_concurrent_bursts_conserve_and_dont_collide")
