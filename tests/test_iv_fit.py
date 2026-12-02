"""
tests/test_iv_fit.py

MK15: fitting an Id-Vg table (docs/CALIBRATION_RECOVERY.md section 9).

The point of adding I-V is that it sees mobility, which the capacitance model does not contain — and the
point of the study is that it does NOT see Na and tox separately. Both facts are tested, because the second
one is the one a user would get wrong.
"""
from __future__ import annotations
import math

import pytest
from fastapi.testclient import TestClient

from backend.core import calibrate
from backend.api import app

client = TestClient(app)


def test_all_six_checks_pass():
    res = calibrate.public_iv()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 6


def test_noiseless_recovery_of_doping_and_mobility():
    r = calibrate.recover_iv(noise_pct=0.0, seed=1)
    assert abs(r["error"]["log10_na_dex"]) < 0.02
    assert abs(r["error"]["mu_rel"]) < 0.02


def test_mobility_is_recovered_because_iv_sees_it():
    """C-V has no mobility in it at all; I-V recovers it to a fraction of a percent."""
    r = calibrate.recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2,
                             fit_tox_nm=3.0, fit_na_cm3=3e17)
    assert abs(r["error"]["mu_rel"]) < 0.01


def test_na_and_tox_are_not_separable_from_id_vg_alone():
    """Hand the fitter a wrong oxide and it still fits the curve to 0.003 dex with Na off by 0.38 dex.
    That is why the recommended order is C-V first, then I-V."""
    r = calibrate.recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=2.0)
    assert r["rms_dex"] < 0.01                      # a beautiful fit...
    assert abs(r["error"]["log10_na_dex"]) > 0.2    # ...with the wrong answer


def test_one_percent_noise_is_tolerated():
    r = calibrate.recover_iv(noise_pct=1.0, seed=3)
    assert abs(r["error"]["log10_na_dex"]) < 0.05
    assert abs(r["error"]["mu_rel"]) < 0.05


def test_the_fit_is_closed_form_and_cheap():
    """No 1-D solve per evaluation, so this is a fraction of a second where the C-V fit is ~48 s."""
    r = calibrate.recover_iv(noise_pct=0.0, seed=1)
    assert r["evaluations"] < 2000


def test_negative_or_zero_currents_are_refused():
    with pytest.raises(ValueError, match="positive"):
        calibrate.fit_iv("vg,id\n0,1e-9\n0.1,0\n0.2,1e-8\n0.3,1e-8\n0.4,1e-8\n0.5,1e-8\n0.6,1e-8\n0.7,1e-8\n")


def test_synthetic_iv_is_the_model_at_known_parameters():
    text = calibrate.synthetic_iv(1e17, 2.0, 400.0, n=8)
    vg, ids = calibrate.parse_table(text)
    theta = [17.0, 2.0, math.log10(400.0), 0.0]
    pred = calibrate._iv_model(theta, vg, 1.0, "npoly", 10.0, 1.0)
        # the table rounds Vg to 4 decimals and the subthreshold current is exponential in it, so re-evaluating
    # at the parsed Vg differs by ~5e-4 even though the generator used the exact value
    assert all(p == pytest.approx(i, rel=2e-3) for p, i in zip(pred, ids))


# ---------------------------------------------------------------- API
def test_api_fits_a_table():
    text = calibrate.synthetic_iv(1e17, 2.0, 400.0)
    r = client.post("/api/tcad/calibrate/iv", json={"csv": text}).json()
    assert r["params"]["mu_cm2_vs"] == pytest.approx(400.0, rel=0.02)
    assert r["rms_dex"] < 1e-3


def test_api_study_is_fast_and_complete():
    r = client.post("/api/tcad/calibrate/iv/study").json()
    assert len(r["rows"]) == 5 and len(r["checks"]) == 6
    assert any(row["case"].startswith("WRONG") for row in r["rows"])


def test_api_validates():
    assert client.post("/api/tcad/calibrate/iv", json={"csv": "x"}).status_code == 422
    assert client.post("/api/tcad/calibrate/iv", json={"csv": calibrate.synthetic_iv(1e17, 2, 400), "vds": 0}).status_code == 422
