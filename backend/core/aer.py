"""
backend/core/aer.py

Cycle-accurate Python model of hdl/aer_router.v (docs/AER_DESIGN.md) plus a feed-forward chain of crossbar cores
joined by routers. The router model is the golden reference for the RTL testbench; the chain is Python only.
"""
from __future__ import annotations
import random
from pathlib import Path

from backend.core.crossbar_sim import Crossbar


class AerRouter:
    def __init__(self, n_src: int, n_dst: int, drop_w: int = 16):
        if not (1 <= n_src <= 256 and 1 <= n_dst <= 256):
            raise ValueError("n_src and n_dst must be in 1..256")
        self.n_src, self.n_dst, self.drop_w = n_src, n_dst, drop_w
        self.table = [0] * n_src
        self.pend = [0] * n_src
        self.rr = 0
        self.out_valid, self.out_src, self.out_mask = 0, 0, 0
        self.drops = 0
        self.sent = 0

    def _select(self):
        for k in range(self.n_src):
            i = (self.rr + k) % self.n_src
            if self.pend[i]:
                return i
        return None

    def step(self, spikes: list[int], tbl_we: int = 0, tbl_addr: int = 0, tbl_data: int = 0, out_ready: int = 1):
        """One clock edge. Returns the registered outputs after the edge: (valid, src, mask, drops)."""
        if len(spikes) != self.n_src:
            raise ValueError(f"expected {self.n_src} spike lines")
        sel = self._select() if out_ready else None    # out_ready=0: hold, nothing is selected
        self.out_valid = 1 if sel is not None else 0
        if sel is not None:
            self.out_src, self.out_mask = sel, self.table[sel]
            self.rr = (sel + 1) % self.n_src
            self.sent += 1
        lost = 0
        new = []
        for i in range(self.n_src):
            served = sel == i
            if spikes[i] and self.pend[i] and not served:
                lost += 1
            new.append(1 if (spikes[i] or (self.pend[i] and not served)) else 0)
        self.pend = new
        self.drops = (self.drops + lost) % (1 << self.drop_w)
        if tbl_we:
            if tbl_addr >= self.n_src:
                raise ValueError("table address out of range")
            self.table[tbl_addr] = tbl_data & ((1 << self.n_dst) - 1)
        return self.out_valid, self.out_src, self.out_mask, self.drops


def random_table(n_src: int, n_dst: int, fanout: int, rng: random.Random) -> list[int]:
    fanout = max(1, min(fanout, n_dst))
    out = []
    for _ in range(n_src):
        m = 0
        for j in rng.sample(range(n_dst), fanout):
            m |= 1 << j
        out.append(m)
    return out


def generate_test_vectors(n_src=8, n_dst=8, steps=120, p_spike=0.2, seed=41, fanout=3, out_dir="../hdl"):
    """Vectors for hdl/aer_router_tb.v: a table-load phase (one write per cycle), then random spikes, with some
    table rewrites during the run, plus the expected output stream and final drop count."""
    if n_dst > 32 or n_src > 48:
        raise ValueError("test-vector format supports N_DST <= 32 and N_SRC <= 48 (the router itself is not limited by this)")
    rng = random.Random(seed)
    table = random_table(n_src, n_dst, fanout, rng)
    cycles = []   # (spikes, we, addr, data)
    for a in range(n_src):
        cycles.append(([0] * n_src, 1, a, table[a]))
    for _ in range(steps):
        sp = [1 if rng.random() < p_spike else 0 for _ in range(n_src)]
        if rng.random() < 0.1:
            a = rng.randrange(n_src)
            cycles.append((sp, 1, a, rng.getrandbits(n_dst)))
        else:
            cycles.append((sp, 0, 0, 0))
    for _ in range(n_src + 4):                        # drain: let pending events go out
        cycles.append(([0] * n_src, 0, 0, 0))
    r = AerRouter(n_src, n_dst)
    exp = [r.step(*c) for c in cycles]
    out = Path(out_dir)
    hx = lambda v, w: format(v, "x").zfill(max(1, (w + 3) // 4))
    (out / "aer_spikes.hex").write_text("\n".join(hx(sum(b << i for i, b in enumerate(c[0])), n_src) for c in cycles) + "\n")
    (out / "aer_tbl.hex").write_text("\n".join(hx((c[1] << 40) | (c[2] << 32) | c[3], 48) for c in cycles) + "\n")
    (out / "aer_expected.hex").write_text("\n".join(hx((e[0] << 40) | (e[1] << 32) | e[2], 48) for e in exp) + "\n")
    (out / "aer_expected_drops.hex").write_text(hx(exp[-1][3], 16) + "\n")
    return {"cycles": len(cycles), "packets": r.sent, "drops": r.drops}


def simulate_chain(n_cores=2, n_neurons=8, steps=200, p_spike=0.3, seed=5, fanout=3, width=6, shift_n=2) -> dict:
    """Feed-forward chain: external spikes -> core 0 -> router 0 -> core 1 -> router 1 -> ... Each router's packet
    (registered on the edge after the source is selected) drives the next core's inputs on the following cycle."""
    if not (2 <= n_cores <= 4 and 2 <= n_neurons <= 16):
        raise ValueError("n_cores must be 2..4 and n_neurons 2..16")
    rng = random.Random(seed)
    cores = [Crossbar(n_neurons, n_neurons, width, shift_n, seed=seed + k) for k in range(n_cores)]
    routers = [AerRouter(n_neurons, n_neurons) for _ in range(n_cores - 1)]
    tables = [random_table(n_neurons, n_neurons, fanout, rng) for _ in routers]
    # MK76: this loop used `t` for a routing table, and the cycle loop below uses `t` for the cycle index. It
    # worked because the second loop rebinds it, but a shadowed name in one scope is a trap for the next edit.
    for r, tbl in zip(routers, tables):
        r.table = tbl[:]
    ext: list[list[int]] = [[1 if rng.random() < p_spike else 0 for _ in range(n_neurons)]
                            for _ in range(steps)]
    pending_in = [[0] * n_neurons for _ in cores]       # inputs to deliver to each core next cycle
    raster: list[list[list[int]]] = [[] for _ in cores]
    packets = []
    spikes_gen = [0] * n_cores
    for t in range(steps):
        # MK76: spelled out so the types are unambiguous - core 0 takes the external row, the rest take what was
        # pending for them. The behaviour is unchanged; the previous one-liner was correct at runtime but mypy
        # could not follow the list concatenation.
        first: list[int] = ext[t]
        pre: list[list[int]] = [first] + [pending_in[k] for k in range(1, n_cores)]
        pending_in = [[0] * n_neurons for _ in cores]
        for k, core in enumerate(cores):
            post = core.step(pre[k])
            raster[k].append(post)
            spikes_gen[k] += sum(post)
            if k < len(routers):
                valid, src, mask, _ = routers[k].step(post)
                if valid:
                    packets.append({"cycle": t, "router": k, "src": src, "mask": mask})
                    pending_in[k + 1] = [(mask >> j) & 1 for j in range(n_neurons)]
    for k, r in enumerate(routers):       # flush: packets still pending after the last step
        for _ in range(n_neurons + 2):
            valid, src, mask, _ = r.step([0] * n_neurons)
            if valid:
                packets.append({"cycle": steps, "router": k, "src": src, "mask": mask})
    return {
        "n_cores": n_cores, "n_neurons": n_neurons, "steps": steps,
        "post_spikes": spikes_gen, "packets_sent": [r.sent for r in routers], "drops": [r.drops for r in routers],
        "packets": packets[:400], "packets_total": len(packets),
        "raster": [[[i for i, s in enumerate(row) if s] for row in rc] for rc in raster],
        "tables": tables,
        "verification": "golden-model",
        "note": "Python model of the router (RTL-verified standalone) and a feed-forward chain of crossbar cores. "
                "The chain itself is not simulated in RTL.",
    }
