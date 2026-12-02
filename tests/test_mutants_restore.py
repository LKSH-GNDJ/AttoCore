"""
tests/test_mutants_restore.py

MK76 / PRD R68: mutation testing edits the source tree, so it must prove it put it back.

MK76 found a mutant **applied in the shipped tree**. `backend/api.py` read

    code = 500
    raise HTTPException(status_code=code, detail=err)

directly beneath a comment saying a validation failure inside the job must reach the caller as 422, not 500. That is
exactly M14's mutation, and it had been live for at least three releases: `/api/synth` returned 500 for an unknown
design name instead of 422.

It was invisible because the mutant reported `stale` — the line it looked for had been replaced *by the mutant
itself*, so the corruption looked like ordinary drift. This file makes that state detectable.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.mutants_py import MUTANTS   # noqa: E402


def test_no_mutant_is_applied_in_the_tree():
    """The check that would have caught it: a mutant's replacement text must not be in the source."""
    applied = []
    for m in MUTANTS:
        mid, rel, old, new = m[0], m[1], m[2], m[3]
        if not new:
            continue
        src = (ROOT / rel).read_text()
        if new in src and old not in src:
            applied.append((mid, rel))
    assert not applied, f"mutant(s) left applied in the tree: {applied}"


def test_every_mutant_targets_text_that_exists():
    """A mutant whose original text is gone is either stale or already applied - both need a human."""
    stale = [m[0] for m in MUTANTS if m[2] not in (ROOT / m[1]).read_text()]
    assert not stale, f"stale mutant(s): {stale}"


def test_the_runner_verifies_the_restore():
    """The tool must compare the file before and after, not merely write it back and hope."""
    src = (ROOT / "tools" / "mutants_py.py").read_text()
    assert "restored" in src or "hashlib" in src, "the runner must verify the restore"
    assert "CORRUPTED" in src, "the runner must say so loudly when a restore fails"


def test_the_job_hand_off_maps_validation_errors_to_422():
    """The behaviour M14 protects, asserted directly - it shipped broken for three releases."""
    from fastapi.testclient import TestClient
    from backend.api import app

    res = TestClient(app).post("/api/synth", json={"design": "nope"})
    assert res.status_code == 422, (res.status_code, res.json())
