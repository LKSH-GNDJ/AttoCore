"""
tests/test_gui_render.py

MK30 / PRD R22: the screens are executed, not just their endpoints.

Until this layer no React component had ever been run in this project. There is no browser here, so every
claim about a screen rested on the API returning the right JSON - a different question from whether the
component can display it. A renamed field, a null, or an array that arrives as an object all throw inside JSX,
and none of them show up in an API test.

This mounts EVERY tab in jsdom with the API stubbed by payloads captured from the REAL endpoints,
clicks the button a user would click, and asserts that numbers from those payloads reach the DOM.

What it is NOT: a browser. No layout, no CSS, no real network, and chart contents are invisible to it because
jsdom has no layout - the assertions therefore target values the cards render as TEXT, and that limitation is
stated rather than papered over.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

from _bundle import ensure_bundle

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend_react"
NODE = shutil.which("node")


def _node_ready() -> bool:
    return bool(NODE) and (FRONTEND / "node_modules" / "jsdom").exists()


pytestmark = pytest.mark.skipif(not _node_ready(),
                                reason="needs node and `npm install` in frontend_react (jsdom)")


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    """Capture the payloads the screens consume, from the real endpoints."""
    from fastapi.testclient import TestClient
    from backend.api import app

    c = TestClient(app)

    def P(path, body=None):
        return c.post(path, json=body or {}).json()

    # MK32: every endpoint the frontend calls, so a tab's click path can be exercised - not just the two
    # screens MK30 covered. A missing fixture makes the stub answer 404 and the component crash, which is how
    # this list was found to be incomplete.
    fx = {
        "consistency": c.get("/api/tcad/consistency").json(),
        "status": c.get("/api/status").json(), "ops": c.get("/api/jobs/ops").json(),
        "designs": c.get("/api/synth/designs").json(), "runs_stats": c.get("/api/runs/stats").json(),
        "runs": c.get("/api/runs").json(),
        "traps": P("/api/benchmark/traps"), "shortchannel": P("/api/tcad/shortchannel"),
        "benchmark": P("/api/benchmark", {"draws": 2}), "device_chain": P("/api/benchmark/device"),
        "knobs": P("/api/benchmark/knobs"), "knobs_vg": P("/api/benchmark/knobs/vg"),
        "mos": P("/api/tcad/mos", {"na_cm3": 1e17, "tox_nm": 2.0}), "tcad_traps": P("/api/tcad/traps"),
        "mosfet": P("/api/tcad/mosfet", {"l_um": 0.15}), "quantum": P("/api/tcad/quantum"),
        "variability": P("/api/tcad/variability"), "synapse": P("/api/tcad/synapse"),
        "float": P("/api/simulate/float", {"u": [1, 0, 1, 0, 1, 0, 1, 0], "beta": 0.9, "theta": 1.0}),
        "compare": P("/api/simulate/compare", {"weighted_inputs": [1, 0, 1, 1, 0, 1, 0, 0] * 8,
                                               "width": 6, "shift_n": 2, "in_width": 8}),
        "crossbar": P("/api/crossbar/simulate", {"n_inputs": 4, "n_neurons": 4, "steps": 20}),
        "stdp": P("/api/crossbar/stdp", {"n_inputs": 4, "n_neurons": 4, "steps": 20}),
        "hdl": P("/api/hdl/generate", {"width": 6, "shift_n": 2, "in_width": 8}),
        "aer": P("/api/aer/simulate"), "noc": P("/api/noc/simulate"), "power": P("/api/power"),
        "link": P("/api/link/simulate"), "multichip": P("/api/multichip/simulate"),
        "synth": P("/api/synth", {"design": "lif_neuron", "target": "ice40", "params": {}}),
        # MK52: the calibration journey needs a REAL fit response, built from a real table
        "calibrate_iv": P("/api/tcad/calibrate/iv",
                          {"csv": "vg,id\n" + "\n".join(f"{0.1 * (i + 1):.1f},{1e-9 * 10 ** (i * 0.55):.3e}"
                                                         for i in range(12)), "vds": 1.0}),
        "budget": P("/api/tcad/calibrate/budget"),
        "identify": P("/api/tcad/calibrate/identify", {"csv": "vg,id\n" + "\n".join(
            f"{0.1 * (i + 1):.1f},{1e-9 * 10 ** (i * 0.55):.3e}" for i in range(12))}),
    }
    path = tmp_path_factory.mktemp("fx") / "fixtures.json"
    path.write_text(json.dumps(fx))
    return path


@pytest.fixture(scope="module")
def bundle():
    """esbuild the components once; a second bundle is only needed if the JSX changes."""
    out = ensure_bundle()
    yield out


def test_the_screens_mount_and_show_their_numbers(fixtures, bundle):
    res = subprocess.run([NODE, "render_check.cjs", str(fixtures)], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=180)
    assert res.returncode == 0, res.stdout[-2000:] + res.stderr[-1000:]
    assert "all screens mounted and showed their numbers" in res.stdout
    assert "FAIL" not in res.stdout


def test_every_tab_mounts(fixtures, bundle):
    """MK31: all fourteen tabs, not just the two newest.

    The first run of this found a shipped crash: Network.jsx had `{dest, line}` inside JSX text, which evaluates
    two undefined variables and threw a ReferenceError the moment the AER tab was opened. Twenty-nine releases
    of API tests never saw it, because the API was fine.
    """
    res = subprocess.run([NODE, "render_check.cjs", str(fixtures)], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=180)
    mounts = [ln for ln in res.stdout.splitlines() if "mounts" in ln]
    assert len(mounts) >= 14, res.stdout
    assert all(ln.startswith("PASS") for ln in mounts), [ln for ln in mounts if not ln.startswith("PASS")]


def test_the_harness_covers_every_exported_tab():
    entry = (FRONTEND / "components_entry.jsx").read_text()
    harness = (FRONTEND / "render_check.cjs").read_text()
    exported = [ln.split(" as ")[1].split(" ")[0] for ln in entry.splitlines() if "export { default as" in ln]
    assert len(exported) == 14, exported
    for name in exported:
        assert f'"{name}"' in harness, f"{name} is exported but not mounted"


def test_every_tab_runs_its_primary_action(fixtures, bundle):
    """MK32: mounting is not running. The content of a tab appears after a click, and that is where the
    MK31 crash lived.

    Each tab reports through setStatus; this asserts it said something substantive and never printed
    "undefined". That rule caught PowerLab telling the user "undefined pJ/cycle-equivalent" whenever iverilog
    is not on the server's PATH - the default for anyone who has not installed the EDA tools.
    """
    res = subprocess.run([NODE, "render_check.cjs", str(fixtures)], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stdout[-2500:] + res.stderr[-800:]
    runs = [ln for ln in res.stdout.splitlines() if "ran and reported" in ln]
    assert len(runs) >= 13, res.stdout
    assert all(ln.startswith("PASS") for ln in runs), [ln for ln in runs if not ln.startswith("PASS")]
    assert "undefined" not in res.stdout.lower(), "a screen printed 'undefined' to the user"


def test_pasting_a_table_and_fitting_it_works_end_to_end(fixtures, bundle):
    """MK52: the journey the product exists for, executed for the first time.

    The calibration card was never clicked by the harness. This types a real table into the textarea - through
    the native setter, because setting .value does not notify React - clicks "Fit I-V", and requires the fit's
    numbers to appear.
    """
    res = subprocess.run([NODE, "render_check.cjs", str(fixtures)], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=240)
    assert res.returncode == 0, res.stdout[-2500:] + res.stderr[-800:]
    line = next((ln for ln in res.stdout.splitlines() if "Fit I-V" in ln), "")
    assert line.startswith("PASS"), line
    assert "Na =" in line and "mobility" in line, line


def test_the_harness_covers_every_clickable_tab():
    harness = (FRONTEND / "render_check.cjs").read_text()
    for tab in ("DeviceLab", "Variability", "NeuronLab", "CrossbarLab", "HardwareView", "ResourceReport",
                "Network", "MeshLab", "PowerLab", "RunHistory"):
        assert f'["{tab}", "' in harness, f"{tab} has no primary-action check"


def test_the_render_reports_which_numbers_it_checked(fixtures, bundle):
    """A passing run must say what it looked for, or a silently empty DOM would pass."""
    res = subprocess.run([NODE, "render_check.cjs", str(fixtures)], cwd=FRONTEND,
                         capture_output=True, text=True, timeout=180)
    passes = [ln for ln in res.stdout.splitlines() if ln.startswith("PASS")]
    assert len(passes) >= 16, res.stdout


def test_the_harness_exists_and_is_documented(fixtures, bundle):
    body = (FRONTEND / "render_check.cjs").read_text()
    assert "jsdom" in body
    # the limitation must be stated where the next person will read it
    assert "No layout" in body or "no layout" in body
