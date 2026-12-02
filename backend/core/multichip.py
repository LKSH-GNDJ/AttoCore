"""
backend/core/multichip.py

MK4 layer: multi-chip routing (docs/MULTICHIP_ROUTING.md).

N chips in a line. Each chip turns its local spikes into 16-bit packets {dest[3:0], line[11:0]} with an
AER router used as a packetiser, and a chip router decides per packet: mine (eject), further along the
chain (forward down the verified serial link), or behind me (drop - the chain is one-way).

What this model predicts exactly:
  * which chip each injected spike is delivered to, and on which line;
  * the per-chip counters: ejected, forwarded, dropped.

What it does not model: cycle timing. The routing decision is a function of the table and the stimulus,
not of when the clocks fall, so the expected values are counts rather than a cycle-by-cycle trace. The
link's own timing is verified cycle-accurately in hdl/serial_link_tb.v.

The stimulus is spaced so the packetiser never has to merge (a source spiking again while its previous
packet is still pending). The testbench asserts the merge counter is zero, because a merge would make
the expected stream wrong rather than the RTL.
"""
from __future__ import annotations
from pathlib import Path

LINE_W = 12
PKT_W = 16
SPACING = 60          # cycles between injected spikes: longer than one frame (38), so nothing merges
LEAD = 40             # cycles before the first spike, after the table load


def make_table(n_chips: int = 3, n: int = 4, seed: int = 7, forward_only: bool = True) -> list[list[int]]:
    """One destination per (chip, source neuron): table[chip][src] = {dest, line}.

    With forward_only (the default) every destination is reachable: the last chip can only talk to
    itself, and every other chip addresses chips ahead of it. That makes `dropped == 0` a real
    expectation rather than a coincidence. forward_only=False wraps the destinations backwards as well,
    which is the configuration that exercises the drop path (a one-way chain cannot deliver behind it).
    """
    if n_chips < 2:
        raise ValueError("a multi-chip chain needs at least 2 chips")
    table = []
    for c in range(n_chips):
        row = []
        for j in range(n):
            if forward_only:
                ahead = n_chips - 1 - c
                dest = c if ahead <= 0 else c + 1 + ((j + seed) % ahead)
            else:
                dest = (c + 1 + (j + seed)) % n_chips       # may wrap behind: those get dropped
            row.append(((dest & 0xF) << LINE_W) | (j & ((1 << LINE_W) - 1)))
        table.append(row)
    return table


def stimulus(n_chips: int = 3, n: int = 4) -> list[list[tuple[int, int]]]:
    """Per cycle, the list of (chip, neuron) spikes to present."""
    total = LEAD + n_chips * n * SPACING + 8 * SPACING
    out: list[list[tuple[int, int]]] = [[] for _ in range(total)]
    i = 0
    for c in range(n_chips):
        for j in range(n):
            out[LEAD + i * SPACING].append((c, j))
            i += 1
    return out


def plan(n_chips: int = 3, n: int = 4, table: list[list[int]] | None = None,
         stim: list[list[tuple[int, int]]] | None = None) -> dict:
    """Expected deliveries and counters, from the table and the stimulus alone.

    Direction matters: a packet can only travel forward along the chain, so a destination behind the
    sending chip is dropped, not delivered. (The first version of this model ignored that and predicted
    deliveries the RTL correctly refused to make - the testbench caught the disagreement.)
    """
    table = table if table is not None else make_table(n_chips, n)
    stim = stim if stim is not None else stimulus(n_chips, n)
    delivered = [[0] * n for _ in range(n_chips)]        # per chip, per line
    ejected = [0] * n_chips
    forwarded = [0] * n_chips
    dropped = [0] * n_chips
    for cycle, spikes in enumerate(stim):
        for (chip, neuron) in spikes:
            pkt = table[chip][neuron]
            dest, line = (pkt >> LINE_W) & 0xF, pkt & ((1 << LINE_W) - 1)
            if dest == chip:
                ejected[chip] += 1
                delivered[chip][line] += 1
            elif chip < dest < n_chips:
                # it is ejected by the destination chip, and forwarded by every chip in between
                ejected[dest] += 1
                delivered[dest][line] += 1
                for hop in range(chip, dest):
                    forwarded[hop] += 1
            else:
                dropped[chip] += 1                      # behind us, or no such chip
    injected = sum(len(s) for s in stim)
    return {"injected": injected, "delivered": delivered, "ejected": ejected,
            "forwarded": forwarded, "dropped": dropped,
            "delivered_total": sum(sum(r) for r in delivered),
            "cycles": len(stim)}


def multichip_vectors(out_dir: str, n_chips: int = 3, n: int = 4, seed: int = 7,
                      forward_only: bool = True) -> dict:
    """Write the testbench vectors and return the expected result.

    Files:
      mc_tbl.hex         one 16-bit table entry per line, chip-major then source
      mc_ext.hex         one line per cycle: N_CHIPS*N spike bits, chip 0 first
      mc_exp.hex         delivered counts, N_CHIPS rows of N values (one hex byte per value)
      mc_exp_counts.hex  per chip: ejected, forwarded, dropped (three 4-digit hex fields)
    """
    out = Path(out_dir)
    table = make_table(n_chips, n, seed, forward_only)
    stim = stimulus(n_chips, n)
    exp = plan(n_chips, n, table, stim)

    (out / "mc_tbl.hex").write_text("\n".join(format(v, "04x") for row in table for v in row) + "\n")

    lines = []
    for cycle in stim:
        bits = 0
        for (chip, neuron) in cycle:
            bits |= 1 << (chip * n + neuron)
        lines.append(format(bits, "x").zfill(max(1, (n_chips * n + 3) // 4)))
    (out / "mc_ext.hex").write_text("\n".join(lines) + "\n")

    (out / "mc_exp.hex").write_text(
        "\n".join(" ".join(format(v, "02x") for v in row) for row in exp["delivered"]) + "\n")
    (out / "mc_exp_counts.hex").write_text(
        "\n".join(f"{e:04x} {f:04x} {d:04x}" for e, f, d in zip(exp["ejected"], exp["forwarded"], exp["dropped"])) + "\n")
    return {**exp, "n_chips": n_chips, "n": n, "table": table}
