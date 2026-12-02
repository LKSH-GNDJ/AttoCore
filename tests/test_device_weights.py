"""
tests/test_device_weights.py

MK22 / PRD R15: the device stack's conductance BECOMES the crossbar's weights, and the task's accuracy is
measured against the trap density that produced them.

Before this layer the benchmark used random weights with a statistical perturbation, so the trap model never
reached the task - and the trap density was not even in the physics (validated, defaulted, unused). These
tests hold both halves of that shut.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.core import benchmark, traps
from backend.api import app

client = TestClient(app)


# ---------------------------------------------------------------- the trap density is physical now
def test_trap_density_reaches_the_physics():
    """MK22: nt_cm2 was validated and never used. Conductance change must scale with it."""
    a = traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, 0.35, 1e-15,
                          traps.DEFAULTS["alpha"], 1e-3, nt_cm2=1e12)
    b = traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, 0.35, 1e-15,
                          traps.DEFAULTS["alpha"], 1e-3, nt_cm2=2e12)
    assert (b["g_over_g0_end"] - 1.0) == pytest.approx(2.0 * (a["g_over_g0_end"] - 1.0), rel=1e-9)


def test_the_reference_density_preserves_the_old_behaviour():
    """The scaling is normalised at NT_REF, so every number the model produced before MK22 is unchanged."""
    assert traps.NT_REF_CM2 == 1e12
    assert traps.DEFAULTS["nt_cm2"] == traps.NT_REF_CM2


def test_synapse_weights_respond_to_density():
    lo = traps.synapse_weights(1e17, 2.0, "npoly", n_synapses=12, seed=1, nt_cm2=3e11)
    hi = traps.synapse_weights(1e17, 2.0, "npoly", n_synapses=12, seed=1, nt_cm2=3e12)
    assert hi["mean"] > lo["mean"]


# ---------------------------------------------------------------- the mapping
def test_weights_are_signed_because_a_differential_pair_produces_both_polarities():
    dw = benchmark.device_weights(1e13, 0.12)
    assert dw["signs"]["positive"] > 0 and dw["signs"]["negative"] > 0


def test_weights_stay_inside_the_four_bit_range():
    for nt in (1e11, 1e12, 1e13):
        dw = benchmark.device_weights(nt, 0.12)
        flat = [w for row in dw["weights"] for w in row]
        assert all(-7 <= w <= 7 for w in flat), (nt, flat)


def test_weight_spread_grows_with_trap_density():
    lo = benchmark.device_weights(1e11, 0.12)["std"]
    hi = benchmark.device_weights(1e13, 0.12)["std"]
    assert hi > lo


def test_the_mapping_is_deterministic():
    a = benchmark.device_weights(1e12, 0.12, seed=3)["weights"]
    b = benchmark.device_weights(1e12, 0.12, seed=3)["weights"]
    assert a == b


def test_bad_parameters_are_refused():
    with pytest.raises(ValueError, match="trap density"):
        benchmark.device_weights(0.0)
    with pytest.raises(ValueError, match="spread"):
        benchmark.device_weights(1e12, -0.1)


# ---------------------------------------------------------------- the study
def test_the_four_checks_pass():
    res = benchmark.device_benchmark(draws=1)
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 4


def test_accuracy_improves_from_a_thin_to_a_dense_trap_population():
    res = benchmark.device_benchmark(draws=1)
    assert res["rows"][-1]["accuracy_mean"] > res["rows"][0]["accuracy_mean"]


def test_the_endpoint_answers_the_prd_question():
    r = client.post("/api/benchmark/traps", json={"draws": 1}).json()
    assert len(r["rows"]) == 5
    assert r["rows"][0]["nt_cm2"] == 1e11
    assert all(0.0 <= row["accuracy_mean"] <= 1.0 for row in r["rows"])
    assert client.post("/api/benchmark/traps", json={"et_spread_ev": -1}).status_code == 422


# ---------------------------------------------------------------- MK23: which knobs are live
def test_knob_sensitivity_checks_pass():
    res = benchmark.knob_sensitivity()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 5


def test_doping_is_inert_at_the_default_write_bias_and_live_near_threshold():
    """The regime map: the same 100x doping change is worth nothing at 1 V and a third of the spread at 0.8 V."""
    rows = benchmark.knob_sensitivity()["rows"]
    def spread(psi, na):
        return next(r["weight_std"] for r in rows
                    if r["psi_write"] == psi and r["knob"] == "na_cm3" and r["value"] == na)
    assert abs(spread(1.0, 1e16) - spread(1.0, 1e18)) < 0.01 * max(spread(1.0, 1e16), 1e-9)
    assert spread(0.8, 1e16) > 1.1 * spread(0.8, 1e18)


def test_nothing_is_programmed_below_threshold():
    rows = benchmark.knob_sensitivity()["rows"]
    low = [r["weight_std"] for r in rows if r["psi_write"] == 0.45]
    assert max(low) < 0.05


def test_oxide_thickness_moves_the_gate_voltage_not_the_occupancy():
    """A stated modelling choice: the synapse is driven by surface potential, so tox is not a weight knob."""
    from backend.core import traps
    v1 = traps.surface_electrons(1e17, 1.0, "npoly", 1.0)["vg"]
    v4 = traps.surface_electrons(1e17, 4.0, "npoly", 1.0)["vg"]
    assert 3.0 < v4 / v1 < 5.0
    n1 = traps.surface_electrons(1e17, 1.0, "npoly", 1.0)["n_s_cm3"]
    n4 = traps.surface_electrons(1e17, 4.0, "npoly", 1.0)["n_s_cm3"]
    assert n1 == n4


def test_knob_endpoint():
    r = client.post("/api/benchmark/knobs", json={}).json()
    assert len(r["rows"]) == 16 and len(r["checks"]) == 5
    assert client.post("/api/benchmark/knobs", json={"nt_cm2": 0}).status_code == 422


# ---------------------------------------------------------------- MK24: gate-voltage drive (R16)
def test_gate_drive_inverts_the_solver_exactly():
    from backend.core import traps
    se = traps.surface_electrons(1e17, 2.0, "npoly", 0.8)
    back = traps.surface_electrons_vg(1e17, 2.0, "npoly", se["vg"])
    assert abs(back["psi_s"] - se["psi_s"]) < 1e-6


def test_gate_drive_makes_doping_and_oxide_live():
    """The point of the layer: under surface-potential drive both were inert (MK23)."""
    res = benchmark.knob_sensitivity_vg()
    rows = res["rows"]
    def s(na, tox):
        return next(r["weight_std"] for r in rows if r["na_cm3"] == na and r["tox_nm"] == tox)
    assert s(1e18, 2.0) > 5 * s(1e16, 2.0)          # doping
    assert s(1e17, 4.0) > 5 * s(1e17, 1.0)          # oxide


def test_gate_drive_checks_pass():
    res = benchmark.knob_sensitivity_vg()
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 5


def test_out_of_range_gate_voltage_is_refused():
    from backend.core import traps
    with pytest.raises(ValueError, match="Vg must be"):
        traps.surface_electrons_vg(1e18, 1.0, "npoly", 50.0)


def test_the_surface_potential_default_is_unchanged():
    """R16 must not move MK5/MK22: the default drive is still 'psi' and gives the same conductance."""
    from backend.core import traps
    a = traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, 0.35, 1e-15,
                          traps.DEFAULTS["alpha"], 1e-3)
    b = traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, 0.35, 1e-15,
                          traps.DEFAULTS["alpha"], 1e-3, drive="psi")
    assert a["g_over_g0_end"] == b["g_over_g0_end"]


def test_bad_drive_is_refused():
    from backend.core import traps
    with pytest.raises(ValueError, match="drive"):
        traps.pulse_train(1e17, 2.0, "npoly", 1.0, -0.8, 5e-9, 5e-9, 8, 0.35, 1e-15,
                          traps.DEFAULTS["alpha"], 1e-3, drive="vgs")


def test_vg_endpoint():
    r = client.post("/api/benchmark/knobs/vg", json={}).json()
    assert len(r["rows"]) == 9 and len(r["checks"]) == 5
    assert client.post("/api/benchmark/knobs/vg", json={"vg": 4.9}).status_code == 422
