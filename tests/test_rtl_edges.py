"""
tests/test_rtl_edges.py

MK46 / PRD R38: the edge configurations are guarded, and the claim about them is true.

My own "lacking areas" list said the large configurations were "only exercised through the large sweep, not as
standing tests". That was wrong - MK28 parametrised each one. What was missing is that nothing guarded them,
nothing recorded why they are slow, and one user-visible string still claimed the opposite.
"""
from __future__ import annotations

import pathlib


from backend.api import COMPONENT_STATUS
from backend.core import rtl_verify as rv

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_every_large_configuration_is_a_standing_test():
    """The parametrisation is derived from BIG_CONFIGS, so a new configuration cannot arrive without a test."""
    src = (ROOT / "tests" / "test_v10.py").read_text()
    assert '@pytest.mark.parametrize("cfg", rv.BIG_CONFIGS' in src
    assert "def test_big_config_matches_golden(cfg):" in src


def test_the_large_configurations_are_marked_slow():
    """179 s for one configuration: they belong in the slow shard, and the marker must not be dropped."""
    src = (ROOT / "tests" / "test_v10.py").read_text()
    block = src.split("def test_big_config_matches_golden")[0]
    assert "@pytest.mark.slow" in block.split("@needs_sim")[-1], "the big-config test must stay slow-marked"
    cfg = (ROOT / "pyproject.toml").read_text()
    assert "slow:" in cfg or "slow" in cfg, "the slow marker must be registered"


def test_the_hardest_configuration_still_exists():
    """Deleting the 32x32/16-lane case would silently drop the thing that took twelve releases to verify."""
    assert (32, 32, 6, 2, 16) in rv.BIG_CONFIGS
    assert (10, 13, 6, 2, 8) in rv.BIG_CONFIGS, "the non-square configuration must stay"


def test_the_coverage_claim_is_actually_covered():
    """'lanes above 4 and sizes above 8x8' must be present in the list, not just in the prose."""
    assert any(ln > 4 for (_ni, _nn, _w, _s, ln) in rv.BIG_CONFIGS), "no configuration above 4 lanes"
    assert any(ni > 8 or nn > 8 for (ni, nn, _w, _s, _ln) in rv.BIG_CONFIGS), "no configuration above 8x8"


def test_no_component_claims_the_large_configurations_are_unverified():
    """The evidence string is served to the GUI, so a stale claim there is a falsehood shown to a user."""
    for c in COMPONENT_STATUS:
        ev = c.get("evidence", "")
        assert "above 4 and sizes above 8x8 are not simulated" not in ev, c["name"]
        if "lane" in ev.lower():
            assert "32x32" in ev, c["name"]


def test_the_runtime_table_is_documented():
    doc = (ROOT / "docs" / "RTL_EDGES.md").read_text()
    assert "179 s" in doc, "the measured runtime of the hardest case must be recorded"
    assert "not re-measured in MK46" in doc, "the table must say what it did NOT measure"
