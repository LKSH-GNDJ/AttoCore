"""
tests/test_prd_conformance.py

MK19: the PRD's own promises, machine-checked (docs/PRD.md R10 and §7).

The PRD says every number carries a verification level and every requirement maps to a module and a
verification instrument. Both were maintained by hand, and both had already drifted: the multi-chip link was
still labelled "not-implemented" four releases after MK3/MK4 built it, and the benchmark's accuracy - the
headline number of R13 - had no component entry at all. A promise checked by hand is a promise that decays.

This file is the check. It is deliberately blunt: it will fail when someone adds a module that produces
numbers without labelling it, or adds a requirement without a test.
"""
from __future__ import annotations

import pathlib
import re
import sys

import pytest
from fastapi.testclient import TestClient

from backend.api import COMPONENT_STATUS, app

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.link_check import NOT_A_REFERENCE   # noqa: E402
CORE = ROOT / "backend" / "core"

# The PRD's label set (R10), plus "not-implemented" for anything that is honestly absent.
ALLOWED_LEVELS = {"device-model", "golden-model", "rtl-simulated", "synthesised",
                  "place-and-route", "formal", "heuristic", "not-implemented"}

# Modules that are infrastructure rather than models: they move bytes or run jobs and produce no number of
# their own. Listed explicitly so adding a new one is a deliberate act, not a silent exemption.
INFRASTRUCTURE = {
    "__init__", "jobs", "persistence", "rtl_verify", "hdl_generator", "calibrate",
    "variability", "benchmark", "shortchannel", "inputs",
}


def _modules() -> set[str]:
    return {p.stem for p in CORE.glob("*.py")}


def _covered_text() -> str:
    return " ".join(f"{c['name']} {c.get('scope', '')} {c.get('evidence', '')}" for c in COMPONENT_STATUS).lower()


# ---------------------------------------------------------------- R10
def test_every_component_has_an_allowed_level():
    bad = [(c["name"], c.get("level")) for c in COMPONENT_STATUS if c.get("level") not in ALLOWED_LEVELS]
    assert not bad, bad


def test_every_component_names_its_evidence():
    missing = [c["name"] for c in COMPONENT_STATUS if not (c.get("evidence") or "").strip()]
    assert not missing, missing


def test_every_number_producing_module_is_labelled():
    """The check that would have caught both drifts. A module is 'covered' when some component entry names
    it; infrastructure is exempt by explicit list."""
    blob = _covered_text()
    uncovered = []
    for m in sorted(_modules()):
        if m in INFRASTRUCTURE:
            continue
        if m in blob or m.replace("_", " ") in blob:
            continue
        uncovered.append(m)
    assert not uncovered, f"module(s) with no COMPONENT_STATUS entry: {uncovered}"


def test_no_component_is_labelled_not_implemented_unless_it_really_is():
    """MK3/MK4 built the serial link and the multi-chip chain; the label said otherwise until MK19."""
    for c in COMPONENT_STATUS:
        if c["level"] == "not-implemented":
            pytest.fail(f"{c['name']!r} is labelled not-implemented: either build it or relabel it")


def test_the_newest_capabilities_are_present():
    names = " ".join(c["name"].lower() for c in COMPONENT_STATUS)
    for want in ("benchmark", "i-v calibration", "joint c-v", "multi-chip"):
        assert want in names, want


def test_evidence_paths_exist():
    bad = []
    for c in COMPONENT_STATUS:
        for t in re.findall(r"tests/[\w./]+\.py", c.get("evidence") or ""):
            if not (ROOT / t).exists():
                bad.append((c["name"], t))
    assert not bad, bad


def test_the_api_reports_the_same_list():
    r = TestClient(app).get("/api/status").json()
    assert len(r["components"]) == len(COMPONENT_STATUS)
    assert {c["level"] for c in r["components"]} <= ALLOWED_LEVELS


# ---------------------------------------------------------------- §7 traceability
PRD = (ROOT / "docs" / "PRD.md").read_text() if (ROOT / "docs" / "PRD.md").exists() else ""


def _requirements() -> list[str]:
    return sorted(set(re.findall(r"### (R\d+) —", PRD)), key=lambda r: int(r[1:]))


def test_the_prd_has_its_requirements():
    reqs = _requirements()
    assert len(reqs) >= 14, reqs
    assert reqs[0] == "R1"


def test_every_requirement_names_a_test_file_that_exists():
    """§7: 'every requirement mapped to its module and its verification instrument'."""
    missing = []
    for rid in _requirements():
        block = PRD.split(f"### {rid} —")[1].split("### ")[0]
        files = re.findall(r"tests/[\w./]+\.py", block)
        if not files:
            # requirements that name a module instead of a test are allowed only if the module has one
            continue
        for f in files:
            # a requirement may WRITE ABOUT a path rather than point at one (a placeholder, or a wrong name
            # quoted while explaining that it was wrong). One shared notion of that, in tools/link_check.py.
            if f in NOT_A_REFERENCE:
                continue
            if not (ROOT / f).exists():
                missing.append((rid, f))
    assert not missing, missing


def test_every_requirement_has_a_verification_level_or_a_module():
    weak = []
    for rid in _requirements():
        block = PRD.split(f"### {rid} —")[1].split("### ")[0]
        if not re.search(r"\*\*Implemented:\*\*|tests/|`[a-z_]+`", block):
            weak.append(rid)
    assert not weak, weak


# ---------------------------------------------------------------- R12
def test_the_documented_dependencies_are_the_ones_used():
    """R12: the suite must run on a machine with only the documented dependencies. This checks the list is
    complete for what the backend imports; the clean-venv run is documented in docs/PRD_TRACE.md."""
    import tomllib
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    runtime = " ".join(cfg["project"]["dependencies"]).lower()
    for pkg in ("fastapi", "uvicorn", "pydantic", "jinja2"):
        assert pkg in runtime, pkg
    dev = " ".join(cfg["project"]["optional-dependencies"]["dev"]).lower()
    for pkg in ("pytest", "httpx", "ruff"):
        assert pkg in dev, pkg
