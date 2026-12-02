"""
tests/test_reproducibility.py

MK21: PRD R12 and R8, machine-checked.

R12 says "every testbench vector must be regenerable" and R8 says every hardware number must come from a real
tool run "with the tool and version labelled". Both were true when last checked by hand and neither was
enforced.

The failure mode is not hypothetical: at MK9 the checked-in STDP vectors went stale against the golden model
and a testbench failed with 27 spike mismatches, because the vectors and the model had drifted apart and
nothing noticed. Regenerating them fixed it. This file is the thing that would have caught it in one run
instead of after a debug session.

The vector comparison is byte-for-byte on purpose: a regenerable vector that differs in whitespace is a
vector that was edited by hand.
"""
from __future__ import annotations

import contextlib
import io
import pathlib
import shutil
import sys
import os
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HDL = ROOT / "hdl"
sys.path.insert(0, str(ROOT))


def _tmp() -> pathlib.Path:
    """A fresh scratch directory. ATTOSPIKE_TEST_TMP picks the parent (the author's box has a small /tmp tmpfs and
    keeps scratch space under /scratch/tmp); anywhere else the system temp directory is used (audit F1)."""
    parent = os.environ.get("ATTOSPIKE_TEST_TMP")
    if parent:
        pathlib.Path(parent).mkdir(parents=True, exist_ok=True)
    return pathlib.Path(tempfile.mkdtemp(dir=parent or None))


def _regen_crossbar(out: pathlib.Path) -> None:
    import python.crossbar_golden as CG
    with contextlib.redirect_stdout(io.StringIO()):
        CG.generate(out_dir=str(out))


def _regen_stdp(out: pathlib.Path) -> None:
    import python.crossbar_stdp_golden as SG
    with contextlib.redirect_stdout(io.StringIO()):
        SG.generate_test_vectors(out_dir=str(out))


def _regen_lif(out: pathlib.Path) -> None:
    import python.lif_fixed_point_golden as LG
    with contextlib.redirect_stdout(io.StringIO()):
        LG.generate_test_vectors(path_stub=str(out / "test_vectors"))


GENERATORS = {"crossbar": _regen_crossbar, "stdp": _regen_stdp, "lif": _regen_lif}


@pytest.fixture(scope="module")
def regenerated():
    out = _tmp()
    try:
        for fn in GENERATORS.values():
            fn(out)
        yield out
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_every_checked_in_vector_regenerates_byte_for_byte(regenerated):
    """The check that would have caught the MK9 stale-vector bug in one run."""
    checked_in = sorted(p.name for p in HDL.glob("*.hex"))
    assert checked_in, "no vectors found"
    differs, absent = [], []
    for name in checked_in:
        fresh = regenerated / name
        if not fresh.exists():
            absent.append(name)
        elif (HDL / name).read_bytes() != fresh.read_bytes():
            differs.append(name)
    assert not absent, f"checked-in vector(s) no generator produces: {absent}"
    assert not differs, f"stale vector(s) - run the golden generators: {differs}"


def test_no_generator_writes_a_vector_that_is_not_checked_in(regenerated):
    """The other direction: a generator that produces a file nobody ships is a silent change to the contract."""
    extra = [p.name for p in regenerated.glob("*.hex") if not (HDL / p.name).exists()]
    assert not extra, extra


def _generator_corpus() -> str:
    """All the Python that can write a vector file."""
    files = list((ROOT / "backend" / "core").glob("*.py")) + list((ROOT / "python").glob("*.py"))
    return " ".join(p.read_text() for p in files)


def test_the_vector_set_is_the_one_the_testbenches_read():
    """Every $readmemh/$readmemb must name a file that exists, OR one that some Python generator writes.

    Two kinds of vector live here: the fixed contract (crossbar, STDP, LIF - checked in and compared
    byte-for-byte above) and the per-configuration stimulus (snn, noc, aer, link) which depends on the
    configuration under test and is generated into the working directory at run time. The rule is not a
    prefix list - it is that every name has a producer somewhere in the repo.
    """
    corpus = _generator_corpus()
    missing = []
    for tb in HDL.glob("*_tb.v"):
        for fname in __import__("re").findall(r'\$(?:readmem[hb])\("([^"]+)"', tb.read_text()):
            if (HDL / fname).exists() or fname in corpus:
                continue
            missing.append((tb.name, fname))
    assert not missing, f"vector(s) with no file and no generator: {missing}"


def test_the_runtime_generated_vectors_really_are_generated():
    """The exemption must be earned: each per-configuration family has to name its producer."""
    corpus = _generator_corpus()
    for fname in ("snn_init.hex", "noc_inj.hex", "aer_spikes.hex"):
        assert fname in corpus, f"{fname} has no generator"


# ---------------------------------------------------------------- R8
def test_every_synthesisable_design_names_files_that_exist():
    from backend.core import synth
    bad = []
    for name, d in synth.DESIGNS.items():
        for f in d["files"]:
            if not (HDL / f).exists():
                bad.append((name, f))
        if not any((HDL / f).stem == d["top"] for f in d["files"]):
            bad.append((name, f"top {d['top']} not among its files"))
    assert not bad, bad


def test_the_design_list_matches_the_documented_count():
    """The README and the docs claim ten synthesisable designs; this keeps the claim tied to the code."""
    from backend.core import synth
    assert len(synth.DESIGNS) == 10, sorted(synth.DESIGNS)


def test_the_tools_report_their_versions():
    """R8: a hardware number must be labelled with the tool and version that produced it."""
    from backend.core import synth
    info = synth.tool_info()
    assert info["tool"] == "yosys"
    if not info["available"]:
        pytest.skip("yosys not installed here; the labelling path is still asserted")
    assert info["version"] and info["version"] != "unknown", info


def test_a_synthesis_run_labels_itself(regenerated):
    """A real run, on the smallest design, must carry tool, version and status. About 3 s."""
    from backend.core import synth
    if not synth.tool_info()["available"]:
        pytest.skip("yosys not installed here")
    res = synth.synthesise("lif_neuron", "ice40", {})     # validate() fills the defaults
    assert res["status"] == "ok", res
    assert "yosys" in res["label"]
    assert res.get("cells_by_type"), "a synthesis result with no cell counts is not a synthesis result"
    assert res["luts"] > 0 and res["flip_flops"] > 0


def test_the_pnr_path_is_labelled_too():
    from backend.core import synth
    info = synth.pnr_info()
    assert info["tool"] == "nextpnr-ice40"
    if info["available"]:
        assert info["version"] and info["version"] != "unknown"
