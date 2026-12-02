"""Under-load study for the STDP engine (docs/V09_PLAN.md, acceptance item 4).

The same scripted pre and post spike streams are fed to the ideal immediate-update model and to the
hardware-timing model with LANES = 1, 2, 4. Reports total weight change and the distance of the final
weights from the ideal model's. Golden models only; RTL equals the hardware-timing model by the sweep.
Run:  python tools/stdp_load_study.py
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import python.crossbar_stdp_golden as golden          # noqa: E402
from backend.core.stdp import StdpCrossbar              # noqa: E402

SCENARIOS = [(4, 4, 0.02), (4, 4, 0.15), (8, 8, 0.05), (16, 16, 0.10)]
LANES = [1, 2, 4]
SEEDS = [1, 2, 3, 4, 5]
STEPS = 600


def run(ni, nn, p, seed, lanes=None):
    rng = random.Random(seed)
    pre = [[1 if rng.random() < p else 0 for _ in range(ni)] for _ in range(STEPS)]
    post = [[1 if rng.random() < p else 0 for _ in range(nn)] for _ in range(STEPS)]
    w0 = [[0] * ni for _ in range(nn)]
    if lanes is None:
        m = StdpCrossbar(ni, nn, [r[:] for r in w0])
        for a, b in zip(pre, post):
            m.update(a, b)
        return m.weights, w0
    hw = golden.HwTimingStdpCrossbar(ni, nn, 6, 2, [r[:] for r in w0], lanes=lanes)
    script = iter(post + [[0] * nn] * 4000)
    hw.cb.step = lambda _pre: list(next(script))
    for a in pre:
        hw.step(a)
    for _ in range(8 * ni * nn + 64):          # drain fully, so only merging (not backlog at the end) is measured
        hw.step([0] * ni)
    return hw.cb.weights, w0


def total(w, w0):
    return sum(abs(a - b) for r, r0 in zip(w, w0) for a, b in zip(r, r0))


def dist(w, v):
    return sum(abs(a - b) for r, r0 in zip(w, v) for a, b in zip(r, r0))


def main():
    print(f"{STEPS} cycles, mean over seeds {SEEDS}; spike probability per line per cycle = p; weights start at 0")
    print(f"{'size':>6} {'p':>5} | {'ideal':>7} | " + " | ".join(f"lanes={l}: dw / dist" for l in LANES))
    for ni, nn, p in SCENARIOS:
        ideal_dw, rows = 0, {l: [0, 0] for l in LANES}
        for s in SEEDS:
            wi, w0 = run(ni, nn, p, s)
            ideal_dw += total(wi, w0)
            for l in LANES:
                wh, _ = run(ni, nn, p, s, l)
                rows[l][0] += total(wh, w0)
                rows[l][1] += dist(wh, wi)
        n = len(SEEDS)
        print(f"{ni}x{nn:<3} {p:5.2f} | {ideal_dw/n:7.0f} | " + " | ".join(f"{rows[l][0]/n:8.0f} / {rows[l][1]/n:6.0f}" for l in LANES))


if __name__ == "__main__":
    main()
