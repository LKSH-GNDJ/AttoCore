"""
tests/test_benchmark.py

MK16: the task-level benchmark (docs/PRD.md R13). The chain's last arrow.

What these tests protect: that the number is a real task score rather than a proxy, that the readout is not
re-fitted to the varied chip (which would hide the degradation entirely), and that the checks can fail.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.core import benchmark as B
from backend.core.crossbar_sim import Crossbar
from backend.api import app

client = TestClient(app)


def test_task_is_a_real_classification_problem():
    """Chance is 1/4; the nominal chip must be far above it or the task measures nothing."""
    d = B.task_description()
    assert d["classes"] == 4 and d["chance"] == 0.25
    assert d["rate_high"] > 2 * d["rate_low"]


def test_patterns_carry_the_class_in_their_rates():
    hi = B._class_channels(1)
    tr = B.pattern(1, seed=1, steps=400)
    on = sum(row[j] for row in tr for j in hi) / (400 * 2)
    off = sum(row[j] for row in tr for j in range(B.N_INPUTS) if j not in hi) / (400 * 6)
    assert on > off * 2


def test_nominal_accuracy_is_high_and_spread_costs_accuracy():
    res = B.benchmark(draws=2)
    assert res["ideal_accuracy"] >= 0.95
    assert res["rows"][-1]["accuracy_mean"] < res["ideal_accuracy"] - 0.10


def test_the_readout_is_calibrated_on_the_nominal_chip():
    """The whole point: centroids come from the unvaried chip. If they were recomputed on the varied chip the
    accuracy would stay near 0.93 even at sigma_ln = 6, which is what the first version did and why it hid
    everything."""
    base = Crossbar(B.N_INPUTS, B.N_CLASSES, 6, 2, seed=1)
    a0 = B.evaluate(base.weights, 0.0, seed=1)["accuracy"]
    a1 = B.evaluate(base.weights, 1.0, seed=1)["accuracy"]
    assert a0 >= 0.95 and a1 < a0 - 0.05


def test_all_five_checks_pass():
    res = B.benchmark(draws=2)
    fails = [(c["name"], c["value"]) for c in res["checks"] if not c["pass"]]
    assert not fails, fails
    assert len(res["checks"]) == 5


def test_the_checks_can_fail():
    """A benchmark whose checks cannot fail is decoration. Feed run_checks a flat curve."""
    flat = [{"sigma_ln": s, "accuracy_mean": 0.30, "accuracy_min": 0.30, "accuracy_max": 0.30,
             "draws": [0.3, 0.3, 0.3]} for s in (0.0, 0.5, 1.0)]
    fails = [c for c in B.run_checks(flat) if not c["pass"]]
    assert fails, "a flat, low-accuracy curve must fail the checks"


def test_determinism():
    a = B.benchmark(seed=1, draws=2)
    b = B.benchmark(seed=1, draws=2)
    assert [r["accuracy_mean"] for r in a["rows"]] == [r["accuracy_mean"] for r in b["rows"]]


def test_device_link_reaches_accuracy_from_sigma_vt():
    d = B.device_link()
    assert d["rows"][0]["accuracy_mean"] >= 0.95
    assert d["rows"][-1]["accuracy_mean"] < d["rows"][0]["accuracy_mean"]
    assert d["nominal_sigma_vt_mv"] > 0


# ---------------------------------------------------------------- API
def test_api_runs_the_benchmark():
    r = client.post("/api/benchmark", json={"draws": 2}).json()
    assert len(r["rows"]) == 7 and r["ideal_accuracy"] >= 0.95
    assert r["verification"] == "golden-model"


def test_api_device_chain():
    r = client.post("/api/benchmark/device").json()
    assert len(r["rows"]) == 6 and r["nominal_sigma_vt_mv"] > 0


def test_api_validates():
    assert client.post("/api/benchmark", json={"draws": 99}).status_code == 422
    assert client.post("/api/benchmark", json={"seed": -1}).status_code == 422
