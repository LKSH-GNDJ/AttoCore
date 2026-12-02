"""
backend/core/synth.py

Real synthesis numbers via Yosys (replaces the heuristic estimator in the GUI
when yosys is installed). Every result is labelled with tool, version, target
and the exact parameters used. These are post-synthesis cell counts from a
logic-synthesis tool: NOT place-and-route, NOT timing closure, NOT measured
power.
"""
from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HDL = Path(__file__).resolve().parent.parent.parent / "hdl"

DESIGNS = {
    "lif_neuron": {"files": ["lif_neuron.v"], "top": "lif_neuron", "params": ["WIDTH", "SHIFT_N", "IN_WIDTH"]},
    "crossbar_core": {"files": ["lif_neuron.v", "crossbar_core.v"], "top": "crossbar_core",
                      "params": ["N_INPUTS", "N_NEURONS", "WIDTH", "SHIFT_N", "WEIGHT_WIDTH", "LANES"]},
    "stdp_update": {"files": ["stdp_update.v"], "top": "stdp_update",
                    "params": ["N_INPUTS", "N_NEURONS", "WEIGHT_WIDTH", "LANES"]},
    "aer_router": {"files": ["aer_router.v"], "top": "aer_router", "params": ["N_SRC", "N_DST"]},
    "noc_router": {"files": ["noc_router.v"], "top": "noc_router", "params": ["XPOS", "YPOS", "DEPTH"]},
    "noc_mesh": {"files": ["noc_router.v", "noc_mesh.v"], "top": "noc_mesh", "params": ["ROWS", "COLS", "DEPTH"]},
    # MK7: the router behind serial pads - the wrapper docs/V10_PLAN.md said was needed and was not built,
    # because the router's own 200-bit port list does not fit an HX8K package
    "noc_router_serial": {"files": ["serial_link.v", "noc_router.v", "noc_router_serial.v"],
                          "top": "noc_router_serial", "params": ["XPOS", "YPOS", "DEPTH", "HALF"]},
    "snn_tile": {"files": ["lif_neuron.v", "crossbar_core.v", "stdp_update.v", "snn_tile.v"], "top": "snn_tile",
                 "params": ["N_INPUTS", "N_NEURONS", "WIDTH", "SHIFT_N", "LANES"]},
    # MK3: the off-chip link, so its cell count and Fmax are tool numbers rather than a guess
    "serial_link": {"files": ["serial_link.v"], "top": "serial_link", "params": ["DATA_W", "DEPTH", "HALF"]},
    # MK4: the multi-chip chain, so its area is a tool number too
    "multichip_chain": {"files": ["aer_router.v", "serial_link.v", "chip_router.v", "multichip_chain.v"],
                        "top": "multichip_chain", "params": ["N_CHIPS", "N", "DEPTH", "HALF"]},
}
TIMEOUT_S = float(os.environ.get("ATTOSPIKE_SYNTH_TIMEOUT_S", "120"))   # slower machines need more (audit F4: 8x8, 4 lanes took >120 s on a 2-core container)
# Parameters for which 0 is a legitimate value: a router's mesh coordinates. Every other parameter is
# a count or a width, where 0 is nonsense. (Found in MK2: the blanket 1..256 rule made
# synthesise("noc_router", params={"XPOS": 0}) impossible, so the router at position 0,0 could never
# be synthesised through the API - the GUI simply never offered that design, which hid it.)
ZERO_OK = {"XPOS", "YPOS"}
TARGETS = {
    "generic": "synth -top {top} -flatten",
    "ice40": "synth_ice40 -top {top}",
    "ecp5": "synth_ecp5 -top {top}",
}


def tool_info() -> dict:
    exe = shutil.which("yosys")
    if not exe:
        return {"available": False, "tool": "yosys", "version": None}
    out = subprocess.run([exe, "-V"], capture_output=True, text=True).stdout
    m = re.search(r"Yosys ([\d.]+)", out)
    return {"available": True, "tool": "yosys", "version": m.group(1) if m else "unknown"}


def _summarise(cells: dict, target: str) -> dict:
    ff = sum(n for k, n in cells.items() if re.search(r"DFF|SDFF|ADFF|DLATCH|TRELLIS_FF", k))
    if target == "ice40":
        luts = cells.get("SB_LUT4", 0)
    elif target == "ecp5":
        luts = cells.get("LUT4", 0) + 0
        luts += sum(n for k, n in cells.items() if k.startswith("L6MUX") or k.startswith("PFUMX"))
    else:
        luts = None  # generic gate-level cells are not LUTs
    return {"flip_flops": ff, "luts": luts,
            "total_cells": sum(cells.values()), "cells_by_type": cells}


def validate(design: str, target: str | None, params: dict[str, int]) -> dict:
    """Check the request BEFORE looking for the tool (MK2 fix).

    Until MK2 this ran after the `tool_info()` early return, so on a machine without yosys
    `POST /api/synth {"design": "nope"}` answered 200 "unavailable" and echoed the invalid
    design back as if it were valid, and the repo's own 422 test failed. Validation is now a
    separate function so it cannot drift back below the tool check.
    """
    if design not in DESIGNS:
        raise ValueError(f"unknown design {design!r}")
    if target is not None and target not in TARGETS:
        raise ValueError(f"unknown target {target!r}")
    spec = DESIGNS[design]
    bad = set(params) - set(spec["params"])
    if bad:
        raise ValueError(f"unknown parameter(s) for {design}: {sorted(bad)}")
    for k, v in params.items():
        lo = 0 if k in ZERO_OK else 1
        if not isinstance(v, int) or not (lo <= v <= 256):
            raise ValueError(f"parameter {k} must be an integer in {lo}..256")
    return spec


def synthesise(design: str, target: str, params: dict[str, int]) -> dict:
    spec = validate(design, target, params)
    info = tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "design": design, "target": target, "params": params,
                "message": "yosys is not installed on this server; the request was still validated."}
    with tempfile.TemporaryDirectory() as d:
        out_json = Path(d) / "stat.json"
        files = " ".join((HDL / f).as_posix() for f in spec["files"])
        chp = "".join(f"chparam -set {k} {v} {spec['top']}\n" for k, v in params.items())
        script = (f"read_verilog -sv {files}\n{chp}"
                  + TARGETS[target].format(top=spec["top"]) + "\n"
                  f"tee -q -o {out_json.as_posix()} stat -json\n")
        (Path(d) / "s.ys").write_text(script, encoding="utf-8")
        try:
            r = subprocess.run(["yosys", "-q", (Path(d) / "s.ys").as_posix()], capture_output=True, text=True, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return {**info, "status": "timeout", "design": design, "target": target, "params": params,
                    "message": f"yosys did not finish within {TIMEOUT_S:g}s (ATTOSPIKE_SYNTH_TIMEOUT_S raises the limit). The design is probably too large for this server's time limit; try smaller parameters."}
        if r.returncode != 0 or not out_json.exists():
            return {**info, "status": "error", "design": design, "target": target, "params": params,
                    "message": (r.stderr or r.stdout)[-500:]}
        stat = json.loads(out_json.read_text())
    cells = stat.get("design", {}).get("num_cells_by_type") or {}
    if not cells:  # hierarchical output fallback
        mods = stat.get("modules", {})
        mod: dict = mods.get("\\" + str(spec["top"])) or next(iter(mods.values()), {})
        cells = mod.get("num_cells_by_type", {}) if isinstance(mod, dict) else {}
    return {**info, "status": "ok", "design": design, "target": target, "params": params,
            "verification": "synthesised",
            "label": f"{info['tool']} {info['version']}, target={target}",
            "note": "Post-synthesis cell counts only: no place-and-route, timing or power.",
            **_summarise(cells, target)}


# ---------------------------------------------------------------- place and route (iCE40 only)
PNR_TIMEOUT_S = 90
PNR_DEVICE: dict[str, str | int] = {"flag": "--hx8k", "package": "ct256", "name": "iCE40 HX8K (ct256)", "lcs": 7680}


def pnr_tool() -> str | None:
    return shutil.which("nextpnr-ice40") or shutil.which("yowasp-nextpnr-ice40")


def pnr_info() -> dict:
    exe = pnr_tool()
    if not exe:
        return {"available": False, "tool": "nextpnr-ice40", "version": None}
    out = subprocess.run([exe, "--version"], capture_output=True, text=True)
    m = re.search(r"Version (?:nextpnr-)?([\d.]+)", out.stdout + out.stderr)
    return {"available": True, "tool": "nextpnr-ice40", "version": m.group(1) if m else "unknown"}


def place_and_route(design: str, params: dict[str, int], freq_mhz: float = 50.0, seed: int = 1) -> dict:
    """Yosys synth_ice40 -> nextpnr-ice40 on an HX8K. Reports post-route Fmax and logic-cell use.
    One device, one seed, no pin or placement constraints: nextpnr's timing estimate, not a board measurement."""
    spec = validate(design, None, params)          # MK2: validate before the tool probe
    ys, pi = tool_info(), pnr_info()
    base = {"design": design, "params": params, "freq_target_mhz": freq_mhz, "seed": seed, "device": PNR_DEVICE["name"]}
    if not ys["available"]:
        return {**base, "status": "unavailable", "message": "yosys is not installed on this server."}
    # MK47: the guard and the use were two different calls to the same predicate. If they ever disagreed,
    # subprocess.run would receive None and raise TypeError instead of reporting an unavailable tool.
    pnr = pnr_tool()
    if not pi["available"] or pnr is None:
        return {**base, "status": "unavailable",
                "message": "nextpnr-ice40 is not installed (pip install yowasp-nextpnr-ice40)."}
    with tempfile.TemporaryDirectory() as d:
        dd = Path(d)
        files = " ".join((HDL / f).as_posix() for f in spec["files"])
        chp = "".join(f"chparam -set {k} {v} {spec['top']}\n" for k, v in params.items())
        (dd / "s.ys").write_text(f"read_verilog -sv {files}\n{chp}synth_ice40 -top {spec['top']} -json {(dd / 'o.json').as_posix()}\n",
                                 encoding="utf-8")
        try:
            r = subprocess.run(["yosys", "-q", (dd / "s.ys").as_posix()], capture_output=True, text=True, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return {**base, **{"tool": f"yosys {ys['version']} + nextpnr {pi['version']}"}, "status": "timeout",
                    "message": f"yosys did not finish within {TIMEOUT_S}s, so place-and-route did not start."}
        if r.returncode != 0 or not (dd / "o.json").exists():
            return {**base, "status": "error", "message": (r.stderr or r.stdout)[-500:]}
        cmd = [pnr, str(PNR_DEVICE["flag"]), "--package", str(PNR_DEVICE["package"]), "--json", "o.json",
               "--freq", str(freq_mhz), "--seed", str(seed), "--pcf-allow-unconstrained", "--timing-allow-fail", "--quiet",
               "--log", "p.log"]       # relative names: the wasm build of nextpnr cannot open absolute paths
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=PNR_TIMEOUT_S, cwd=dd)
        except subprocess.TimeoutExpired:
            return {**base, "status": "timeout", "message": f"nextpnr did not finish within {PNR_TIMEOUT_S}s."}
        log = (dd / "p.log").read_text() if (dd / "p.log").exists() else ""
    freqs = re.findall(r"Max frequency for clock '([^']+)': ([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)", log)
    lcs = re.findall(r"ICESTORM_LC:\s+(\d+)/\s*(\d+)", log)
    if p.returncode != 0 or not freqs:
        tail = (p.stderr or log)[-400:]
        return {**base, "status": "error", "message": f"nextpnr failed: {tail}"}
    clk, mhz, verdict, _ = freqs[-1]          # last report = after routing
    return {**base, "status": "ok", "verification": "place-and-route",
            "label": f"yosys {ys['version']} + nextpnr-ice40 {pi['version']}, {PNR_DEVICE['name']}, seed {seed}",
            "fmax_mhz": float(mhz), "clock": clk, "meets_target": verdict == "PASS",
            "logic_cells": int(lcs[-1][0]) if lcs else None, "device_logic_cells": int(lcs[-1][1]) if lcs else PNR_DEVICE["lcs"],
            "note": "nextpnr post-route timing estimate: one device, one seed, no pin or placement constraints. "
                    "Not measured on hardware. No power estimate."}
