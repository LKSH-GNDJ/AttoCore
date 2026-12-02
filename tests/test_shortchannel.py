"""
tests/test_shortchannel.py

MK12: natural-length short-channel electrostatics (docs/SHORTCHANNEL.md).

The point of this layer is that it removes two hand-picked constants, so the tests are the analytic
scalings a natural-length model must obey, plus the two comparisons that matter: the derived DIBL against
the fit it replaces (they agree at the length the fit was tuned at and diverge elsewhere), and the
MOSFET's own DIBL path against this module.
"""
from __future__ import annotations
import math

import pytest
from fastapi.testclient import TestClient

from backend.core import shortchannel as S
from backend.core import mosfet
from backend.api import app

client = TestClient(app)


# ---------------------------------------------------------------- the model
def test_all_checks_pass():
    res = S.public()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 8


def test_lambda_scales_as_sqrt_tox():
    a = S.natural_length_m(2.0, 50.0)
    b = S.natural_length_m(8.0, 50.0)
    assert b / a == pytest.approx(2.0, rel=1e-12)


def test_lambda_scales_as_sqrt_xj():
    a = S.natural_length_m(2.0, 25.0)
    b = S.natural_length_m(2.0, 100.0)
    assert b / a == pytest.approx(2.0, rel=1e-12)


def test_lambda_is_a_few_tens_of_nanometres_for_a_2nm_oxide():
    lam = S.natural_length_m(2.0, 50.0) * 1e9
    assert 10 < lam < 30          # 17.3 nm: the scale that makes 0.1 um devices leaky and 1 um devices not


def test_eta_decays_exponentially_with_the_predicted_slope():
    lam = S.natural_length_m(2.0, 50.0)
    slope = (math.log(S.dibl_eta(0.2, 2.0, 50.0)) - math.log(S.dibl_eta(0.1, 2.0, 50.0))) / 0.1
    assert slope == pytest.approx(-1.0 / (2 * lam * 1e6), rel=1e-12)


def test_long_channel_has_no_dibl():
    assert S.dibl_eta(10.0, 2.0, 50.0) < 1e-9
    assert S.dibl_eta(1.0, 2.0, 50.0) < 1e-6


def test_rolloff_exists_without_drain_bias():
    """A short device has a lower threshold than a long one even at Vds = 0: that is roll-off, not DIBL."""
    short = S.barrier_lowering_v(0.1, 2.0, 50.0, 0.9, 0.0)
    long = S.barrier_lowering_v(5.0, 2.0, 50.0, 0.9, 0.0)
    assert short > 1e3 * long
    assert short > 0.01


def test_dibl_is_the_drain_derivative_of_the_same_exponential():
    h = 1e-5
    num = (S.barrier_lowering_v(0.15, 2.0, 50.0, 0.9, 1.0 + h)
           - S.barrier_lowering_v(0.15, 2.0, 50.0, 0.9, 1.0 - h)) / (2 * h)
    assert num == pytest.approx(S.dibl_eta(0.15, 2.0, 50.0), rel=1e-9)


def test_the_fit_it_replaces_matched_only_where_it_was_tuned():
    """MK11's eta0 = 0.15, L0 = 0.1 um was tuned at 0.1 um; the physics decays ~2.6x faster."""
    assert S.dibl_eta(0.10, 2.0, 50.0) == pytest.approx(S.fitted_eta(0.10), rel=0.05)
    assert S.dibl_eta(0.25, 2.0, 50.0) < S.fitted_eta(0.25) / 3


def test_rejects_nonsense():
    with pytest.raises(ValueError):
        S.natural_length_m(0.0, 50.0)
    with pytest.raises(ValueError):
        S.natural_length_m(2.0, -1.0)


# ---------------------------------------------------------------- the MOSFET uses it
def test_mosfet_dibl_comes_from_this_module_by_default():
    d = mosfet.params(l_um=0.15)
    assert mosfet.dibl_eta(d) == pytest.approx(S.dibl_eta(0.15, 2.0, 50.0), rel=1e-12)
    assert d["a"]["dibl_model"] == "natural_length"


def test_mosfet_can_still_use_the_fitted_form():
    d = mosfet.params(l_um=0.15, dibl_model="fitted")
    assert mosfet.dibl_eta(d) == pytest.approx(S.fitted_eta(0.15), rel=1e-12)


def test_mosfet_checks_pass_with_the_derived_dibl():
    for L in (10.0, 1.0, 0.25, 0.15, 0.1):
        res = mosfet.public(l_um=L)
        fails = [c["name"] for c in res["checks"] if not c["pass"]]
        assert not fails, (L, fails)


def test_deeper_junctions_worse_dibl():
    """lambda grows with Xj, so a deeper junction leaks more at the same length."""
    assert S.dibl_eta(0.1, 2.0, 100.0) > S.dibl_eta(0.1, 2.0, 25.0)


# ---------------------------------------------------------------- API
def test_api_payload():
    r = client.post("/api/tcad/shortchannel", json={}).json()
    assert len(r["checks"]) == 8 and all(c["pass"] for c in r["checks"])
    assert 10 < r["lambda_nm"] < 30
    assert len(r["curve"]) == 7
    assert r["curve"][0]["eta_derived"] > r["curve"][-1]["eta_derived"]
    assert "NOT a numerical 2D Poisson solve" in r["note"]


def test_api_validates():
    assert client.post("/api/tcad/shortchannel", json={"tox_nm": 0.1}).status_code == 422
    assert client.post("/api/tcad/shortchannel", json={"xj_nm": 0}).status_code == 422


def test_mosfet_api_reports_which_dibl_model_it_used():
    r = client.post("/api/tcad/mosfet", json={"l_um": 0.15}).json()
    assert r["validity"]["short_channel"]["dibl_model"] == "natural_length"
    r2 = client.post("/api/tcad/mosfet", json={"l_um": 0.15, "dibl_model": "fitted"}).json()
    assert r2["validity"]["short_channel"]["dibl_model"] == "fitted"
    assert r2["validity"]["short_channel"]["eta_at_this_length"] > r["validity"]["short_channel"]["eta_at_this_length"]
