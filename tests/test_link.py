"""
tests/test_link.py

MK3 layer 1: the off-chip serial link (docs/MULTICHIP.md).

Three levels are checked here:
  * the Python transmit model on its own (framing, FIFO rules, counters, overload);
  * the API endpoint that exposes it;
  * the RTL, by running hdl/serial_link_tb.v against the model's vectors through the same harness the
    sweep uses - skipped with a reason, not silently passed, when iverilog is missing.

The mutants that prove the RTL check has teeth live in backend/core/rtl_verify.py (MUTANTS), so they run
with the rest of the mutation check rather than only here.
"""
from __future__ import annotations
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.core import link
from backend.api import app

client = TestClient(app)
needs_sim = pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")


# ---------------------------------------------------------------- model
def test_frame_is_start_payload_parity():
    assert link.frame_bits(16) == 18
    assert link.frame_time_cycles(half=1) == 38          # 19 bit times x 2 cycles
    assert link.frame_time_cycles(half=3) == 114


def test_parity_is_even_over_start_and_payload():
    for w in (0x0000, 0x0001, 0xFFFF, 0x42F8, 0xAAAA):
        ones = 1 + bin(w).count("1")                      # start bit + payload
        assert link.parity_ok(w) == (ones % 2 == 0)


def test_clean_stream_sends_everything():
    res = link.simulate_tx(link.burst_stimulus(n=24, gap_cycles=40), depth=4, half=1)
    assert res["presented"] == 24 and res["sent"] == 24 and res["drops"] == 0
    assert res["accepted"] == [p for _, p in res["frames"]]     # nothing reordered


def test_overload_drops_and_counts_them():
    res = link.simulate_tx(link.burst_stimulus(n=24, gap_cycles=0), depth=4, half=1)
    assert res["drops"] > 0
    assert res["sent"] + res["drops"] == res["presented"]       # every packet accounted for
    assert res["sent"] == len(res["accepted"])


def test_deeper_fifo_accepts_more_under_overload():
    shallow = link.simulate_tx(link.burst_stimulus(n=24, gap_cycles=0), depth=2, half=1)
    deep = link.simulate_tx(link.burst_stimulus(n=24, gap_cycles=0), depth=16, half=1)
    assert deep["sent"] > shallow["sent"] and deep["drops"] < shallow["drops"]


def test_latency_window_widens_with_the_bit_time():
    a = link.analytic_latency(half=1)
    b = link.analytic_latency(half=3)
    assert b["min_cycles"] == 3 * a["min_cycles"]
    assert b["max_cycles"] > b["min_cycles"]


def test_model_rejects_bad_parameters():
    with pytest.raises(ValueError):
        link.LinkTx(depth=1)
    with pytest.raises(ValueError):
        link.LinkTx(half=0)


def test_vectors_are_written_and_reproducible(tmp_path):
    a = link.link_vectors(str(tmp_path), depth=4, half=1, n=8, gap_cycles=40, seed=3)
    first = (tmp_path / "link_in.hex").read_text()
    b = link.link_vectors(str(tmp_path), depth=4, half=1, n=8, gap_cycles=40, seed=3)
    assert first == (tmp_path / "link_in.hex").read_text()
    assert a["accepted"] == b["accepted"]
    assert (tmp_path / "link_exp_counts.hex").exists()


# ---------------------------------------------------------------- API
def test_api_reports_the_stream_and_the_counters():
    r = client.post("/api/link/simulate", json={"depth": 4, "half": 1, "packets": 24, "gap_cycles": 40}).json()
    assert r["packets_sent"] == 24 and r["drops"] == 0
    assert r["properties"]["counters_reconcile"] is True
    assert r["properties"]["overload_loses_packets"] is False
    assert r["frame_cycles"] == 38 and r["frame_bits"] == 18
    assert r["latency"]["max_cycles"] > r["latency"]["min_cycles"] > 0
    assert r["throughput"]["mbit_per_s"] > 0


def test_api_overload_says_so():
    r = client.post("/api/link/simulate", json={"packets": 24, "gap_cycles": 0}).json()
    assert r["drops"] > 0 and r["properties"]["overload_loses_packets"] is True
    assert r["packets_sent"] + r["drops"] == r["packets_presented"]


def test_api_validates_parameters():
    assert client.post("/api/link/simulate", json={"depth": 1}).status_code == 422
    assert client.post("/api/link/simulate", json={"half": 0}).status_code == 422
    assert client.post("/api/link/simulate", json={"gap_cycles": 9999}).status_code == 422


# ---------------------------------------------------------------- RTL
@needs_sim
@pytest.mark.parametrize("depth,half,gap", [(4, 1, 40), (4, 1, 0), (2, 2, 40), (4, 3, 40)])
def test_rtl_matches_the_model(depth, half, gap, tmp_path):
    from backend.core import rtl_verify
    for f in rtl_verify.HDL.glob("*.v"):
        shutil.copy(f, tmp_path)
    tbn, params, _ = rtl_verify.prep_multi("link", tmp_path, (depth, half, gap), seed=31)
    res = rtl_verify._run(tmp_path, tbn, params)
    assert res["passed"], res["detail"]


@needs_sim
@pytest.mark.slow
def test_link_synthesises_and_places():
    from backend.core import synth
    if not synth.tool_info()["available"]:
        pytest.skip("yosys not installed")
    r = synth.synthesise("serial_link", "ice40", {"DATA_W": 16, "DEPTH": 4, "HALF": 1})
    assert r["status"] == "ok" and r["flip_flops"] > 0 and r["luts"] > 0
    if synth.pnr_info()["available"]:
        p = synth.place_and_route("serial_link", {"DATA_W": 16, "DEPTH": 4, "HALF": 1}, 50.0, 1)
        assert p["status"] == "ok" and p["fmax_mhz"] > 0
