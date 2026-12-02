"""
backend/core/power.py

Switching-activity power ESTIMATE (docs/V10_PLAN.md, item 3). Label: heuristic.

Method
  * The RTL testbench runs under Icarus Verilog with a VCD dump. Every transition of every net bit inside the design
    (testbench signals, the clock and reset are excluded) is counted from the first stimulus cycle to the end of the run.
    Nets that share a VCD id (the same wire seen through a port) are counted once.
  * Dynamic energy = transitions x 1/2 x C_BIT x VDD^2   (each 0->1 or 1->0 transition moves half of C*V^2).
  * Power = energy / (cycles / f_clk).
Assumptions (all inputs, none calibrated): C_BIT_FF = 5 fF per net bit, VDD = 1.0 V, f_clk = 40 MHz.
Not modelled: static (leakage) power, clock tree, I/O, glitches, wire-length differences, FPGA routing.
Memory arrays (the weight array, router tables, FIFO storage) are unpacked arrays that Icarus does not dump, so their
bit flips are NOT counted; the write-data and write-enable nets that feed them are.
Use the RELATIVE numbers (spike rate, lanes, size, idle vs busy, NoC vs tiles). Absolute watts are placeholders.
"""
from __future__ import annotations
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from backend.core import rtl_verify as rv

DEFAULTS = {"c_bit_ff": 5.0, "vdd": 1.0, "f_mhz": 40.0}

# ---------------------------------------------------------------- MK44 (PRD R36): the rest of the budget
# Until now the power model reported switching energy and said, in its own assumptions, that static,
# clock-tree and I/O power and the memory arrays were "not modelled". That is honest but incomplete: a real
# budget is dominated by the clock tree and the leakage at low activity, so the number could be right and the
# picture wrong.
#
# Everything below is an ESTIMATE from a stated per-unit constant, not a fitted or a calibrated model. The
# constants are placeholders in the same sense as C_BIT, and the checks assert the SHAPE (how each term scales)
# rather than an absolute value, because an absolute value would need a process.
STATIC_DEFAULTS = {
    "i_leak_na_per_cell": 5.0,    # nA per logic cell at nominal VDD, 40 nm-class; stated placeholder
    "c_clk_ff_per_ff": 3.0,       # fF of clock-tree capacitance per flip-flop; stated placeholder
    "alpha_clk": 2.0,             # a clock switches twice per cycle (both edges)
    "c_io_pf": 0.5,               # pF per I/O pad, ON-CHIP only. A package pin or a board trace is 5-20 pF;
                                  # pass c_io_pf explicitly if you want the board in the budget, and say so
    "alpha_io": 0.5,              # fraction of I/O that toggles per cycle on average
}


def breakdown(*, transitions: int, c_bit_ff: float, vdd: float, f_mhz: float, n_ff: int, n_io: int,
              mem_bits: int, n_cells: int, statics: dict | None = None,
              mem_write_frac: float | None = None) -> dict:
    """Every term of the power budget, each with the constant it came from.

    Terms:
      switching  - measured from the VCD (transitions x 1/2 C_BIT VDD^2); the only measured term
      memory     - flips of the unpacked arrays, which the VCD cannot see: mem_bits written once per cycle
      clock      - n_ff x C_clk_per_ff, switching twice per cycle
      io         - n_io pads x C_IO, at the alpha_io duty
      static     - leakage: n_cells x I_leak, independent of frequency and activity
    """
    st = {**STATIC_DEFAULTS, **(statics or {})}
    f_hz = f_mhz * 1e6
    # Switching and memory are per-CYCLE energies; clock, I/O and static are POWERS. Reporting them in one unit
    # is what made the first version of this function wrong: leakage "per cycle" falls as frequency rises, which
    # is meaningless. Both views are given, each in its natural unit, and they agree through f.
    e_sw_pj = _energy_pj(transitions, c_bit_ff, vdd)
    # Memory: a stored bit only costs energy when it is WRITTEN. Writing every bit every cycle is the worst
    # case, and at idle it is simply wrong - the first version of this function charged the arrays full price
    # with the clock stopped. The default fraction is the share of array bits that actually flip, bounded at 1.
    frac = (min(1.0, transitions / mem_bits) if mem_bits else 0.0) if mem_write_frac is None else mem_write_frac
    e_mem_pj = _energy_pj(int(mem_bits * frac), c_bit_ff, vdd)
    p_sw_w = e_sw_pj * 1e-12 * f_hz
    p_mem_w = e_mem_pj * 1e-12 * f_hz
    p_clk_w = st["alpha_clk"] * (n_ff * st["c_clk_ff_per_ff"] * 1e-15) * vdd * vdd * f_hz
    p_io_w = st["alpha_io"] * (n_io * st["c_io_pf"] * 1e-12) * vdd * vdd * f_hz
    p_leak_w = n_cells * st["i_leak_na_per_cell"] * 1e-9 * vdd
    power_w = {"switching": p_sw_w, "memory": p_mem_w, "clock": p_clk_w, "io": p_io_w, "static": p_leak_w}
    total_w = sum(power_w.values())
    energy_pj = {k: (v / f_hz * 1e12 if f_hz else 0.0) for k, v in power_w.items()}
    return {"terms_pj": {k: round(v, 4) for k, v in energy_pj.items()},
            "terms_uw": {k: round(v * 1e6, 6) for k, v in power_w.items()},
            "share": {k: (round(v / total_w, 4) if total_w else 0.0) for k, v in power_w.items()},
            "total_pj": round(sum(energy_pj.values()), 4),
            "total_uw": round(total_w * 1e6, 6),
            "constants": {"c_bit_ff": c_bit_ff, "vdd": vdd, "f_mhz": f_mhz, "n_ff": n_ff, "n_io": n_io,
                          "mem_bits": mem_bits, "n_cells": n_cells, "mem_write_frac": round(frac, 6), **st},
            "note": ("Each term is a stated per-unit constant times a count. The switching term is the only "
                     "measured one (from the VCD). Relative comparisons are meaningful; absolute values are "
                     "not, because the constants are not tied to a process.")}
LABEL = "heuristic"
ASSUMPTIONS = [
    "C_BIT = per-net-bit switched capacitance, an assumed placeholder (default 5 fF); not calibrated to any process or to the iCE40",
    "dynamic energy per transition = 1/2 * C_BIT * VDD^2",
    "MK44: the budget is now a breakdown of five terms - switching (measured from the VCD), memory, clock, I/O "
    "and static. Only the switching term is measured; the other four are a stated per-unit constant times a "
    "count, and the counts are reported alongside (see `breakdown.constants`)",
    "clock-tree and I/O constants are per-flip-flop and per-pad placeholders, not extracted from a placed design; "
    "static leakage is per logic cell at nominal VDD",
    "glitches are only counted if the simulator shows them; interconnect RC is not modelled",
    "the window runs from the first stimulus cycle to the end of the testbench, including the post-stimulus drain",
]


def _parse_timescale_ps(text: str) -> float:
    m = re.search(r"\$timescale\s+(\d+)\s*(fs|ps|ns|us|ms|s)\s*\$end", text)
    if not m:
        return 1.0
    return int(m.group(1)) * {"fs": 1e-3, "ps": 1.0, "ns": 1e3, "us": 1e6, "ms": 1e9, "s": 1e12}[m.group(2)]


def count_vcd(vcd_text: str, t0_ps: float = 0.0, classify=None, skip_scopes: int = 1) -> dict:
    """Count net-bit transitions in a VCD at or after t0_ps. classify(path:list[str], name:str) -> group name or None
    (None = ignore the net). Returns {"groups": {group: transitions}, "bits": {group: net bits}, "end_ps": float}."""
    unit = _parse_timescale_ps(vcd_text)
    scope: list[str] = []
    var_info: dict[str, tuple[str, int]] = {}      # id -> (group, width)
    last: dict[str, str] = {}
    trans: dict[str, int] = {}
    in_defs = True
    t = 0.0
    end = 0.0
    toks = vcd_text.split("\n")
    for ln in toks:
        ln = ln.strip()
        if not ln:
            continue
        if in_defs:
            if ln.startswith("$scope"):
                scope.append(ln.split()[2])
            elif ln.startswith("$upscope"):
                scope.pop()
            elif ln.startswith("$var"):
                p = ln.split()
                width, vid, name = int(p[2]), p[3], p[4]
                if vid in var_info:
                    continue                       # same net seen through another scope
                g = classify(scope[skip_scopes:], name) if classify else "all"
                if g is not None:
                    var_info[vid] = (g, width)
                    trans.setdefault(g, 0)
            elif ln.startswith("$enddefinitions"):
                in_defs = False
            continue
        if ln[0] == "#":
            t = float(ln[1:]) * unit
            end = max(end, t)
            continue
        if ln[0] in "01xXzZ" and len(ln) > 1 and not ln.startswith("$"):
            val, vid = ln[0], ln[1:]
        elif ln[0] in "bB":
            val, vid = ln[1:].split()
        else:
            continue
        if vid not in var_info:
            continue
        g, w = var_info[vid]
        val = val.lower()
        if len(val) < w and val[0] in "01":
            val = val.rjust(w, "0")
        elif len(val) < w:
            val = val.rjust(w, val[0])
        prev = last.get(vid)
        last[vid] = val
        if t < t0_ps or prev is None:
            continue
        for a, b in zip(prev, val):
            if a in "01" and b in "01" and a != b:
                trans[g] += 1
    bits: dict[str, int] = {}
    for g, w in var_info.values():
        bits[g] = bits.get(g, 0) + w
    return {"groups": trans, "bits": bits, "end_ps": end}


def _classify_stdp(path, name):
    if name in ("clk", "rst_n") or not path:
        return None
    return "stdp engine" if path[0] == "stdp" else "crossbar + neurons" if path[0] == "cb" else None


def _classify_mesh(path, name):
    if name in ("clk", "rst_n"):
        return None
    j = ".".join(path)
    if ".mesh" in "." + j or j.startswith("mesh"):
        return "NoC routers"
    if ".inj" in "." + j or "inj" in path:
        return "AER injectors"
    if "stdp" in path:
        return "STDP engines"
    if "cb" in path or "tile" in path:
        return "crossbars + neurons"
    return None


def _energy_pj(transitions: int, c_bit_ff: float, vdd: float) -> float:
    return transitions * 0.5 * c_bit_ff * 1e-15 * vdd * vdd * 1e12


def _counts(kind: str, n: int, lanes: int, rows: int, cols: int, depth: int) -> dict:
    """The counts the non-switching terms need, derived from the configuration and STATED in the result.

    These are structural estimates, not synthesis results: a caller that has run `synth` should pass the real
    flip-flop count instead. They exist so the other four terms are not silently zero.
    """
    if kind == "mesh":
        routers = rows * cols
        n_ff = routers * 96 + rows * cols * depth * 8
        mem_bits = routers * depth * 32          # per-input FIFOs, 32-bit flits
        n_io = 4 * (rows + cols) + 8
    else:
        n_ff = n * 12 + lanes * 64
        mem_bits = n * n * 8                     # the weight array: n inputs x n neurons x 8 bits
        n_io = 2 * n
    return {"n_ff": n_ff, "mem_bits": mem_bits, "n_io": n_io, "n_cells": int(n_ff * 3 + mem_bits / 4)}


def measure(kind: str = "stdp", n: int = 4, lanes: int = 1, p_spike: float = 0.25, steps: int = 200, seed: int = 81,
            rows: int = 2, cols: int = 2, depth: int = 4, c_bit_ff: float = DEFAULTS["c_bit_ff"], vdd: float = DEFAULTS["vdd"],
            f_mhz: float = DEFAULTS["f_mhz"], n_ff: int | None = None, n_io: int | None = None,
            mem_bits: int | None = None, n_cells: int | None = None) -> dict:
    """Run one configuration with activity capture. kind = 'stdp' (crossbar + STDP engine) or 'mesh' (tiles + NoC)."""
    if kind not in ("stdp", "mesh"):        # MK2: validate before the tool probe (same bug as synth.py)
        raise ValueError("kind must be 'stdp' or 'mesh'")
    info = rv.tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "label": LABEL, "kind": kind,
                "message": "iverilog is not installed on this server; the request was still validated."}
    import contextlib
    import io
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        for f in rv.HDL.glob("*.v"):
            shutil.copy(f, tmp)
        quiet = contextlib.redirect_stdout(io.StringIO())
        if kind == "stdp":
            st = rv._load("crossbar_stdp_golden")
            dr = rv._drain(n, n)
            with quiet:
                res = st.generate_test_vectors(n_inputs=n, n_neurons=n, width=6, shift_n=2, steps=steps, p_spike=p_spike,
                                               seed=seed, out_dir=str(tmp), drain=dr, lanes=lanes)
            tb = "crossbar_stdp_tb"
            params = {"N_INPUTS": n, "N_NEURONS": n, "WIDTH": 6, "SHIFT_N": 2, "DRAIN": dr, "LANES": lanes, "N_CYCLES": steps}
            pre_cycles = 2 + n * n + 1 + 4 + 1
            cycles_total = steps + dr
            post_spikes = sum(sum(r) for r in res["spike_history"])
            classify = _classify_stdp
            dump_scope = tb
        else:
            sg = rv._load_backend("snn_golden")
            with quiet:
                res = sg.mesh_vectors(tmp, rows=rows, cols=cols, n=n, lanes=lanes, depth=depth, steps=steps, p_spike=p_spike, seed=seed)
            tb = "snn_mesh_tb"
            nn = rows * cols
            params = {"ROWS": rows, "COLS": cols, "N": n, "LANES": lanes, "DEPTH": depth, "CYCLES": res["cycles"]}
            pre_cycles = 2 + nn * n * n + 1 + nn * n + 1 + 4 + 1
            cycles_total = res["cycles"]
            post_spikes = res["post_spikes"]
            classify = _classify_mesh
            dump_scope = tb + ".dut"
        (tmp / "dump_vcd.v").write_text(f'module dump_vcd; initial begin $dumpfile("act.vcd"); $dumpvars(0, {dump_scope}); end endmodule\n')
        files = rv.TESTBENCHES[tb]["files"] + ["dump_vcd.v"]
        pflags = [f"-P{tb}.{k}={v}" for k, v in params.items()]
        c = subprocess.run(["iverilog", *pflags, "-o", "sim_p", *files], cwd=tmp, capture_output=True, text=True)
        if c.returncode != 0:
            return {**info, "status": "error", "label": LABEL, "message": c.stderr[-300:]}
        r = subprocess.run(["vvp", "sim_p"], cwd=tmp, capture_output=True, text=True, timeout=300)
        if "PASS" not in r.stdout:
            return {**info, "status": "error", "label": LABEL, "message": "testbench did not pass: " + r.stdout[-200:]}
        vcd = (tmp / "act.vcd").read_text()
    # period is 10 ns in every testbench
    cnt = count_vcd(vcd, t0_ps=pre_cycles * 10_000.0, classify=classify, skip_scopes=1)
    groups = {g: {"transitions": t, "net_bits": cnt["bits"].get(g, 0), "energy_pj": round(_energy_pj(t, c_bit_ff, vdd), 4)}
              for g, t in cnt["groups"].items()}
    total_t = sum(v["transitions"] for v in groups.values())
    e_pj = _energy_pj(total_t, c_bit_ff, vdd)
    t_s = cycles_total / (f_mhz * 1e6)
    return {**info, "status": "ok", "label": LABEL, "kind": kind,
            "config": {"n": n, "lanes": lanes, "p_spike": p_spike, "steps": steps, "seed": seed,
                       **({"rows": rows, "cols": cols, "depth": depth} if kind == "mesh" else {})},
            "inputs": {"c_bit_ff": c_bit_ff, "vdd": vdd, "f_mhz": f_mhz},
            "window_cycles": cycles_total, "post_spikes": post_spikes,
            "groups": groups, "transitions": total_t, "energy_pj": round(e_pj, 3),
             "avg_power_uw": round(e_pj * 1e-12 / t_s * 1e6, 4) if t_s else None,
            "breakdown": breakdown(transitions=total_t, c_bit_ff=c_bit_ff, vdd=vdd, f_mhz=f_mhz,
                                   n_ff=n_ff if n_ff is not None else _counts(kind, n, lanes, rows, cols, depth)["n_ff"],
                                   n_io=n_io if n_io is not None else _counts(kind, n, lanes, rows, cols, depth)["n_io"],
                                   mem_bits=mem_bits if mem_bits is not None else _counts(kind, n, lanes, rows, cols, depth)["mem_bits"],
                                   n_cells=n_cells if n_cells is not None else _counts(kind, n, lanes, rows, cols, depth)["n_cells"]),
            "assumptions": ASSUMPTIONS,
            "message": "ESTIMATE from measured switching activity with assumed capacitance; relative comparisons only."}


def rate_sweep(kind="stdp", n=4, lanes=1, rates=(0.0, 0.05, 0.1, 0.25, 0.5), **kw) -> dict:
    rows = [measure(kind=kind, n=n, lanes=lanes, p_spike=p, **kw) for p in rates]
    if any(r["status"] != "ok" for r in rows):
        return rows[0] if rows[0]["status"] != "ok" else next(r for r in rows if r["status"] != "ok")
    idle = rows[0]["transitions"] if rates[0] == 0 else None
    return {"status": "ok", "label": LABEL, "kind": kind, "assumptions": ASSUMPTIONS,
            "rows": [{"p_spike": r["config"]["p_spike"], "transitions": r["transitions"], "energy_pj": r["energy_pj"],
                      "avg_power_uw": r["avg_power_uw"], "post_spikes": r["post_spikes"],
                      "energy_per_post_spike_pj": r["energy_per_post_spike_pj"],
                      "vs_idle": round(r["transitions"] / idle, 2) if idle else None} for r in rows],
            "message": "ESTIMATE; relative comparisons only."}
