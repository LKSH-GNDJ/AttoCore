"""
tests/test_consistency.py

MK25 / PRD R17: the three device models must agree where they describe the same device.

tcad_mos solves the capacitor numerically, mosfet computes the transistor analytically, shortchannel derives
the decay length. They were written independently, so a divergence between them would surface as an
unexplained number rather than a failed test. This file is the cross-check.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.core import consistency, mosfet, tcad_mos as M
from backend.api import app

client = TestClient(app)


def test_all_six_checks_pass():
    res = consistency.public()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 6


def test_the_only_difference_between_the_two_thresholds_is_the_stated_offset():
    """Not 'close': the difference is one documented constant, on every stack."""
    for row in consistency.overlap():
        assert row["vt_difference"] - row["vfb_offset"] == pytest.approx(0.0, abs=1e-3), row


def test_the_residual_is_numerical_not_a_model_disagreement():
    """It must fall as the solver grid is refined and then stop at tens of microvolts."""
    res = []
    for n in (120, 480, 960):
        cap = M.simulate(1e17, 2.0, "npoly", n_grid=n)
        res.append(abs(mosfet.params(na_cm3=1e17, tox_nm=2.0)["vt"] - cap["vt_numeric"] - 0.45))
    assert res[2] <= res[1] <= res[0]
    assert res[2] < 1e-4


def test_fermi_potential_and_oxide_capacitance_are_the_same_quantity_in_both_models():
    for row in consistency.overlap():
        assert row["phif_capacitor"] == pytest.approx(row["phif_transistor"], rel=1e-9)
        assert row["cox_capacitor"] == pytest.approx(row["cox_transistor"], rel=1e-9)


def test_the_long_channel_limit_holds_where_the_transistor_model_assumes_it():
    """mosfet assumes a long channel; shortchannel must agree that at 1 um that is fine."""
    for row in consistency.overlap():
        assert row["dibl_eta_at_1um"] < 0.01, row


def test_the_endpoint_serves_it():
    r = client.get("/api/tcad/consistency").json()
    assert len(r["overlap"]) == 5 and len(r["checks"]) == 6
    assert all(c["pass"] for c in r["checks"])
