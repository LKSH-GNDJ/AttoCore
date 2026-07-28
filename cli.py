#!/usr/bin/env python3
"""
cli.py -- command-line interface into the neuromorphic core, no web server
required. Mirrors the role of a standalone CLI in the AttoSense-style
layout (there: bot.py).

Usage:
  python3 cli.py simulate --width 6 --shift-n 2 --steps 64
  python3 cli.py hdl --width 6 --shift-n 2 --in-width 8 --neurons 16
"""
from __future__ import annotations
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.core.lif_sim import simulate_fixed_point, estimate_hardware_metrics
from backend.core.hdl_generator import generate_verilog

CHOICES = [0, 1, 2, 3, 5, 8, 13, 21, 34, -2]


def cmd_simulate(args):
    random.seed(args.seed)
    weighted_inputs = [random.choice(CHOICES) for _ in range(args.steps)]
    result = simulate_fixed_point(weighted_inputs, width=args.width, shift_n=args.shift_n)
    print(json.dumps(result, indent=2))


def cmd_hdl(args):
    verilog = generate_verilog(width=args.width, shift_n=args.shift_n, in_width=args.in_width)
    estimate = estimate_hardware_metrics(
        width=args.width, shift_n=args.shift_n, in_width=args.in_width, n_neurons=args.neurons
    )
    print(verilog)
    print("\n// --- heuristic resource/power estimate ---")
    print("// " + json.dumps(estimate))


def main():
    parser = argparse.ArgumentParser(description="Neuromorphic core CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sim = sub.add_parser("simulate", help="Run a fixed-point LIF simulation")
    sim.add_argument("--width", type=int, default=6)
    sim.add_argument("--shift-n", type=int, default=2)
    sim.add_argument("--steps", type=int, default=64)
    sim.add_argument("--seed", type=int, default=42)
    sim.set_defaults(func=cmd_simulate)

    hdl = sub.add_parser("hdl", help="Generate parameterized Verilog + resource estimate")
    hdl.add_argument("--width", type=int, default=6)
    hdl.add_argument("--shift-n", type=int, default=2)
    hdl.add_argument("--in-width", type=int, default=8)
    hdl.add_argument("--neurons", type=int, default=1)
    hdl.set_defaults(func=cmd_hdl)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
