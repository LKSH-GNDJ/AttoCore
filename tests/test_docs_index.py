"""
tests/test_docs_index.py

MK62 / PRD R54: the documentation has a map, and it cannot fall behind.

Thirty-four documents with no index is a real cost for a project whose argument is that claims come with evidence:
a reader cannot tell a current specification from a record of what was true in v0.10.0.

The index is generated, and this file fails when a document exists that the index does not describe — which is
how `V10_RESULTS.md` was found on the generator's first run.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.docs_index import GROUPS, WHAT, build   # noqa: E402


def _docs() -> set[str]:
    return {p.name for p in (ROOT / "docs").glob("*.md")} - {"INDEX.md"}


def test_every_document_is_described():
    """A document without a description is one a reader will not open."""
    missing = sorted(_docs() - set(WHAT))
    assert not missing, f"document(s) with no description: {missing}"


def test_every_document_is_in_a_group():
    listed = {n for _t, names in GROUPS for n in names}
    orphan = sorted(_docs() - listed)
    assert not orphan, f"document(s) not in any group: {orphan}"


def test_the_index_is_current():
    doc = ROOT / "docs" / "INDEX.md"
    assert doc.exists(), "run python tools/docs_index.py"
    assert doc.read_text().strip() == build().strip(), "docs/INDEX.md is stale"


def test_no_group_names_a_missing_document():
    """A dead link in the map is worse than no map."""
    present = _docs()
    for title, names in GROUPS:
        for name in names:
            assert name in present, (title, name)


def test_the_check_command_agrees():
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "docs_index.py"), "--check"],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
