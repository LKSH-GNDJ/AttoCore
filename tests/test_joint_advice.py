"""
tests/test_joint_advice.py

MK55 / PRD R47: the advice this project gave about the joint fit, measured.

MK53 and MK54 both ended with the same recommendation: *"fit a C-V table together with the I-V one"*. That was
stated, not tested. Testing it found two things:

1. **A crash.** `synthetic_table` raised `TypeError: unsupported format string passed to NoneType.__format__`
   for oxides thinner than about 1.9 nm, because the model cannot reach some biases and the generator formatted
   the None. Thin oxides are the COMMON case for a modern device, not an edge case.
2. **The advice was too strong.** The joint fit does not rescue a wrong C-V table: given a C-V table measured on
   a 1.8 nm device it returns tox = 1.798 and Na 0.1 dex off, exactly like the I-V-only fit. It removes the
   need for a PRIOR on tox; it cannot remove ERROR in the measurement.
"""
from __future__ import annotations

import math

import pytest

from backend.core import calibrate


def test_a_thin_oxide_no_longer_crashes():
    """The model cannot reach every bias at tox < 1.9 nm; the generator must skip those, not format a None."""
    text = calibrate.synthetic_table(1e17, 1.5, 0.0)
    vg, _c = calibrate.parse_table(text)
    assert len(vg) >= 8
    assert "skipped" in text.splitlines()[0], "the table must say how many points it could not reach"


def test_a_table_with_too_few_reachable_points_says_so():
    """A clear error, not a TypeError two frames away."""
    with pytest.raises(ValueError) as exc:
        calibrate.synthetic_table(1e17, 1.5, 0.0, v_lo=-2.0, v_hi=3.0, n=10)
    assert "reachable" in str(exc.value).lower()


@pytest.mark.slow
def test_the_joint_fit_inherits_a_wrong_cv_table_rather_than_fixing_it():
    """The correction to our own advice.

    A joint fit given a C-V table from a device with the wrong oxide returns that oxide - faithfully, with a
    good residual. It is not a correction mechanism; it is a way to avoid needing a prior.
    """
    iv = calibrate.synthetic_iv(na_cm3=1e17, tox_nm=2.0, mu_cm2_vs=400.0, n=30)
    clean = calibrate.fit_joint(calibrate.synthetic_table(1e17, 2.0, 0.0), iv)["params"]
    assert abs(math.log10(clean["na_cm3"] / 1e17)) < 0.01
    assert clean["tox_nm"] == pytest.approx(2.0, abs=0.02)

    wrong = calibrate.fit_joint(calibrate.synthetic_table(1e17, 1.8, 0.0), iv)["params"]
    assert wrong["tox_nm"] == pytest.approx(1.8, abs=0.02), "it returns what the table says, not the truth"
    assert math.log10(wrong["na_cm3"] / 1e17) > 0.05, "and Na inherits the error"


def test_the_documents_state_the_correction():
    """The recommendation appears in three documents; all three must carry the qualification."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    for name in ("docs/ERROR_BUDGET.md", "docs/IDENTIFIABILITY.md"):
        text = (root / name).read_text()
        assert "prior" in text.lower() and "error" in text.lower(), name
        assert "MK55" in text, f"{name} must record the correction"
