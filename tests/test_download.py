"""
tests/test_download.py

MK65 / PRD R57: the export buttons, end to end.

MK64 fixed the CSV that two of them write. This covers the other half: the `download` helper itself, and the
buttons' disabled state — a button that silently does nothing is worse than one that is visibly unavailable.

Probed with stubs: one blob is created, one click is dispatched, the object URL is **revoked** (so a session that
exports fifty runs does not hold fifty blobs), and the filename and content are what was asked for.

Two things this cannot check, and says so:
  * the anchor is never appended to the document, which older Firefox required for a detached `click()` to start a
    download;
  * the object URL is revoked immediately after the click, which is a known race in some browsers.
Both need a real browser. Stating them is better than a green tick that implies more than it proves.
"""
from __future__ import annotations

import json
import pathlib
import subprocess

import pytest

from _bundle import ensure_bundle

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend_react"
NODE = "node"


def _have_node_modules() -> bool:
    return (FRONTEND / "node_modules").exists()


pytestmark = pytest.mark.skipif(not _have_node_modules(), reason="frontend node_modules are not installed")


@pytest.fixture(scope="module", autouse=True)
def bundle():
    out = ensure_bundle()
    yield out


PROBE = r"""
const { download } = require("./components.bundle.cjs");
const state = { made: 0, revoked: 0, clicked: 0, name: null, href: null, type: null, content: null };
global.URL = {
  createObjectURL: (b) => { state.made++; state.type = b.type; state.content = b.parts[0]; return "blob:x"; },
  revokeObjectURL: () => { state.revoked++; },
};
global.Blob = class { constructor(parts, opts) { this.parts = parts; this.type = opts && opts.type; } };
global.document = { createElement: () => ({
  set href(v) { state.href = v; }, set download(v) { state.name = v; }, click() { state.clicked++; } }) };
download(process.argv[1], process.argv[2]);
process.stdout.write(JSON.stringify(state));
"""


def _probe(name: str, text: str) -> dict:
    res = subprocess.run([NODE, "-e", PROBE, name, text], cwd=FRONTEND, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr[-600:]
    return json.loads(res.stdout)


def test_a_download_creates_one_blob_clicks_once_and_revokes():
    s = _probe("out.csv", "a,b\n1,2")
    assert s["made"] == 1 and s["clicked"] == 1
    assert s["revoked"] == 1, "the object URL must be revoked, or every export leaks a blob for the session"
    assert s["name"] == "out.csv" and s["href"] == "blob:x"
    assert s["content"] == "a,b\n1,2"
    assert s["type"] == "text/plain"


def test_a_verilog_download_carries_the_source_unchanged():
    """The .v download must not mangle the source: it is the artefact a user takes to a synthesiser."""
    src = "module m(input a);\n  assign a = 1'b0;\nendmodule\n"
    s = _probe("lif_neuron.v", src)
    assert s["content"] == src
    assert s["name"] == "lif_neuron.v"


def test_an_empty_export_still_produces_a_file():
    """An empty CSV is a legitimate result (no rows); it must not throw."""
    s = _probe("empty.csv", "")
    assert s["made"] == 1 and s["content"] == ""


def test_the_buttons_are_disabled_until_there_is_data():
    """A button that silently does nothing is worse than one that is visibly unavailable."""
    src = (FRONTEND / "src" / "components" / "NeuronLab.jsx").read_text()
    assert 'disabled={!res}' in src, "Export CSV must be disabled until there is a result"
    hw = (FRONTEND / "src" / "components" / "HardwareView.jsx").read_text()
    assert 'disabled={!hdl.verilog}' in hw, "Download .v must be disabled until there is Verilog"
    rh = (FRONTEND / "src" / "components" / "RunHistory.jsx").read_text()
    assert 'disabled={!compat}' in rh, "Export overlay CSV must be disabled until two comparable runs are chosen"
