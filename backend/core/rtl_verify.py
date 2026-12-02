"""
backend/core/rtl_verify.py

Golden-model vs RTL verification. For each seed: regenerate the golden test
vectors into a scratch copy of hdl/, compile + run the real Verilog
testbenches under Icarus Verilog, and report PASS/FAIL per testbench.
Nothing in the repo's hdl/ directory is modified.

The result is labelled with tool + version so the GUI never shows an
unlabelled verification claim.
"""
from __future__ import annotations
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
HDL = ROOT / "hdl"
PY = ROOT / "python"

TESTBENCHES = {
    "lif_neuron_tb": {"scope": "single LIF neuron", "files": ["lif_neuron.v", "lif_neuron_tb.v"]},
    "crossbar_tb": {"scope": "crossbar + LIF", "files": ["lif_neuron.v", "crossbar_core.v", "crossbar_tb.v"]},
    "crossbar_stdp_tb": {"scope": "crossbar + STDP engine",
                         "files": ["lif_neuron.v", "crossbar_core.v", "stdp_update.v", "crossbar_stdp_tb.v"]},
    "stdp_reset_tb": {"scope": "STDP engine right after reset (directed)",
                      "files": ["stdp_update.v", "stdp_reset_tb.v"]},
    "aer_router_tb": {"scope": "AER router (standalone)", "files": ["aer_router.v", "aer_router_tb.v"]},
    "snn_chain_tb": {"scope": "STDP tiles chained through AER routers",
                     "files": ["lif_neuron.v", "crossbar_core.v", "stdp_update.v", "snn_tile.v", "aer_router.v", "snn_chain.v", "snn_chain_tb.v"]},
    "noc_mesh_tb": {"scope": "XY mesh with flow control (standalone)", "files": ["noc_router.v", "noc_mesh.v", "noc_mesh_tb.v"]},
    "serial_link_tb": {"scope": "off-chip serial link between two chips with independent clocks (MK3)",
                       "files": ["serial_link.v", "serial_link_tb.v"]},
    "noc_router_serial_tb": {"scope": "NoC router behind serial pads, for placement (MK7)",
                             "files": ["serial_link.v", "noc_router.v", "noc_router_serial.v",
                                       "noc_router_serial_tb.v"]},
    "multichip_chain_tb": {"scope": "N chips in a line routing packets to the right die (MK4)",
                           "files": ["aer_router.v", "serial_link.v", "chip_router.v", "multichip_chain.v",
                                     "multichip_chain_tb.v"]},
    "snn_mesh_tb": {"scope": "STDP tiles on a flow-controlled mesh",
                    "files": ["lif_neuron.v", "crossbar_core.v", "stdp_update.v", "snn_tile.v", "aer_router.v", "noc_router.v",
                              "noc_mesh.v", "snn_mesh.v", "snn_mesh_tb.v"]},
}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, PY / f"{name}.py")
    # MK40: mypy found that `spec` (and its loader) can be None - a missing golden file would have raised
    # AttributeError instead of saying which file is missing.
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load the golden model {name!r} from {PY}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses needs the module registered
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(mod)
    return mod


def tool_info() -> dict:
    exe = shutil.which("iverilog")
    if not exe:
        return {"available": False, "tool": "iverilog", "version": None}
    out = subprocess.run([exe, "-V"], capture_output=True, text=True).stdout
    m = re.search(r"Icarus Verilog version ([\d.]+)", out)
    return {"available": True, "tool": "iverilog", "version": m.group(1) if m else "unknown"}


def _run(tmp: Path, name: str, params: dict | None = None) -> dict:
    tb = TESTBENCHES[name]
    sim = tmp / f"sim_{name}"
    pflags = [f"-P{name}.{k}={v}" for k, v in (params or {}).items()]   # override testbench parameters
    c = subprocess.run(["iverilog", *pflags, "-o", str(sim), *tb["files"]], cwd=tmp, capture_output=True, text=True)
    if c.returncode != 0:
        return {"testbench": name, "scope": tb["scope"], "passed": False, "detail": c.stderr[-400:]}
    r = subprocess.run(["vvp", str(sim)], cwd=tmp, capture_output=True, text=True, timeout=60)
    out = r.stdout
    passed = "PASS" in out and "FAIL" not in out and "MISMATCH" not in out
    last = [l for l in out.splitlines() if l.startswith(("PASS", "FAIL"))]
    return {"testbench": name, "scope": tb["scope"], "passed": passed, **({"params": params} if params else {}),
            "mismatches": out.count("MISMATCH"), "detail": last[-1] if last else out[-200:]}


_LAST: dict | None = None
_LAST_FILE = ROOT / "data" / "last_verify.json"


def last_result() -> dict | None:
    global _LAST
    if _LAST is None and _LAST_FILE.exists():
        import json
        try:
            _LAST = json.loads(_LAST_FILE.read_text())
        except Exception:
            _LAST = None
    return _LAST


def _remember(res: dict) -> dict:
    import json
    import time
    global _LAST
    res = {**res, "finished_at": time.time()}
    _LAST = res
    try:
        _LAST_FILE.parent.mkdir(parents=True, exist_ok=True)
        _LAST_FILE.write_text(json.dumps(res))
    except OSError:
        pass
    return res


def verify(seeds: list[int] | None = None) -> dict:
    info = tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "results": [],
                "message": "iverilog is not installed on this server; run the GitHub Actions workflow instead."}
    seeds = seeds or [11, 12, 13]
    lif = _load("lif_fixed_point_golden")
    xb = _load("crossbar_golden")
    st = _load("crossbar_stdp_golden")
    from backend.core import aer
    results = []
    import contextlib
    import io
    for seed in seeds:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for f in HDL.glob("*.v"):
                shutil.copy(f, tmp)
            with contextlib.redirect_stdout(io.StringIO()):
                lif.generate_test_vectors(path_stub=str(tmp / "test_vectors"), seed=seed)
                xb.generate(seed=seed, out_dir=str(tmp))
                st.generate_test_vectors(seed=seed, out_dir=str(tmp))
                aer.generate_test_vectors(seed=seed, out_dir=str(tmp))
            for name in TESTBENCHES:
                # these need their own vectors, generated per configuration below
                if name in ("snn_chain_tb", "noc_mesh_tb", "snn_mesh_tb", "serial_link_tb", "multichip_chain_tb"):
                    continue
                results.append({"seed": seed, **_run(tmp, name)})
            for kind, cfg in (("chain", (2, 4, 1)), ("noc", (2, 2, 4, 0.3, "uniform")), ("mesh", (2, 2, 4, 1, 4)),
                              ("link", (4, 1, 40)), ("multichip", (3, 4, True))):
                tbn, pr, _ = prep_multi(kind, tmp, cfg, seed)
                results.append({"seed": seed, **_run(tmp, tbn, pr)})
    ok = all(r["passed"] for r in results)
    return _remember({**info, "status": "pass" if ok else "fail", "seeds": seeds, "results": results,
                      "message": f"{sum(r['passed'] for r in results)}/{len(results)} testbench runs passed"})


# ---------------------------------------------------------------- configuration sweep
# Neuron: (WIDTH, SHIFT_N, IN_WIDTH), signed stimulus over the full lane range.
NEURON_CONFIGS = [(4, 1, 6), (4, 3, 12), (5, 2, 10), (6, 2, 8), (8, 1, 8), (8, 3, 12), (10, 2, 6), (10, 3, 12)]
# Crossbar and STDP: (N_INPUTS, N_NEURONS, WIDTH, SHIFT_N)
SIZE_CONFIGS = [(2, 2, 6, 2), (3, 5, 6, 2), (4, 4, 8, 3), (6, 3, 5, 1), (8, 8, 6, 2)]
# STDP lanes: (N_INPUTS, N_NEURONS, WIDTH, SHIFT_N, LANES); includes sizes where N_NEURONS is not a multiple of LANES.
LANE_CONFIGS = [(4, 4, 6, 2, 2), (4, 4, 6, 2, 4), (3, 5, 6, 2, 2), (3, 6, 5, 1, 4), (8, 8, 6, 2, 2), (8, 8, 6, 2, 4)]
# v0.10: lane counts above 4 and sizes above 8x8 (incl. uneven splits and a non-square size).
BIG_CONFIGS = [(8, 8, 6, 2, 8), (12, 12, 6, 2, 1), (12, 12, 6, 2, 4), (12, 12, 6, 2, 8), (16, 16, 6, 2, 1),
               (16, 16, 6, 2, 8), (16, 16, 6, 2, 16), (10, 13, 6, 2, 8), (24, 24, 6, 2, 12), (32, 32, 6, 2, 16)]
# MK3: off-chip serial link. (DEPTH, HALF, gap_cycles between packets). gap_cycles shorter than one frame
# time overloads the FIFO on purpose, so the drops counter is exercised rather than assumed.
LINK_CONFIGS = [(4, 1, 40), (4, 1, 0), (8, 1, 0), (2, 2, 40), (4, 3, 40), (4, 2, 20), (16, 1, 40)]
# MK4: multi-chip chain. (N_CHIPS, N neurons per chip, forward_only table). forward_only=False addresses
# chips behind the sender on purpose, which the one-way chain must drop and count.
MULTICHIP_CONFIGS = [(2, 4, True), (3, 4, True), (3, 4, False), (4, 4, True), (3, 6, True)]
# AER router: (N_SRC, N_DST, spike probability); the high-rate ones overload the router on purpose so drops are exercised.
AER_CONFIGS = [(1, 1, 0.5), (4, 4, 0.15), (8, 8, 0.2), (8, 8, 0.9), (5, 12, 0.5), (16, 6, 0.3), (24, 32, 0.1)]


# v0.10 multi-tile tops. CHAIN: (n_tiles, n, lanes). NOC: (rows, cols, depth, p_inject, mode). MESH: (rows, cols, n, lanes, depth).
CHAIN_CONFIGS = [(2, 3, 1), (2, 4, 2), (3, 4, 1), (3, 6, 2), (4, 4, 4), (2, 8, 4), (3, 8, 1)]
NOC_CONFIGS = [(1, 1, 2, 0.5, "uniform"), (1, 4, 3, 0.6, "uniform"), (2, 2, 4, 0.3, "uniform"), (2, 2, 2, 0.9, "hotspot"),
               (3, 3, 2, 0.8, "hotspot"), (3, 3, 4, 0.5, "uniform"), (4, 4, 3, 0.6, "hotspot"), (2, 5, 2, 0.7, "hotspot")]
MESH_CONFIGS = [(1, 1, 4, 1, 2), (2, 2, 4, 1, 4), (2, 2, 4, 2, 2), (1, 4, 4, 1, 3), (3, 3, 6, 2, 3), (2, 3, 5, 4, 2)]


def prep_multi(kind: str, tmp: Path, cfg: tuple, seed: int) -> tuple[str, dict, dict]:
    """Write golden vectors for a multi-tile / mesh testbench into tmp. Returns (testbench name, -P params, vector info)."""
    import contextlib
    import io
    sg = _load_backend("snn_golden")
    noc = _load_backend("noc")
    link = _load_backend("link")
    mc = _load_backend("multichip")
    with contextlib.redirect_stdout(io.StringIO()):
        if kind == "multichip":                  # MK4: chips in a line
            n_chips, n, fwd = cfg
            info = mc.multichip_vectors(str(tmp), n_chips=n_chips, n=n, forward_only=fwd)
            return "multichip_chain_tb", {"N_CHIPS": n_chips, "N": n, "CYCLES": info["cycles"]}, info
        if kind == "link":                       # MK3: off-chip serial link
            depth, half, gap = cfg
            info = link.link_vectors(str(tmp), depth=depth, half=half, gap_cycles=gap, n=24, seed=seed)
            return "serial_link_tb", {"DEPTH": depth, "HALF": half, "N_CYCLES": info["cycles"],
                                      "N_EXP": len(info["accepted"])}, info
        if kind == "chain":
            nt, n, ln = cfg
            info = sg.chain_vectors(tmp, n_tiles=nt, n=n, lanes=ln, seed=seed)
            return "snn_chain_tb", {"N_TILES": nt, "N": n, "LANES": ln, "CYCLES": info["cycles"]}, info
        if kind == "noc":
            r, c, dp, p, mode = cfg
            info = noc.noc_vectors(tmp, rows=r, cols=c, depth=dp, cycles=150, p_inject=p, mode=mode, seed=seed)
            return "noc_mesh_tb", {"ROWS": r, "COLS": c, "DEPTH": dp, "CYCLES": info["cycles"]}, info
        r, c, n, ln, dp = cfg
        info = sg.mesh_vectors(tmp, rows=r, cols=c, n=n, lanes=ln, depth=dp, p_spike=0.5, seed=seed)
        return "snn_mesh_tb", {"ROWS": r, "COLS": c, "N": n, "LANES": ln, "DEPTH": dp, "CYCLES": info["cycles"]}, info


def _load_backend(name: str):
    import importlib
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return importlib.import_module(f"backend.core.{name}")


def _drain(ni: int, nn: int) -> int:
    """Cycles the testbench must keep running after the stimulus so every pending update is applied.

    MK9: each synapse can now hold up to MAX_EVENTS (7) events instead of one flag, so the pending work is
    up to 7x larger. The old 4*ni*nn+16 window drained the flags but not the counters, which showed up as
    the RTL's final weights lagging the golden model's - a testbench window, not a logic mismatch.
    """
    return (4 * ni * nn + 16) * 7


def sweep(seeds: list[int] | None = None, big: bool = False, only: list | None = None) -> dict:
    """Golden-vs-RTL over many parameter sets (not only WIDTH=6, SHIFT_N=2, 4x4). big=True adds BIG_CONFIGS
    (lanes above 4, sizes above 8x8; slower).

    `only` runs a SUBSET of BIG_CONFIGS (MK28). The full big sweep is twenty RTL simulations in one test,
    which meant a failure was unattributable and the whole thing never finished inside a tool timeout - so it
    was reported as "not re-run" for a dozen releases. One configuration per test fixes both.
    """
    if only:
        big = True
    info = tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "results": [], "message": "iverilog is not installed on this server."}
    seeds = seeds or [31, 32]
    lif, xb, st = _load("lif_fixed_point_golden"), _load("crossbar_golden"), _load("crossbar_stdp_golden")
    from backend.core import aer
    import contextlib
    import io
    results = []
    for seed in seeds:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for f in HDL.glob("*.v"):
                shutil.copy(f, tmp)
            quiet = contextlib.redirect_stdout(io.StringIO())
            for (w, sh, iw) in NEURON_CONFIGS:
                with quiet:
                    lif.generate_test_vectors(path_stub=str(tmp / "test_vectors"), n_cycles=64, width=w, shift_n=sh,
                                              seed=seed, in_width=iw, profile="signed")
                results.append({"seed": seed, "config": f"neuron W={w} N={sh} IN={iw}",
                                **_run(tmp, "lif_neuron_tb", {"WIDTH": w, "SHIFT_N": sh, "IN_WIDTH": iw})})
            for (ni, nn, w, sh) in SIZE_CONFIGS:
                with quiet:
                    xb.generate(n_inputs=ni, n_neurons=nn, width=w, shift_n=sh, steps=64, seed=seed, out_dir=str(tmp))
                results.append({"seed": seed, "config": f"crossbar {ni}x{nn} W={w} N={sh}",
                                **_run(tmp, "crossbar_tb", {"N_INPUTS": ni, "N_NEURONS": nn, "WIDTH": w, "SHIFT_N": sh})})
                dr = _drain(ni, nn)
                with quiet:
                    st.generate_test_vectors(n_inputs=ni, n_neurons=nn, width=w, shift_n=sh, steps=100, seed=seed,
                                             out_dir=str(tmp), drain=dr)
                results.append({"seed": seed, "config": f"stdp {ni}x{nn} W={w} N={sh}",
                                **_run(tmp, "crossbar_stdp_tb", {"N_INPUTS": ni, "N_NEURONS": nn, "WIDTH": w,
                                                                 "SHIFT_N": sh, "DRAIN": dr})})
            for (ni, nn, w, sh, ln) in LANE_CONFIGS:
                dr = _drain(ni, nn)
                with quiet:
                    st.generate_test_vectors(n_inputs=ni, n_neurons=nn, width=w, shift_n=sh, steps=100, seed=seed,
                                             out_dir=str(tmp), drain=dr, lanes=ln)
                results.append({"seed": seed, "config": f"stdp {ni}x{nn} W={w} N={sh} lanes={ln}",
                                **_run(tmp, "crossbar_stdp_tb", {"N_INPUTS": ni, "N_NEURONS": nn, "WIDTH": w,
                                                                 "SHIFT_N": sh, "DRAIN": dr, "LANES": ln})})
            if big:
                for (ni, nn, w, sh, ln) in (only or BIG_CONFIGS):
                    dr = _drain(ni, nn)
                    with quiet:
                        st.generate_test_vectors(n_inputs=ni, n_neurons=nn, width=w, shift_n=sh, steps=100, seed=seed,
                                                 out_dir=str(tmp), drain=dr, lanes=ln)
                    results.append({"seed": seed, "config": f"stdp {ni}x{nn} W={w} N={sh} lanes={ln} (large)",
                                    **_run(tmp, "crossbar_stdp_tb", {"N_INPUTS": ni, "N_NEURONS": nn, "WIDTH": w,
                                                                     "SHIFT_N": sh, "DRAIN": dr, "LANES": ln})})
            for (n_chips, n, fwd) in MULTICHIP_CONFIGS:
                tbn, pr, _ = prep_multi("multichip", tmp, (n_chips, n, fwd), seed)
                results.append({"seed": seed, "config": f"multichip {n_chips} chips N={n} forward_only={fwd}",
                                **_run(tmp, tbn, pr)})
            for (depth, half, gap) in LINK_CONFIGS:
                tbn, pr, _ = prep_multi("link", tmp, (depth, half, gap), seed)
                results.append({"seed": seed, "config": f"link depth={depth} half={half} gap={gap}",
                                **_run(tmp, tbn, pr)})
            for (ns, nd, p) in AER_CONFIGS:
                with quiet:
                    ainfo = aer.generate_test_vectors(n_src=ns, n_dst=nd, steps=120, p_spike=p, seed=seed, out_dir=str(tmp))
                results.append({"seed": seed, "config": f"aer {ns}->{nd} p={p}",
                                **_run(tmp, "aer_router_tb", {"N_SRC": ns, "N_DST": nd, "N_CYCLES": ainfo["cycles"]})})
            for kind, cfgs, label in (("chain", CHAIN_CONFIGS, "chain {} tiles N={} lanes={}"),
                                      ("noc", NOC_CONFIGS, "noc {}x{} depth={} p={} {}"),
                                      ("mesh", MESH_CONFIGS, "mesh {}x{} N={} lanes={} depth={}")):
                for cfg in cfgs:
                    tbn, pr, _ = prep_multi(kind, tmp, cfg, seed)
                    results.append({"seed": seed, "config": label.format(*cfg), **_run(tmp, tbn, pr)})
    ok = all(r["passed"] for r in results)
    return {**info, "status": "pass" if ok else "fail", "seeds": seeds, "results": results,
            "message": f"{sum(r['passed'] for r in results)}/{len(results)} configuration runs passed"}


# Each mutant breaks one line of RTL; the sweep must FAIL on it, otherwise the checks would be blind there.
MUTANTS = [
    {"name": "wrong decay shift", "file": "lif_neuron.v", "old": "v_ext >>> SHIFT_N;", "new": "v_ext >>> (SHIFT_N + 1);", "tb": "lif_neuron_tb"},
    {"name": "unsigned input extension", "file": "lif_neuron.v", "old": "win_ext    = weighted_in;", "new": "win_ext    = $unsigned(weighted_in);", "tb": "lif_neuron_tb"},
    # MK20 (PRD R9): four modules had no mutant at all, so nothing had shown that their testbenches could
    # fail. R9 says every testbench must be demonstrated capable of failing; these are the demonstrations.
    {"name": "crossbar: read the weight transposed", "file": "crossbar_core.v",
     "old": "? weights[weight_raddr_neuron[8*l +: 8]][weight_raddr_input[8*l +: 8]]",
     "new": "? weights[weight_raddr_input[8*l +: 8]][weight_raddr_neuron[8*l +: 8]]",
     "tb": "crossbar_tb"},
    {"name": "multi-chip chain: stop counting drops", "file": "multichip_chain.v",
     "old": "assign pkt_drops[k] = |adrops[15:0];",
     "new": "assign pkt_drops[k] = 1'b0;",
     "tb": "multichip_chain_tb"},
    {"name": "mesh: sever the south input of a router", "file": "noc_mesh.v",
     "old": "assign iv[5*I+1] = ov[5*(I-COLS)+3];",
     "new": "assign iv[5*I+1] = 1'b0;",
     "tb": "noc_mesh_tb"},
    {"name": "tile: drop the lane write addresses", "file": "snn_tile.v",
     "old": "we = s_we; wn = s_wn; wi = s_wi; wd = s_wd;",
     "new": "we = s_we; wn = {8*LANES{1'b0}}; wi = s_wi; wd = s_wd;",
     "tb": "snn_chain_tb"},
    {"name": "LTD adds instead of subtracts", "file": "stdp_update.v", "old": "new_weight = w_base - $signed({1'b0, ltd_mag});",
     "new": "new_weight = w_base + $signed({1'b0, ltd_mag});", "tb": "crossbar_stdp_tb"},
    {"name": "STDP lanes: lane 1 writes lane 0's address", "file": "stdp_update.v",
     "old": "weight_waddr_neuron[8*ln_i +: 8] <= s_n;", "new": "weight_waddr_neuron[8*ln_i +: 8] <= l_sel_n[7:0];", "tb": "crossbar_stdp_tb", "lanes": 2},
    {"name": "STDP lanes: every lane scans all neurons", "file": "stdp_update.v",
     "old": "for (sn = ln; sn < N_NEURONS; sn = sn + LANES)", "new": "for (sn = 0; sn < N_NEURONS; sn = sn + 1)", "tb": "crossbar_stdp_tb", "lanes": 2},
    {"name": "STDP lanes (8): lane 1 writes lane 0's address", "file": "stdp_update.v",
     "old": "weight_waddr_neuron[8*ln_i +: 8] <= s_n;", "new": "weight_waddr_neuron[8*ln_i +: 8] <= l_sel_n[7:0];", "tb": "crossbar_stdp_tb", "lanes": 8,
     "size": (8, 8)},
    {"name": "chain: router packet ignores valid", "file": "snn_chain.v", "old": "ov ? omask : {N{1'b0}}", "new": "omask",
     "tb": "snn_chain_tb", "multi": ("chain", (3, 4, 2))},
    {"name": "chain: router reads external spikes, not the tile", "file": "snn_chain.v", "old": ".spikes(post_all[k*N +: N])",
     "new": ".spikes(ext_spikes)", "tb": "snn_chain_tb", "multi": ("chain", (3, 4, 2))},
    {"name": "mesh: output arbiter pointer stuck at 0", "file": "noc_router.v", "old": "rr[q] <= (gnt[3*q +: 3] == 3'd4) ? 3'd0 : gnt[3*q +: 3] + 3'd1;",
     "new": "rr[q] <= 3'd0;", "tb": "noc_mesh_tb", "multi": ("noc", (3, 3, 2, 0.8, "hotspot"))},
    {"name": "mesh: flow control ignored (ready not checked)", "file": "noc_router.v", "old": "if (|req && !out_ready[o]) blk = 1'b1;",
     "new": "if (1'b0) blk = 1'b1;", "tb": "noc_mesh_tb", "multi": ("noc", (3, 3, 2, 0.8, "hotspot"))},
    {"name": "mesh: wrong Y direction in XY routing", "file": "noc_router.v", "old": "else if (hd_w[16*p + 8 +: 4]  > YPOS) want[3*p +: 3] = 3'd3;",
     "new": "else if (hd_w[16*p + 8 +: 4]  > YPOS) want[3*p +: 3] = 3'd1;", "tb": "noc_mesh_tb", "multi": ("noc", (2, 2, 4, 0.3, "uniform"))},
    {"name": "mesh: eject line decoded from wrong bits", "file": "snn_mesh.v", "old": "<< ej_data[16*i +: 8]", "new": "<< ej_data[16*i + 1 +: 7]",
     "tb": "snn_mesh_tb", "multi": ("mesh", (2, 2, 4, 1, 4))},
    {"name": "AER drop counter never counts", "file": "aer_router.v", "old": "drops <= drops + lost;", "new": "drops <= drops;", "tb": "aer_router_tb"},
    {"name": "AER arbiter always restarts at source 0", "file": "aer_router.v", "old": "rr       <= (sel + 1) % N_SRC;", "new": "rr       <= 8'd0;", "tb": "aer_router_tb"},
    # MK3: the off-chip link. Both mutants are silent on the wire - no error, no exception - so only the
    # testbench can catch them, which is exactly why they are here.
    {"name": "link: payload sent LSB first (bit order flipped)", "file": "serial_link.v",
     "old": "next_frame = {par, rev(head), 1'b1};", "new": "next_frame = {par, head, 1'b1};",
     "tb": "serial_link_tb", "multi": ("link", (4, 1, 40))},
    {"name": "link: transmit FIFO never frees a slot", "file": "serial_link.v",
     "old": "- ((fall_edge && !busy && (tx_cnt != 0)) ? 1'b1 : 1'b0);", "new": "- 1'b0;",
     "tb": "serial_link_tb", "multi": ("link", (4, 1, 40))},
    # MK4: multi-chip routing. Both are silent on the wire - every packet still arrives somewhere,
    # in order - so only the delivery counters can catch them.
    {"name": "chip router: ejects everything (destination ignored)", "file": "chip_router.v",
     "old": "wire mine    = (d_sel == MY_ID);", "new": "wire mine    = 1'b1;",
     "tb": "multichip_chain_tb", "multi": ("multichip", (3, 4, True))},
    {"name": "chip router: forwards packets addressed behind it", "file": "chip_router.v",
     "old": "wire fwd     = (d_sel > MY_ID) && (d_sel < N_CHIPS);", "new": "wire fwd     = (d_sel != MY_ID) && (d_sel < N_CHIPS);",
     "tb": "multichip_chain_tb", "multi": ("multichip", (3, 4, False))},
    # MK7: the serial-pad wrapper. Wired wrong, every port still moves packets - just not the right ones.
    {"name": "serial pads: every egress pad sends port 0's data", "file": "noc_router_serial.v",
     "old": ".in_data(r_out_data[16*p +: 16]), .in_ready(r_out_ready[p]),", "new": ".in_data(r_out_data[15:0]), .in_ready(r_out_ready[p]),",
     "tb": "noc_router_serial_tb"},
]


def mutation_check(seed: int = 31) -> dict:
    """Run the neuron / STDP testbench against deliberately broken RTL; every mutant must be caught."""
    info = tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "results": []}
    lif, st = _load("lif_fixed_point_golden"), _load("crossbar_stdp_golden")
    from backend.core import aer
    import contextlib
    import io
    out = []
    for m in MUTANTS:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for f in HDL.glob("*.v"):
                shutil.copy(f, tmp)
            text = (tmp / m["file"]).read_text()
            if m["old"] not in text:
                out.append({"mutant": m["name"], "caught": False, "detail": "mutation target not found"})
                continue
            (tmp / m["file"]).write_text(text.replace(m["old"], m["new"], 1))
            if "multi" in m:
                tbn, pr, _ = prep_multi(m["multi"][0], tmp, m["multi"][1], seed)
                r = _run(tmp, tbn, pr)
                out.append({"mutant": m["name"], "testbench": tbn, "caught": not r["passed"], "detail": r["detail"]})
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                lif.generate_test_vectors(path_stub=str(tmp / "test_vectors"), seed=seed, profile="signed")
                ni, nn = m.get("size", (4, 4))
                st.generate_test_vectors(n_inputs=ni, n_neurons=nn, seed=seed, out_dir=str(tmp), steps=200, p_spike=0.3,
                                         lanes=m.get("lanes", 1), drain=_drain(ni, nn) if "size" in m else 64)
                aer.generate_test_vectors(n_src=8, n_dst=8, steps=120, p_spike=0.5, seed=seed, out_dir=str(tmp))
            pr = {"LANES": m["lanes"]} if m.get("lanes", 1) > 1 else None
            if "size" in m:
                pr = {**(pr or {}), "N_INPUTS": m["size"][0], "N_NEURONS": m["size"][1], "DRAIN": _drain(*m["size"])}
            r = _run(tmp, m["tb"], pr)
            out.append({"mutant": m["name"], "testbench": m["tb"], "caught": not r["passed"], "detail": r["detail"]})
    return {**info, "status": "pass" if all(o["caught"] for o in out) else "fail", "results": out,
            "message": f"{sum(o['caught'] for o in out)}/{len(out)} mutants caught"}
