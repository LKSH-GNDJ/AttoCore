"""Exact-timing property of the v0.5 STDP engine: with sparse events (no backlog,
no merging) and weight clamping out of the picture, the hardware-timing model
produces EXACTLY the same weights as the ideal immediate-update model when both
are driven by identical pre/post spike streams. This is what "stamp each event
with its spike time" buys; remaining differences at high event rates come from
merging and service order, which are documented, not from timing error."""
import random
import python.crossbar_stdp_golden as golden
from backend.core.crossbar_sim import Crossbar
from backend.core.stdp import StdpCrossbar


def _compare(seed, ni=4, nn=4, groups=40, gap=24):
    """Isolated event groups: each group is a pre spike and a post spike k cycles
    apart (either order, k in 1..9 so some fall outside the window), followed by
    `gap` silent cycles so the scanner fully drains and nothing merges."""
    rng = random.Random(seed)
    pre, post = [], []
    for _ in range(groups):
        k = rng.randint(1, 9) * rng.choice([-1, 1])
        span = abs(k) + 1
        gp = [[0] * ni for _ in range(span)]
        gq = [[0] * nn for _ in range(span)]
        i, n = rng.randrange(ni), rng.randrange(nn)
        pre_t, post_t = (0, k) if k > 0 else (-k, 0)
        gp[pre_t][i] = 1
        gq[post_t][n] = 1
        pre += gp + [[0] * ni] * gap
        post += gq + [[0] * nn] * gap
    w0 = [r[:] for r in Crossbar(ni, nn, 6, 2, seed=seed).weights]
    ideal = StdpCrossbar(ni, nn, w0)
    for a, b in zip(pre, post):
        ideal.update(a, b)
    hw = golden.HwTimingStdpCrossbar(ni, nn, 6, 2, w0)
    script = iter(post + [[0] * nn] * 400)
    hw.cb.step = lambda _pre: list(next(script))   # same scripted post spikes
    for a in pre:
        hw.step(a)
    for _ in range(100):
        hw.step([0] * ni)
    return ideal.weights, hw.cb.weights, w0


def test_isolated_events_match_ideal_model_exactly():
    changed = 0
    for seed in range(1, 21):
        a, b, w0 = _compare(seed)
        assert a == b, f"seed {seed}: hardware-timing model deviates from the ideal model for isolated events"
        changed += a != w0
    assert changed >= 15, "scenario must actually exercise weight updates"
