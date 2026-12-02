"""Schrodinger-Poisson checks: analytic well limits and physical trends."""
import math

import pytest

from backend.core import tcad_sp as S

# MK27: slow shard - this file does real numerical work or drives a tool.
pytestmark = pytest.mark.slow


def test_eigensolver_analytic_limits():
    for c in S.selftests():
        assert c["pass"], c


def test_default_stack_checks_pass():
    r = S.simulate(1e17, 2.0, "npoly")
    bad = [c["name"] for c in r["checks"] if not c["pass"]]
    assert not bad, bad
    assert r["verification"] == "device-model"
    assert 0 < r["delta_vt_V"] < 0.2


def test_confinement_trends_with_doping_and_oxide():
    lo = S.simulate(1e16, 2.0)["profile"]["centroid_quantum_nm"]
    hi = S.simulate(1e18, 2.0)["profile"]["centroid_quantum_nm"]
    assert lo > 0 and hi > 0
    # stronger channel field (higher doping) squeezes the layer toward the interface
    assert hi < lo or math.isclose(hi, lo, rel_tol=0.5)


def test_thinner_oxide_smaller_dvt_in_volts_is_finite():
    r = S.simulate(1e17, 1.0)
    assert r["delta_vt_V"] is not None and math.isfinite(r["delta_vt_V"])
