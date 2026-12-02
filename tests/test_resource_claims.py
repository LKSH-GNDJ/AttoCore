"""Audit F8: the resource numbers the README quotes for the STDP engine are re-measured, not inherited.

At MK78 the README still quoted 379 / 433 / 601 LUTs for 4x4 - the numbers of the one-bit-flag engine that MK9/MK10
replaced. The shipped counter engine needs 3142 / 5562 / 8607. Nothing compared the claim with the tool, so it sat
there for several releases. This does, for the cheapest configuration."""
import pathlib
import re
import shutil

import pytest

from backend.core import synth

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _claim() -> int:
    m = re.search(r"STDP 4x4 on iCE40[^=]*=\s*(\d+)\s*/", (ROOT / "README.md").read_text())
    assert m, "README no longer states the STDP 4x4 LUT count in the expected form"
    return int(m.group(1))


@pytest.mark.slow
@pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")
def test_readme_stdp_4x4_one_lane_lut_count_matches_yosys():
    r = synth.synthesise("stdp_update", "ice40", {"N_INPUTS": 4, "N_NEURONS": 4, "LANES": 1})
    assert r["status"] == "ok", r
    claimed = _claim()
    assert abs(r["luts"] - claimed) <= 0.1 * claimed, f"README says {claimed} LUTs, Yosys says {r['luts']}"


def test_readme_does_not_still_quote_the_retired_flag_engine_as_current():
    text = (ROOT / "README.md").read_text()
    for stale in ("379 / 433 / 601 LUTs at 1 / 2 / 4 lanes;", "8x8 = 1359 / 1538 / 1828;"):
        assert stale not in text.replace("were for the one-bit-flag engine", ""), stale
