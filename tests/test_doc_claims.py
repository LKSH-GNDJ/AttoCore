"""
tests/test_doc_claims.py

MK41 / PRD R33: the documents' numbers are checked against the tree.

Five documents were stale when this was written: the README claimed **8 testbenches** where there are 11 and
**14 mutants** where there are 23, the release manual repeated both, the STDP fidelity document said 19 mutants,
and the PRD's own §8 release list stopped at MK18 — twenty-two releases behind.

Every one of those numbers was true when written. That is the pattern this project has now met five times (MK19's
labels, MK37's audit, MK38's coverage doc, MK40's coverage doc again), so this file generalises the check rather
than fixing the instances.
"""
from __future__ import annotations

import pathlib
import re


ROOT = pathlib.Path(__file__).resolve().parent.parent
sys_path = None

from backend.core import rtl_verify as rv, synth      # noqa: E402
from backend.api import COMPONENT_STATUS              # noqa: E402

DOCS = [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md"))

# Documents that describe a moment in time rather than the current tree: the plan documents, the audit log and
# the release notes record what was true then, and rewriting them would make the history unreadable.
HISTORICAL = {"V08_PLAN.md", "V09_PLAN.md", "V10_PLAN.md", "AUDIT_LOG.md", "PRD_TRACE.md"}


# Claims that are deliberately NOT totals: per-component counts in the generated component table, and the
# audit's own historical wording quoted in its status ("the GUI could synthesise 3 of 7 designs" was true in
# v0.10.0). Each is listed so an exemption is a deliberate act rather than a silent skip.
LOCAL_CLAIMS = {
    # per-component counts only. ("COMPONENTS.md", "14 mutants") used to be here and was WRONG to exempt: that
    # row's 14 was a total for the whole sweep, and it had drifted to 23. A total is a claim wherever it lives.
    ("COMPONENTS.md", "2 mutants"), ("COMPONENTS.md", "4 mutants"),
    ("README.md", "2 mutants"),
    ("AUDIT_STATUS.md", "7 designs"),
}


def _current_docs():
    return [d for d in DOCS if d.name not in HISTORICAL]


def _claims(text: str) -> str:
    """Strip backticked spans before matching: a number in backticks is a QUOTATION, not a claim.

    MK41 needs this because its own prose says "the README claimed `8 testbenches`" - a sentence about a past
    error. The convention is stated here so the next person quoting an old number knows how to do it.
    """
    import re as _re
    return _re.sub(r"`[^`]*`", " ", text)


def test_testbench_counts_match_the_tree():
    n = len(list((ROOT / "hdl").glob("*_tb.v")))
    bad = []
    for d in _current_docs():
        for m in re.finditer(r"(\d+)\s+testbenches?", _claims(d.read_text())):
            if int(m.group(1)) != n:
                bad.append((d.name, m.group(0)))
    assert not bad, f"the tree has {n} testbenches; {bad} disagree"


def test_mutant_counts_match_the_tree():
    """The numeric check is about the RTL mutant set. The PYTHON mutant set (tools/mutants_py.py) is guarded by
    tests/test_python_mutants.py instead - two suites, two guards, and the prose has to say which it means."""
    n = len(rv.MUTANTS)
    bad = []
    for d in _current_docs():
        if d.name == "MUTANTS_PY.md":
            continue                       # the PYTHON set; checked by the next test against its own source
        for m in re.finditer(r"(\d+)\s+mutants?", _claims(d.read_text())):
            if int(m.group(1)) != n and (d.name, m.group(0)) not in LOCAL_CLAIMS:
                bad.append((d.name, m.group(0)))
    assert not bad, f"the tree has {n} mutants; {bad} disagree"


def test_the_python_mutant_count_matches_its_own_source():
    """Two suites now exist, so each document is checked against the set it describes."""
    import sys
    sys.path.insert(0, str(ROOT))
    from tools.mutants_py import CONTROLS, MUTANTS as PY_MUTANTS

    n = len(PY_MUTANTS)
    text = _claims((ROOT / "docs" / "MUTANTS_PY.md").read_text())
    for m in re.finditer(r"(\d+)\s+mutants?", text):
        assert int(m.group(1)) == n, f"the Python set has {n} mutants; the doc says {m.group(0)}"
    assert "1/1 control" in (ROOT / "docs" / "MUTANTS_PY.md").read_text() or CONTROLS


def test_design_counts_match_the_tree():
    n = len(synth.DESIGNS)
    bad = []
    for d in _current_docs():
        for m in re.finditer(r"(\d+)\s+(?:synthesisable )?designs", _claims(d.read_text())):
            if int(m.group(1)) != n and (d.name, m.group(0)) not in LOCAL_CLAIMS:
                bad.append((d.name, m.group(0)))
    assert not bad, f"the tree has {n} synthesisable designs; {bad} disagree"


def test_the_component_count_matches():
    n = len(COMPONENT_STATUS)
    bad = []
    for d in _current_docs():
        for m in re.finditer(r"(\d+)\s+components", _claims(d.read_text())):
            if int(m.group(1)) != n:
                bad.append((d.name, m.group(0)))
    assert not bad, f"the tree has {n} components; {bad} disagree"


def test_the_prd_release_list_is_current():
    """§8 stopped at MK18 while the tree was at MK40. A release history that stops is a reader being misled
    about what exists."""
    prd = (ROOT / "docs" / "PRD.md").read_text()
    section = prd.split("## 8.")[1].split("## 9.")[0]
    listed = {int(m) for m in re.findall(r"\*\*MK(\d+)", section)}
    current = int((ROOT / "VERSION").read_text().strip().replace("MK", ""))
    # every release from MK16 (where the PRD starts counting) to the current one must be mentioned
    missing = [m for m in range(16, current + 1) if m not in listed]
    assert not missing, f"the PRD's release list is missing MK{missing}"
