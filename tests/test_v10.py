"""v0.10: chain / mesh / NoC / power / large sweeps (docs/V10_PLAN.md)."""
import shutil
import pytest

from backend.core import aer, noc, power, rtl_verify as rv
from backend.core import synth as _synth

HAVE_IVERILOG = bool(shutil.which("iverilog"))
needs_sim = pytest.mark.skipif(not HAVE_IVERILOG, reason="iverilog not installed")


# ---------------------------------------------------------------- router flow control (Python only)
def test_router_out_ready_holds_and_counts_merges():
    r = aer.AerRouter(4, 4)
    r.table = [1, 2, 4, 8]
    r.step([1, 0, 0, 0], out_ready=0)
    assert r.out_valid == 0 and r.pend[0] == 1
    r.step([1, 0, 0, 0], out_ready=0)             # second spike on a still-pending source merges
    assert r.drops == 1 and r.pend[0] == 1
    r.step([0, 0, 0, 0], out_ready=1)
    assert r.out_valid == 1 and r.out_src == 0 and r.out_mask == 1 and r.pend[0] == 0


# ---------------------------------------------------------------- NoC properties (Python model)
@pytest.mark.parametrize("rows,cols,depth,p,mode,seed", [(2, 2, 2, 0.5, "uniform", 1), (3, 3, 2, 0.9, "hotspot", 2),
                                                          (1, 5, 2, 0.8, "uniform", 3), (4, 4, 3, 0.9, "hotspot", 4)])
def test_noc_lossless_in_order_drains(rows, cols, depth, p, mode, seed):
    res = noc.run_traffic(rows, cols, depth, cycles=40, p_inject=p, mode=mode, seed=seed)
    props = noc.check_properties(res)
    assert {k: props[k] for k in ("lost", "duplicated", "misdelivered", "in_order", "drained", "overflows")} == \
        {"lost": 0, "duplicated": 0, "misdelivered": 0, "in_order": True, "drained": True, "overflows": 0}, props
    assert props["checked"] == res["injected"]        # MK2: every packet is checked, not a 255-tag window


def test_noc_back_pressure_actually_happens_under_hotspot():
    res = noc.run_traffic(3, 3, 2, cycles=60, p_inject=0.9, mode="hotspot", seed=2)
    assert res["stalls"] > 0 and res["overflows"] == 0


def test_noc_rejects_bad_sizes():
    with pytest.raises(ValueError):
        noc.Noc(2, 2, depth=1)
    with pytest.raises(ValueError):
        noc.Noc(0, 2)


# ---------------------------------------------------------------- RTL vs golden
@needs_sim
@pytest.mark.slow
def test_multi_tile_sweep_all_pass():
    res = rv.sweep([31], big=False)
    bad = [(r["config"], r["detail"]) for r in res["results"] if not r["passed"]]
    assert not bad, bad
    kinds = [r["config"].split()[0] for r in res["results"]]
    assert kinds.count("chain") == len(rv.CHAIN_CONFIGS) and kinds.count("noc") == len(rv.NOC_CONFIGS) and kinds.count("mesh") == len(rv.MESH_CONFIGS)


@needs_sim
@pytest.mark.slow
@pytest.mark.parametrize("cfg", rv.BIG_CONFIGS, ids=lambda c: f"{c[0]}x{c[1]}-lanes{c[4]}")
def test_big_config_matches_golden(cfg):
    """One configuration per test (MK28).

    This used to be a single test running all ten BIG_CONFIGS over two seeds - twenty RTL simulations. A
    failure in any of them was unattributable, and the whole thing never finished inside a tool timeout, so
    the 32x32/16-lane configuration was reported as "not re-run" for a dozen releases. Run alone it takes
    about 195 s and PASSES; it was never broken, only unverifiable.
    """
    res = rv.sweep([31, 32], only=[cfg])
    big = [r for r in res["results"] if "(large)" in r["config"]]
    assert len(big) == 2, big                       # one config, two seeds
    assert all(r["passed"] for r in big), [(r["config"], r["detail"]) for r in big if not r["passed"]]


@needs_sim
@pytest.mark.slow
def test_big_configs_are_not_trivial():
    """The large runs must actually spike and change weights, otherwise 'match' would mean nothing."""
    import random
    st = rv._load("crossbar_stdp_golden")
    from backend.core.crossbar_sim import Crossbar
    n, lanes = 32, 16
    cb = Crossbar(n_inputs=n, n_neurons=n, width=6, shift_n=2, seed=31)
    init = [[max(-8, min(7, w)) for w in r] for r in cb.weights]
    h = st.HwTimingStdpCrossbar(n, n, 6, 2, [r[:] for r in init], lanes=lanes)
    rng = random.Random(31)
    res = h.run([[1 if rng.random() < 0.25 else 0 for _ in range(n)] for _ in range(100)])
    assert sum(map(sum, res["spike_history"])) > 100
    assert init != h.cb.weights


@needs_sim
@pytest.mark.slow
def test_all_mutants_caught_including_v10():
    res = rv.mutation_check()
    assert res["status"] == "pass", res
    names = [o["mutant"] for o in res["results"]]
    assert len(names) >= 14 and any(x.startswith("chain") for x in names) and any(x.startswith("mesh") for x in names)


@needs_sim
def test_mesh_backpressure_reaches_the_injector_in_rtl_vectors():
    import tempfile
    from pathlib import Path
    from backend.core import snn_golden
    with tempfile.TemporaryDirectory() as d:
        info = snn_golden.mesh_vectors(Path(d), rows=3, cols=3, n=6, lanes=2, depth=2, p_spike=0.5, seed=71)
    assert info["noc_stalls"] > 0 and info["overflows"] == 0 and info["injector_drops"] > 0


# ---------------------------------------------------------------- power
VCD = """$timescale 1ps $end
$scope module tb $end
$scope module cb $end
$var wire 1 ! clk $end
$var wire 1 " a $end
$var wire 4 # v [3:0] $end
$var wire 1 $ ign $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
0"
b0000 #
0$
#100
1"
b0011 #
#200
0"
b0010 #
1$
#300
1"
bx #
"""


def test_vcd_counter_known_toggles():
    cls = lambda path, name: None if name in ("clk", "ign") else "g"
    out = power.count_vcd(VCD, t0_ps=0, classify=cls, skip_scopes=1)
    # a: 0->1, 1->0, 0->1 = 3 ; v: 0000->0011 (2 bits), 0011->0010 (1 bit), 0010->x (not counted) = 3
    assert out["groups"] == {"g": 6}
    assert out["bits"]["g"] == 5
    late = power.count_vcd(VCD, t0_ps=150, classify=cls, skip_scopes=1)
    assert late["groups"] == {"g": 3}          # a: 1->0, 0->1 ; v: 0011->0010 = 3 after t=150


def test_energy_formula():
    assert power._energy_pj(1000, 5.0, 1.0) == pytest.approx(2.5)     # 1000 * 0.5 * 5fF * 1V^2 = 2.5 pJ


@needs_sim
def test_power_repeatable_scales_and_idle_is_zero():
    a = power.measure("stdp", 4, 1, 0.25, steps=100)
    b = power.measure("stdp", 4, 1, 0.25, steps=100)
    assert a["status"] == "ok" and a["label"] == "heuristic"
    assert a["transitions"] == b["transitions"] > 0
    c = power.measure("stdp", 4, 1, 0.25, steps=100, c_bit_ff=10.0)
    assert c["transitions"] == a["transitions"] and c["energy_pj"] == pytest.approx(2 * a["energy_pj"], rel=1e-3)
    idle = power.measure("stdp", 4, 1, 0.0, steps=100)
    assert idle["transitions"] == 0
    low = power.measure("stdp", 4, 1, 0.05, steps=100)
    assert 0 < low["transitions"] < a["transitions"]


@needs_sim
def test_power_mesh_splits_noc_from_tiles():
    r = power.measure("mesh", 4, 1, 0.3, steps=60, rows=2, cols=2)
    assert r["status"] == "ok" and {"NoC routers", "AER injectors", "STDP engines", "crossbars + neurons"} <= set(r["groups"])
    assert all(v["transitions"] > 0 for v in r["groups"].values())


# ---------------------------------------------------------------- synthesis / place-and-route of the new designs


@pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")
def test_noc_router_and_tile_synthesise_in_reasonable_time():
    """The first noc_router timed out in Yosys (modulo/multiply on variables); keep it synthesisable."""
    import time
    t = time.time()
    r = _synth.synthesise("noc_router", "ice40", {"DEPTH": 4})
    assert r["status"] == "ok" and r["luts"] > 100 and time.time() - t < 60, r
    r = _synth.synthesise("snn_tile", "ice40", {"N_INPUTS": 4, "N_NEURONS": 4, "LANES": 1})
    assert r["status"] == "ok" and r["luts"] > 100, r


@pytest.mark.skipif(not (shutil.which("yosys") and shutil.which("nextpnr-ice40")), reason="yosys or nextpnr-ice40 not installed")
def test_snn_tile_places_on_hx8k():
    r = _synth.place_and_route("snn_tile", {"N_INPUTS": 4, "N_NEURONS": 4, "LANES": 1}, 50.0, 1)
    assert r["status"] == "ok" and r["fmax_mhz"] > 10 and r["logic_cells"] < r["device_logic_cells"], r
