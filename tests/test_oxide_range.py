"""
tests/test_oxide_range.py

MK56 / PRD R48: the C-V fit across the oxide range, including the thin end.

MK55 found that `synthetic_table` crashed for every oxide below ~1.9 nm. The reason it survived so long is
visible in the tests: **every recovery study in the project used tox = 2.0 nm**. Nothing exercised the thin end,
where a modern device lives, so nothing noticed that the generator could not produce a table there.

Measured after the fix: the FIT was never broken - it recovers tox to 0.00 % and Na to 0.0015 dex at 1.5 nm.
Only the generator was. That is worth knowing and worth keeping, so this file covers the range.
"""
from __future__ import annotations

import pytest

from backend.core import calibrate

OXIDES = [1.5, 1.8, 2.0, 3.0, 5.0]


@pytest.mark.parametrize("tox", OXIDES)
def test_the_generator_produces_a_usable_table_at_every_oxide(tox):
    """The fast half: a table that parses, with enough points to fit."""
    text = calibrate.synthetic_table(1e17, tox, 0.0)
    vg, _c = calibrate.parse_table(text)
    assert len(vg) >= 8, (tox, len(vg))
    assert max(vg) > 0, "the table must reach positive gate bias"


@pytest.mark.parametrize("tox", OXIDES)
@pytest.mark.slow
def test_the_fit_recovers_the_oxide_across_the_range(tox):
    """The slow half: the fit itself, at each oxide. About 50 s each, so the slow shard.

    This is the test that would have caught the MK55 crash, and it also states the fit's accuracy where nobody
    had looked: the thin end is as good as the middle.
    """
    r = calibrate.recover(na_cm3=1e17, tox_nm=tox, dv_v=0.0)
    e = r["error"]
    assert abs(e["log10_na_dex"]) < 0.02, (tox, e)
    assert abs(e["tox_rel"]) < 0.02, (tox, e)
    assert r["rms_rel"] < 0.01, (tox, r["rms_rel"])


def test_the_study_can_vary_the_oxide():
    """A study that only ever runs at 2.0 nm is a study of one device - which is why the thin end went unmeasured.

    The default stays at 2.0 nm (each fit is 35-50 s, so the default study must stay small), but the oxide is now
    an AXIS: a caller can widen it, and the rows report which oxides were used.
    """
    import inspect
    sig = inspect.signature(calibrate.recovery_study)
    assert "oxides" in sig.parameters
    assert sig.parameters["oxides"].default == (2.0,), "the default must stay cheap"
    src = inspect.getsource(calibrate.recovery_study)
    assert "tox_nm=tox" in src, "the axis must actually reach the fit"
