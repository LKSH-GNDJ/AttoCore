"""
tests/test_audit_status.py

MK37 / PRD R29: the audit stays a record, and its status stays current.

`AttoSpike_Audit_Report.md` is a snapshot of v0.10.0, and it should stay that way - rewriting history would make
the release notes unreadable. But by MK37 it was actively misleading: G10 still said "no multi-chip/CDC links"
four releases after MK3/MK4 built them, and "the STDP engine still falls behind the ideal model" two releases
after MK9/MK10 fixed it. A non-goal that becomes a goal is the most misleading kind of stale document.

docs/AUDIT_STATUS.md is generated from tools/audit_status.py and checked here.
"""
from __future__ import annotations

import os
import pathlib
import re
import sys

import pytest


ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.audit_status import ENTRIES, G10_RESOLVED, render   # noqa: E402

DOC = ROOT / "docs" / "AUDIT_STATUS.md"
AUDIT = pathlib.Path(os.environ.get("ATTOSPIKE_AUDIT_REPORT", "/scratch/saved/AttoSpike_Audit_Report.md"))   # optional: the cross-check below runs only when the file exists


def test_the_status_document_is_current():
    assert DOC.exists(), "run python tools/audit_status.py"
    assert DOC.read_text().strip() == render().strip(), "docs/AUDIT_STATUS.md is stale"


def test_every_finding_in_the_audit_appears_in_the_status():
    """The audit is not shipped in the tree (it is a delivery artefact), so this checks the ids it is known to
    contain; if it is present, cross-check against it directly."""
    ids = {e[0] for e in ENTRIES}
    assert {f"B{i}" for i in range(1, 13)} <= ids, sorted(ids)
    assert {f"G{i}" for i in range(1, 11)} <= ids, sorted(ids)


def test_status_covers_every_finding_in_the_audit_report_when_it_is_available():
    """Visible skip instead of a silent pass when the report is not on this machine (audit F1).
    Point ATTOSPIKE_AUDIT_REPORT at AttoSpike_Audit_Report.md to run it."""
    if not AUDIT.exists():
        pytest.skip(f"audit report not found at {AUDIT} (set ATTOSPIKE_AUDIT_REPORT)")
    ids = {e[0] for e in ENTRIES}
    found = set(re.findall(r"^### (B\d+)", AUDIT.read_text(), flags=re.M))
    found |= set(re.findall(r"\*\*(G\d+) —", AUDIT.read_text()))
    assert found <= ids, f"audit findings missing from the status: {sorted(found - ids)}"


def test_every_enforcing_test_exists():
    """A finding marked fixed with no test behind it is a claim, not a status."""
    missing = []
    for ident, _title, status, _release, enforced in ENTRIES:
        if not enforced.startswith("tests/"):
            continue
        # an entry may name two tests separated by a comma
        path, _, func = enforced.split(",")[0].strip().partition("::")
        p = ROOT / path
        if not p.exists():
            missing.append((ident, path))
        elif func and func not in p.read_text():
            missing.append((ident, func))
    assert not missing, f"enforcing test(s) that do not exist: {missing}"


def test_no_bug_is_left_open():
    """B1-B12 were all fixed in MK2; if one is reopened it must say so here, not be quietly dropped."""
    for ident, _title, status, _release, _enforced in ENTRIES:
        if ident.startswith("B"):
            assert status.startswith("fixed"), (ident, status)


def test_the_stale_non_goals_are_named():
    """G10 is the finding that decayed, so it carries its own table."""
    doc = DOC.read_text()
    for claim, _now, _where in G10_RESOLVED:
        assert claim in doc, claim
    # and the two that later releases closed must say which
    assert "MK3" in doc and "MK9" in doc


def test_the_open_items_are_stated_not_hidden():
    """G4 and G8 are partly closed. A status that rounds those up to 'closed' is the failure mode."""
    # MK39 closed G4 and MK40 closed G8, so nothing is partly closed any more. The set is asserted literally
    # so reopening one has to be a deliberate edit here.
    partly = [e for e in ENTRIES if e[2].startswith("partly")]
    assert partly == [], [e[0] for e in partly]
