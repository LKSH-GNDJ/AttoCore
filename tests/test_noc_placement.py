"""
tests/test_noc_placement.py

MK7: the NoC router behind serial pads, so it can be placed (docs/NOC_PLACEMENT.md).

docs/V10_PLAN.md left this open with a specific reason - "noc_router/noc_mesh cannot be placed as top
levels (80+ bit ports exceed the HX8K I/O pins); a wrapper with a narrow serial port would be needed and
was not built". These tests check that the wrapper exists, that it does not corrupt traffic, that it
synthesises and places, and that the RTL check has teeth (the mutant lives in rtl_verify.MUTANTS).
"""
from __future__ import annotations
import shutil

import pytest

from backend.core import rtl_verify, synth

# MK27: slow shard - this file does real numerical work or drives a tool.
pytestmark = pytest.mark.slow

needs_sim = pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")


def test_the_design_is_registered_for_synthesis():
    assert "noc_router_serial" in synth.DESIGNS
    assert synth.DESIGNS["noc_router_serial"]["params"] == ["XPOS", "YPOS", "DEPTH", "HALF"]


@needs_sim
def test_packets_cross_the_serial_pads_to_the_right_port(tmp_path):
    for f in rtl_verify.HDL.glob("*.v"):
        shutil.copy(f, tmp_path)
    res = rtl_verify._run(tmp_path, "noc_router_serial_tb")
    assert res["passed"], res["detail"]


@needs_sim
def test_the_wrapper_synthesises():
    if not synth.tool_info()["available"]:
        pytest.skip("yosys not installed")
    r = synth.synthesise("noc_router_serial", "ice40", {"XPOS": 0, "YPOS": 0, "DEPTH": 4, "HALF": 1})
    assert r["status"] == "ok" and r["luts"] > 0 and r["flip_flops"] > 0


@needs_sim
def test_the_wrapper_places_which_is_the_whole_point():
    """The router's own port list is ~200 bits and cannot be placed. The wrapper's is 54."""
    if not (synth.tool_info()["available"] and synth.pnr_info()["available"]):
        pytest.skip("yosys or nextpnr not installed")
    p = synth.place_and_route("noc_router_serial", {"XPOS": 0, "YPOS": 0, "DEPTH": 4, "HALF": 1}, 50.0, 1)
    assert p["status"] == "ok", p.get("message")
    assert p["fmax_mhz"] > 0 and p["logic_cells"] < p["device_logic_cells"]


@needs_sim
def test_the_link_still_behaves_with_the_external_rx_option():
    """EXTERNAL_RX=1 is what the pad-facing receiver uses; the default must be unchanged (the sweep
    covers that separately, this is the cheap guard that the option exists and does not break the link)."""
    import pathlib
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        for f in rtl_verify.HDL.glob("*.v"):
            shutil.copy(f, tmp)
        tbn, pr, _ = rtl_verify.prep_multi("link", tmp, (4, 1, 40), seed=11)
        res = rtl_verify._run(tmp, tbn, pr)
    assert res["passed"], res["detail"]
