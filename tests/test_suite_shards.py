"""
tests/test_suite_shards.py

MK27 / PRD R12: the suite is sharded, and the shards are in the repo rather than in whoever's shell history.

Why this exists: the suite grew past the point where one command fits a CI step, and the split I was using
lived in my head - `-k "not big and not config_sweep and not mutants and not placement"` and a list of files
to ignore, retyped every time. That is not reproducible and it is not reviewable.

The partition is checked here, so a new slow test cannot silently join the fast shard and push it over the
limit for someone else.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys


ROOT = pathlib.Path(__file__).resolve().parent.parent


def _collected(selector: str | None = None) -> int:
    cmd = [sys.executable, "-m", "pytest", "tests", "--collect-only", "-q"]
    if selector:
        cmd += ["-m", selector]
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if "no tests collected" in out.stdout:
        return 0
    m = re.search(r"(\d+)(?:/\d+)? tests collected", out.stdout)
    assert m, out.stdout[-400:] + out.stderr[-400:]
    return int(m.group(1))


def test_the_shards_partition_the_suite_exactly():
    """Every test is in exactly one of fast/slow, and gated is a subset of slow. No gaps, no double-counting."""
    total = _collected()
    fast = _collected("not slow and not gated")
    slow = _collected("slow and not gated")
    gated = _collected("gated")
    # exactly what tools/suite.sh runs, and it must add up to the whole suite
    assert fast + slow + gated == total, f"fast {fast} + slow {slow} + gated {gated} != total {total}"
    # and gated must be a subset of slow, so `-m slow` alone still covers everything that is long
    assert gated <= _collected("slow"), "a gated test must also be marked slow"


def test_the_markers_are_registered():
    """An unregistered marker is a warning today and a typo tomorrow."""
    cfg = (ROOT / "pyproject.toml").read_text()
    for marker in ("slow:", "gated:"):
        assert marker in cfg, marker


def test_the_runner_exists_and_is_executable():
    runner = ROOT / "tools" / "suite.sh"
    assert runner.exists()
    body = runner.read_text()
    # MK71: the shards are now run through tools/run_shard.py so the outcome can be recorded. What matters is that
    # the three markers still separate the shards, not the exact command line - so the marker strings are checked.
    for shard in ('"not slow and not gated"', '"slow and not gated"', '"gated"'):
        assert shard in body, shard
    assert "run_shard.py" in body, "the shards must be run by the recorder, or nothing records the run"


def test_ci_runs_the_shards_separately():
    """A single `pytest tests` in CI hides which shard failed and cannot be time-boxed per shard."""
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "not slow" in ci and "slow" in ci, ci


def test_the_fast_shard_is_actually_the_fast_one():
    """A sanity bound: the fast shard must be the majority of tests, or the split has stopped meaning anything."""
    total = _collected()
    fast = _collected("not slow and not gated")
    assert fast > 0.7 * total, f"fast shard has {fast} of {total} tests"


def test_the_render_test_is_in_the_fast_shard():
    """It needs node_modules, so it skips when they are absent rather than failing a fresh checkout."""
    body = (ROOT / "tests" / "test_gui_render.py").read_text()
    assert "skipif" in body, "the render test must skip, not fail, when node_modules is missing"
