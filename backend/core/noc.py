"""
backend/core/noc.py

Cycle-accurate Python model of hdl/noc_router.v / hdl/noc_mesh.v (docs/V10_PLAN.md, item 2): XY-routed mesh,
single-flit packets {dx, dy, line}, per-input FIFOs, round-robin output arbiters, valid/ready back-pressure.
It is the golden reference for the RTL testbench. Label: golden-model.
"""
from __future__ import annotations
import random
from pathlib import Path

L, N, E, S, W = range(5)
OPP = {N: S, E: W, S: N, W: E}          # a packet leaving through port o arrives at the neighbour's input OPP[o]


def pkt(dx: int, dy: int, line: int) -> int:
    return ((dx & 15) << 12) | ((dy & 15) << 8) | (line & 255)


def unpack(p: int) -> tuple[int, int, int]:
    return (p >> 12) & 15, (p >> 8) & 15, p & 255


class Noc:
    def __init__(self, rows: int, cols: int, depth: int = 4):
        if not (1 <= rows <= 15 and 1 <= cols <= 15):
            raise ValueError("rows and cols must be 1..15 (4-bit coordinates)")
        if not (2 <= depth <= 15):
            raise ValueError("depth must be 2..15")
        self.rows, self.cols, self.depth = rows, cols, depth
        n = rows * cols
        self.fifo = [[[] for _ in range(5)] for _ in range(n)]
        self.rr = [[0] * 5 for _ in range(n)]
        self.stalls = [0] * n
        self.ovf = [0] * n
        self.injected = self.ejected = 0
        # MK2: every ejection is logged as (node, uid) so a caller can follow one packet from
        # injection to delivery. The FIFO still carries the same flit bits as the RTL; the uid is a
        # parallel tag that never enters the flit, which is what lets the property check run at any
        # load instead of being switched off once the 8-bit `line` tag wraps.
        self.delivered: list[tuple[int, int | None]] = []

    def nn(self) -> int:
        return self.rows * self.cols

    def neighbour(self, node: int, port: int):
        r, c = divmod(node, self.cols)
        if port == N: r -= 1
        elif port == E: c += 1
        elif port == S: r += 1
        elif port == W: c -= 1
        if 0 <= r < self.rows and 0 <= c < self.cols:
            return r * self.cols + c
        return None

    def ready(self, node: int, port: int) -> bool:
        return len(self.fifo[node][port]) < self.depth - (1 if port == L else 0)

    def next_port(self, node: int, dest: int) -> int:
        """MK45 (PRD R37): the routing function, on its own, so the dimension-order premise can be checked.

        It is a function of (node, destination) ONLY - no traffic, no history, no adaptive choice. That is the
        premise the deadlock-freedom argument rests on, so it is exposed rather than inferred from a run.
        """
        r, c = divmod(node, self.cols)
        dr, dc = divmod(dest, self.cols)
        if dc > c: return E
        if dc < c: return W
        if dr > r: return S
        if dr < r: return N
        return L

    def want(self, node: int, p: int) -> int:
        dx, dy, _ = unpack(self.fifo[node][p][0][0])
        r, c = divmod(node, self.cols)
        if dx > c: return E
        if dx < c: return W
        if dy > r: return S
        if dy < r: return N
        return L

    def _grants(self):
        """Combinational: per node, per output o -> granted input or None; plus the blocked flag."""
        out = []
        for node in range(self.nn()):
            g, blk = [None] * 5, False
            heads = {p: self.want(node, p) for p in range(5) if self.fifo[node][p]}
            for o in range(5):
                if o == L:
                    rdy = True
                else:
                    nb = self.neighbour(node, o)
                    rdy = nb is not None and self.ready(nb, OPP[o])
                for k in range(5):
                    p = (self.rr[node][o] + k) % 5
                    if heads.get(p) == o:
                        if not rdy:
                            blk = True
                        elif g[o] is None:
                            g[o] = p
            out.append((g, blk))
        return out

    def step(self, inject: list):
        """One clock edge. inject[node] = packet or (packet, uid) or None (only legal when ready(node, L)).
        Returns (ejects, inj_ready): ejects[node] = packet leaving on the local port this cycle (comb, before the edge),
        inj_ready[node] = the local ready seen this cycle."""
        grants = self._grants()
        pre_len = [[len(f) for f in node] for node in self.fifo]     # occupancy before this edge's pops
        inj_ready = [self.ready(i, L) for i in range(self.nn())]
        ejects = [None] * self.nn()
        pushes = [[None] * 5 for _ in range(self.nn())]
        for node, (g, blk) in enumerate(grants):
            for o in range(5):
                if g[o] is None:
                    continue
                data = self.fifo[node][g[o]][0]
                if o == L:
                    ejects[node] = data[0]
                    self.delivered.append((node, data[1]))
                else:
                    pushes[self.neighbour(node, o)][OPP[o]] = data
        for node in range(self.nn()):
            if inject[node] is not None:
                v = inject[node]
                pushes[node][L] = v if isinstance(v, tuple) else (v, None)   # (flit, uid)
                self.injected += 1
        for node, (g, blk) in enumerate(grants):
            for o in range(5):
                if g[o] is not None:
                    self.fifo[node][g[o]].pop(0)
                    self.rr[node][o] = (g[o] + 1) % 5
            if blk:
                self.stalls[node] = (self.stalls[node] + 1) & 0xFFFF
            for p in range(5):
                if pushes[node][p] is not None:
                    if pre_len[node][p] == self.depth:
                        # RTL counts a push into a full FIFO; a correct source never causes this
                        self.ovf[node] = (self.ovf[node] + 1) & 0xFFFF
                    self.fifo[node][p].append(pushes[node][p])
        self.ejected += sum(e is not None for e in ejects)
        return ejects, inj_ready

    def empty(self) -> bool:
        return all(not f for node in self.fifo for f in node)


def _traffic_dest(rng, rows, cols, src, mode):
    n = rows * cols
    if mode == "hotspot" and rng.random() < 0.8:
        d = 0
    else:
        d = rng.randrange(n)
    return d


LATENCY_WINDOW = 255      # tags are the 8-bit `line` field, so only the first 255 packets are unique


def run_traffic(rows=2, cols=2, depth=4, cycles=200, p_inject=0.3, mode="uniform", seed=61) -> dict:
    """Closed-loop traffic: each node holds one pending packet and injects it when its local port is ready.
    Returns the per-cycle stimulus and expected outputs plus the invariants measured on this run.

    MK2: each packet now carries a uid that the model follows from injection to ejection, so latency is
    measured (it used to be instrumented and thrown away) and the property check works at any load
    (it used to be skipped above 255 packets, because the 8-bit `line` tag wraps).
    """
    rng = random.Random(seed)
    noc = Noc(rows, cols, depth)
    n = noc.nn()
    pending = [None] * n
    inj_log, ej_log, rdy_log = [], [], []
    sent = {}          # (src, dst) -> [tag, ...]                 unchanged shape, kept for callers
    meta = {}          # uid -> (src, dst, tag)
    born = {}          # uid -> cycle injected
    delivered = []     # (node, uid), in ejection order
    lat = []
    seq = 0
    t = 0

    def one_cycle(allow_new):
        nonlocal seq, t
        for i in range(n):
            if pending[i] is None and allow_new and rng.random() < p_inject:
                d = _traffic_dest(rng, rows, cols, i, mode)
                seq += 1
                pending[i] = (pkt(d % cols, d // cols, seq & 255), i, d, seq)
        inj = [None] * n
        for i in range(n):
            if pending[i] is not None and noc.ready(i, L):
                inj[i] = (pending[i][0], pending[i][3])          # (flit, uid)
        n0 = len(noc.delivered)
        ej, rd = noc.step(inj)
        for i in range(n):
            if inj[i] is not None:
                _, src, dst, sq = pending[i]
                sent.setdefault((src, dst), []).append(sq & 255)
                meta[sq] = (src, dst, sq & 255)
                born[sq] = t
                pending[i] = None
        for node, uid in noc.delivered[n0:]:
            delivered.append((node, uid))
            if uid is not None and uid in born:
                lat.append(t - born[uid])
        for i in range(n):
            if ej[i] is not None:
                dx, dy, _ = unpack(ej[i])
                assert dy * cols + dx == i, "packet ejected at the wrong node"
        inj_log.append(inj); ej_log.append(ej); rdy_log.append(rd)
        t += 1
        return ej

    delivered_cycles = []
    for _ in range(cycles):
        delivered_cycles.append(one_cycle(True))
    guard = 0
    while (not noc.empty() or any(p is not None for p in pending)) and guard < 20000:
        delivered_cycles.append(one_cycle(False)); guard += 1
    drained = noc.empty() and all(p is None for p in pending)
    total_inj = sum(len(v) for v in sent.values())
    latency = {"measured": len(lat),
               "mean": (sum(lat) / len(lat)) if lat else None,
               "max": max(lat) if lat else None,
               "unit": "cycles, injection edge to ejection edge"}
    return {"noc": noc, "inj": inj_log, "ej": ej_log, "rdy": rdy_log, "cycles": len(inj_log),
            "injected": total_inj, "ejected": noc.ejected, "drained": drained, "overflows": sum(noc.ovf),
            "stalls": sum(noc.stalls), "sent": sent, "meta": meta, "delivered": delivered,
            "latency": latency}


def noc_vectors(out_dir, rows=2, cols=2, depth=4, cycles=200, p_inject=0.3, mode="uniform", seed=61) -> dict:
    out = Path(out_dir)
    res = run_traffic(rows, cols, depth, cycles, p_inject, mode, seed)
    n = rows * cols
    flit = lambda v: (v[0] if isinstance(v, tuple) else v)      # MK2: inject entries are (flit, uid)
    word = lambda v, d: ((1 if v is not None else 0) << 16) | (d if v is not None else 0)
    def line(vs):
        val = 0
        for i, v in enumerate(vs):
            v = flit(v)
            val |= word(v, v if v is not None else 0) << (20 * i)
        return format(val, "x").zfill(5 * n)
    (out / "noc_inj.hex").write_text("\n".join(line(c) for c in res["inj"]) + "\n")
    (out / "noc_ej.hex").write_text("\n".join(line(c) for c in res["ej"]) + "\n")
    (out / "noc_rdy.hex").write_text("\n".join(format(sum(int(b) << i for i, b in enumerate(c)), "x").zfill(max(1, (n + 3) // 4)) for c in res["rdy"]) + "\n")
    nc = res["noc"]
    (out / "noc_stalls.hex").write_text("\n".join(format(s, "x") for s in nc.stalls) + "\n")
    return {k: res[k] for k in ("cycles", "injected", "ejected", "drained", "overflows", "stalls")}


def check_properties(res: dict) -> dict:
    """Properties on a run_traffic() result: nothing lost, nothing duplicated, nothing misdelivered,
    per (source, destination) order preserved, network drained.

    MK2: checked per packet via the model's uid, so it holds at any load. Before MK2 the check was
    skipped entirely once a run injected 256+ packets (the flit tag is 8 bits), which meant the
    default /api/noc/simulate request reported no properties at all.
    """
    meta, delivered = res["meta"], res["delivered"]
    seen = {}
    for node, uid in delivered:
        if uid is not None:
            seen.setdefault(uid, []).append(node)
    lost = [u for u in meta if u not in seen]
    dup = [u for u, v in seen.items() if len(v) > 1]
    wrong = [u for u, v in seen.items() if u in meta and v[0] != meta[u][1]]
    order_ok = True
    per_pair = {}
    for uid, (src, dst, _tag) in meta.items():
        per_pair.setdefault((src, dst), []).append(uid)
    delivered_pair = {}
    for node, uid in delivered:
        if uid is not None and uid in meta:
            src, dst, _ = meta[uid]
            delivered_pair.setdefault((src, dst), []).append(uid)
    for pair, order in per_pair.items():
        order_ok &= delivered_pair.get(pair, []) == order
    return {"lost": len(lost), "duplicated": len(dup), "misdelivered": len(wrong), "in_order": order_ok,
            "drained": res["drained"], "overflows": res["overflows"], "checked": len(meta)}
