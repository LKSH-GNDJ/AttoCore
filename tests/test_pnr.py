"""Place-and-route (nextpnr-ice40): Fmax parsed, repeatable, honest about failures."""
import shutil
import pytest
from fastapi.testclient import TestClient
from backend.api import app
from backend.core import synth

client = TestClient(app)
have = bool(shutil.which("yosys")) and synth.pnr_info()["available"]
pytestmark = pytest.mark.skipif(not have, reason="yosys or nextpnr-ice40 not installed")


def test_lif_neuron_fmax_plausible_and_repeatable():
    a = synth.place_and_route("lif_neuron", {})
    b = synth.place_and_route("lif_neuron", {})
    assert a["status"] == "ok" and a["verification"] == "place-and-route"
    assert 30 < a["fmax_mhz"] < 500 and a["fmax_mhz"] == b["fmax_mhz"]   # same seed, same result
    assert a["logic_cells"] > 10 and a["device_logic_cells"] == 7680


def test_unmet_target_is_reported_not_hidden():
    r = synth.place_and_route("lif_neuron", {}, freq_mhz=500)
    assert r["status"] == "ok" and r["meets_target"] is False


@pytest.mark.slow
def test_larger_design_is_slower_and_bigger():
    small = synth.place_and_route("stdp_update", {"N_INPUTS": 2, "N_NEURONS": 2})
    big = synth.place_and_route("stdp_update", {"N_INPUTS": 4, "N_NEURONS": 4})
    assert big["logic_cells"] > small["logic_cells"]
    assert big["fmax_mhz"] < small["fmax_mhz"]


def test_endpoint_with_pnr_and_non_ice40():
    r = client.post("/api/synth", json={"design": "lif_neuron", "target": "ice40", "pnr": True}).json()
    assert r["status"] == "ok" and r["pnr"]["status"] == "ok" and "nextpnr" in r["pnr"]["label"]
    r = client.post("/api/synth", json={"design": "lif_neuron", "target": "ecp5", "pnr": True}).json()
    assert r["pnr"]["status"] == "unavailable"


def test_bad_params_rejected():
    with pytest.raises(ValueError):
        synth.place_and_route("lif_neuron", {"BOGUS": 3})
    with pytest.raises(ValueError):
        synth.place_and_route("nope", {})
