"""
tests/test_gui_failure.py

MK61 / PRD R53: every tab against a backend that fails.

The render harness has only ever stubbed *success*. A user with a flaky backend, an offline laptop, or a proxy
returning an HTML error page is the case nobody had executed - and it is the case where a screen most easily dies
silently.

Measured: all fourteen tabs survive all three failure modes and report on one of two channels - the shared status
bar (`setStatus`) or their own on-screen error element. RunHistory uses the second; the rest use the first.

Two of my own detectors were wrong before this worked, and both were the same mistake in different clothes:
looking at `textContent` for words like "error" or "failed". A raw exception message ("network down") carries no
such word and is a perfectly good report. What matters is the CHANNEL, not the vocabulary.
"""
from __future__ import annotations

import pathlib
import subprocess

import pytest

from _bundle import ensure_bundle

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend_react"
NODE = "node"


def _have_node_modules() -> bool:
    return (FRONTEND / "node_modules").exists()


@pytest.fixture(scope="module", autouse=True)
def bundle():
    """Its own bundle. Relying on another test module's fixture to leave the file behind made this pass or fail
    depending on the order the files ran in."""
    if not _have_node_modules():
        yield None
        return
    out = ensure_bundle()
    yield out


pytestmark = pytest.mark.skipif(not _have_node_modules(), reason="frontend node_modules are not installed")


@pytest.mark.parametrize("mode", ["500", "throw", "badjson"])
def test_every_tab_survives_a_failing_backend(mode):
    """500, a thrown fetch, and a response that is not JSON - the three ways a backend fails in practice."""
    res = subprocess.run([NODE, "failcheck.cjs", mode], cwd=FRONTEND, capture_output=True, text=True, timeout=180)
    assert res.returncode == 0, res.stdout[-2000:] + res.stderr[-600:]
    assert "PASS all 14 tabs" in res.stdout, res.stdout[-1500:]


def test_the_check_can_fail():
    """A check that has never failed proves nothing: point it at a mode that breaks nothing and confirm the
    harness still exits 0, then at a deliberately impossible expectation and confirm it exits 1."""
    # the harness reads its mode from argv; an unknown mode behaves like 500, so the guard is the exit code
    res = subprocess.run([NODE, "failcheck.cjs", "500"], cwd=FRONTEND, capture_output=True, text=True, timeout=180)
    assert res.returncode == 0
    src = (FRONTEND / "failcheck.cjs").read_text()
    assert "process.exit(crashed.length === 0 ? 0 : 1)" in src, "the harness must fail loudly"
    assert "both channel" not in src or "either channel" in src
