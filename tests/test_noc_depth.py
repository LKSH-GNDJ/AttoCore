"""
tests/test_noc_depth.py

MK59 / PRD R51: the NoC across its full buffer-depth range.

`docs/PARAM_COVERAGE.md` showed `Noc.depth` exercised over **2 … 4** against a declared **2 … 15**. Buffer depth
is not cosmetic in a mesh - it sets how much back-pressure a node can absorb - so the top of the range is worth
visiting rather than assuming.

Measured: the network is correct at every depth (no loss, duplication, misordering or reordering), and beyond
depth ~8 it **saturates** - deeper buffers change neither the injected count nor the latency, because the limit is
injection, not storage. That is worth stating: a reader could otherwise assume depth is a performance knob.
"""
from __future__ import annotations

import pytest

from backend.core import noc


@pytest.mark.parametrize("depth", [2, 3, 4, 5, 8, 12, 15])
def test_the_mesh_is_lossless_at_every_depth(depth):
    res = noc.run_traffic(rows=3, cols=3, depth=depth, cycles=250, p_inject=0.5, seed=5)
    props = noc.check_properties(res)
    assert res["injected"] == res["ejected"], (depth, res["injected"], res["ejected"])
    assert props["lost"] == 0 and props["duplicated"] == 0 and props["misdelivered"] == 0
    assert props["in_order"] is True
    assert res["drained"] is True


@pytest.mark.parametrize("depth", [5, 15])
def test_a_saturated_deep_buffer_still_drains(depth):
    """The deadlock argument must hold at the top of the range too, not only at the depths that were tested."""
    n = noc.Noc(2, 2, depth=depth)
    far = 3
    for node in range(4):
        for port in range(5):
            if port == noc.L:
                continue
            while n.ready(node, port):
                n.fifo[node][port].append((noc.pkt(far % 2, far // 2, node % 8), node * 100 + port))
    for _ in range(3000):
        n.step([None] * 4)
        if n.empty():
            break
    assert n.empty(), f"depth {depth} did not drain"


def test_depth_beyond_eight_buys_nothing_for_this_traffic():
    """The measured saturation: injection and latency stop changing once buffers are deep enough.

    Not a defect - it says the limit is injection rate, not storage - but a reader could otherwise treat depth as
    a performance knob, and this project's whole point is that claims come with a number.
    """
    lat = {}
    inj = {}
    for depth in (2, 4, 8, 15):
        res = noc.run_traffic(rows=3, cols=3, depth=depth, cycles=300, p_inject=0.5, seed=5)
        lat[depth] = res["latency"]["mean"]
        inj[depth] = res["injected"]
    assert inj[8] == inj[15], (inj[8], inj[15])
    assert lat[8] == pytest.approx(lat[15], abs=1e-9)
    assert inj[2] < inj[8], "a shallow buffer must accept fewer packets"
