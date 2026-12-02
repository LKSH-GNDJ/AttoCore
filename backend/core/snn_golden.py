"""
backend/core/snn_golden.py

Cycle-accurate golden models of the multi-tile RTL tops (docs/V10_PLAN.md):
  * SnnChain: hdl/snn_chain.v   (STDP tiles joined by multicast aer_router)
  * SnnMesh : hdl/snn_mesh.v    (STDP tiles on an XY mesh with back-pressure)   [added with the mesh]
Each tile is HwTimingStdpCrossbar (already matched to RTL); routers are AerRouter; the mesh is backend/core/noc.py.
Timing written out edge by edge in the step() docstrings. Label: golden-model.
"""
from __future__ import annotations
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT / "python") not in sys.path:
    sys.path.insert(0, str(ROOT / "python"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from crossbar_stdp_golden import HwTimingStdpCrossbar   # noqa: E402
from backend.core.crossbar_sim import Crossbar          # noqa: E402
from backend.core.aer import AerRouter, random_table    # noqa: E402

WEIGHT_WIDTH = 4


def _init_weights(n_in: int, n_out: int, width: int, shift_n: int, seed: int) -> list[list[int]]:
    cb = Crossbar(n_inputs=n_in, n_neurons=n_out, width=width, shift_n=shift_n, seed=seed)
    lo, hi = -(1 << (WEIGHT_WIDTH - 1)), (1 << (WEIGHT_WIDTH - 1)) - 1
    return [[max(lo, min(hi, w)) for w in row] for row in cb.weights]


def hx(v: int, bits: int) -> str:
    return format(v & ((1 << bits) - 1), "x").zfill(max(1, (bits + 3) // 4))


def pack(bits: list[int]) -> int:
    return sum((b & 1) << i for i, b in enumerate(bits))


class SnnChain:
    """tile 0 <- external; router k reads tile k's post spikes and drives tile k+1."""

    def __init__(self, n_tiles: int, n: int, width: int, shift_n: int, lanes: int, weights: list, tables: list):
        self.n_tiles, self.n = n_tiles, n
        self.tiles = [HwTimingStdpCrossbar(n, n, width, shift_n, [r[:] for r in weights[k]], lanes=lanes) for k in range(n_tiles)]
        self.routers = [AerRouter(n, n) for _ in range(n_tiles - 1)]
        for r, t in zip(self.routers, tables):
            r.table = t[:]
        self.prev_post = [[0] * n for _ in range(n_tiles)]

    def step(self, ext: list[int]) -> list[list[int]]:
        """One clock edge. Order mirrors the RTL: (1) tile inputs come from the routers' registered outputs (state before
        this edge), (2) each router samples its source tile's post spikes as they were before this edge, (3) tiles step."""
        n = self.n
        pre = [ext[:]]
        for r in self.routers:
            pre.append([(r.out_mask >> j) & 1 for j in range(n)] if r.out_valid else [0] * n)
        for k, r in enumerate(self.routers):
            r.step(self.prev_post[k])
        post = [t.step(pre[k]) for k, t in enumerate(self.tiles)]
        self.prev_post = [p[:] for p in post]
        return post


def chain_vectors(out_dir, n_tiles=2, n=4, width=6, shift_n=2, lanes=1, steps=100, p_spike=0.3, seed=51, fanout=3, drain=None) -> dict:
    out = Path(out_dir)
    rng = random.Random(seed)
    drain = drain if drain is not None else 4 * n * n + 16 + 4 * n
    weights = [_init_weights(n, n, width, shift_n, seed + 7 * k) for k in range(n_tiles)]
    tables = [random_table(n, n, fanout, rng) for _ in range(n_tiles - 1)]
    ext = [[1 if rng.random() < p_spike else 0 for _ in range(n)] for _ in range(steps)] + [[0] * n] * drain
    ch = SnnChain(n_tiles, n, width, shift_n, lanes, weights, tables)
    post = [ch.step(e) for e in ext]
    lines = lambda xs: "\n".join(xs) + "\n"
    (out / "snn_init.hex").write_text(lines(hx(w, WEIGHT_WIDTH) for k in range(n_tiles) for row in weights[k] for w in row))
    (out / "snn_tbl.hex").write_text(lines([hx(m, n) for t in tables for m in t] + [hx(0, n)] * n))
    (out / "snn_ext.hex").write_text(lines(hx(pack(e), n) for e in ext))
    (out / "snn_exp_post.hex").write_text(lines(hx(sum(pack(p[k]) << (k * n) for k in range(n_tiles)), n_tiles * n) for p in post))
    (out / "snn_exp_final.hex").write_text(lines(hx(w, WEIGHT_WIDTH) for t in ch.tiles for row in t.cb.weights for w in row))
    (out / "snn_exp_drops.hex").write_text(lines([hx(r.drops, 16) for r in ch.routers] + ["0"]))
    return {"cycles": len(ext), "post_spikes": [sum(sum(p[k]) for p in post) for k in range(n_tiles)],
            "packets": [r.sent for r in ch.routers], "drops": [r.drops for r in ch.routers],
            "weights_changed": [weights[k] != t.cb.weights for k, t in enumerate(ch.tiles)]}


# ------------------------------------------------------------------------------------------------ mesh of tiles
from backend.core.noc import Noc, pkt   # noqa: E402


class SnnMesh:
    """ROWS x COLS tiles on an XY mesh. Node i: tile -> AerRouter (unicast injector, table value = packet) -> noc local
    inject; noc local eject -> tile pre input (one-hot, OR-ed with the external spikes). The NoC's flow control stalls
    the injector (out_ready); the injector's pending flags then merge newer spikes and count them as drops."""

    def __init__(self, rows, cols, n, width, shift_n, lanes, weights, tables, depth):
        self.rows, self.cols, self.n = rows, cols, n
        nn = rows * cols
        self.noc = Noc(rows, cols, depth)
        self.tiles = [HwTimingStdpCrossbar(n, n, width, shift_n, [r[:] for r in weights[i]], lanes=lanes) for i in range(nn)]
        self.inj = [AerRouter(n, 16) for _ in range(nn)]
        for r, t in zip(self.inj, tables):
            r.table = t[:]
        self.prev_post = [[0] * n for _ in range(nn)]

    def step(self, ext: list[list[int]]) -> list[list[int]]:
        nn = self.rows * self.cols
        inject = [(r.out_mask if r.out_valid else None) for r in self.inj]     # registered injector outputs, pre-edge
        ejects, ready = self.noc.step(inject)
        pre = []
        for i in range(nn):
            line = (ejects[i] & 255) if ejects[i] is not None else None
            pre.append([1 if (ext[i][j] or (line == j)) else 0 for j in range(self.n)])
        for i, r in enumerate(self.inj):
            r.step(self.prev_post[i], out_ready=1 if ready[i] else 0)
        post = [t.step(pre[i]) for i, t in enumerate(self.tiles)]
        self.prev_post = [p[:] for p in post]
        return post


def mesh_vectors(out_dir, rows=2, cols=2, n=4, width=6, shift_n=2, lanes=1, depth=4, steps=100, p_spike=0.3, seed=71, drain=None) -> dict:
    out = Path(out_dir)
    rng = random.Random(seed)
    nn = rows * cols
    drain = drain if drain is not None else 4 * n * n + 16 + 40 + 8 * nn
    weights = [_init_weights(n, n, width, shift_n, seed + 5 * i) for i in range(nn)]
    tables = [[pkt(d % cols, d // cols, rng.randrange(n)) for d in (rng.randrange(nn) for _ in range(n))] for _ in range(nn)]
    ext = [[[1 if rng.random() < p_spike else 0 for _ in range(n)] for _ in range(nn)] for _ in range(steps)]
    ext += [[[0] * n for _ in range(nn)] for _ in range(drain)]
    m = SnnMesh(rows, cols, n, width, shift_n, lanes, weights, tables, depth)
    post = [m.step(e) for e in ext]
    lines = lambda xs: "\n".join(xs) + "\n"
    (out / "mesh_init.hex").write_text(lines(hx(w, WEIGHT_WIDTH) for i in range(nn) for row in weights[i] for w in row))
    (out / "mesh_tbl.hex").write_text(lines(hx(v, 16) for t in tables for v in t))
    (out / "mesh_ext.hex").write_text(lines(hx(sum(pack(e[i]) << (i * n) for i in range(nn)), nn * n) for e in ext))
    (out / "mesh_exp_post.hex").write_text(lines(hx(sum(pack(p[i]) << (i * n) for i in range(nn)), nn * n) for p in post))
    (out / "mesh_exp_final.hex").write_text(lines(hx(w, WEIGHT_WIDTH) for t in m.tiles for row in t.cb.weights for w in row))
    (out / "mesh_exp_drops.hex").write_text(lines(hx(r.drops, 16) for r in m.inj))
    (out / "mesh_exp_stalls.hex").write_text(lines(hx(s, 16) for s in m.noc.stalls))
    return {"cycles": len(ext), "post_spikes": sum(sum(sum(r) for r in p) for p in post), "packets_injected": m.noc.injected,
            "packets_delivered": m.noc.ejected, "injector_drops": sum(r.drops for r in m.inj), "noc_stalls": sum(m.noc.stalls),
            "overflows": sum(m.noc.ovf), "noc_empty_at_end": m.noc.empty()}
