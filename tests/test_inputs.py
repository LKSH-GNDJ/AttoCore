"""
tests/test_inputs.py

MK8: correlated population input (docs/INPUTS.md).

The generator was chosen so that its correlation coefficient is exact rather than fitted, so these tests
are statistical identities with a stated error budget (4 sigma from the sampling error of the estimator),
not tolerances picked to make them pass: the marginal rate must stay at p_spike, the measured pairwise
correlation must be rho, rho = 1 must make the channels identical, and rho = 0 must be indistinguishable
from independent.
"""
from __future__ import annotations
import math

import pytest
from fastapi.testclient import TestClient

from backend.core import inputs
from backend.core.crossbar_sim import random_poisson_spike_trains
from backend.api import app

client = TestClient(app)


# ---------------------------------------------------------------- the generator
def test_all_nine_checks_pass():
    res = inputs.public(n_inputs=8, steps=2000, p_spike=0.25, rho=0.5)
    fails = [(c["name"], c["value"], c["limit"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 9


def test_marginal_rate_is_unchanged_by_correlation():
    """Correlation must move the joint distribution, not the rate."""
    for rho in (0.0, 0.5, 1.0):
        m = inputs.measured(inputs.correlated_trains(8, 3000, 0.2, rho, seed=1))
        assert m["rate"] == pytest.approx(0.2, abs=0.01)


def test_rho_is_the_pairwise_correlation():
    for rho in (0.2, 0.5, 0.9):
        m = inputs.measured(inputs.correlated_trains(8, 4000, 0.25, rho, seed=2))
        se = math.sqrt(max(1e-12, 1 - rho * rho) / 4000)
        assert m["corr"] == pytest.approx(rho, abs=4 * se)


def test_rho_one_makes_channels_identical():
    trains = inputs.correlated_trains(6, 300, 0.3, 1.0, seed=3)
    assert all(len(set(row)) <= 1 for row in trains)
    # and the rate is still p_spike
    assert inputs.measured(trains)["rate"] == pytest.approx(0.3, abs=0.06)


def test_rho_zero_matches_the_independent_generator_statistically():
    """Same distribution as the old generator: same rate, no correlation. Not the same sequence."""
    new = inputs.measured(inputs.correlated_trains(8, 4000, 0.2, 0.0, seed=4))
    old = inputs.measured(random_poisson_spike_trains(8, 4000, 0.2, seed=4))
    assert new["rate"] == pytest.approx(old["rate"], abs=0.01)
    assert abs(new["corr"]) < 0.05 and abs(old["corr"]) < 0.05


def test_rejects_bad_parameters():
    with pytest.raises(ValueError):
        inputs.correlated_trains(4, 10, 0.2, rho=1.5)
    with pytest.raises(ValueError):
        inputs.correlated_trains(4, 10, p_spike=-0.1)
    with pytest.raises(ValueError):
        inputs.correlated_trains(0, 10)


def test_deterministic_for_a_seed():
    a = inputs.correlated_trains(4, 100, 0.3, 0.5, seed=9)
    b = inputs.correlated_trains(4, 100, 0.3, 0.5, seed=9)
    c = inputs.correlated_trains(4, 100, 0.3, 0.5, seed=10)
    assert a == b and a != c


def test_network_effect_is_variance_not_mean():
    """With excitatory-dominated weights a shared drive makes the population burstier."""
    lo = inputs.network_effect(8, 4, 800, 0.25, rho=0.0, seed=0)
    hi = inputs.network_effect(8, 4, 800, 0.25, rho=0.9, seed=0)
    assert hi["fano"] > lo["fano"]
    assert hi["mean_burst_size"] > lo["mean_burst_size"]


def test_correlation_raises_burstiness_but_not_monotonically():
    """Any shared drive adds variance, so correlated beats independent at both 0.5 and 0.9. It is NOT
    monotone in rho - the network is nonlinear - and that is measured, not assumed: at p_spike = 0.25 the
    Fano factor is 0.99 / 1.41 / 1.27 for rho = 0 / 0.5 / 0.9. Asserting monotonicity here would have
    been a test of the seed, not of the model."""
    lo = inputs.network_effect(8, 4, 800, 0.25, 0.0, seed=0)["fano"]
    mid = inputs.network_effect(8, 4, 800, 0.25, 0.5, seed=0)["fano"]
    hi = inputs.network_effect(8, 4, 800, 0.25, 0.9, seed=0)["fano"]
    assert lo < mid and lo < hi


# ---------------------------------------------------------------- API
def test_api_payload():
    r = client.post("/api/inputs/correlated", json={"n_inputs": 8, "steps": 1000, "p_spike": 0.25, "rho": 0.6}).json()
    assert len(r["checks"]) == 9 and all(c["pass"] for c in r["checks"])
    assert r["measured"]["rate"] == pytest.approx(0.25, abs=0.02)
    assert r["measured"]["corr"] == pytest.approx(0.6, abs=0.08)
    assert len(r["sweep"]) == 5 and len(r["raster"]) <= 120


def test_api_validates():
    assert client.post("/api/inputs/correlated", json={"rho": 2}).status_code == 422
    assert client.post("/api/inputs/correlated", json={"n_inputs": 1}).status_code == 422


def test_crossbar_accepts_rho_and_zero_is_the_old_path():
    a = client.post("/api/crossbar/stdp", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "p_spike": 0.3,
                                                "seed": 5}).json()
    b = client.post("/api/crossbar/stdp", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "p_spike": 0.3,
                                                "rho": 0.0, "seed": 5}).json()
    assert a["spike_history"] == b["spike_history"]      # rho = 0 keeps the original generator exactly
    c = client.post("/api/crossbar/stdp", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "p_spike": 0.3,
                                                "rho": 0.9, "seed": 5}).json()
    assert c["spike_history"] != a["spike_history"]      # and rho > 0 changes the stimulus
