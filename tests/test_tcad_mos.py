"""TCAD-lite checks against closed-form theory (docs/TCAD_DIRECTION.md section 5)."""
import math
import pytest
from backend.core import tcad_mos as t
from backend.core import variability as v

CASES = [(1e17, 2.0, "npoly"), (1e16, 5.0, "npoly"), (5e17, 1.5, "midgap"), (1e15, 10.0, "npoly")]


@pytest.mark.parametrize("na,tox,gate", CASES)
def test_all_analytic_checks_pass(na, tox, gate):
    out = t.public(t.simulate(na, tox, gate))
    failed = [c for c in out["checks"] if not c["pass"]]
    assert not failed, failed


def test_vt_increases_with_doping_and_with_tox():
    a = t.simulate(1e16, 2.0)["vt_numeric"]; b = t.simulate(1e17, 2.0)["vt_numeric"]
    c = t.simulate(1e17, 5.0)["vt_numeric"]
    assert a < b < c


def test_cv_monotone_rise_into_inversion_not_required_but_min_in_depletion():
    r = t.simulate(1e17, 2.0)
    c = r["c_over_cox"]; i = c.index(min(c))
    assert 0 < i < len(c) - 1 and c[0] > 0.9


def test_sigma_vt_scaling_laws():
    base = t.sigma_vt(1e17, 2, 100, 100)["sigma_vt_V"]
    assert math.isclose(t.sigma_vt(1e17, 2, 400, 100)["sigma_vt_V"], base / 2, rel_tol=1e-9)   # 1/sqrt(area)
    assert math.isclose(t.sigma_vt(1e17, 4, 100, 100)["sigma_vt_V"], base * 2, rel_tol=1e-9)   # proportional to tox


def test_input_validation():
    with pytest.raises(ValueError):
        t.simulate(1e20, 2)
    with pytest.raises(ValueError):
        t.simulate(1e17, 100)
    with pytest.raises(ValueError):
        t.sigma_vt(1e17, 2, 0, 50)


def test_variability_zero_sigma_is_exact_and_deviation_grows():
    r = v.monte_carlo([0.0, 0.01, 0.05], draws=12, seed=3)
    p = r["points"]
    assert p[0]["count_dev_mean"] == 0 and p[0]["mismatch_mean"] == 0
    assert p[2]["mismatch_mean"] > p[1]["mismatch_mean"] > 0


def test_variability_is_deterministic_for_a_seed():
    assert v.monte_carlo([0.03], draws=6, seed=5) == v.monte_carlo([0.03], draws=6, seed=5)
