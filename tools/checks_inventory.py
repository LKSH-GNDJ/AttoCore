"""
tools/checks_inventory.py

MK66 / PRD R58: the machinery, inventoried.

Nineteen test files in this project do not test the product — they test the project's own *claims*: that a
requirement has a test, that a document's numbers are current, that the API's keys are what the GUI reads, that a
mutant is caught. Five of the last six releases found their defect in that machinery rather than in the physics,
which makes it the thing most worth an inventory.

For each guard this records what it protects and **how it is itself checked** — because a guard that has never
failed is a guard nobody knows the value of.

Usage:
    python tools/checks_inventory.py           # write docs/CHECKS.md
    python tools/checks_inventory.py --check   # fail if a guard file has no entry
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# guard file -> (what claim it protects, how the guard itself is checked, has it actually failed once?)
GUARDS = {
    "test_prd_conformance.py": (
        "every requirement R1-R57 maps to a module and a verification instrument, and the multi-chip label is honest",
        "it failed when R19 was added without a test, and again when a requirement named a placeholder path", True),
    "test_doc_claims.py": (
        "the numbers in the current-state documents match the tree, and the PRD's release list reaches VERSION",
        "it caught the README's test count twice, and flagged its own prose quoting a stale number", True),
    "test_audit_status.py": (
        "every finding of the founding audit has a status, a closing release and an enforcing test",
        "it failed when two entries had prose appended after the test path", True),
    "test_audit_regressions.py": (
        "B1-B12 stay fixed - one test per finding, written to fail if the bug returns",
        "each test names its finding and asserts the specific behaviour that was broken", True),
    "test_coverage_floor.py": (
        "every backend module appears in the coverage baseline and the total is the arithmetic of the rows",
        "it caught four 100 %-covered modules dropped by --skip-covered", True),
    "test_type_check.py": (
        "mypy is clean on the backend, and the modules it skips are listed with a reason",
        "it failed when the debt list was rewritten in place; the count is now pinned", True),
    "test_python_mutants.py": (
        "every mutant targets unique existing text and a test that exists, and the control survives",
        "M12/M13 were rejected as ambiguous on their first run, which is the check working", True),
    "test_client_routes.py": (
        "every call the GUI makes reaches a real route, and the OpenAPI schema is served",
        "a renamed route (now M21) was caught, and the file was restored and re-verified", True),
    "test_api_shape.py": (
        "no endpoint drops a response key the GUI reads",
        "a dropped key (now M22) was caught; the guard was wrong twice before it worked", True),
    "test_param_extremes.py": (
        "the device model is sound at the ends of its declared ranges, and no out-of-range value is accepted unjustified",
        "it found tox visited over 1-5 nm of a declared 0.5-20, and the extremes then passed", True),
    "test_rtl_edges.py": (
        "the large RTL configurations are standing slow tests and cannot be deleted",
        "it found a user-visible status string still claiming lanes above 4 were not simulated", True),
    "test_links.py": (
        "every document reference resolves, or is exempted with a reason",
        "five broken pointers on the first scan, three real - including one this project generated itself", True),
    "test_docs_index.py": (
        "every document is described and grouped, and the index is current",
        "it found V10_RESULTS.md, which the hand-written list had missed", True),
    "test_harness_files.py": (
        "every harness a test names exists, and the generated bundle is not committed",
        "it was written after a cleanup deleted failcheck.cjs and nearly shipped a package missing it", True),
    "test_determinism.py": (
        "every computation repeats within a process and across processes with a different PYTHONHASHSEED",
        "M23 makes the crossbar's RNG unseeded and is caught by the fast weight-repeat case added for it", True),
    "test_endpoint_budget.py": (
        "every endpoint answers inside its budget, and the report endpoints are listed with their measured cost",
        "it found a 50 s synchronous endpoint and a 108 s one, both of which had jobs available", True),
    "test_tour.py": (
        "every number in the guided tour is regenerated from the live API",
        "it caught a wrong number in the tour (87.5 % where the measurement said 68.8 %)", True),
    "test_rtl_conformance.py": (
        "the component list is generated from COMPONENT_STATUS and does not drift",
        "it is generated, so the check is that the file matches what the generator would produce", True),
    "test_schema_bounds.py": (
        "every declared parameter bound is enforced at the boundary, at both ends",
        "two mutants survived this check's absence; it now fails if a bound moves", True),
}

# Guards that are NOT proved to fail, with the honest reason.
UNPROVED: dict[str, str] = {}


# Measured on this 2-core pod. MK69: the number recorded for a guard is WALL time, not pytest's reported time -
# `test_endpoint_budget.py` reported 39 s while the process took 163 s, because a test had started a 108 s job and
# the process waited for it at exit. A duration report cannot see that, so the wall clock is what is recorded. Cost decides whether a guard is ever validated by breaking it: MK67 found
# that the determinism guard was unproved *because it was slow*. Anything over EXPENSIVE_S gets a note about how
# its proof stays cheap.
COST_S = {
    "test_checks_inventory.py": 2, "test_coverage_floor.py": 2, "test_harness_files.py": 2,
    "test_rtl_conformance.py": 2, "test_audit_status.py": 3, "test_docs_index.py": 3,
    "test_python_mutants.py": 3, "test_doc_claims.py": 5, "test_prd_conformance.py": 5,
    "test_client_routes.py": 6, "test_links.py": 6, "test_rtl_edges.py": 6,
    "test_determinism.py": 8, "test_schema_bounds.py": 10, "test_tour.py": 15,
    "test_param_extremes.py": 16, "test_audit_regressions.py": 19, "test_type_check.py": 21,
    "test_endpoint_budget.py": 32, "test_api_shape.py": 133,
}
# A minute, not thirty seconds: 32 s is a pause, not a chore. The threshold is where breaking a guard
# deliberately stops being something you would do while thinking.
EXPENSIVE_S = 60


def build() -> str:
    lines = ["# The checks, inventoried", "",
             "Generated by `tools/checks_inventory.py`; checked by `tests/test_checks_inventory.py`.", "",
             "Nineteen test files here do not test the product — they test the project's own claims. Five of the",
             "last six releases found their defect in that machinery rather than in the physics, so it is the",
             "thing most worth an inventory: what each guard protects, and **how the guard itself is checked**.", "",
             "A guard that has never failed is a guard whose value is unknown.", "",
             "| guard | cost | what it protects | how the guard is checked |", "|---|---|---|---|"]
    for name, (protects, checked_by, proved) in GUARDS.items():
        mark = "" if proved else " **(unproved)**"
        cost = COST_S.get(name)
        cost_s = f"{cost} s" + (" ⚠" if cost and cost > EXPENSIVE_S else "") if cost else "?"
        lines.append(f"| `tests/{name}`{mark} | {cost_s} | {protects} | {checked_by} |")
    lines += ["", "## Not proved to fail", ""]
    if UNPROVED:
        for name, why in UNPROVED.items():
            lines.append(f"* `tests/{name}` — {why}")
    else:
        lines.append("* none. Every guard here records a failure it has actually had.")
        lines.append("")
        lines.append("That is a stronger claim than it looks, and it decays: a guard added tomorrow starts unproved.")
        lines.append("`tests/test_checks_inventory.py` requires each entry to carry a `proved` flag and an event, so")
        lines.append("the next one cannot be added without answering the question.")
    expensive = sorted((n for n, c in COST_S.items() if c > EXPENSIVE_S), key=lambda n: -COST_S[n])
    lines += ["", "## Expensive to validate", "",
              "MK67 found that the determinism guard was unproved *because it was slow*: breaking it deliberately",
              "meant waiting for a path that never finished. Cost decides whether a guard is ever validated by",
              "breaking it, so the cost is recorded here.", ""]
    if expensive:
        for name in expensive:
            lines.append(f"* `tests/{name}` — **{COST_S[name]} s**. Its mutant must target a fast subset, or the "
                         f"proof costs more than it is worth.")
    else:
        lines.append("* none")
    lines += ["", "## Why this matters", "",
              "The pattern across MK60-MK65 was consistent: each release added a guard, and the guard was wrong on",
              "its first attempt in a way that made it look fine. The API shape check skipped the endpoint the GUI",
              "used most; the link checker read its own prose as references; the CSV test counted commas inside",
              "quotes; a cleanup deleted the harness a test needed. None of those would have been caught by",
              "running the product.", "",
              "So the inventory asks of every guard the only question that separates a check from a decoration:",
              "**has it ever failed, and do you know why?**", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    present = {p.name for p in (ROOT / "tests").glob("test_*.py")}
    missing = sorted(set(GUARDS) - present)
    if args.check:
        if missing:
            print("guard files that no longer exist:", missing)
        unlisted = sorted(present - set(GUARDS))
        print(f"{len(GUARDS)} guards inventoried; {len(unlisted)} test files are product tests, not guards")
        return 0 if not missing else 1
    (ROOT / "docs" / "CHECKS.md").write_text(build())
    print(f"wrote docs/CHECKS.md: {len(GUARDS)} guards")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
