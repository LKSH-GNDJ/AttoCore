"""
tests/test_python_mutants.py

MK48 / PRD R40: the Python tests are tested.

The project has 23 RTL mutants, and the PRD's non-functional section says "every check can fail". That was
enforced for the Verilog and never once for the Python: forty releases of backend tests were trusted rather than
tested.

`tools/mutants_py.py` applies a deliberate semantic change to a backend function and requires the named tests to
fail. A mutant that survives is a hole in the suite - that is the whole point.

This file is the guard: the mutants must stay APPLICABLE (their target text must still exist), the control must
stay a control, and the harness must be able to tell the two apart.
"""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.mutants_py import CONTROLS, MUTANTS   # noqa: E402


def test_every_mutant_targets_a_unique_existing_string():
    """A mutant whose target text has moved is silently skipped, and a skipped mutant is not a check."""
    stale, ambiguous = [], []
    for mid, rel, old, _new, _tests in MUTANTS + CONTROLS:
        text = (ROOT / rel).read_text()
        n = text.count(old)
        if n == 0:
            stale.append((mid, rel))
        elif n > 1:
            ambiguous.append((mid, rel, n))
    assert not stale, f"mutant(s) whose target text is gone: {stale}"
    assert not ambiguous, f"mutant(s) matching more than once: {ambiguous}"


def test_every_mutant_names_a_test_that_exists():
    missing = []
    for mid, _rel, _old, _new, tests in MUTANTS + CONTROLS:
        for t in tests:
            path, _, func = t.partition("::")
            p = ROOT / path
            if not p.exists():
                missing.append((mid, path))
            elif func and func not in p.read_text():
                missing.append((mid, func))
    assert not missing, f"mutant(s) pointing at tests that do not exist: {missing}"


def test_the_control_is_not_a_mutant():
    """A control must change no behaviour, or it is testing the wrong thing."""
    assert CONTROLS, "without a control, a harness that always reports 'caught' looks perfect"
    for _mid, _rel, old, new, _tests in CONTROLS:
        assert old.strip() in new, "a control may only add a comment or whitespace"


def test_the_suite_covers_several_modules():
    """Concentrating every mutant in one file would test one file."""
    files = {rel for _mid, rel, _o, _n, _t in MUTANTS}
    assert len(files) >= 8, sorted(files)
    for expected in ("backend/core/mosfet.py", "backend/core/noc.py", "backend/core/power.py",
                     "backend/models/schemas.py", "backend/api.py"):
        assert expected in files, expected


@pytest.mark.slow
def test_every_mutant_is_caught_and_the_control_survives():
    """The real run: apply each mutant, require the named tests to fail, restore, verify the restore."""
    import subprocess
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "mutants_py.py")],
                         cwd=ROOT, capture_output=True, text=True, timeout=290)
    assert "SURVIVORS" not in res.stdout, res.stdout[-2000:]
    assert "CONTROLS CAUGHT" not in res.stdout, res.stdout[-2000:]
    assert res.returncode == 0, res.stdout[-2000:] + res.stderr[-800:]
    assert f"mutants:  {len(MUTANTS)}/{len(MUTANTS)} caught" in res.stdout, res.stdout[-1500:]
