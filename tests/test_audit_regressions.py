"""
tests/test_audit_regressions.py

MK36 / PRD R28: the original audit's twelve findings, kept closed.

`AttoSpike_Audit_Report.md` is the document the whole project grew out of: B1–B12, fixed in MK2. Until now **no
test named any of them**, so nothing could tell you whether a fix had quietly regressed - the fixes were real
and then forgotten by name.

One test per finding, each written to FAIL if the bug returns. Where the fix is a source-level contract (a
Verilog default, a guard clause) the test reads the source and says so, because a behavioural test for it would
need a full testbench for a one-line invariant.
"""
from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from backend.api import app
from backend.core import synth

ROOT = pathlib.Path(__file__).resolve().parent.parent
HDL = ROOT / "hdl"
client = TestClient(app)


# ---------------------------------------------------------------- B1
def test_b1_validation_runs_before_the_tool_probe(monkeypatch):
    """An invalid request must be rejected even when the tool is missing.

    The bug was a tool-availability check that returned early, so a nonsense request came back as
    "unavailable" instead of an error.
    """
    monkeypatch.setattr(synth, "tool_info", lambda: {"available": False, "tool": "yosys", "version": None})
    with pytest.raises(ValueError):
        synth.synthesise("no_such_design", "ice40", {})


# ---------------------------------------------------------------- B2
def test_b2_noc_latency_is_actually_computed():
    """The latency metric was instrumented and then abandoned; it must carry a finite number."""
    res = client.post("/api/noc/simulate", json={}).json()
    assert "latency" in res, sorted(res)
    lat = res["latency"]
    value = lat["mean"] if isinstance(lat, dict) else lat
    assert isinstance(value, (int, float)) and value >= 0


# ---------------------------------------------------------------- B3
def test_b3_noc_properties_are_computed_at_the_default_load():
    """The default request injected 719 packets, the 8-bit tag overflowed, and `properties` came back null."""
    res = client.post("/api/noc/simulate", json={}).json()
    props = res.get("properties")
    assert isinstance(props, dict), "properties must be a dict, not null"
    for key in ("lost", "duplicated", "misdelivered", "in_order", "drained"):
        assert key in props, key


# ---------------------------------------------------------------- B4
def test_b4_run_history_is_bounded_and_limit_is_clamped():
    """`limit=-1` returned every row; the table also had no retention policy."""
    from backend.core import persistence

    assert client.get("/api/runs?limit=-1").status_code == 422
    assert persistence.MAX_RUNS > 0, "the run table must have a retention limit"


# ---------------------------------------------------------------- B5 / B6
@pytest.mark.parametrize("na,tox", [(5e16, 0.5), (1e18, 20.0), (1e19, 2.0)])
def test_b5_b6_device_models_pass_their_own_checks_at_the_range_extremes(na, tox):
    """The solvers failed their own checks at parameter values the API accepted. Extremes, not midpoints."""
    mos = client.post("/api/tcad/mos", json={"na_cm3": na, "tox_nm": tox})
    assert mos.status_code in (200, 422), mos.text[:200]
    if mos.status_code == 200:
        body = mos.json()
        fails = [c["name"] for c in body["checks"] if not c["pass"]]
        assert not fails, (na, tox, fails)


# ---------------------------------------------------------------- B7
def test_b7_the_rtl_default_shift_n_matches_the_system_default():
    """`lif_neuron.v` shipped SHIFT_N = 1 while everything else used 2."""
    src = (HDL / "lif_neuron.v").read_text()
    line = next(ln for ln in src.splitlines() if "parameter integer SHIFT_N" in ln)
    assert "= 2" in line, line


# ---------------------------------------------------------------- B8
def test_b8_stimulus_and_weights_use_different_streams():
    """Both RNGs started from the same seed, so a "seed sweep" was not a sample of independent runs."""
    src = (ROOT / "backend" / "api.py").read_text()
    assert "seed=req.seed + 1" in src, "the stimulus stream must be seeded apart from the weights"


# ---------------------------------------------------------------- B9
def test_b9_fixed_point_inputs_are_checked_against_the_rtl_port_width():
    """The endpoint had no `in_width`, so a user could "verify" the model with values the RTL truncates."""
    big = (1 << 7) + 5          # does not fit in a signed 8-bit port
    res = client.post("/api/simulate/fixed",
                      json={"weighted_inputs": [1, big], "width": 6, "shift_n": 2, "in_width": 8})
    assert res.status_code == 200, res.text[:200]
    assert res.json()["input_fits_in_width"] is False


# ---------------------------------------------------------------- B10
def test_b10_the_tile_init_port_yields_to_a_live_stdp_write():
    """The init port used to win over lane 0, silently dropping that weight update."""
    src = (HDL / "snn_tile.v").read_text()
    assert "init_we && !s_we[0]" in src, "the init write must yield to a live STDP write"


# ---------------------------------------------------------------- B11
def test_b11_build_artefacts_are_ignored_and_the_nested_dist_is_gone():
    """The release zip carried `data/runs.db`, 42 `.pyc` files, `.pytest_cache` and a nested `dist/dist/`.

    Checking the live tree for `__pycache__` would fail every time the suite runs, which is not the point: the
    defect was that they were SHIPPED. So this checks what makes them unshippable - the ignore rules - plus the
    two artefacts that were persistent rather than transient.
    """
    ignore = (ROOT / ".gitignore").read_text()
    for pattern in ("__pycache__", ".pytest_cache", "*.pyc"):
        assert pattern in ignore, f".gitignore must exclude {pattern}"
    assert not (ROOT / "frontend_react" / "dist" / "dist").exists(), "the nested dist/dist/ duplicate is back"
    # `data/runs.db` is CREATED by running the suite, so its presence proves nothing - the ignore rule is the
    # thing that stops it being shipped. (The first version of this test made exactly the mistake it warns
    # about, one line above.)
    assert "data/" in ignore, ".gitignore must exclude the run database directory"


# ---------------------------------------------------------------- B12
def test_b12_the_sweep_and_formal_endpoints_report_failures_instead_of_raising():
    """They were the only routes with no try/except, so an unexpected error was a bare 500 with no trace."""
    src = (ROOT / "backend" / "api.py").read_text()
    for name in ("def verify_sweep_endpoint", "def verify_formal_endpoint"):
        start = src.index(name)
        body = src[start:start + 900]
        assert "try:" in body and ("HTTPException" in body or "except" in body), name


def test_b12_the_readme_does_not_state_a_current_test_count():
    """The README said 87 tests when there were 105; fixed in MK2, drifted again to 270 when there were 410.

    A hand-maintained count always drifts, so the README must not carry one - historical measurements in the
    release table are fine, a claim about the current suite is not.
    """
    import re
    readme = (ROOT / "README.md").read_text()
    row = next((ln for ln in readme.splitlines() if ln.startswith("| Tests |")), "")
    assert row, "the README should have a Tests row"
    claims = re.findall(r"\d{3}\s+(?:pytest\s+)?tests", row)
    assert not claims, f"the Tests row states a count ({claims}); point at the suite instead"
