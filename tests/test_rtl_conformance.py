"""
tests/test_rtl_conformance.py

MK20: PRD R9, machine-checked.

R9 says: "Every RTL module must be matched to a golden model over a seed sweep, and every testbench must be
shown to be capable of failing (mutation)."

The first half was true and tested. The second half was true for most modules but not all: crossbar_core.v,
multichip_chain.v, noc_mesh.v and snn_tile.v had **no mutant at all**, so nothing had ever demonstrated that
their testbenches could fail. They do now, and this file keeps it that way.

It also checks that docs/COMPONENTS.md is current, because a hand-maintained verification table drifts from
the code exactly as the labels did before MK19.
"""
from __future__ import annotations

import pathlib
import re

import pytest

from backend.core import rtl_verify
from backend.api import COMPONENT_STATUS

ROOT = pathlib.Path(__file__).resolve().parent.parent
HDL = ROOT / "hdl"


def _modules() -> list[str]:
    return sorted(p.name for p in HDL.glob("*.v") if not p.name.endswith("_tb.v"))


def _testbenches() -> list[str]:
    return sorted(p.name for p in HDL.glob("*_tb.v"))


# ---------------------------------------------------------------- R9, second half
def test_every_rtl_module_has_at_least_one_mutant():
    targeted = {m["file"] for m in rtl_verify.MUTANTS}
    untested = [m for m in _modules() if m not in targeted]
    assert not untested, f"module(s) with no mutant, so no evidence their testbench can fail: {untested}"


def test_every_mutant_targets_a_file_that_exists():
    bad = [m["file"] for m in rtl_verify.MUTANTS if not (HDL / m["file"]).exists()]
    assert not bad, bad


def test_every_mutant_names_a_testbench_that_exists():
    tbs = set(_testbenches())
    bad = [(m["name"], m["tb"]) for m in rtl_verify.MUTANTS if f"{m['tb']}.v" not in tbs]
    assert not bad, bad


def test_every_mutant_has_a_distinct_name():
    names = [m["name"] for m in rtl_verify.MUTANTS]
    assert len(names) == len(set(names)), "duplicate mutant names make a failure report ambiguous"


def test_mutants_are_not_trivial_no_ops():
    """A mutant whose `old` and `new` are the same proves nothing."""
    bad = [m["name"] for m in rtl_verify.MUTANTS if m["old"].strip() == m["new"].strip()]
    assert not bad, bad


@pytest.mark.slow
@pytest.mark.gated
def test_the_mutation_run_catches_them_all():
    """The full run takes about two minutes, so it is gated: CI sets ATTOSPIKE_SLOW=1."""
    import os
    if os.environ.get("ATTOSPIKE_SLOW") != "1":
        pytest.skip("set ATTOSPIKE_SLOW=1 to run the full mutation check")
    res = rtl_verify.mutation_check()
    missed = [m["mutant"] for m in res["results"] if not m["caught"]]
    assert not missed, missed


# ---------------------------------------------------------------- R9, first half
def _instantiates() -> dict[str, set[str]]:
    """module -> the modules it instantiates (scanned from the source)."""
    mods = [m[:-2] for m in _modules()]
    graph: dict[str, set[str]] = {}
    for m in _modules():
        text = (HDL / m).read_text()
        graph[m[:-2]] = {o for o in mods if o != m[:-2] and re.search(rf"\b{o}\b\s*(#|\(|\w+\s*\()", text)}
    return graph


def test_every_module_is_exercised_by_a_testbench_directly_or_through_its_parent():
    """A module no testbench reaches, directly or through instantiation, has no golden-model match.

    chip_router.v is instantiated by multichip_chain.v and never named by a testbench - that is correct
    coverage through its parent, not a gap, so the check follows instantiation.
    """
    graph = _instantiates()
    tb_text = " ".join((HDL / t).read_text() for t in _testbenches())
    reached = {m for m in graph if m in tb_text}
    frontier = set(reached)
    while frontier:
        nxt = set()
        for m in frontier:
            for child in graph.get(m, ()):
                if child not in reached:
                    reached.add(child)
                    nxt.add(child)
        frontier = nxt
    orphan = [m for m in graph if m not in reached]
    assert not orphan, f"module(s) no testbench reaches: {orphan}"


def test_the_testbench_list_is_not_empty():
    assert len(_testbenches()) >= 10


# ---------------------------------------------------------------- the generated document
def test_components_document_is_current():
    """docs/COMPONENTS.md is generated; a stale copy is a documentation defect, not a build artefact."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("components_doc", ROOT / "tools" / "components_doc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    on_disk = (ROOT / "docs" / "COMPONENTS.md").read_text()
    assert on_disk == mod.render(), "docs/COMPONENTS.md is stale: run python tools/components_doc.py"


def test_the_document_covers_every_component():
    doc = (ROOT / "docs" / "COMPONENTS.md").read_text()
    missing = [c["name"] for c in COMPONENT_STATUS if c["name"] not in doc]
    assert not missing, missing
