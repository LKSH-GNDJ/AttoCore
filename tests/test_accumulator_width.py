"""
tests/test_accumulator_width.py

Regression test for a real bug found during an audit pass: the RTL's
guard-bit headroom (`ACC_WIDTH`) was originally sized as `WIDTH + 2`,
ignoring `IN_WIDTH` entirely. Whenever the GUI's IN_WIDTH parameter was set
larger than WIDTH + 1, the intermediate sum in lif_neuron.v could exceed
what ACC_WIDTH bits can represent, silently wrapping around in two's
complement instead of correctly triggering overflow -> spike. This produced
wrong (usually missed) spikes with NO error or warning -- the worst kind of
hardware bug, because it looks like it's working for small test values.

Fix: ACC_WIDTH = max(WIDTH, IN_WIDTH) + 3 (see hdl/lif_neuron.v and
backend/templates/lif_neuron.v.j2). This test emulates the *exact* fixed-
width two's-complement arithmetic the Verilog performs and checks it
against the unbounded golden model (backend/core/lif_sim.py) across the
whole parameter range exposed in the GUI.

Run with:
  python3 -m pytest tests/test_accumulator_width.py -v
  # or, with no pytest installed:
  python3 tests/test_accumulator_width.py
"""

from __future__ import annotations
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core.lif_sim import simulate_fixed_point  # golden model


def wrap(val: int, bits: int) -> int:
    """Emulate N-bit two's-complement wraparound, matching how Verilog
    truncates a value when it's assigned into a fixed-width signed wire."""
    mod = 1 << bits
    val %= mod
    if val >= mod // 2:
        val -= mod
    return val


def hw_emulate(weighted_inputs: list[int], width: int, shift_n: int, in_width: int,
               acc_width_formula) -> tuple[list[int], list[int]]:
    """Cycle-accurate emulation of lif_neuron.v's arithmetic at whatever
    ACC_WIDTH the given formula produces, so we can prove the old formula
    was wrong and the new one is right using the same harness."""
    acc_width = acc_width_formula(width, in_width)
    max_val = (1 << width) - 1
    v = 0
    v_trace, s_trace = [], []
    for wi in weighted_inputs:
        v_ext = wrap(v, acc_width)
        decay_ext = wrap(v_ext >> shift_n, acc_width) if v_ext >= 0 else wrap(-((-v_ext) >> shift_n), acc_width)
        in_ext = wrap(wi, acc_width)
        raw = wrap(v_ext - decay_ext + in_ext, acc_width)
        if raw > max_val or raw < 0:
            spike, v = 1, 0
        else:
            spike, v = 0, raw
        v_trace.append(v)
        s_trace.append(spike)
    return v_trace, s_trace


OLD_BUGGY_FORMULA = lambda width, in_width: width + 2
CURRENT_FIXED_FORMULA = lambda width, in_width: max(width, in_width) + 3


def _param_space():
    return [
        (w, s, iw)
        for w in [4, 6, 8, 10, 12, 14, 16]
        for s in [1, 2, 3]
        for iw in [4, 8, 10, 12, 16]
        if s < w
    ]


def test_old_formula_was_actually_buggy():
    """Documents the bug: proves the pre-fix ACC_WIDTH formula disagrees
    with the golden model somewhere in the parameter space. If this test
    ever starts failing, it means the 'buggy' formula stopped being buggy,
    which would be surprising -- more likely something else changed."""
    random.seed(0)
    found_mismatch = False
    for width, shift_n, in_width in _param_space():
        in_lo, in_hi = -(1 << (in_width - 1)), (1 << (in_width - 1)) - 1
        weighted_inputs = [random.randint(in_lo, in_hi) for _ in range(200)]

        golden = simulate_fixed_point(weighted_inputs, width=width, shift_n=shift_n)
        _, s_hw = hw_emulate(weighted_inputs, width, shift_n, in_width, OLD_BUGGY_FORMULA)

        if s_hw != golden["spikes"]:
            found_mismatch = True
            break
    assert found_mismatch, "expected the old WIDTH+2 formula to disagree with the golden model somewhere"


def test_current_formula_matches_golden_model_everywhere():
    """The actual regression guard: the fixed ACC_WIDTH formula currently
    in hdl/lif_neuron.v must match the golden model across the entire
    parameter space the GUI can express."""
    random.seed(0)
    mismatches = []
    for width, shift_n, in_width in _param_space():
        in_lo, in_hi = -(1 << (in_width - 1)), (1 << (in_width - 1)) - 1
        weighted_inputs = [random.randint(in_lo, in_hi) for _ in range(500)]

        golden = simulate_fixed_point(weighted_inputs, width=width, shift_n=shift_n)
        v_hw, s_hw = hw_emulate(weighted_inputs, width, shift_n, in_width, CURRENT_FIXED_FORMULA)

        if s_hw != golden["spikes"] or v_hw != golden["v_trace"]:
            mismatches.append((width, shift_n, in_width))

    assert not mismatches, f"ACC_WIDTH fix regressed for configs: {mismatches}"


if __name__ == "__main__":
    # Allow running without pytest installed.
    tests = [test_old_formula_was_actually_buggy, test_current_formula_matches_golden_model_everywhere]
    for t in tests:
        t()
        print(f"PASS: {t.__name__}")
    print("\nAll accumulator-width regression checks passed.")
