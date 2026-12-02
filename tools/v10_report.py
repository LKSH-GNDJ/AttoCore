#!/usr/bin/env python3
"""Measured numbers for docs/V10_RESULTS.md. Prints Markdown tables; nothing here is asserted in advance.
Run: python3 tools/v10_report.py"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.core import noc, power, snn_golden, synth


def table(head, rows):
    print("| " + " | ".join(head) + " |"); print("|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")
    print()


print("### NoC throughput and back-pressure (Python golden model, 4x4, uniform traffic, 300 injection cycles)\n")
rows = []
for depth in (2, 4, 8):
    for p in (0.1, 0.3, 0.6):
        r = noc.run_traffic(4, 4, depth, cycles=300, p_inject=p, mode="uniform", seed=7)
        acc = sum(1 for c in r["inj"][:300] for v in c if v is not None)
        rows.append((depth, p, f"{acc / (300 * 16):.3f}", r["stalls"], r["overflows"], r["drained"]))
table(["FIFO depth", "offered p/node/cycle", "accepted pkts/node/cycle", "blocked router-cycles", "FIFO overflows", "drained"], rows)

print("### Back-pressure reaching the spikes (3x3 mesh of STDP tiles, N=6, p_spike=0.5, 100 stimulus cycles)\n")
rows = []
for depth in (2, 4, 8):
    with tempfile.TemporaryDirectory() as d:
        i = snn_golden.mesh_vectors(Path(d), rows=3, cols=3, n=6, lanes=2, depth=depth, p_spike=0.5, seed=71)
    rows.append((depth, i["post_spikes"], i["packets_injected"], i["injector_drops"], i["noc_stalls"], i["overflows"]))
table(["FIFO depth", "post spikes", "packets injected", "injector drops (merged spikes)", "blocked router-cycles", "FIFO overflows"], rows)

print("### Power estimate (ESTIMATE; assumed 5 fF/net bit, 1.0 V, 40 MHz; relative numbers only)\n")
rows = []
for lanes in (1, 4):
    for p in (0.0, 0.05, 0.1, 0.25, 0.5):
        r = power.measure("stdp", 8, lanes, p, steps=200)
        rows.append((lanes, p, r["transitions"], r["energy_pj"], r["avg_power_uw"], r["post_spikes"], r["energy_per_post_spike_pj"]))
table(["lanes", "input spike p", "net-bit transitions", "energy pJ", "avg power uW", "post spikes", "pJ / post spike"], rows)
r = power.measure("mesh", 4, 1, 0.3, steps=100, rows=2, cols=2)
print("Mesh 2x2, N=4, p=0.3, share of transitions by block:\n")
table(["block", "transitions", "net bits", "energy pJ"], [(g, v["transitions"], v["net_bits"], v["energy_pj"]) for g, v in r["groups"].items()])

print("### Yosys iCE40 cell counts (synthesis only, no place-and-route)\n")
rows = []
for d, p in [("aer_router", {"N_SRC": 8, "N_DST": 8}), ("noc_router", {"DEPTH": 2}), ("noc_router", {"DEPTH": 4}),
             ("noc_mesh", {"ROWS": 2, "COLS": 2, "DEPTH": 4}), ("snn_tile", {"N_INPUTS": 4, "N_NEURONS": 4, "LANES": 1}),
             ("snn_tile", {"N_INPUTS": 8, "N_NEURONS": 8, "LANES": 4})]:
    t = time.time(); s = synth.synthesise(d, "ice40", p)
    rows.append((d, p, s.get("status"), s.get("luts"), s.get("flip_flops"), f"{time.time() - t:.0f}s"))
table(["design", "params", "status", "LUTs", "FFs", "yosys time"], rows)
