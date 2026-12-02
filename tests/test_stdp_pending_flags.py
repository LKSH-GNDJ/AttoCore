"""Python-level properties of the pending-flag STDP scanner (golden model of
hdl/stdp_update.v v0.4). Replaces the old circular-queue pointer tests: there
is no queue any more, so those failure modes (pointer width, collisions,
overflow drops) no longer exist. Hardware agreement is checked in
tests/test_rtl_simulation.py."""
from python.crossbar_stdp_golden import MAX_EVENTS, HwTimingStdpCrossbar
from backend.core.crossbar_sim import Crossbar


def _hw(n_in=4, n_out=4, seed=1):
    w = [row[:] for row in Crossbar(n_in, n_out, 6, 2, seed=seed).weights]
    return HwTimingStdpCrossbar(n_in, n_out, 6, 2, w)


def _flat(grid):
    return [c for row in grid for cell in row for c in cell]


def test_burst_never_drops_work():
    """All inputs spiking every cycle can't overflow: the counters only saturate.

    MK10: each synapse carries three counters (one per LUT magnitude), each saturating at MAX_EVENTS, so
    the ceiling on pending work is 16 synapses x 3 groups x MAX_EVENTS and nothing wraps."""
    hw = _hw()
    for _ in range(50):
        hw.step([1, 1, 1, 1])
    flat = _flat(hw.pend_ltd) + _flat(hw.pend_ltp)
    assert all(0 <= c <= MAX_EVENTS for c in flat), flat
    assert sum(_flat(hw.pend_ltd)) <= 16 * 3 * MAX_EVENTS


def test_pending_work_drains_to_empty_when_idle():
    hw = _hw()
    for _ in range(30):
        hw.step([1, 1, 1, 1])
    for _ in range(64):
        hw.step([0, 0, 0, 0])
    assert not any(_flat(hw.pend_ltp)) and not any(_flat(hw.pend_ltd))


def test_repeated_events_accumulate_then_saturate():
    """MK9 changed this deliberately: repeated events on one synapse used to MERGE into a single flag,
    which is why the engine applied 189 of the ideal model's 943 updates at 16x16 under load. They now
    accumulate in a counter, and the counter saturates at MAX_EVENTS instead of wrapping."""
    hw = _hw()
    # force post spikes every cycle so the same synapse keeps seeing LTP events (the engine only counts
    # an event when the partner spiked inside the LUT window, so a bare pre spike is not enough)
    for _ in range(4):
        hw.prev_post = [1, 1, 1, 1]
        hw.step([1, 0, 0, 0])
    counted = [c for c in _flat(hw.pend_ltp) if c]
    assert counted and max(counted) >= 2, counted          # more than the old single flag
    for _ in range(20):
        hw.prev_post = [1, 1, 1, 1]
        hw.step([1, 0, 0, 0])
    assert all(c <= MAX_EVENTS for c in _flat(hw.pend_ltp))
    assert max(_flat(hw.pend_ltp)) == MAX_EVENTS           # saturated, not wrapped


def test_ltp_scanned_before_ltd():
    hw = _hw()
    hw.pend_ltp[2][1] = [0, 0, 1]      # one pending update of magnitude 1
    hw.pend_ltd[0][0] = [0, 0, 1]
    hw.step([0, 0, 0, 0])
    assert hw.pend_ltp[2][1] == [0, 0, 0] and hw.pend_ltd[0][0] == [0, 0, 1]


def test_pending_work_is_recorded_by_magnitude_not_by_age():
    """MK10: an event is stored by the *weight change* it will cause, not by its dt.

    The engine only ever applies lut[dt] (3, 2 or 1), so the magnitude is the whole of what the pending
    state has to remember - and unlike a single stored dt it cannot lose the spread of a burst. A pre
    spike followed by a post spike at age d must leave one pending update of magnitude lut[d]."""
    hw = _hw()
    for step in range(12):
        pre = [1, 0, 0, 0] if step in (0, 4, 5) else [0, 0, 0, 0]
        hw.step(pre)
    hw.prev_post = [0, 0, 0, 1]
    before = hw.age_p_d[0]
    hw.step([0, 0, 0, 0])
    want = hw.lut["ltp"][before] if before < hw.n_buckets else 0
    slot = 0 if want >= 3 else (1 if want == 2 else 2)
    assert before < hw.n_buckets
    assert hw.pend_ltp[3][0][slot] >= 1, hw.pend_ltp[3][0]


def test_back_to_back_updates_on_one_synapse_are_not_lost():
    """LTP then LTD on the same synapse in consecutive cycles: the second read
    must see the first update (read-after-write bypass), not the stale weight."""
    hw = _hw()
    hw.cb.weights[0][0] = 0
    hw.pend_ltp[0][0] = [0, 1, 0]                   # one pending update of magnitude 2, both classes
    hw.pend_ltd[0][0] = [0, 1, 0]
    for _ in range(6):
        hw.step([0, 0, 0, 0])
    assert hw.cb.weights[0][0] == 0                # +2 then -2; without the bypass this would be -2
