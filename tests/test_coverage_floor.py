"""
tests/test_coverage_floor.py

MK38 / PRD R30 (audit G8): a coverage baseline that cannot quietly lose a module.

The audit's G8 said "no lint, type or coverage job". Ruff arrived in MK2; coverage did not, and by MK37 the gap
was still listed as partly closed. This adds a measured baseline, a reproducible script and an enforced floor -
and deliberately leaves the mypy half open, because it is still open.

The test does not re-measure coverage (that is a four-minute run); it checks the properties of the recorded
baseline that make it trustworthy.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "COVERAGE.md"


def _rows():
    text = DOC.read_text()
    return re.findall(r"^\| `(backend/core/\w+\.py)` \| (\d+) \| (\d+) \| (\d+) % \|", text, flags=re.M)


def test_the_baseline_covers_every_backend_core_module():
    """A new module that is not in the baseline is a module with no coverage floor."""
    listed = {r[0] for r in _rows()}
    actual = {f"backend/core/{p.name}" for p in (ROOT / "backend" / "core").glob("*.py")
              if p.name != "__init__.py"}
    missing = sorted(actual - listed)
    assert not missing, f"module(s) with no coverage baseline: {missing}"


def test_the_baseline_states_its_method():
    """A coverage number without its selection is a number nobody can compare against."""
    text = DOC.read_text()
    assert "fast shard" in text
    assert "not a claim about the whole suite" in text


def test_the_floor_is_declared_and_enforced_by_a_script():
    cfg = (ROOT / "pyproject.toml").read_text()
    assert "[tool.coverage.report]" in cfg and "fail_under" in cfg
    script = ROOT / "tools" / "coverage.sh"
    assert script.exists()
    assert "--cov-fail-under" in script.read_text()


def test_the_documented_total_matches_the_rows():
    """Internal consistency: the total must be the arithmetic of the table, not a separate claim."""
    text = DOC.read_text()
    total = re.search(r"^\| \*\*TOTAL\*\* \| (\d+) \| (\d+) \| \*\*(\d+) %\*\*", text, flags=re.M)
    assert total, "the document has no TOTAL row"
    st = sum(int(r[1]) for r in _rows())
    missed = sum(int(r[2]) for r in _rows())
    assert int(total.group(1)) == st, (total.group(1), st)
    assert int(total.group(2)) == missed, (total.group(2), missed)
    assert int(total.group(3)) == round(100 * (st - missed) / st), "the stated percentage does not follow"


def test_g8_is_now_closed_and_the_documents_agree():
    """MK38 left G8's mypy half open and this file asserted that. MK40 closed it, so the assertion inverts:
    both documents must now say so, and neither may still claim mypy is missing."""
    doc = DOC.read_text()
    assert "MK40" in doc, "the coverage document must record where the mypy half was closed"
    assert "still no `mypy`" not in doc, "the coverage document still claims mypy is absent"
    status = (ROOT / "docs" / "AUDIT_STATUS.md").read_text()
    assert "partly closed" not in status, "nothing is partly closed any more"
