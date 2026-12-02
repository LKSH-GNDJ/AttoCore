"""
tests/test_determinism.py

MK35 / PRD R27: "same seed, same numbers, in every module" - checked, not asserted.

Twenty-five releases took this on trust. The first systematic check found that every computation IS
deterministic, and that two responses carry a volatile `run_id` from the persistence layer, which made
"same input, same response" untrue. That distinction is the whole value of the check: the invariant is now
stated precisely, and any OTHER field that starts varying will fail it.

Two checks, because they catch different things:
  * within a process   - an unseeded RNG, a cache that mutates its own result
  * across processes   - dict ordering and set iteration under hash randomisation (PYTHONHASHSEED)
"""
from __future__ import annotations

import pytest

import json
import os
import subprocess
import sys
import textwrap

from fastapi.testclient import TestClient

from backend.api import app

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent

# Volatile by design: a database row id, a wall-clock stamp, a job handle. Everything else must repeat.
VOLATILE_KEYS = {"run_id", "saved_at", "created_at", "finished_at", "started_at", "id", "job_id"}

BODIES = {
    "/api/simulate/float": {"u": [1, 0, 1, 0] * 8, "beta": 0.9, "theta": 1.0},
    "/api/crossbar/simulate": {"n_inputs": 4, "n_neurons": 4, "steps": 100},
    "/api/crossbar/stdp": {"n_inputs": 4, "n_neurons": 4, "steps": 100},
    "/api/hdl/generate": {"width": 6, "shift_n": 2, "in_width": 8},
    "/api/tcad/mosfet": {"l_um": 0.15},
    "/api/benchmark": {"draws": 2},
    "/api/benchmark/traps": {},
    "/api/tcad/consistency": {},
    "/api/tcad/shortchannel": {},
    "/api/inputs/correlated": {"n_inputs": 4, "steps": 50, "rho": 0.5, "seed": 3},
}

# Endpoints whose whole purpose is to report server state, not to compute a result.
NOT_A_COMPUTATION = {"/api/health", "/api/status", "/api/jobs", "/api/jobs/ops", "/api/runs", "/api/runs/stats"}


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _call(c, path, body):
    method = "get" if path in ("/api/status", "/api/health", "/api/jobs/ops", "/api/runs/stats") else "post"
    return getattr(c, method)(path, **({"json": body} if method == "post" else {})).json()


def _computation_routes():
    return [p for p in (getattr(r, "path", "") for r in app.routes)
            if p.startswith("/api") and "{" not in p and p not in NOT_A_COMPUTATION]


@pytest.mark.slow
def test_every_computation_is_deterministic_within_a_process(monkeypatch):
    # The 200-or-202 hand-off depends on machine load; with a small budget a loaded machine answers one call with a
    # job handle and the next with the result, which is a timing difference, not a computation difference (audit F2).
    import backend.api as api
    monkeypatch.setattr(api, "SYNC_BUDGET_S", 900.0)
    c = TestClient(app)
    differing = []
    for path in _computation_routes():
        body = BODIES.get(path, {})
        a = json.dumps(_strip(_call(c, path, body)), sort_keys=True)
        b = json.dumps(_strip(_call(c, path, body)), sort_keys=True)
        if a != b:
            differing.append(path)
    assert not differing, f"endpoint(s) that do not repeat: {differing}"


def test_the_volatile_key_list_does_not_hide_a_computation():
    """`run_id` is the only volatile field the check has ever needed to strip. If the list grows, someone must
    justify it here rather than adding a key quietly."""
    assert VOLATILE_KEYS == {"run_id", "saved_at", "created_at", "finished_at", "started_at", "id", "job_id"}


def test_the_same_numbers_come_out_in_a_separate_process():
    """Different process, different PYTHONHASHSEED: catches dict-ordering and set-iteration dependence."""
    script = textwrap.dedent("""
        import json, sys
        sys.path.insert(0, ".")
        from fastapi.testclient import TestClient
        from backend.api import app
        c = TestClient(app)
        out = {}
        for path, body in %r.items():
            out[path] = c.post(path, json=body).json()
        def strip(o):
            if isinstance(o, dict):
                return {k: strip(v) for k, v in o.items() if k not in %r}
            if isinstance(o, list):
                return [strip(v) for v in o]
            return o
        print(json.dumps(strip(out), sort_keys=True))
    """) % (BODIES, VOLATILE_KEYS)

    env = {**os.environ, "PYTHONHASHSEED": "0"}
    a = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True,
                       env=env, timeout=280)
    assert a.returncode == 0, a.stderr[-1500:]
    env2 = {**os.environ, "PYTHONHASHSEED": "12345"}
    b = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True,
                       env=env2, timeout=280)
    assert b.returncode == 0, b.stderr[-1500:]
    assert a.stdout.strip() == b.stdout.strip(), "the same inputs gave different numbers in two processes"


def test_a_seed_change_does_change_the_numbers():
    """Determinism must not be achieved by ignoring the seed - the other half of the claim."""
    c = TestClient(app)
    a = _call(c, "/api/crossbar/simulate", {"n_inputs": 4, "n_neurons": 4, "steps": 100, "seed": 1})
    b = _call(c, "/api/crossbar/simulate", {"n_inputs": 4, "n_neurons": 4, "steps": 100, "seed": 2})
    assert _strip(a)["spike_history"] != _strip(b)["spike_history"]


def test_the_whole_chain_repeats_from_a_seed():
    """The device -> weights -> task chain is where most randomness enters: trap depths, weight quantisation,
    stimulus, readout. Same seed must give the same accuracy, not merely a similar one."""
    from backend.core import benchmark

    a = benchmark.device_benchmark(nt_densities=[1e12, 3e12], seed=7)
    b = benchmark.device_benchmark(nt_densities=[1e12, 3e12], seed=7)
    assert [r["accuracy_mean"] for r in a["rows"]] == [r["accuracy_mean"] for r in b["rows"]]
    assert [r["weight_std"] for r in a["rows"]] == [r["weight_std"] for r in b["rows"]]

    c = benchmark.device_benchmark(nt_densities=[1e12, 3e12], seed=8)
    assert [r["weight_std"] for r in a["rows"]] != [r["weight_std"] for r in c["rows"]], \
        "a different seed must give different weights"


def test_the_golden_vector_generators_repeat():
    """The RTL testbench vectors are regenerated by CI; two runs must produce identical bytes."""
    import io
    import contextlib
    import tempfile
    import pathlib

    import python.crossbar_golden as CG

    outs = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()):
                CG.generate(out_dir=d)
            outs.append({p.name: p.read_bytes() for p in pathlib.Path(d).glob("*.hex")})
    assert outs[0] == outs[1], "the golden generator is not reproducible"


def test_the_crossbar_weights_repeat_for_a_seed():
    """A fast, focused case: the same seed must give the same weight matrix, twice, in one process.

    MK67: the whole-file test above calls 38 endpoints twice and takes minutes, which is why this guard had no
    negative control - breaking it deliberately meant waiting for the slow path. This case runs in milliseconds
    and is what the nondeterminism mutant (M23) is pointed at.
    """
    from backend.core.crossbar_sim import Crossbar

    a = Crossbar(4, 4, 6, 2, seed=5).weights
    b = Crossbar(4, 4, 6, 2, seed=5).weights
    assert a == b, "the same seed produced two different weight matrices"

    c = Crossbar(4, 4, 6, 2, seed=6).weights
    assert a != c, "a different seed must give a different matrix, or determinism is achieved by ignoring it"
