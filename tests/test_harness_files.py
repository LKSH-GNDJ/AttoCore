"""
tests/test_harness_files.py

MK65b: every harness a test depends on must ship.

While cleaning probe scripts before packaging MK65 I deleted `frontend_react/failcheck.cjs` — which is not a probe
script but the failure-mode harness that `tests/test_gui_failure.py` runs. The package would have shipped a test
file whose harness was missing, and it would have failed only on a machine that had `node_modules` installed.

A cleanup step that removes files by pattern is exactly the kind of thing that eats a required file, so the
requirement is now asserted rather than remembered.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend_react"


# Built by the tests themselves from components_entry.jsx; it must NOT be in the tree (it is a build artefact,
# and shipping it would mean shipping a stale bundle).
GENERATED = {"components.bundle.cjs"}


def _harnesses_referenced_by_tests() -> set[str]:
    """Every .cjs filename a test invokes, except the ones it builds itself."""
    names = set()
    for t in (ROOT / "tests").glob("test_*.py"):
        for m in re.finditer(r'"([\w.]+\.cjs)"', t.read_text()):
            if m.group(1) not in GENERATED:
                names.add(m.group(1))
    return names


def test_every_harness_a_test_runs_exists():
    missing = sorted(n for n in _harnesses_referenced_by_tests() if not (FRONTEND / n).exists())
    assert not missing, f"test(s) run harness(es) that are not in the tree: {missing}"


def test_the_generated_bundle_is_not_shipped():
    """A committed bundle would go stale silently and the tests would run the stale one."""
    # The tests now leave the shared bundle in place until the session ends (audit F3), so the live file can exist
    # mid-session; what must hold is that it can never reach a release archive.
    import sys
    sys.path.insert(0, str(ROOT))
    from tools import make_archive
    shipped = [p.name for p in make_archive.files(with_gui=True)]
    assert "components.bundle.cjs" not in shipped, "components.bundle.cjs must not be in the archive"


def test_the_known_harnesses_are_present():
    for name in ("render_check.cjs", "failcheck.cjs", "components_entry.jsx"):
        assert (FRONTEND / name).exists(), name


def test_the_failure_harness_can_still_fail():
    """A restored file must be the real one: it exits non-zero when a tab neither renders nor reports."""
    src = (FRONTEND / "failcheck.cjs").read_text()
    assert "process.exit(crashed.length === 0 ? 0 : 1)" in src
    assert "PASS all" in src
