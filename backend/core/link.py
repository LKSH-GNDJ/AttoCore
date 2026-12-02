"""
backend/core/link.py

MK3 layer 1: the off-chip serial link of docs/MULTICHIP.md, modelled in Python and used to generate the
testbench vectors for hdl/serial_link.v.

What is modelled exactly (cycle by cycle, and checked against the RTL by the testbench):
  * the transmit-side packet FIFO: accept while full is a counted drop, never an overwrite;
  * the bit timing: ser_clk is a divided copy of clk_tx, the serialiser only advances on its falling
    edge, and one idle bit separates consecutive frames;
  * which packets leave, in which order, and the sent/drops counters.

What is NOT modelled cycle by cycle:
  * the receiver's clock-domain crossing. That depends on the relationship between the two clocks, and
    the honest way to check it is to measure it in simulation rather than predict it from a model that
    would just be a second implementation of the same guess. The testbench measures latency in RTL and
    compares it against the analytic bound below; `analytic_latency()` gives that bound.

Label: golden-model for the transmit side, analytic for the timing.
"""
from __future__ import annotations
from pathlib import Path

DATA_W = 16


def frame_bits(data_w: int = DATA_W) -> int:
    """start + payload + parity."""
    return data_w + 2


def parity_ok(word: int, data_w: int = DATA_W) -> bool:
    """Even parity over {start, payload}, the same check hdl/serial_link.v makes."""
    v = word & ((1 << data_w) - 1)
    return (1 + bin(v).count("1")) % 2 == 0


def bit_time_cycles(half: int = 1) -> int:
    """One serialised bit lasts 2*HALF cycles of clk_tx (ser_clk is divided by 2*HALF)."""
    return 2 * half


def frame_time_cycles(half: int = 1, data_w: int = DATA_W) -> int:
    """One frame plus its idle bit, in clk_tx cycles."""
    return (frame_bits(data_w) + 1) * bit_time_cycles(half)


def analytic_latency(half: int = 1, data_w: int = DATA_W, sync_cycles_rx: int = 6) -> dict:
    """Where the first delivered packet must land, in clk_tx cycles from the accept edge.

    frame_time is exact. The crossing adds a toggle handshake round trip: two flops in, two flops back,
    plus the register that sees it. That part is bounded, not predicted - the testbench checks the
    measured latency against this window and the window is stated, not implied.
    """
    f = frame_time_cycles(half, data_w)
    return {"min_cycles": f, "max_cycles": f + sync_cycles_rx * 2,
            "note": "frame time is exact; the clock-domain round trip is bounded, not predicted"}


class LinkTx:
    """Cycle-accurate model of the transmit half of hdl/serial_link.v (clk_tx domain)."""

    def __init__(self, depth: int = 4, half: int = 1, data_w: int = DATA_W):
        if depth < 2:
            raise ValueError("DEPTH must be >= 2")
        if half < 1:
            raise ValueError("HALF must be >= 1")
        self.depth, self.half, self.data_w = depth, half, data_w
        self.fifo: list[int] = []
        self.div = 0
        self.ser_clk = 0
        self.busy = False
        self.gap = False
        self.bit_idx = 0
        self.sent = 0
        self.drops = 0
        self.accepted: list[int] = []
        self.frames: list[tuple[int, int]] = []      # (cycle the frame started, packet)

    @property
    def in_ready(self) -> bool:
        return len(self.fifo) < self.depth

    def step(self, cycle: int, in_valid: bool, in_data: int) -> None:
        bit_tick = self.div == self.half - 1
        fall_edge = bit_tick and self.ser_clk == 1
        acc = bool(in_valid) and len(self.fifo) < self.depth
        load = fall_edge and not self.busy and len(self.fifo) > 0   # occupancy BEFORE this cycle's accept

        # ---- clock divider
        if bit_tick:
            self.div = 0
            self.ser_clk ^= 1
        else:
            self.div += 1

        # ---- serialiser (the RTL loads only when the FIFO was already non-empty)
        if fall_edge:
            if self.busy:
                if self.bit_idx == frame_bits(self.data_w) - 1:
                    self.busy = False
                    self.gap = True
                    self.bit_idx = 0
                else:
                    self.bit_idx += 1
            else:
                self.gap = False
                if load:
                    pkt = self.fifo.pop(0)
                    self.frames.append((cycle, pkt))
                    self.busy = True
                    self.bit_idx = 0
                    self.sent += 1

        # ---- source handshake
        if acc:
            pkt = in_data & ((1 << self.data_w) - 1)
            self.fifo.append(pkt)
            self.accepted.append(pkt)
        elif in_valid:
            self.drops += 1


def simulate_tx(stimulus: list[tuple[int, int]], depth: int = 4, half: int = 1,
                data_w: int = DATA_W) -> dict:
    """Run the transmit model over a stimulus of (valid, packet) pairs, one per clk_tx cycle."""
    tx = LinkTx(depth=depth, half=half, data_w=data_w)
    for cycle, (valid, pkt) in enumerate(stimulus):
        tx.step(cycle, bool(valid), pkt)
    # let the FIFO drain: one frame per frame_time_cycles
    cycle = len(stimulus)
    for _ in range(frame_time_cycles(half, data_w) * (len(tx.fifo) + 1)):
        tx.step(cycle, False, 0)
        cycle += 1
    return {"accepted": list(tx.accepted), "frames": list(tx.frames), "sent": tx.sent, "drops": tx.drops,
            "presented": sum(1 for v, _ in stimulus if v),
            "latency": analytic_latency(half, data_w)}


def burst_stimulus(n: int = 24, gap_cycles: int = 0, seed: int = 7, data_w: int = DATA_W) -> list[tuple[int, int]]:
    """Deterministic stimulus: n packets, `gap_cycles` idle cycles between them, values from a fixed LCG
    so the vectors are reproducible without depending on the random module's version."""
    out = []
    x = seed & 0xFFFF
    mask = (1 << data_w) - 1
    for i in range(n):
        x = (x * 1103515245 + 12345) & 0xFFFFFFFF
        pkt = (x >> 8) & mask
        if pkt == 0:
            pkt = 1                                    # keep 0 out: an all-zero flit is a legal packet
        out.append((1, pkt))                           # valid cycle
        out.extend([(0, 0)] * gap_cycles)
    return out


def link_vectors(out_dir: str, depth: int = 4, half: int = 1, n: int = 24, gap_cycles: int = 40,
                 data_w: int = DATA_W, seed: int = 7) -> dict:
    """Write the testbench vectors. Returns the expected stream and counters.

    gap_cycles defaults to 40, which is longer than one frame time at HALF=1 (38 cycles), so the default
    stimulus is a clean stream with no drops. Pass gap_cycles=0 for the overload case, where the FIFO
    fills and the drops counter is the thing under test.

    Files (one line per clk_tx cycle, hex):
      link_in.hex        {valid, data}  -> 5 nibbles for a 16-bit flit
      link_exp.hex       the packets that must come out, in order
      link_exp_counts.hex  sent, drops
    """
    out = Path(out_dir)
    stim = burst_stimulus(n=n, gap_cycles=gap_cycles, seed=seed, data_w=data_w)
    res = simulate_tx(stim, depth=depth, half=half, data_w=data_w)
    nibbles = (data_w + 1 + 3) // 4
    (out / "link_in.hex").write_text(
        "\n".join(format((1 << data_w) | pkt if v else pkt, "x").zfill(nibbles) for v, pkt in stim) + "\n")
    (out / "link_exp.hex").write_text("\n".join(format(p, "x").zfill((data_w + 3) // 4) for p in res["accepted"]) + "\n")
    (out / "link_exp_counts.hex").write_text(f"{res['sent']:04x}\n{res['drops']:04x}\n")
    return {**res, "cycles": len(stim), "depth": depth, "half": half, "data_w": data_w}
