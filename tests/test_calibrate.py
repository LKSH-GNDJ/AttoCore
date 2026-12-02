"""Synthetic round trip: data generated from KNOWN parameters (plus noise) must be recovered.
This tests the fitting tool, not the physics: it says nothing about real devices."""
import math
import random
import pytest
from backend.core import calibrate as C, tcad_mos as M

# MK27: slow shard - this file does real numerical work or drives a tool.
pytestmark = pytest.mark.slow


def _table(na, tox, dv, noise, seed, n=60, units="uF_cm2"):
    r = M.simulate(na, tox, "npoly")
    pairs = sorted(zip(r["vg"], r["c_over_cox"]))
    cox = r["params"]["cox"]
    vgs = [-1.2 + 2.6 * i / (n - 1) for i in range(n)]
    rng = random.Random(seed)
    rows = []
    for v in vgs:
        y = C._interp([p[0] for p in pairs], [p[1] for p in pairs], v - dv)
        c = y * (cox * 1e6 if units == "uF_cm2" else 1.0)
        rows.append((v, c * (1 + noise * rng.gauss(0, 1))))
    return "vg,c\n" + "\n".join(f"{a:.4f},{b:.6f}" for a, b in rows)


def test_round_trip_recovers_parameters():
    res = C.fit(_table(3e17, 1.8, 0.05, 0.01, 1))
    p = res["params"]
    assert abs(p["log10_na"] - math.log10(3e17)) < 0.1
    assert abs(p["tox_nm"] - 1.8) / 1.8 < 0.05
    assert abs(p["dv_V"] - 0.05) < 0.02
    assert res["rms_rel"] < 0.03
    assert res["std_err"] is not None


def test_bad_inputs_reported():
    with pytest.raises(ValueError):
        C.fit("1,2\n3,4\n")                      # too few points
    with pytest.raises(ValueError):
        C.fit("vg,c\n" + "\n".join(f"{i},abc" for i in range(10)))
    with pytest.raises(ValueError):
        C.fit(_table(1e17, 2, 0, 0, 1), units="pF")


def test_wrong_physics_is_flagged_not_hidden():
    # a capacitance that is not a MOS C-V at all: flat line with a spike
    txt = "vg,c\n" + "\n".join(f"{-1 + i * 0.1:.2f},{(0.5 if i != 10 else 3.0):.3f}" for i in range(20))
    res = C.fit(txt)
    assert res["warnings"], "a poor fit must come with a warning"
