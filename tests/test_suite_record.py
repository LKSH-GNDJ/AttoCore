"""
tests/test_suite_record.py

MK71 / PRD R63: shipping without a full suite run must be visible.

MK70 found two failures that had been live for sixteen releases — one test file had not been run, and one guard
only passed because of local state. The lesson is that "the suite is green" is a claim, and this project's
discipline is that claims carry evidence.

`tools/run_shard.py` records each shard's outcome into `docs/SUITE_STATUS.md`, which ships. This fails when VERSION
moves past the recorded run.

The record is a **document**, not runtime state, deliberately: MK63 and MK70b both found checks that passed locally
and failed on a fresh checkout because they read `data/`. A shipped document cannot do that.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import suite_status   # noqa: E402


def _state() -> dict:
    state = pathlib.Path(ROOT / "data" / "suite_status.json")
    return json.loads(state.read_text()) if state.exists() else {}


def test_the_record_matches_the_version():
    """The check that would have caught MK70: a release shipped without the whole suite being run."""
    state = _state()
    assert state, "no suite run has been recorded; run tools/suite.sh"
    assert state["version"] == suite_status.version(), (
        f"the recorded suite run is for {state['version']}, the tree is {suite_status.version()} - "
        "run tools/suite.sh before shipping")


def test_the_recorded_runs_were_green():
    """Whatever WAS run must have passed. An unrecorded shard is a gap; a recorded failure is a red run."""
    state = _state()
    failed = sum(s["failed"] for s in state["shards"].values())
    assert failed == 0, f"the recorded run had {failed} failure(s): {state['shards']}"


def test_an_unrun_shard_is_visible_in_the_document():
    """A shard that was not run must SAY so, not be quietly missing.

    MK71 was built in an environment where the slow shard (63 tests, several at ~50 s) does not fit a single
    session. Rather than record a number that was not measured, the document states which shards were run and which
    were not - a visible gap is the whole point of the instrument. What is forbidden is silence.
    """
    shards = _state().get("shards", {})
    doc = (ROOT / "docs" / "SUITE_STATUS.md").read_text()
    for name in ("fast", "slow", "gated"):
        if name in shards:
            assert f"| {name} |" in doc, name
        else:
            assert f"| {name} | — | — | — | not recorded |" in doc, f"{name} must be shown as not recorded"


def test_the_document_is_current():
    """The shipped document must match the state, or a reader is told about a run that did not happen."""
    doc = pathlib.Path(ROOT / "docs" / "SUITE_STATUS.md")
    assert doc.exists(), "run tools/suite_status.py"
    state = _state()
    assert suite_status.version() in doc.read_text(), doc.read_text()[:200]
    assert str(sum(s["passed"] for s in state["shards"].values())) in doc.read_text()


def test_a_partial_run_is_recorded_as_partial():
    """MK72: a shard run in part must show both numbers. Recording "27 passed" as if it were the slow shard would
    be the lie this document exists to prevent."""
    state = _state()
    doc = (ROOT / "docs" / "SUITE_STATUS.md").read_text()
    partial = [n for n, r in state["shards"].items()
               if r.get("collected") and r["passed"] + r["failed"] + r["skipped"] < r["collected"]]
    for name in partial:
        assert f"of {state['shards'][name]['collected']}" in doc, name
    if partial:
        assert "Partially run" in doc, "a partial shard must be called out, not just numbered"


def test_a_shard_that_ran_nothing_is_not_green():
    """MK75: the gated shard SKIPS silently without ATTOSPIKE_SLOW=1 - it reports "2 skipped" and exits 0.

    A shard recorded with zero passed and everything skipped would look green while doing nothing. That is the
    same species as a guard that is never run, and it is the reason the environment flag is set by suite.sh.
    """
    state = _state()
    for name, row in state["shards"].items():
        assert row["passed"] > 0, f"shard '{name}' recorded {row['passed']} passed - it did nothing"


def test_the_gated_shard_needs_its_flag_and_suite_sh_sets_it():
    """The flag is what makes the gated shard do work; if it is dropped the shard silently passes."""
    import pathlib as _p
    src = (_p.Path(ROOT) / "tests" / "test_rtl_conformance.py").read_text()
    assert "ATTOSPIKE_SLOW" in src, "the gated shard must be gated on the environment flag"
    sh = (_p.Path(ROOT) / "tools" / "suite.sh").read_text()
    assert "ATTOSPIKE_SLOW=1" in sh, "suite.sh must set the flag, or the gated shard does nothing"


def test_a_batched_run_is_distinguished_from_a_partial_one():
    """MK74: "run in batches" and "partially run" are different claims. The first says every test ran; the second
    says some did not. Conflating them would misreport both."""
    state = _state()
    doc = (ROOT / "docs" / "SUITE_STATUS.md").read_text()
    for name, row in state["shards"].items():
        got = row.get("collected")
        partial = bool(got) and row["passed"] + row["failed"] + row["skipped"] < got
        if row.get("batched") and not partial:
            assert "Run in batches" in doc, name
            assert "(batched)" in doc, name
        if partial:
            assert "Partially run" in doc, name


def test_the_document_says_what_it_is_for():
    doc = (ROOT / "docs" / "SUITE_STATUS.md").read_text()
    assert "sixteen releases" in doc, "the document should say why it exists"
    assert "recorded" in doc
