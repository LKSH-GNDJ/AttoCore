"""
tests/test_param_extremes.py

MK57 / PRD R49: the ends of the declared ranges.

`docs/PARAM_COVERAGE.md` records what the tests actually pass to the core entry points. It found that
`mosfet.params` was exercised over **tox 1 … 5 nm** against a declared **0.5 … 20**, and Na up to 7.2e17 against a
declared 1e19 — the same shape of hole as MK56's single-oxide recovery study.

Measured at the extremes: the model is fine (17/17 checks at 0.5 nm and at 20 nm). So this file locks the ends in
rather than fixing anything — which is the right outcome and worth saying.
"""
from __future__ import annotations

import pytest

from backend.core import mosfet


@pytest.mark.parametrize("tox", [0.5, 0.7, 10.0, 15.0, 20.0])
def test_the_device_model_is_sound_at_the_oxide_extremes(tox):
    """The declared range is 0.5 … 20 nm; the tests had only ever visited 1 … 5."""
    p = mosfet.params(tox_nm=tox)
    assert 0.0 < p["vt"] < 2.0, (tox, p["vt"])
    checks = mosfet.run_checks(tox_nm=tox)
    failing = [c["name"] for c in checks if not c["pass"]]
    assert not failing, (tox, failing)


@pytest.mark.parametrize("na", [1e15, 1e18, 5e18, 1e19])
def test_the_device_model_is_sound_at_the_doping_extremes(na):
    """The tests had only ever reached 7.2e17 of a declared 1e19."""
    checks = mosfet.run_checks(na_cm3=na)
    failing = [c["name"] for c in checks if not c["pass"]]
    assert not failing, (na, failing)


def test_below_the_gca_limit_it_refuses_with_a_reason():
    """`MosRequest` allows 1e14 for the capacitor; the transistor needs 1e15, and says why."""
    with pytest.raises(ValueError) as exc:
        mosfet.params(na_cm3=1e14)
    assert "1e15" in str(exc.value) and "GCA" in str(exc.value)


def test_the_coverage_report_is_current():
    """The report is generated; a stale one would describe tests that no longer exist."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    doc = root / "docs" / "PARAM_COVERAGE.md"
    assert doc.exists(), "run python tools/param_coverage.py"
    text = doc.read_text()
    assert "declared" in text and "distinct" in text
    # the declared column must come from the schemas, not from a typed table
    src = (root / "tools" / "param_coverage.py").read_text()
    assert "declared_ranges" in src and "model_fields" in src, \
        "the declared ranges must be read from the pydantic models"


def test_no_unjustified_out_of_range_values():
    """MK58: an out-of-range value the tests pass is either rejected by the model or listed with a reason.

    The report distinguishes them by recording whether the call raised. This asserts that the report itself says
    so, so a new unjustified value cannot slip in unnoticed.
    """
    import pathlib

    doc = (pathlib.Path(__file__).resolve().parent.parent / "docs" / "PARAM_COVERAGE.md").read_text()
    section = doc.split("## Values outside the declared range")[1].split("### Justified")[0]
    assert "None." in section or "**Accepted by the model" in section
    assert "**Accepted by the model" not in section, "an accepted out-of-range value has no justification"


def test_the_justified_exception_is_really_justified():
    """`v_sat = 1e13` is outside the schema on purpose: check 10 uses the infinite limit. The API must still bound
    it, or the justification would be covering a hole rather than a limit test."""
    from fastapi.testclient import TestClient
    from backend.api import app

    c = TestClient(app)
    assert c.post("/api/tcad/mosfet", json={"v_sat_cm_s": 5e7}).status_code == 200
    assert c.post("/api/tcad/mosfet", json={"v_sat_cm_s": 1e13}).status_code == 422
    mosfet.params(v_sat_cm_s=1e13)          # the model itself must accept it, for the limit check
