"""
tests/test_power_breakdown.py

MK44 / PRD R36 (the "lacking areas" item 3): the rest of the power budget.

The model used to report switching energy and say, in its own assumptions, that static, clock-tree and I/O
power and the memory arrays were "not modelled". Honest, and incomplete: a real budget is dominated by the clock
tree and by leakage, so the number could be right while the picture was wrong.

Only the switching term is measured (from a VCD). The other four are a stated per-unit constant times a count,
which is why these tests assert the SHAPE - how each term scales - and never an absolute value.
"""
from __future__ import annotations

import pytest

from backend.core import power


def _b(**kw):
    base = dict(transitions=50_000, c_bit_ff=5.0, vdd=1.0, f_mhz=40.0, n_ff=1200, n_io=16,
                mem_bits=1024, n_cells=4000)
    base.update(kw)
    return power.breakdown(**base)


def test_every_term_is_present_and_the_total_is_the_sum():
    b = _b()
    assert set(b["terms_pj"]) == {"switching", "memory", "clock", "io", "static"}
    assert set(b["terms_uw"]) == {"switching", "memory", "clock", "io", "static"}
    assert b["total_pj"] == pytest.approx(sum(b["terms_pj"].values()), abs=1e-3)
    assert b["total_uw"] == pytest.approx(sum(b["terms_uw"].values()), abs=1e-5)
    assert sum(b["share"].values()) == pytest.approx(1.0, abs=1e-3)


def test_the_switching_term_is_unchanged_by_this_release():
    """The measured term must not move: the new work is additive."""
    assert _b()["terms_pj"]["switching"] == pytest.approx(power._energy_pj(50_000, 5.0, 1.0), rel=1e-6)


def test_static_power_does_not_depend_on_frequency_or_activity():
    """Leakage is leakage: constant power, whatever the clock or the workload does.

    This is why the breakdown reports power as well as energy per cycle - leakage "per cycle" falls as frequency
    rises, which is meaningless, and the first version of this function made exactly that mistake.
    """
    lo, hi = _b(f_mhz=10.0), _b(f_mhz=100.0)
    assert lo["terms_uw"]["static"] == pytest.approx(hi["terms_uw"]["static"], rel=1e-9)
    busy, idle = _b(transitions=10 ** 6), _b(transitions=0)
    assert busy["terms_uw"]["static"] == pytest.approx(idle["terms_uw"]["static"], rel=1e-9)


def test_the_clock_tree_scales_with_frequency_and_flip_flops():
    a, b = _b(f_mhz=20.0), _b(f_mhz=80.0)
    assert b["terms_uw"]["clock"] == pytest.approx(4 * a["terms_uw"]["clock"], rel=1e-6)
    c, d = _b(n_ff=1000), _b(n_ff=3000)
    assert d["terms_uw"]["clock"] == pytest.approx(3 * c["terms_uw"]["clock"], rel=1e-6)
    # per-cycle clock ENERGY is frequency-independent: it is alpha*C*V^2, nothing else
    assert b["terms_pj"]["clock"] == pytest.approx(a["terms_pj"]["clock"], rel=1e-6)


def test_io_scales_with_the_pad_count():
    a, b = _b(n_io=8), _b(n_io=32)
    assert b["terms_uw"]["io"] == pytest.approx(4 * a["terms_uw"]["io"], rel=1e-6)


def test_memory_flips_are_counted_because_the_vcd_cannot_see_them():
    """Unpacked arrays do not appear in the VCD, which is exactly why the term exists."""
    assert _b(mem_bits=0)["terms_pj"]["memory"] == 0.0
    assert _b(mem_bits=4096)["terms_pj"]["memory"] == pytest.approx(
        4 * _b(mem_bits=1024)["terms_pj"]["memory"], rel=1e-6)


def test_the_ranking_changes_with_the_workload():
    """The reason the breakdown matters: with the clock stopped the switching term is zero and everything that
    is left is clock, I/O and leakage; at full activity switching dominates."""
    idle = _b(transitions=0)
    assert idle["share"]["switching"] == 0.0
    assert idle["share"]["clock"] + idle["share"]["io"] + idle["share"]["static"] > 0.99
    busy = _b(transitions=10 ** 7)
    assert busy["share"]["switching"] > 0.9


def test_memory_costs_nothing_when_nothing_is_written():
    """The arrays were charged full price with the clock stopped in the first version of this function."""
    assert _b(transitions=0)["terms_pj"]["memory"] == 0.0
    assert _b(transitions=10 ** 6)["terms_pj"]["memory"] > 0.0


def test_the_io_term_is_on_chip_only_by_default():
    """5 pF per pad is a package pin, and it swamps a core estimate by three orders of magnitude. The default is
    the on-chip pad; a caller who wants the board passes c_io_pf and owns that choice."""
    assert power.STATIC_DEFAULTS["c_io_pf"] <= 1.0
    board = _b(statics={"c_io_pf": 10.0})
    assert board["terms_uw"]["io"] == pytest.approx(20 * _b()["terms_uw"]["io"], rel=1e-6)


def test_the_constants_are_reported_with_the_numbers():
    """A number whose constant is invisible cannot be argued with."""
    c = _b()["constants"]
    for key in ("c_bit_ff", "vdd", "f_mhz", "n_ff", "n_io", "mem_bits", "n_cells",
                "i_leak_na_per_cell", "c_clk_ff_per_ff", "c_io_pf"):
        assert key in c, key


@pytest.mark.slow
def test_the_endpoint_reports_the_breakdown():
    from fastapi.testclient import TestClient
    from backend.api import app

    r = TestClient(app).post("/api/power", json={}).json()
    pt = r["point"]                       # the endpoint nests the measurement under "point"
    assert pt["status"] in ("ok", "unavailable")
    if pt["status"] == "ok":
        b = pt["breakdown"]
        assert set(b["terms_pj"]) == {"switching", "memory", "clock", "io", "static"}
        assert b["total_pj"] > 0
