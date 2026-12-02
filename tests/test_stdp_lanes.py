"""STDP lanes (docs/V09_PLAN.md): LANES=1 is unchanged, isolated events stay exact at any lane count, and
more lanes bring the engine closer to the ideal model under load."""
import random
import shutil
import tempfile
from pathlib import Path

import pytest

import python.crossbar_stdp_golden as golden
from backend.core import rtl_verify
from backend.core.crossbar_sim import Crossbar
from backend.core.stdp import StdpCrossbar


def _final(ni, nn, lanes, seed, p=0.25, steps=150):
    rng = random.Random(seed)
    w0 = [r[:] for r in Crossbar(ni, nn, 6, 2, seed=seed).weights]
    hw = golden.HwTimingStdpCrossbar(ni, nn, 6, 2, w0, lanes=lanes)
    for _ in range(steps):
        hw.step([1 if rng.random() < p else 0 for _ in range(ni)])
    for _ in range(8 * ni * nn):
        hw.step([0] * ni)
    return hw.cb.weights


def test_lanes_one_equals_default_model():
    for seed in range(1, 6):
        w0 = [r[:] for r in Crossbar(4, 4, 6, 2, seed=seed).weights]
        a = golden.HwTimingStdpCrossbar(4, 4, 6, 2, w0)
        b = golden.HwTimingStdpCrossbar(4, 4, 6, 2, w0, lanes=1)
        rng = random.Random(seed)
        for _ in range(120):
            s = [1 if rng.random() < 0.3 else 0 for _ in range(4)]
            assert a.step(s) == b.step(s)
        assert a.cb.weights == b.cb.weights


def test_isolated_events_exact_for_every_lane_count():
    """Isolated events never overlap, so lanes cannot matter: result equals the ideal model for lanes 1, 2, 4."""
    for lanes in (1, 2, 4):
        for seed in range(1, 9):
            rng = random.Random(seed)
            ni = nn = 4
            w0 = [r[:] for r in Crossbar(ni, nn, 6, 2, seed=seed).weights]
            ideal = StdpCrossbar(ni, nn, [r[:] for r in w0])
            hw = golden.HwTimingStdpCrossbar(ni, nn, 6, 2, [r[:] for r in w0], lanes=lanes)
            pre, post = [], []
            for _ in range(30):
                k = rng.randint(1, 9) * rng.choice([-1, 1])
                span = abs(k) + 1
                gp, gq = [[0] * ni for _ in range(span)], [[0] * nn for _ in range(span)]
                pt, qt = (0, k) if k > 0 else (-k, 0)
                gp[pt][rng.randrange(ni)] = 1
                gq[qt][rng.randrange(nn)] = 1
                pre += gp + [[0] * ni] * 24
                post += gq + [[0] * nn] * 24
            for a, b in zip(pre, post):
                ideal.update(a, b)
            script = iter(post + [[0] * nn] * 400)
            hw.cb.step = lambda _p: list(next(script))
            for a in pre:
                hw.step(a)
            for _ in range(100):
                hw.step([0] * ni)
            assert hw.cb.weights == ideal.weights, (lanes, seed)


def test_more_lanes_move_closer_to_ideal_under_load():
    from tools.stdp_load_study import run, dist
    gap = {1: 0, 4: 0}
    for seed in (1, 2, 3):
        wi, _ = run(8, 8, 0.05, seed)
        for lanes in gap:
            wh, _ = run(8, 8, 0.05, seed, lanes)
            gap[lanes] += dist(wh, wi)
    assert gap[4] < gap[1]


def test_invalid_lane_count():
    with pytest.raises(ValueError):
        golden.HwTimingStdpCrossbar(4, 4, 6, 2, [[0] * 4 for _ in range(4)], lanes=0)


@pytest.mark.skipif(shutil.which("iverilog") is None, reason="iverilog not installed")
def test_rtl_lanes_match_golden_including_uneven_split():
    st = rtl_verify._load("crossbar_stdp_golden")
    import contextlib
    import io
    for (ni, nn, w, sh, ln) in [(4, 4, 6, 2, 2), (3, 5, 6, 2, 2), (3, 6, 5, 1, 4), (8, 8, 6, 2, 4)]:
        for seed in (51, 52):
            with tempfile.TemporaryDirectory() as d:
                tmp = Path(d)
                for f in rtl_verify.HDL.glob("*.v"):
                    shutil.copy(f, tmp)
                dr = rtl_verify._drain(ni, nn)
                with contextlib.redirect_stdout(io.StringIO()):
                    st.generate_test_vectors(n_inputs=ni, n_neurons=nn, width=w, shift_n=sh, steps=100, seed=seed,
                                             out_dir=str(tmp), drain=dr, lanes=ln)
                r = rtl_verify._run(tmp, "crossbar_stdp_tb", {"N_INPUTS": ni, "N_NEURONS": nn, "WIDTH": w,
                                                              "SHIFT_N": sh, "DRAIN": dr, "LANES": ln})
                assert r["passed"], (ni, nn, ln, seed, r["detail"])
