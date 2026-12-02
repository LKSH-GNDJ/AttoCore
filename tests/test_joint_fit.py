"""
tests/test_joint_fit.py

MK18 / PRD R14: fitting a C-V table and an Id-Vg table against one parameter set.

The claim this file protects: the joint fit identifies all four parameters with NO prior, where each table
alone leaves one unidentified - C-V has no mobility in it, and Id-Vg cannot separate Na from tox.

Three joint fits at ~85 s each, so they are module-scoped: computed once, asserted many times.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.core import calibrate
from backend.api import app

# MK27: slow shard - this file does real numerical work or drives a tool.
pytestmark = pytest.mark.slow

client = TestClient(app)


@pytest.fixture(scope="module")
def default_fit():
    return calibrate.recover_joint(noise_pct=0.0, seed=1)


@pytest.fixture(scope="module")
def second_stack():
    return calibrate.recover_joint(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2)


def test_default_stack_recovers_all_four_parameters(default_fit):
    e = default_fit["error"]
    assert abs(e["log10_na_dex"]) < 0.02
    assert abs(e["tox_rel"]) < 0.02
    assert abs(e["mu_rel"]) < 0.02
    assert abs(e["dv_V"]) < 0.02


def test_second_stack_needs_no_prior(second_stack):
    """No tox is supplied: the joint fit has to find it, which is exactly what I-V alone cannot do."""
    e = second_stack["error"]
    assert abs(e["log10_na_dex"]) < 0.02
    assert abs(e["tox_rel"]) < 0.02
    assert abs(e["mu_rel"]) < 0.02


def test_both_residuals_are_small(default_fit):
    assert default_fit["rms_cv_rel"] < 1e-3
    assert default_fit["rms_iv_dex"] < 1e-2


def test_the_control_still_fails_iv_alone():
    """MK15's measured gap, kept as a control: a wrong tox still fits Id-Vg perfectly with Na off."""
    c = calibrate.recover_iv(na_cm3=3e17, tox_nm=3.0, mu_cm2_vs=250.0, dv_v=0.2, seed=2, fit_tox_nm=2.0)
    assert c["rms_dex"] < 0.01 and abs(c["error"]["log10_na_dex"]) > 0.2


def test_cost_is_bounded(second_stack):
    assert second_stack["evaluations"] < 400


@pytest.mark.gated
def test_the_checks_pass():
    """The full R14 check set - four minutes, so it is the job rather than a unit test. Guarded by an env
    flag so the default suite stays quick; CI runs it with ATTOSPIKE_SLOW=1."""
    import os
    if os.environ.get("ATTOSPIKE_SLOW") != "1":
        pytest.skip("set ATTOSPIKE_SLOW=1 to run the full R14 check set")
    fails = [c["name"] for c in calibrate.run_checks_joint() if not c["pass"]]
    assert not fails, fails


def test_api_registers_the_joint_fit_as_a_job():
    ops = [o["op"] for o in client.get("/api/jobs/ops").json()["ops"]]
    assert "calibrate_joint" in ops


def test_api_rejects_a_bad_joint_payload():
    assert client.post("/api/jobs", json={"op": "calibrate_joint", "payload": {"cv_csv": "x"}}).status_code == 422
    assert client.post("/api/jobs", json={"op": "calibrate_joint",
                                          "payload": {"cv_csv": "x" * 20, "iv_csv": "y" * 20, "vds": -1}}).status_code == 422
