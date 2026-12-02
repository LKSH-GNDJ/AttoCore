"""
tests/test_validation_order.py

MK2 regression: an invalid request must be rejected even when the EDA tool is missing.

Before MK2, `synth.synthesise()` and `power.measure()` probed for the tool first and returned
"unavailable" before validating the design/kind. On a machine without yosys that meant
POST /api/synth {"design": "nope"} answered 200 and echoed the typo back as if it were valid - and
tests/test_api_validation.py failed on every developer machine that had not installed yosys.

The tests below force the "tool missing" path, so they hold whether or not the tools are installed.
"""
from __future__ import annotations
import pytest
from fastapi.testclient import TestClient

from backend.core import power, synth
from backend.api import app

client = TestClient(app)


@pytest.fixture()
def no_tools(monkeypatch):
    monkeypatch.setattr(synth, "tool_info", lambda: {"available": False, "tool": "yosys", "version": None})
    monkeypatch.setattr(power.rv, "tool_info", lambda: {"available": False, "tool": "iverilog", "version": None})
    return None


def test_synth_still_validates_without_yosys(no_tools):
    with pytest.raises(ValueError, match="unknown design"):
        synth.synthesise("nope", "ice40", {})
    with pytest.raises(ValueError, match="unknown target"):
        synth.synthesise("lif_neuron", "nope", {})
    with pytest.raises(ValueError, match="unknown parameter"):
        synth.synthesise("lif_neuron", "ice40", {"BOGUS": 1})
    with pytest.raises(ValueError, match="integer in 1..256"):
        synth.synthesise("lif_neuron", "ice40", {"WIDTH": 0})


def test_synth_reports_unavailable_only_for_a_valid_request(no_tools):
    out = synth.synthesise("lif_neuron", "ice40", {"WIDTH": 6})
    assert out["status"] == "unavailable"
    assert out["design"] == "lif_neuron" and out["params"] == {"WIDTH": 6}


def test_place_and_route_validates_first_too(no_tools):
    with pytest.raises(ValueError, match="unknown design"):
        synth.place_and_route("nope", {})


def test_power_validates_kind_without_iverilog(no_tools):
    with pytest.raises(ValueError, match="kind"):
        power.measure("nope")
    assert power.measure("stdp")["status"] == "unavailable"


def test_api_returns_422_not_200(no_tools):
    """The exact request that used to come back as 200 on a tool-less machine."""
    r = client.post("/api/synth", json={"design": "nope"})
    assert r.status_code == 422, r.text
    r = client.post("/api/synth", json={"design": "lif_neuron", "params": {"BOGUS": 1}})
    assert r.status_code == 422, r.text
    r = client.post("/api/power", json={"kind": "nope"})
    assert r.status_code == 422, r.text
