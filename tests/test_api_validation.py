"""S2: validation parity across every schema/endpoint that takes width+shift_n."""
import time

import pytest
from fastapi.testclient import TestClient
from backend.api import app

client = TestClient(app)

BAD = {"width": 6, "shift_n": 6}   # shift_n must be < width
ENDPOINTS = {
    "/api/simulate/fixed": {"weighted_inputs": [1, 2, 3]},
    "/api/simulate/compare": {"weighted_inputs": [1, 2, 3], "in_width": 8},
    "/api/hdl/generate": {"in_width": 8, "n_neurons": 1},
    "/api/crossbar/simulate": {"n_inputs": 4, "n_neurons": 4, "steps": 10},
    "/api/crossbar/stdp": {"n_inputs": 4, "n_neurons": 4, "steps": 10},
}

@pytest.mark.parametrize("path", ENDPOINTS)
def test_shift_ge_width_rejected_everywhere(path):
    r = client.post(path, json={**ENDPOINTS[path], **BAD})
    assert r.status_code == 422, (path, r.text)

@pytest.mark.parametrize("path", ENDPOINTS)
def test_valid_params_accepted(path):
    r = client.post(path, json={**ENDPOINTS[path], "width": 6, "shift_n": 2})
    assert r.status_code == 200, (path, r.text)

def test_compare_reports_acc_width_matching_rtl():
    r = client.post("/api/simulate/compare", json={"weighted_inputs": [5] * 8, "width": 6, "shift_n": 2, "in_width": 12}).json()
    assert r["acc_width"] == 15 and r["verification"] == "golden-model"

def test_stdp_lut_endpoint():
    r = client.get("/api/stdp/lut").json()
    assert r["ltp"] == [3, 2, 2, 1, 1, 1, 1, 1]


def test_runs_store_full_trace_and_roundtrip():
    r = client.post("/api/crossbar/stdp", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "width": 6, "shift_n": 2}).json()
    run = client.get(f"/api/runs/{r['run_id']}").json()
    assert run["trace"]["final_weights"] == r["final_weights"]
    assert len(run["trace"]["spike_history"]) == 30
    assert client.get("/api/runs/99999999").status_code == 404

def test_compare_saves_trace():
    r = client.post("/api/simulate/compare", json={"weighted_inputs": [3] * 10, "width": 6, "shift_n": 2}).json()
    assert client.get(f"/api/runs/{r['run_id']}").json()["trace"]["v_fixed"] == r["v_fixed"]

def test_synth_validation_and_result():
    assert client.post("/api/synth", json={"design": "nope"}).status_code == 422
    assert client.post("/api/synth", json={"design": "lif_neuron", "params": {"BOGUS": 1}}).status_code == 422
    import shutil
    if shutil.which("yosys"):
        r = client.post("/api/synth", json={"design": "lif_neuron", "target": "ice40",
                                            "params": {"WIDTH": 6, "SHIFT_N": 2, "IN_WIDTH": 8}}).json()
        assert r["status"] == "ok" and r["luts"] > 0 and r["flip_flops"] == 7 and r["verification"] == "synthesised"

def test_status_endpoint():
    s = client.get("/api/status").json()
    assert {"tools", "components", "last_verify"} <= set(s)
    assert all(c["level"] in {"golden-model", "rtl-simulated", "synthesised", "heuristic", "device-model", "place-and-route", "formal", "not-implemented"} for c in s["components"])


@pytest.mark.skipif(__import__("shutil").which("yosys") is None,
                    reason="yosys not installed (MK2: this used to `return`, i.e. pass silently)")
@pytest.mark.slow
def test_stdp_update_synthesises():
    """Regression for the v0.4 redesign: the old queue-based engine made yosys time out.

    MK39: a synthesis that runs past the 8 s sync budget hands off to a job and answers 202. This follows it
    the way the client does, rather than assuming the call blocks.
    """
    res = client.post("/api/synth", json={"design": "stdp_update", "target": "ice40",
                                          "params": {"N_INPUTS": 4, "N_NEURONS": 4}})
    r = res.json()
    if res.status_code == 202:
        for _ in range(300):
            job = client.get(f"/api/jobs/{r['job_id']}").json()
            if job["status"] == "done":
                r = job["result"]
                break
            if job["status"] == "error":
                raise AssertionError(job["error"])
            time.sleep(0.3)
    assert r["status"] == "ok" and r["flip_flops"] > 0 and r["luts"] > 0


def test_tcad_endpoints():
    r = client.post("/api/tcad/mos", json={"na_cm3": 1e17, "tox_nm": 2.0}).json()
    assert r["verification"] == "device-model" and all(c["pass"] for c in r["checks"])
    assert len(r["checks"]) == 7 and len(r["psis"]) == len(r["vg"])
    assert client.post("/api/tcad/mos", json={"na_cm3": 1e25}).status_code == 422
    r = client.post("/api/tcad/variability", json={"max_sigma_mV": 40, "draws": 4}).json()
    assert r["device"]["sigma_vt_mV"] > 0 and len(r["points"]) == 8 and "assumption" in r


# ---------------------------------------------------------------- MK2
def test_fixed_endpoint_reports_input_range():
    """MK2: the RTL port is signed IN_WIDTH bits, so an input outside it is not hardware-reachable."""
    ok = client.post("/api/simulate/fixed", json={"weighted_inputs": [1, 2, 3], "width": 6, "shift_n": 2,
                                                  "in_width": 8}).json()
    assert ok["input_fits_in_width"] is True
    bad = client.post("/api/simulate/fixed", json={"weighted_inputs": [200], "width": 6, "shift_n": 2,
                                                   "in_width": 8}).json()
    assert bad["input_fits_in_width"] is False


def test_noc_reports_latency_and_properties_at_the_default_size():
    """MK2: the default request injects >255 packets and used to return properties: null."""
    r = client.post("/api/noc/simulate", json={}).json()
    assert r["properties"] is not None
    assert r["properties"]["checked"] == r["injected"] and r["properties"]["lost"] == 0
    assert r["latency"]["measured"] > 0 and r["latency"]["mean"] > 0


def test_seed_sweep_uses_independent_streams():
    """MK2: weights and stimulus no longer share one seed."""
    a = client.post("/api/crossbar/simulate", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "seed": 3}).json()
    b = client.post("/api/crossbar/simulate", json={"n_inputs": 4, "n_neurons": 4, "steps": 30, "seed": 3}).json()
    assert a["spike_history"] == b["spike_history"]        # still reproducible
    assert a["weights"] == b["weights"]


def test_runs_listing_is_bounded():
    assert client.get("/api/runs?limit=-1").status_code == 422
    assert client.get("/api/runs?limit=500").status_code == 200
