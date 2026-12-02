"""
tests/test_calibration_recovery.py

MK13: does the fitting tool recover parameters it was given? (docs/CALIBRATION_RECOVERY.md)

The fitter costs about 35 s per run, so these tests are deliberately few and each one earns its place:
a noiseless recovery, a different stack, and the API surface. The full six-check study is the
"calibrate_recovery" job, not a unit test.
"""
from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from backend.core import calibrate
from backend.api import app

# MK27: slow shard - this file does real numerical work or drives a tool.
pytestmark = pytest.mark.slow

client = TestClient(app)

# one fit each; the whole file is about 80 s
slow = pytest.mark.slow if hasattr(pytest.mark, "slow") else (lambda f: f)


def test_synthetic_table_is_the_model_at_known_parameters():
    """The ground truth has to actually be the model's own output, or the study proves nothing."""
    text = calibrate.synthetic_table(1e17, 2.0, 0.0, n=8)
    rows = [ln.split(",") for ln in text.strip().splitlines()[1:]]
    assert len(rows) == 8
    pred = calibrate._predict([17.0, 2.0, 0.0], [float(rows[3][0])], "npoly", "uF_cm2", calibrate.N_GRID_FIT)[0]
    assert float(rows[3][1]) == pytest.approx(pred, rel=1e-6)


def test_noise_is_reproducible_and_scales_with_the_request():
    a = calibrate.synthetic_table(1e17, 2.0, 0.0, noise_pct=2.0, seed=5)
    b = calibrate.synthetic_table(1e17, 2.0, 0.0, noise_pct=2.0, seed=5)
    clean = calibrate.synthetic_table(1e17, 2.0, 0.0, noise_pct=0.0, seed=5)
    assert a == b and a != clean


def test_noiseless_recovery_returns_the_parameters_it_was_given():
    """The core claim: the optimiser finds the point that generated the data."""
    r = calibrate.recover(noise_pct=0.0, seed=1)
    assert abs(r["error"]["log10_na_dex"]) < 0.01
    assert abs(r["error"]["tox_rel"]) < 0.02
    assert r["rms_rel"] < 1e-3


def test_noisy_recovery_does_not_settle_in_a_bad_minimum():
    """MK14 regression: with the MK13 early exit this residual was 0.079 - eight times the 1 % noise -
    because the first start that cleared a loss of 0.02 was accepted."""
    r = calibrate.recover(noise_pct=1.0, seed=3)
    assert r["rms_rel"] < 0.02, r["rms_rel"]
    assert r["evaluations"] > 140, "all three starts plus the polish must run"


def test_recovery_on_a_different_stack():
    r = calibrate.recover(na_cm3=5e17, tox_nm=3.5, dv_v=0.15, noise_pct=0.0, seed=2)
    assert abs(r["error"]["log10_na_dex"]) < 0.02
    assert abs(r["error"]["tox_rel"]) < 0.02


def test_reported_uncertainty_exists_and_is_finite():
    r = calibrate.recover(noise_pct=1.0, seed=3)
    assert r["std_err"] is not None
    for k in ("log10_na", "tox_nm", "dv_V"):
        assert math.isfinite(r["std_err"][k]) and r["std_err"][k] >= 0
    # and the fit still lands inside a usable band
    assert abs(r["error"]["log10_na_dex"]) < 0.15


def test_recovery_payload_is_labelled_as_a_fitter_test():
    r = calibrate.public.__doc__
    assert "fitter" in r.lower() or "fit" in r.lower()
    res = calibrate.recover(noise_pct=0.0, seed=1)
    assert "truth" in res and "fitted" in res and "covered_by_3sigma" in res


# ---------------------------------------------------------------- API
def test_api_validates_the_recovery_request():
    assert client.post("/api/tcad/calibrate/recover", json={"na_cm3": 1e25}).status_code == 422
    assert client.post("/api/tcad/calibrate/recover", json={"noise_pct": 50}).status_code == 422
    assert client.post("/api/tcad/calibrate/recover", json={"tox_nm": 0.1}).status_code == 422


def test_the_full_study_is_a_job_not_a_request():
    """It is four fits - about three minutes - so it must not be a synchronous endpoint."""
    ops = [o["op"] for o in client.get("/api/jobs/ops").json()["ops"]]
    assert "calibrate_recovery" in ops
