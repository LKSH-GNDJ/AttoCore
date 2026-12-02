"""
tests/test_noc_deadlock.py

MK45 / PRD R37: deadlock freedom, proved rather than observed.

The docs used to say "deadlock freedom is observed, not proved" - honest, and the weakest sentence in the
project's own documentation, because a deadlock is exactly the event an observation misses.

The claim now is the Dally-Seitz theorem: dimension-order XY routing on a mesh with finite buffers and
back-pressure cannot deadlock. A theorem is only as good as its premises, so each one is checked against THIS
implementation rather than assumed. docs/NOC_DEADLOCK.md states them and says what is still not proved.
"""
from __future__ import annotations

import pytest

from backend.core import noc

E, W, S, N, L = noc.E, noc.W, noc.S, noc.N, noc.L


# ---------------------------------------------------------------- premise 1: dimension order
@pytest.mark.parametrize("rows,cols", [(2, 2), (3, 3), (4, 2), (2, 4), (4, 4)])
def test_routing_is_dimension_order_by_construction(rows, cols):
    """X first, always: a packet whose column is wrong moves in X even when its row is also wrong.

    This is the premise that makes the channel dependency graph acyclic. If any (src, dst) pair preferred Y, the
    argument would not hold, so every pair on several meshes is checked.
    """
    n = noc.Noc(rows, cols, depth=2)
    for src in range(rows * cols):
        r, c = divmod(src, cols)
        for dst in range(rows * cols):
            dr, dc = divmod(dst, cols)
            port = n.next_port(src, dst)
            if dc != c:
                assert port == (E if dc > c else W), (src, dst, port)
            elif dr != r:
                assert port == (S if dr > r else N), (src, dst, port)
            else:
                assert port == L, (src, dst, port)


def test_the_next_port_depends_only_on_node_and_destination():
    """No traffic, no history, no adaptive choice. Adaptivity is what reintroduces cycles."""
    n = noc.Noc(3, 3, depth=2)
    for src in range(9):
        for dst in range(9):
            first = n.next_port(src, dst)
            for _ in range(5):
                assert n.next_port(src, dst) == first


def test_every_hop_sequence_is_monotone():
    """Walk every packet through the routing function: hops must be X*, then Y*, then L, never X after Y."""
    for rows, cols in ((2, 2), (3, 3), (4, 4)):
        n = noc.Noc(rows, cols, depth=2)
        for src in range(rows * cols):
            for dst in range(rows * cols):
                node, hops, seen_y = src, [], False
                for _ in range(2 * (rows + cols) + 2):
                    port = n.next_port(node, dst)
                    hops.append(port)
                    if port == L:
                        break
                    if port in (N, S):
                        seen_y = True
                    if port in (E, W):
                        assert not seen_y, f"X hop after a Y hop: {src}->{dst} {hops}"
                    node = n.neighbour(node, port)
                    assert node is not None, (src, dst, hops)
                assert node == dst, (src, dst, hops)


# ---------------------------------------------------------------- premise 2: single flit
def test_a_packet_is_one_flit():
    """A multi-flit packet can hold a channel while waiting for another, which breaks the ordering argument."""
    p = noc.pkt(2, 1, 5)
    assert isinstance(p, int)
    assert noc.unpack(p) == (2, 1, 5)
    # the whole packet is one buffer entry: a FIFO of depth 2 holds two packets, not two flits of one
    n = noc.Noc(2, 2, depth=2)
    n.fifo[0][L].append((noc.pkt(1, 0, 1), 1))
    n.fifo[0][L].append((noc.pkt(1, 1, 2), 2))
    assert len(n.fifo[0][L]) == 2
    assert not n.ready(0, L), "a depth-2 local FIFO must be full after two packets"


def test_a_fifo_never_exceeds_its_depth():
    """MK49: a mutant that let a FIFO hold one extra packet survived, because only the LOCAL port's capacity was
    checked. A buffer that overflows its declared depth is a buffer whose back-pressure is wrong."""
    n = noc.Noc(2, 2, depth=2)
    for port in (E, W, S, N):
        # fill through the model's own ready() so the check is about the invariant, not about list length
        while n.ready(0, port):
            n.fifo[0][port].append((noc.pkt(1, 1, port), port))
        assert len(n.fifo[0][port]) == 2, (port, len(n.fifo[0][port]))
        assert not n.ready(0, port), f"port {port} still accepts a third packet at depth 2"


# ---------------------------------------------------------------- premise 3: no drops
def test_nothing_is_dropped():
    res = noc.run_traffic(rows=3, cols=3, depth=2, cycles=300, p_inject=0.5, seed=5)
    assert res["injected"] == res["ejected"], (res["injected"], res["ejected"])
    assert res["drained"] is True
    props = noc.check_properties(res)
    assert props["lost"] == 0 and props["duplicated"] == 0 and props["misdelivered"] == 0
    assert props["in_order"] is True


# ---------------------------------------------------------------- the saturation test
@pytest.mark.parametrize("rows,cols,depth", [(2, 2, 2), (2, 2, 3), (3, 3, 2), (2, 3, 2), (3, 3, 4)])
def test_a_saturated_network_still_drains(rows, cols, depth):
    """The classic trigger: fill every buffer, then require progress.

    A deadlock, if there is one, closes in exactly this state - every packet waiting on a channel held by
    another. Dimension-order routing must still drain it.
    """
    n = noc.Noc(rows, cols, depth=depth)
    nn = rows * cols
    # fill every input FIFO to its capacity with packets headed for the far corner
    far = nn - 1
    for node in range(nn):
        for port in range(5):
            if port == L:
                continue
            while n.ready(node, port):
                n.fifo[node][port].append((noc.pkt(far % cols, far // cols, node % 8), node * 100 + port))

    for cycle in range(2000):
        n.step([None] * nn)                      # inject nothing: only drain
        if n.empty():
            break
    assert n.empty(), f"{rows}x{cols} depth {depth} did not drain in 2000 cycles"


@pytest.mark.parametrize("src", range(4))
@pytest.mark.parametrize("dst", range(4))
def test_every_single_packet_reaches_its_destination(src, dst):
    """Exhaustive over all (src, dst) pairs of a 2x2: every packet must arrive, in bounded hops."""
    n = noc.Noc(2, 2, depth=2)
    r, c = divmod(dst, 2)
    p = noc.pkt(c, r, 1)
    n.fifo[src][L].append((p, 1))
    ejected = []
    for _ in range(50):
        ejects, _ = n.step([None] * 4)
        ejected.extend(e for e in ejects if e is not None)
        if n.empty():
            break
    assert n.empty()
    assert len(ejected) == 1, ejected
    assert noc.unpack(ejected[0])[2] == 1


def test_the_theorem_is_what_the_docs_claim():
    """The document must state the premises and the limits, not just assert freedom."""
    import pathlib
    doc = pathlib.Path(__file__).resolve().parent.parent / "docs" / "NOC_DEADLOCK.md"
    text = doc.read_text()
    for phrase in ("Dimension-order routing", "Single flit", "back-pressure", "Livelock"):
        assert phrase in text, phrase
    # the old caveat is quoted on purpose, in the "what was claimed before" section: the check is that the
    # argument is present, not that the history is erased
    assert "Dally" in text and "cannot deadlock" in text
    assert "What is still not proved" in text, "the limits must be stated, not only the claim"
