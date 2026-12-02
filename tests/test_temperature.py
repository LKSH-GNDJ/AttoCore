"""
tests/test_temperature.py

MK43 / PRD R35: temperature in the device models.

`t_k` was a parameter that looked supported - validated 200-500 K, in the schema, flowing into `phif` - and was
inert, exactly like `nt_cm2` before MK22. Measured before any change: Vt went from 0.403 V at 300 K to 0.696 V
at 400 K, **+2.93 mV/K**, the wrong sign. Real silicon falls.

Two defects, both found by taking the parameter seriously:

1. `ni` was frozen at its 300 K value, so `phif = kT ln(Na/ni)` rose with T instead of falling.
2. The Poisson solver used the module-level `VT = k*300` while receiving 400 K's `ni` - a mixed state that made
   the closed-form Vt and the numerical solver disagree by 4.8 % at 400 K. They now agree to 0.00 % at every
   temperature.
"""
from __future__ import annotations

import pytest

from backend.core import mosfet, tcad_mos as M


def test_the_threshold_falls_with_temperature():
    """The sign was wrong. This is the whole point of the release."""
    vt300 = mosfet.params(t_k=300.0)["vt"]
    vt400 = mosfet.params(t_k=400.0)["vt"]
    assert vt400 < vt300, "Vt must fall as temperature rises"
    tempco = (vt400 - vt300) / 100 * 1000
    assert -2.5 <= tempco <= -0.2, f"{tempco:.2f} mV/K"


def test_it_is_monotonic_across_the_allowed_range():
    vts = [mosfet.params(t_k=t)["vt"] for t in (200, 250, 300, 350, 400, 450, 500)]
    assert vts == sorted(vts, reverse=True), vts


def test_nothing_moves_at_300_k():
    """Adding temperature must not change a single existing number - and "not a single number" means EXACTLY.

    MK49: this test originally allowed 1 mV of slack, and a mutant that changed ni(300 K) by 0.01 % survived it,
    because that moves Vt by far less than a millivolt. The values are now pinned to the last digit.
    """
    p = mosfet.params()
    assert mosfet.params(t_k=300.0) == p
    assert p["vt"] == 0.40301756124654264
    assert p["phif"] == 0.41668500531930236
    assert p["beta"] == 0.006906266493984001


def test_the_intrinsic_carrier_density_grows():
    assert M.ni_at(300.0) == M.NI
    ratio = M.ni_at(400.0) / M.ni_at(300.0)
    assert 250 <= ratio <= 450, ratio          # textbook is ~340 for silicon


def test_the_bandgap_is_anchored_at_300_k():
    """An unanchored Varshni form gave 1.1145 eV at 300 K and moved Vt by 2.8 mV."""
    assert M.eg_at(300.0) == M.EG
    assert M.eg_at(400.0) < M.eg_at(300.0)


def test_the_subthreshold_swing_follows_the_thermal_limit():
    for t in (250, 300, 350, 400):
        assert mosfet.params(t_k=t)["swing_mv_dec"] == pytest.approx(60.0 * t / 300.0)


def test_mobility_and_saturation_velocity_fall_with_temperature():
    a = mosfet.params(t_k=300.0)
    b = mosfet.params(t_k=400.0)
    assert b["mu"] < a["mu"] and b["v_sat"] < a["v_sat"]
    assert b["mu"] == pytest.approx(a["mu"] * (400 / 300) ** -1.5)


def test_the_closed_form_and_the_solver_agree_at_every_temperature():
    """They agreed at 300 K only because the solver's thermal voltage was hard-coded to 300 K."""
    for t in (250.0, 300.0, 350.0, 400.0):
        d = mosfet.params(l_um=0.15, t_k=t)
        ref = M.simulate(d["a"]["na_cm3"], d["a"]["tox_cm3"] if "tox_cm3" in d["a"] else d["a"]["tox_nm"],
                         d["a"]["gate"], t_k=t)["vt_numeric"] + d["a"]["vfb_offset_v"]
        assert abs(d["vt"] - ref) / abs(ref) < 0.02, (t, d["vt"], ref)


def test_the_endpoint_carries_temperature_through():
    from fastapi.testclient import TestClient
    from backend.api import app

    c = TestClient(app)
    a = c.post("/api/tcad/mosfet", json={"t_k": 300}).json()["scalars"]
    b = c.post("/api/tcad/mosfet", json={"t_k": 400}).json()["scalars"]
    assert b["vt"] < a["vt"]
    assert b["swing_mv_dec"] > a["swing_mv_dec"]
    assert b["ni_cm3"] > a["ni_cm3"]
    for c_ in c.post("/api/tcad/mosfet", json={"t_k": 400}).json()["checks"]:
        assert c_["pass"], c_["name"]
