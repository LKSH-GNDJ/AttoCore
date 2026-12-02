"""
tests/test_incident_record.py

MK78 / PRD R70: the incident is written down, with evidence, and the document stays true.

MK77 found a mutant applied in the shipped tree. A defect that is fixed and forgotten teaches nothing; the value is
in the record of how it got through, which is why `docs/INCIDENT_M14.md` names the releases that carried it and the
three reasons the checks missed it.
"""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "INCIDENT_M14.md"


def test_the_incident_is_recorded():
    assert DOC.exists(), "the M14 incident must be written down"
    text = DOC.read_text()
    for section in ("What happened", "Which packages carried it", "Why the checks did not catch it",
                    "What changed"):
        assert section in text, section


def test_the_record_names_every_affected_release():
    """The table is the part a user needs: which archive to distrust."""
    text = DOC.read_text()
    for rel in ("MK72", "MK73", "MK74", "MK75"):
        assert rel in text, rel
    for clean in ("MK70", "MK71"):
        assert clean in text, clean


def test_the_affected_releases_are_marked_not_merely_listed():
    """A list of release numbers without a verdict is not a record."""
    text = DOC.read_text()
    assert text.count("**corrupted**") >= 4, "each affected release must carry a verdict"


def test_the_fix_is_named_and_exists():
    text = DOC.read_text()
    assert "SHA-256" in text, "the record must say what changed"
    assert (ROOT / "tests" / "test_mutants_restore.py").exists()
    src = (ROOT / "tools" / "mutants_py.py").read_text()
    assert "_sha(" in src and "NOT restored correctly" in src


def test_the_incident_is_indexed():
    """A document nobody can find is not a record either."""
    index = (ROOT / "docs" / "INDEX.md").read_text()
    assert "INCIDENT_M14.md" in index
