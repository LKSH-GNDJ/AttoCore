"""
tests/test_traps.py

MK5: trap-based synapse physics (docs/SYNAPSE_DIRECTION.md).

The point of this layer is that it is physics rather than a fitted curve, so the tests are the analytic
identities that a two-state trap must satisfy: detailed balance against Fermi-Dirac, the closed-form
step against an independent integration, the time constant, convergence, and the two trends. If any of
those were wrong the model would still produce a plausible-looking conductance curve.
"""
from __future__ import annotations
import math

import pytest
from fastapi.testclient import TestClient

from backend.core import traps
from backend.api import app

client = TestClient(app)


# ---------------------------------------------------------------- the model
def test_all_seven_checks_pass():
    res = traps.public()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 7


def test_steady_state_is_fermi_dirac():
    """The core claim: with n_s from the MOS solve and n1 = Nc exp(-Et/kT), f_inf is exactly FD."""
    hi = traps.surface_electrons(1e17, 2.0, "npoly", 0.66)
    r = traps.rates(hi["n_s_cm3"], 0.35, 1e-15)
    kt = traps.KB_EV * 300.0
    ef_rel_ec = kt * math.log(hi["n_s_cm3"] / traps.NC_300)
    fd = 1.0 / (1.0 + math.exp(-(0.35 + ef_rel_ec) / kt))
    assert r["f_inf"] == pytest.approx(fd, abs=1e-12)


def test_occupancy_is_bounded_and_monotone_within_a_pulse():
    tr = traps.pulse_train(1e17, 2.0, "npoly", 0.66, -0.30, 1e-6, 1e-6, 5, 0.35, 1e-15, 1.0, 1e-5)
    fs = [q["f"] for q in tr["trajectory"]]
    assert all(0.0 <= f <= 1.0 for f in fs)
    # the pulse raises it, the gap lowers it
    for i in range(0, len(tr["trajectory"]) - 1, 2):
        assert tr["trajectory"][i]["f"] >= tr["trajectory"][i + 1]["f"] - 1e-15


def test_longer_pulse_reaches_higher_occupancy():
    short = traps.pulse_train(1e17, 2.0, "npoly", 0.66, -0.30, 2e-7, 1e-6, 1, 0.35, 1e-15, 1.0, 1e-5)
    long = traps.pulse_train(1e17, 2.0, "npoly", 0.66, -0.30, 2e-6, 1e-6, 1, 0.35, 1e-15, 1.0, 1e-5)
    assert long["trajectory"][0]["f"] > short["trajectory"][0]["f"]


def test_conductance_reads_out_the_occupancy():
    tr = traps.pulse_train(1e17, 2.0, "npoly", 0.66, -0.30, 1e-6, 1e-6, 3, 0.35, 1e-15, 2.0, 1e-5)
    for q in tr["trajectory"]:
        assert q["g_over_g0"] == pytest.approx(1.0 + 2.0 * q["f"])


def test_decay_returns_toward_the_low_state():
    tr = traps.pulse_train(1e17, 2.0, "npoly", 0.66, -0.30, 1e-6, 1e-6, 5, 0.35, 1e-15, 1.0, 1e-4)
    fs = [q["f"] for q in tr["decay"]]
    assert fs == sorted(fs, reverse=True)                  # monotone decay
    assert fs[-1] < fs[0]


def test_deeper_trap_holds_charge_longer():
    """A trap further from the conduction band emits more slowly: higher occupancy, longer tau."""
    shallow = traps.rates(1e14, 0.25, 1e-15)
    deep = traps.rates(1e14, 0.45, 1e-15)
    assert deep["f_inf"] > shallow["f_inf"]
    assert deep["tau_s"] > shallow["tau_s"]


def test_rates_reject_nonsense():
    with pytest.raises(ValueError):
        traps.rates(1e14, 2.0, 1e-15)                      # Et out of range
    with pytest.raises(ValueError):
        traps.rates(1e14, 0.35, 1e-3)                      # cross-section out of range


def test_weights_come_from_the_physics():
    w = traps.synapse_weights(1e17, 2.0, "npoly", n_synapses=12, seed=3)
    assert len(w["weights"]) == 12
    assert all(-7 <= x <= 7 for x in w["weights"])          # crossbar range respected
    assert w["std"] >= 0.0


def test_weights_are_reproducible():
    a = traps.synapse_weights(1e17, 2.0, "npoly", seed=5)
    b = traps.synapse_weights(1e17, 2.0, "npoly", seed=5)
    assert a["weights"] == b["weights"]


# ---------------------------------------------------------------- API
def test_api_returns_the_curve_and_the_checks():
    r = client.post("/api/tcad/traps", json={}).json()
    assert len(r["checks"]) == 7 and all(c["pass"] for c in r["checks"])
    assert r["verification"] == "device-model"
    assert len(r["train"]["trajectory"]) == 2 * 20          # pulse + gap per pulse
    assert r["train"]["g_over_g0_max"] > r["train"]["g_over_g0_min"]
    assert "TCAD_DIRECTION" in r["source"]


def test_api_synapse_endpoint_gives_weights():
    r = client.post("/api/tcad/synapse", json={"n_pulses": 5}).json()
    assert len(r["weights"]) == 16 and all(-7 <= w <= 7 for w in r["weights"])


def test_api_validates():
    assert client.post("/api/tcad/traps", json={"et_ev": 2.0}).status_code == 422
    assert client.post("/api/tcad/traps", json={"sigma_cm2": 1e-3}).status_code == 422
    assert client.post("/api/tcad/traps", json={"na_cm3": 1e25}).status_code == 422
    assert client.post("/api/tcad/traps", json={"n_pulses": 0}).status_code == 422


def test_temperature_is_in_the_model():
    cold = client.post("/api/tcad/traps", json={"t_k": 250}).json()
    hot = client.post("/api/tcad/traps", json={"t_k": 400}).json()
    assert hot["train"]["f_high"] < cold["train"]["f_high"]     # trap above E_F empties when hot
