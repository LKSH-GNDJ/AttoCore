"""
tests/test_identifiability.py

MK54 / PRD R46: what a table determines, and what it only inherits from the oxide you supplied.

MK53 measured that a 10 % error in tox biases Na by ~0.1 dex while the residual stays tiny. The obvious next
question - can the fit DETECT that? - has an honest answer: **no**. Measured here: the residual profile in Na is
almost identical with the right and the wrong tox. The fit is confidently wrong, not visibly uncertain.

So this reports the two things that are knowable: how sharply the table pins Na, and how far the user's own oxide
uncertainty moves it. When the second exceeds the first, the fit says which one is limiting.
"""
from __future__ import annotations


import pytest

from backend.core import calibrate

TABLE = calibrate.synthetic_iv(na_cm3=1e17, tox_nm=2.0, mu_cm2_vs=400.0, n=30)


@pytest.fixture(scope="module")
def wide():
    return calibrate.identifiability(TABLE, tox_nm=2.0, tox_uncertainty_pct=10.0)


@pytest.fixture(scope="module")
def narrow():
    return calibrate.identifiability(TABLE, tox_nm=2.0, tox_uncertainty_pct=2.0)


def test_a_wide_oxide_uncertainty_is_named_as_the_limit(wide):
    """10 % of tox moves Na by more than the table pins it to, so the oxide is what limits the answer."""
    assert wide["limited_by"] == "oxide uncertainty"
    band = max(abs(wide["tox_band"]["na_dex_at_thin_oxide"]), abs(wide["tox_band"]["na_dex_at_thick_oxide"]))
    assert band > wide["profile_half_width_dex"]
    assert "oxide" in wide["verdict"].lower()


def test_a_narrow_oxide_uncertainty_leaves_the_table_as_the_limit(narrow):
    assert narrow["limited_by"] == "this table"
    band = max(abs(narrow["tox_band"]["na_dex_at_thin_oxide"]), abs(narrow["tox_band"]["na_dex_at_thick_oxide"]))
    assert band < narrow["profile_half_width_dex"]


def test_the_tox_band_has_the_physical_sign(wide):
    """A thinner oxide drives the fitted Na UP and the mobility DOWN - the trade-off MK53 measured."""
    assert wide["tox_band"]["na_dex_at_thin_oxide"] > 0
    assert wide["tox_band"]["na_dex_at_thick_oxide"] < 0
    assert wide["tox_band"]["mu_pct_at_thin_oxide"] < 0


def test_the_profile_is_reported_and_is_not_flat(wide):
    """The profile is the evidence for 'how sharply this table pins Na'. A flat one would mean 'not at all'."""
    rms = [p["rms_dex"] for p in wide["profile"]]
    assert min(rms) < 0.01
    assert max(rms) > 5 * min(rms), rms
    assert 0.0 < wide["profile_half_width_dex"] < 0.15


def test_it_states_the_thing_it_cannot_do(wide):
    """The honest part: a wrong oxide is invisible in the residual, and the payload says so."""
    assert "confidently wrong" in wide["not_detectable"]
    assert wide["verification"] == "heuristic"


def test_the_endpoint_serves_it():
    from fastapi.testclient import TestClient
    from backend.api import app

    r = TestClient(app).post("/api/tcad/calibrate/identify",
                             json={"csv": TABLE, "tox_uncertainty_pct": 10}).json()
    assert r["limited_by"] in ("this table", "oxide uncertainty")
    assert "verdict" in r and "tox_band" in r


def test_a_negative_uncertainty_band_below_the_oxide_is_refused():
    with pytest.raises(ValueError):
        calibrate.identifiability(TABLE, tox_nm=0.5, tox_uncertainty_pct=30)
