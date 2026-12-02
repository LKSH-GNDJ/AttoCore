"""
tests/test_mosfet.py

MK6: the gradual-channel MOSFET (docs/MOSFET_DIRECTION.md).

A transistor model is easy to draw and hard to get right, so every test here is an identity that a
long-channel device must satisfy: the threshold against the solver, the subthreshold slope against
n x 60 mV/dec, the square law, the linear-region conductance, flat saturation, the body effect, the
off-state slope, and the interpolation staying between its two branches.
"""
from __future__ import annotations
import math

import pytest
from fastapi.testclient import TestClient

from backend.core import mosfet
from backend.api import app

client = TestClient(app)


# ---------------------------------------------------------------- the model
def test_all_checks_pass():
    res = mosfet.public()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    # MK43: 14 -> 17, the three temperature checks of docs/TEMPERATURE.md
    assert len(res["checks"]) == 17


def test_all_checks_pass_at_every_channel_length():
    """MK11: the checks must hold across the whole allowed range, not just the default device."""
    for L in (10.0, 1.0, 0.5, 0.25, 0.15, 0.1):
        res = mosfet.public(l_um=L)
        fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
        assert not fails, (L, fails)


def test_threshold_is_physical():
    d = mosfet.params()
    assert 0.2 < d["vt"] < 0.6           # the stated +0.45 V offset puts Vt where a real NMOS sits
    assert 1.0 < d["n"] < 1.5


def test_subthreshold_slope_is_n_times_60():
    d = mosfet.params()
    vt = d["vt"]
    i1, i2 = mosfet.id_of(d, vt - 0.5, 0.5), mosfet.id_of(d, vt - 0.3, 0.5)
    slope_mv = 0.2 / math.log10(i2 / i1) * 1000
    ideal = d["n"] * d["kt"] * math.log(10) * 1000
    assert slope_mv == pytest.approx(ideal, rel=0.02)


def test_square_law():
    """The square law is the long-channel limit (MK11): at L = 1 um velocity saturation already takes 12 %."""
    d = mosfet.params(l_um=10.0)
    vt = d["vt"]
    assert mosfet.id_of(d, vt + 0.8, 1.5) / mosfet.id_of(d, vt + 0.4, 1.5) == pytest.approx(4.0, rel=0.02)


def test_linear_region_conductance():
    d = mosfet.params(l_um=10.0)                 # long channel: no velocity-saturation denominator
    g = mosfet.id_of(d, d["vt"] + 0.6, 0.01) / 0.01
    assert g == pytest.approx(d["beta"] * 0.595, rel=0.02)


def test_saturation_is_flat_without_dibl():
    d = mosfet.params(dibl_eta0=0.0)
    vgs = d["vt"] + 0.8
    assert mosfet.id_of(d, vgs, 1.8) == pytest.approx(mosfet.id_of(d, vgs, 0.8), rel=1e-9)


def test_body_effect_matches_the_derivative():
    d = mosfet.params()
    h, vsb = 1e-4, 0.5
    num = (mosfet.vt_at(d, vsb + h) - mosfet.vt_at(d, vsb - h)) / (2 * h)
    ana = d["gamma"] / (2 * math.sqrt(2 * d["phif"] + vsb))
    assert num == pytest.approx(ana, rel=1e-6)


def test_off_state_is_far_below_on_state():
    d = mosfet.params()
    assert mosfet.id_of(d, 0.0, 1.8) < mosfet.id_of(d, d["vt"] + 0.8, 1.8) / 1e6


def test_current_is_monotone_in_gate_bias():
    d = mosfet.params()
    pts = [mosfet.id_of(d, v, 0.5) for v in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.4)]
    assert pts == sorted(pts)


def test_short_channel_is_modelled_and_too_short_is_refused():
    """MK11: velocity saturation and DIBL are modelled, so 0.1 um works; below that, 2D electrostatics
    dominate and the model says so instead of extrapolating."""
    d = mosfet.params(l_um=0.1)
    assert d["ec_v_cm"] * d["l_cm"] > 0
    with pytest.raises(ValueError, match="2D electrostatics"):
        mosfet.params(l_um=0.05)


def test_velocity_saturation_bends_the_current_off_the_square_law():
    """Id must grow more slowly than 1/L once Ec*L approaches Vov - that is the whole effect."""
    i_long = mosfet.id_of(mosfet.params(l_um=1.0), 1.0, 1.5)
    i_short = mosfet.id_of(mosfet.params(l_um=0.1), 1.0, 1.5)
    assert i_short / i_long < 10.0        # 1/L alone would give 10x; velocity saturation takes some back


def test_dibl_lowers_the_threshold_with_drain_bias():
    d = mosfet.params(l_um=0.1)
    assert mosfet.vt_eff(d, 1.5) < mosfet.vt_eff(d, 0.0)
    assert mosfet.dibl_eta(mosfet.params(l_um=10.0)) < 1e-9      # and vanishes with length


def test_nonsense_parameters_are_refused():
    with pytest.raises(ValueError):
        mosfet.params(na_cm3=1e12)
    with pytest.raises(ValueError):
        mosfet.params(mu_cm2_vs=5000)


def test_spread_follows_the_two_laws():
    r = mosfet.on_current_spread(0.005)                 # small sigma: the textbook limit holds
    sub = r["subthreshold"]
    assert sub["relative_spread"] == pytest.approx(sub["small_sigma_limit"], rel=0.01)
    big = mosfet.on_current_spread(0.03)["subthreshold"]
    assert big["relative_spread"] == pytest.approx(big["analytic"], rel=0.01)   # sinh, not the linearisation


def test_above_threshold_spread_is_two_sigma_over_overdrive():
    r = mosfet.on_current_spread(0.03)["above_threshold"]
    assert r["relative_spread"] == pytest.approx(r["analytic"], rel=0.01)


def test_curves_have_the_expected_shape():
    res = mosfet.public()
    assert len(res["idvg"]) == 37 and len(res["idvd"]) == 3
    assert res["idvg"][-1]["id"] > res["idvg"][0]["id"]
    for curve in res["idvd"]:
        ids = [p["id"] for p in curve["points"]]
        assert ids == sorted(ids)                        # rising output characteristic


# ---------------------------------------------------------------- API
def test_api_payload():
    r = client.post("/api/tcad/mosfet", json={}).json()
    assert len(r["checks"]) == 17 and all(c["pass"] for c in r["checks"])
    assert r["verification"] == "device-model"
    assert r["scalars"]["vt"] > 0 and r["scalars"]["on_off_decades"] > 6
    assert "spread" in r and r["spread"]["sigma_vt_mv"] == 30.0
    assert "TCAD_DIRECTION" in r["source"]


def test_api_validates():
    assert client.post("/api/tcad/mosfet", json={"l_um": 0.05}).status_code == 422   # MK11: 0.2 is legal now
    assert client.post("/api/tcad/mosfet", json={"na_cm3": 1e12}).status_code == 422
    assert client.post("/api/tcad/mosfet", json={"sigma_vt_mv": 0}).status_code == 422


def test_api_scales_with_gate_oxide():
    thin = client.post("/api/tcad/mosfet", json={"tox_nm": 1.0}).json()
    thick = client.post("/api/tcad/mosfet", json={"tox_nm": 5.0}).json()
    assert thin["scalars"]["i_on_a"] > thick["scalars"]["i_on_a"]      # thinner oxide, more current
