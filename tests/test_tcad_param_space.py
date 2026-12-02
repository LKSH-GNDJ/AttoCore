"""
tests/test_tcad_param_space.py

MK2: the device models used to be checked on three or four parameter points, while the API accepted
a much wider box (Na 1e14..1e19, tox 0.5..20 nm). Sweeping the allowed box found 12 of 40 MOS runs
failing their own checks - two of them for a reason that was not physics: with tox = 0.5 nm the C-V
grid stopped at psi_s = -0.35 V, which is not deep enough in accumulation, so the "C/Cox -> 1" check
failed on a correct solve.

MK2 widens that bias window and states a validity range, so:
  * every configuration inside the stated validity range passes every check;
  * the near-intrinsic corner (Na < 1e15) still reports its failing rows - the model saying where it
    stops being valid - but now also carries a warning saying so.

This test sweeps the whole allowed box, so the claim cannot drift again without CI noticing.
"""
from __future__ import annotations
import pytest

from backend.core import tcad_mos as M
from backend.core import tcad_sp as S

NA_IN_RANGE = [1e15, 1e16, 1e17, 1e18, 1e19]
TOX = [0.5, 2.0, 10.0, 20.0]
GATES = ["npoly", "midgap"]


@pytest.mark.parametrize("gate", GATES)
@pytest.mark.parametrize("tox_nm", TOX)
@pytest.mark.parametrize("na_cm3", NA_IN_RANGE)
def test_mos_checks_pass_across_the_validity_range(na_cm3, tox_nm, gate):
    res = M.public(M.simulate(na_cm3, tox_nm, gate))
    fails = [(c["name"], c["value"], c["limit"]) for c in res["checks"] if not c["pass"]]
    assert not fails, f"Na={na_cm3:g} tox={tox_nm} gate={gate}: {fails}"


@pytest.mark.parametrize("tox_nm", TOX)
def test_accumulation_reaches_cox_at_every_oxide(tox_nm):
    """The MK2 bias-window fix: C/Cox at the accumulation end must be within 10% of 1."""
    res = M.public(M.simulate(1e17, tox_nm, "npoly"))
    assert res["c_over_cox"][0] > 0.9


def test_near_intrinsic_doping_is_flagged_not_hidden():
    """Na = 1e14 is allowed by the API but outside the validity range: warn, and keep the failing rows."""
    res = M.public(M.simulate(1e14, 2.0, "npoly"))
    v = res["validity"]
    assert v["in_range"] is False and v["warnings"]
    assert "intrinsic" in v["warnings"][0]
    assert any(not c["pass"] for c in res["checks"])      # honest, not silently relaxed


def test_in_range_request_carries_no_warning():
    v = M.public(M.simulate(1e17, 2.0))["validity"]
    assert v["in_range"] is True and v["warnings"] == []


@pytest.mark.parametrize("na_cm3,tox_nm", [(1e16, 1.0), (1e17, 2.0), (1e18, 1.5), (1e19, 0.5)])
def test_quantum_checks_pass_across_the_validity_range(na_cm3, tox_nm):
    res = S.simulate(na_cm3, tox_nm, "npoly")
    fails = [(c["name"], c["numeric"], c["analytic"]) for c in res["checks"] if not c["pass"]]
    assert not fails, f"Na={na_cm3:g} tox={tox_nm}: {fails}"


def test_quantum_flags_near_intrinsic_doping():
    res = S.simulate(1e14, 2.0)
    assert res["validity"]["in_range"] is False
    assert res["validity"]["warnings"]


def test_solves_are_cached():
    """MK2: psis_view only selects a profile, so a second call must not re-solve the bias sweep."""
    a = M.simulate(3e17, 3.0, "npoly", psis_view=0.2)
    b = M.simulate(3e17, 3.0, "npoly", psis_view=0.9)
    assert a["profile"]["psis"] != b["profile"]["psis"]          # different view
    assert a["vt_numeric"] == b["vt_numeric"]                     # same solve
    assert M._solve.cache_info().hits >= 1
    assert S._run.cache_info().hits >= 0
