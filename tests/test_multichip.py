"""
tests/test_multichip.py

MK4: multi-chip routing (docs/MULTICHIP_ROUTING.md).

The model side is checked directly; the RTL is checked through the same harness the sweep uses, and the
two mutants that prove the routing check has teeth live in backend/core/rtl_verify.py (MUTANTS).
"""
from __future__ import annotations
import shutil

import pytest
from fastapi.testclient import TestClient

from backend.core import multichip as mc
from backend.api import app

client = TestClient(app)
needs_sim = pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")


# ---------------------------------------------------------------- model
def test_forward_only_table_reaches_every_chip():
    table = mc.make_table(3, 4)
    for chip, row in enumerate(table):
        for pkt in row:
            dest = (pkt >> mc.LINE_W) & 0xF
            assert dest >= chip and dest < 3, "a forward-only table never addresses behind the sender"


def test_last_chip_only_talks_to_itself():
    table = mc.make_table(3, 4)
    assert all(((pkt >> mc.LINE_W) & 0xF) == 2 for pkt in table[2])


def test_plan_delivers_everything_when_the_table_is_reachable():
    plan = mc.plan(3, 4)
    assert plan["delivered_total"] == plan["injected"] == 12
    assert sum(plan["dropped"]) == 0


def test_plan_counts_transit_hops():
    """A chip in the middle forwards its own packets AND the ones passing through it."""
    plan = mc.plan(3, 4)
    assert plan["forwarded"][1] > len(mc.make_table(3, 4)[1]) // 2      # more than its own


def test_backward_table_is_dropped_not_delivered():
    table = mc.make_table(3, 4, forward_only=False)
    plan = mc.plan(3, 4, table)
    assert sum(plan["dropped"]) > 0
    assert plan["delivered_total"] + sum(plan["dropped"]) == plan["injected"]


def test_every_packet_is_accounted_for_in_both_directions():
    for fwd in (True, False):
        plan = mc.plan(3, 4, mc.make_table(3, 4, forward_only=fwd))
        assert plan["delivered_total"] + sum(plan["dropped"]) == plan["injected"]


def test_lines_are_the_source_neuron():
    table = mc.make_table(3, 4)
    for row in table:
        for j, pkt in enumerate(row):
            assert (pkt & ((1 << mc.LINE_W) - 1)) == j


def test_vectors_are_reproducible(tmp_path):
    a = mc.multichip_vectors(str(tmp_path), 3, 4)
    first = (tmp_path / "mc_tbl.hex").read_text()
    b = mc.multichip_vectors(str(tmp_path), 3, 4)
    assert first == (tmp_path / "mc_tbl.hex").read_text()
    assert a["delivered"] == b["delivered"]


def test_rejects_a_single_chip():
    with pytest.raises(ValueError):
        mc.make_table(1, 4)


# ---------------------------------------------------------------- API
def test_api_reports_routing_and_properties():
    r = client.post("/api/multichip/simulate", json={}).json()
    assert r["injected"] == r["delivered_total"] == 12
    assert r["properties"]["exactly_once"] is True
    assert r["properties"]["accounted_for"] is True
    assert sum(r["ejected"]) == r["delivered_total"]        # every delivery is an ejection somewhere
    assert len(r["table"]) == 3


def test_api_backward_table_reports_drops():
    r = client.post("/api/multichip/simulate", json={"forward_only": False}).json()
    assert sum(r["dropped"]) > 0
    assert r["properties"]["exactly_once"] is False
    assert r["properties"]["accounted_for"] is True
    assert r["delivered_total"] + sum(r["dropped"]) == r["injected"]


def test_api_validates_parameters():
    assert client.post("/api/multichip/simulate", json={"n_chips": 1}).status_code == 422
    assert client.post("/api/multichip/simulate", json={"n_chips": 9}).status_code == 422
    assert client.post("/api/multichip/simulate", json={"n": 1}).status_code == 422


# ---------------------------------------------------------------- RTL
@needs_sim
@pytest.mark.parametrize("cfg", [(2, 4, True), (3, 4, True), (3, 4, False), (4, 4, True)])
def test_rtl_routes_to_the_right_chip(cfg, tmp_path):
    from backend.core import rtl_verify
    for f in rtl_verify.HDL.glob("*.v"):
        shutil.copy(f, tmp_path)
    tbn, params, _ = rtl_verify.prep_multi("multichip", tmp_path, cfg, seed=31)
    res = rtl_verify._run(tmp_path, tbn, params)
    assert res["passed"], res["detail"]


@needs_sim
@pytest.mark.slow
def test_chain_synthesises():
    from backend.core import synth
    if not synth.tool_info()["available"]:
        pytest.skip("yosys not installed")
    r = synth.synthesise("multichip_chain", "ice40", {"N_CHIPS": 3, "N": 4, "DEPTH": 4, "HALF": 1})
    assert r["status"] == "ok" and r["luts"] > 0 and r["flip_flops"] > 0
