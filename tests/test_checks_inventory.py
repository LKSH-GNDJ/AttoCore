"""
tests/test_checks_inventory.py

MK66 / PRD R58: the machinery, inventoried.

Nineteen test files here do not test the product — they test the project's own claims. Five of the last six
releases found their defect in that machinery rather than in the physics, so this asks of every guard the only
question that separates a check from a decoration: **has it ever failed, and do you know why?**

The inventory is honest about the one guard with no proof (determinism), rather than quietly omitting it.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.checks_inventory import COST_S, EXPENSIVE_S, GUARDS, UNPROVED, build   # noqa: E402


def test_every_inventoried_guard_exists():
    missing = sorted(n for n in GUARDS if not (ROOT / "tests" / n).exists())
    assert not missing, f"inventory names guard(s) that are not in the tree: {missing}"


def test_every_guard_says_what_it_protects_and_how_it_is_checked():
    """Structure, not prose: both fields present and substantive, and `proved` an explicit boolean."""
    for name, (protects, checked_by, proved) in GUARDS.items():
        assert len(protects) > 30, name
        assert len(checked_by) > 20, name
        assert isinstance(proved, bool), name


def test_the_inventory_is_current():
    doc = ROOT / "docs" / "CHECKS.md"
    assert doc.exists(), "run python tools/checks_inventory.py"
    assert doc.read_text().strip() == build().strip(), "docs/CHECKS.md is stale"


def test_the_inventory_states_when_nothing_is_unproved():
    """An empty 'unproved' section must say so explicitly, not leave a reader wondering whether it was omitted."""
    doc = (ROOT / "docs" / "CHECKS.md").read_text()
    section = doc.split("## Not proved to fail")[1].split("## Why this matters")[0]
    if not UNPROVED:
        assert "none. Every guard here records a failure" in section, section
        assert "decays" in section, "the claim must be marked as one that decays"


def test_every_guard_has_a_recorded_cost():
    """MK68: cost decides whether a guard is ever validated by breaking it, so it is part of the record."""
    missing = sorted(set(GUARDS) - set(COST_S))
    assert not missing, f"guard(s) with no recorded cost: {missing}"
    for name, secs in COST_S.items():
        assert isinstance(secs, int) and 0 < secs < 3600, (name, secs)


def test_expensive_guards_are_flagged_in_the_document():
    """A guard over the threshold must appear in the 'expensive to validate' section, so nobody points a slow
    mutant at it and concludes the guard is broken."""
    doc = (ROOT / "docs" / "CHECKS.md").read_text()
    section = doc.split("## Expensive to validate")[1].split("## Why this matters")[0]
    for name, secs in COST_S.items():
        if secs > EXPENSIVE_S:
            assert f"`tests/{name}`" in section, f"{name} is {secs} s and not flagged"
            assert f"**{secs} s**" in section, name


def test_the_unproved_list_matches_the_data():
    """`proved: False` and membership of UNPROVED must be the same set - two places to forget is one too many."""
    unproved_in_data = {n for n, (_p, _c, proved) in GUARDS.items() if not proved}
    assert unproved_in_data == set(UNPROVED), (unproved_in_data, set(UNPROVED))
    for name, why in UNPROVED.items():
        assert len(why) > 30, name


def test_a_new_guard_must_be_inventoried():
    """A guard nobody has inventoried is a guard whose value nobody has asked about."""
    guard_names = {n for n in GUARDS}
    # the guard-style files this project has; a new one must be added here deliberately
    for name in ("test_prd_conformance.py", "test_doc_claims.py", "test_python_mutants.py"):
        assert name in guard_names, name
    assert len(guard_names) >= 19, sorted(guard_names)
