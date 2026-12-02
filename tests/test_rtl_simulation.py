"""Runs the real Verilog testbenches under Icarus Verilog (skipped if absent).
Added after the first real simulator run found bugs that pure-Python
emulation had missed (see docs/AUDIT_LOG.md, Phase 4a)."""
import shutil
import subprocess
import pathlib
import pytest
from backend.core import rtl_verify

HDL = pathlib.Path(__file__).resolve().parent.parent / "hdl"
CASES = {
    "lif_neuron_tb": ["lif_neuron.v", "lif_neuron_tb.v"],
    "crossbar_tb": ["lif_neuron.v", "crossbar_core.v", "crossbar_tb.v"],
    "crossbar_stdp_tb": ["lif_neuron.v", "crossbar_core.v", "stdp_update.v", "crossbar_stdp_tb.v"],
    "stdp_reset_tb": ["stdp_update.v", "stdp_reset_tb.v"],
}

@pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")
@pytest.mark.parametrize("name", CASES)
def test_testbench_passes(name, tmp_path):
    out = tmp_path / "sim"
    subprocess.run(["iverilog", "-o", str(out), *CASES[name]], cwd=HDL, check=True)
    res = subprocess.run(["vvp", str(out)], cwd=HDL, capture_output=True, text=True, check=True)
    assert "PASS" in res.stdout and "FAIL" not in res.stdout and "MISMATCH" not in res.stdout


@pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")
@pytest.mark.slow
def test_multi_seed_golden_vs_rtl_sweep():
    """V3: golden vs RTL across a fixed set of seeds (all three testbenches)."""
    import sys
    sys.path.insert(0, str(HDL.parent))
    from backend.core.rtl_verify import verify
    res = verify(seeds=list(range(1, 11)))
    bad = [r for r in res["results"] if not r["passed"]]
    assert not bad, bad[:3]


@pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_stdp_under_heavy_load(seed, tmp_path):
    """Stress the scanner: ~90% input spike density keeps a large backlog of
    pending flags, exercising priority order and merge-on-pending."""
    import sys
    import contextlib
    import io
    sys.path.insert(0, str(HDL.parent))
    import importlib.util
    spec = importlib.util.spec_from_file_location("crossbar_stdp_golden", HDL.parent / "python" / "crossbar_stdp_golden.py")
    mod = importlib.util.module_from_spec(spec); sys.modules["crossbar_stdp_golden"] = mod; spec.loader.exec_module(mod)
    for f in HDL.glob("*.v"):
        shutil.copy(f, tmp_path)
    with contextlib.redirect_stdout(io.StringIO()):
        mod.generate_test_vectors(seed=seed, out_dir=str(tmp_path), p_spike=0.9)
    out = tmp_path / "sim"
    subprocess.run(["iverilog", "-o", str(out), *CASES["crossbar_stdp_tb"]], cwd=tmp_path, check=True)
    res = subprocess.run(["vvp", str(out)], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert "PASS" in res.stdout and "MISMATCH" not in res.stdout, res.stdout[-400:]


# ---- configuration sweep (v0.8): widths, shifts and crossbar sizes beyond the default
@pytest.mark.skipif(not shutil.which("iverilog"), reason="iverilog not installed")
@pytest.mark.slow
def test_config_sweep_all_pass():
    res = rtl_verify.sweep([31, 32])
    bad = [(r["config"], r["detail"]) for r in res["results"] if not r["passed"]]
    assert not bad, bad
    assert len(res["results"]) == 2 * (len(rtl_verify.NEURON_CONFIGS) + 2 * len(rtl_verify.SIZE_CONFIGS) + len(rtl_verify.LANE_CONFIGS)
                                       + len(rtl_verify.LINK_CONFIGS) + len(rtl_verify.MULTICHIP_CONFIGS)
                                       + len(rtl_verify.AER_CONFIGS)
                                       + len(rtl_verify.CHAIN_CONFIGS) + len(rtl_verify.NOC_CONFIGS) + len(rtl_verify.MESH_CONFIGS))


@pytest.mark.skipif(not shutil.which("iverilog"), reason="iverilog not installed")
@pytest.mark.slow
def test_mutants_are_caught():
    res = rtl_verify.mutation_check()
    assert res["status"] == "pass", res
    # Caught by a data check, not by a compile error or a missing mutation target. The neuron/crossbar
    # testbenches report "mismatches"; the link testbench reports its own "N checks failed".
    assert all(any(k in o["detail"] for k in ("mismatched", "mismatches", "checks failed"))
               for o in res["results"]), res
