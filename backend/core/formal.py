"""
backend/core/formal.py

Formal checks with Yosys only (no SymbiYosys, no external solver): temporal induction
(`sat -tempinduct -prove-asserts`) on the assertion wrappers in hdl/formal/. Every property is also run
against a deliberately broken copy of the RTL (a mutant) and must produce a counterexample, so a
proof cannot be vacuous because of a wrapper mistake.

What a pass means: the stated properties hold for ALL reachable states and ALL inputs of the small
configuration checked (unbounded, by induction). What it does not mean: full functional correctness,
other configurations, or anything about the properties not written.
"""
from __future__ import annotations
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
HDL = ROOT / "hdl"
TIMEOUT_S = 120

PROPERTIES = {
    "lif_equivalence": {
        "rtl": "lif_neuron.v", "wrapper": "formal/lif_formal.v", "top": "lif_formal",
        "claim": "lif_neuron (W=4, N=2, IN=6) equals an integer-arithmetic specification in every reachable state "
                 "for every input; a spike always comes with a reset membrane",
        "mutants": [
            {"name": "decay shift off by one", "old": "v_ext >>> SHIFT_N;", "new": "v_ext >>> (SHIFT_N + 1);"},
            {"name": "unsigned input extension", "old": "win_ext    = weighted_in;", "new": "win_ext    = $unsigned(weighted_in);"},
        ],
    },
    "stdp_weight_bounds": {
        "rtl": "stdp_update.v", "wrapper": "formal/stdp_formal.v", "top": "stdp_formal",
        "claim": "stdp_update (2x2) never writes a weight outside -7..7, never writes outside the array, and "
                 "never writes right after reset, for any spike inputs and any weight read data",
        "mutants": [
            {"name": "upper clamp removed", "old": "if (new_weight > WEIGHT_MAX) new_weight = WEIGHT_MAX;", "new": ""},
            {"name": "lower clamp removed", "old": "if (new_weight < WEIGHT_MIN) new_weight = WEIGHT_MIN;", "new": ""},
        ],
    },
}


def tool_info() -> dict:
    exe = shutil.which("yosys")
    if not exe:
        return {"available": False, "tool": "yosys", "version": None}
    out = subprocess.run([exe, "-V"], capture_output=True, text=True).stdout
    m = re.search(r"Yosys ([\d.+]+)", out)
    return {"available": True, "tool": "yosys", "version": m.group(1) if m else "unknown"}


def _prove(workdir: Path, rtl: str, wrapper: str, top: str) -> dict:
    script = (f"read_verilog -formal {rtl} {wrapper}; prep -top {top}; flatten; memory_map; async2sync; dffunmap; "
              f"opt -fast; sat -tempinduct -prove-asserts -set-init-zero -maxsteps 40 -verify")
    try:
        r = subprocess.run(["yosys", "-p", script], cwd=workdir, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "detail": f"no result within {TIMEOUT_S} s"}
    out = r.stdout + r.stderr
    if "Induction step proven: SUCCESS" in out:
        m = re.findall(r"induction length (\d+)", out)
        return {"status": "proven", "induction_length": int(m[-1]) if m else None}
    if re.search(r"(failed|FAIL|counterexample|Temporal induction failed)", out, re.I) and "ERROR: Failed to import" not in out:
        return {"status": "counterexample", "detail": [l for l in out.splitlines() if re.search(r"fail|FAIL", l)][:2]}
    return {"status": "error", "detail": out[-300:]}


def run_all() -> dict:
    info = tool_info()
    if not info["available"]:
        return {**info, "status": "unavailable", "results": [], "message": "yosys is not installed on this server."}
    results = []
    for name, p in PROPERTIES.items():
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            shutil.copytree(HDL, tmp / "hdl")
            work = tmp / "hdl"
            base = _prove(work, p["rtl"], p["wrapper"], p["top"])
            mutants = []
            for m in p["mutants"]:
                text = (work / p["rtl"]).read_text()
                if m["old"] not in text:
                    mutants.append({"mutant": m["name"], "caught": False, "detail": "mutation target not found"})
                    continue
                with tempfile.TemporaryDirectory() as d2:
                    w2 = Path(d2) / "hdl"
                    shutil.copytree(HDL, w2)
                    (w2 / p["rtl"]).write_text((w2 / p["rtl"]).read_text().replace(m["old"], m["new"], 1))
                    r = _prove(w2, p["rtl"], p["wrapper"], p["top"])
                mutants.append({"mutant": m["name"], "caught": r["status"] == "counterexample"})
            ok = base["status"] == "proven" and all(x["caught"] for x in mutants)
            results.append({"property": name, "claim": p["claim"], **base, "mutants": mutants, "ok": ok})
    ok = all(r["ok"] for r in results)
    return {**info, "status": "pass" if ok else "fail", "results": results,
            "message": f"{sum(r['ok'] for r in results)}/{len(results)} properties proven by induction, "
                       f"every mutant caught" if ok else "a property failed or a mutant was not caught",
            "verification": "formal"}
