"""
tests/test_type_check.py

MK40 / PRD R32 (audit G8, second half): type checking runs, and its debt is written down.

MK38 closed the coverage half of G8 and left the mypy half open. This closes it as a *check that runs* rather
than as full typing: mypy is clean on 30 backend modules, and the modules it does not check are listed in
pyproject.toml with a reason each.

What it found on the first run: `importlib.util.spec_from_file_location` can return None and `rtl_verify._load`
indexed it without a guard — a missing golden model would have raised AttributeError instead of saying which
file was missing. And `jobs.get()` was annotated `-> dict` while returning None for an unknown id; `submit()`
returned that straight through.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent

# The modules mypy is told to skip, and why. If this list changes, the test says so.
DEBT = {
    # MK76 removed aer and mosfet: annotated, clean, and aer's typing turned up a shadowed loop variable.
    # MK47 removed traps and synth: annotated, clean, and synth's typing turned up a real guard/use mismatch.
    "backend.core.noc": "dict/list payloads whose element types are not annotated",
    "backend.core.rtl_verify": "golden models are loaded as untyped modules",
    "backend.core.calibrate": "parameter vectors are heterogeneous tuples",
    "backend.core.formal": "paths and sequences are passed through several helpers",
    "backend.core.power": "VCD-derived counts are dict-shaped",
    "backend.api": "request/response payloads are dict-shaped across the boundary",
}


def _mypy_available() -> bool:
    return subprocess.run([sys.executable, "-m", "mypy", "--version"],
                          capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not _mypy_available(), reason="mypy is not installed")


def test_mypy_is_clean_on_the_backend():
    res = subprocess.run([sys.executable, "-m", "mypy", "backend"], cwd=ROOT, capture_output=True, text=True,
                         timeout=280)
    assert res.returncode == 0, res.stdout[-2500:] + res.stderr[-800:]
    assert "Success" in res.stdout, res.stdout[-800:]


def test_the_debt_list_is_exactly_what_is_documented():
    """An override that grows quietly is how a type-checking job stops meaning anything."""
    cfg = (ROOT / "pyproject.toml").read_text()
    block = cfg.split("[[tool.mypy.overrides]]")[-1]
    listed = set(re.findall(r'"(backend[\w.]*)"', block.split("ignore_errors")[0]))
    assert listed == set(DEBT), f"undocumented: {sorted(listed - set(DEBT))}, stale: {sorted(set(DEBT) - listed)}"


def test_the_debt_list_shrinks_and_never_grows():
    """MK47: the list went from ten modules to eight. A test that only forbids growth would let it be rewritten
    in place; this one pins the count so shrinking has to be recorded and growing has to be argued."""
    assert len(DEBT) <= 6, "the debt list grew - annotate the module instead, or say why here"


def test_the_two_real_defects_it_found_stay_fixed():
    """The point of running mypy is the class of error it catches, not the badge."""
    rtl = (ROOT / "backend" / "core" / "rtl_verify.py").read_text()
    assert "if spec is None or spec.loader is None" in rtl, "the golden-model loader guard is gone"
    jobs = (ROOT / "backend" / "core" / "jobs.py").read_text()
    assert "def get(job_id: str) -> dict | None:" in jobs, "jobs.get no longer admits it can return None"
    # MK47: the availability guard and the tool it guards must be the same call
    synth = (ROOT / "backend" / "core" / "synth.py").read_text()
    assert "pnr = pnr_tool()" in synth and "if not pi[\"available\"] or pnr is None" in synth


def test_ci_runs_the_type_check():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "mypy" in ci, "the type check must run in CI, not only when someone remembers"
