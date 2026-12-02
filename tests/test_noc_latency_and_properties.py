"""
tests/test_noc_latency_and_properties.py

MK2 regressions for backend/core/noc.py. Before MK2 the mesh model:
  * instrumented latency (`lat`, `born`) and then threw it away, so nothing was ever reported;
  * skipped the lossless/in-order check entirely once a run injected 256+ packets, because the
    flit's `line` field is 8 bits - which meant the DEFAULT /api/noc/simulate request (719 packets)
    returned properties: null.

The check now follows each packet by a uid that never enters the flit, so it works at any load. The
tests below prove both that it passes on a good model AND that it fails on a deliberately broken one:
a property check that cannot fail is not a check.
"""
from __future__ import annotations
import pytest

from backend.core import noc


def test_latency_is_measured():
    res = noc.run_traffic(2, 2, 2, cycles=80, p_inject=0.5, mode="uniform", seed=1)
    lat = res["latency"]
    assert lat["measured"] > 0
    assert lat["mean"] >= 1.0                 # at least the injection edge
    assert lat["max"] >= lat["mean"]
    assert lat["measured"] <= res["injected"]


def test_latency_grows_with_distance():
    """A corner-to-corner hop in a 1x4 line must take longer on average than a 1x1 mesh."""
    small = noc.run_traffic(1, 1, 2, cycles=60, p_inject=0.5, seed=3)["latency"]["mean"]
    line = noc.run_traffic(1, 4, 2, cycles=60, p_inject=0.5, seed=3)["latency"]["mean"]
    assert line > small


def test_properties_are_checked_on_a_heavy_run():
    """The default API request injects ~700 packets. Every one must be checked, not skipped."""
    res = noc.run_traffic(3, 3, 2, cycles=200, p_inject=0.5, mode="uniform", seed=61)
    assert res["injected"] > 256               # the case MK2 fixes
    props = noc.check_properties(res)
    assert props["checked"] == res["injected"]
    assert props["lost"] == 0 and props["duplicated"] == 0 and props["misdelivered"] == 0
    assert props["in_order"] is True and props["drained"] is True and props["overflows"] == 0


def test_latency_is_a_real_distribution_under_back_pressure():
    """Depth 2 + hotspot traffic must queue: the tail is much worse than the mean."""
    res = noc.run_traffic(8, 8, 2, cycles=300, p_inject=0.9, mode="hotspot", seed=2)
    lat = res["latency"]
    assert lat["max"] > 2 * lat["mean"]
    assert res["stalls"] > 0


def test_property_check_catches_a_dropped_packet(monkeypatch):
    """Mutant: the model silently drops every 10th ejection. check_properties must see it."""
    original = noc.Noc.step

    def leaky_step(self, inject):
        ejects, ready = original(self, inject)
        for i in range(len(ejects)):
            if ejects[i] is not None and (self.ejected % 10 == 0):
                self.delivered.pop()           # the ejection is logged then lost
                ejects[i] = None
                self.ejected -= 1
        return ejects, ready

    monkeypatch.setattr(noc.Noc, "step", leaky_step)
    res = noc.run_traffic(2, 2, 2, cycles=80, p_inject=0.8, seed=5)
    props = noc.check_properties(res)
    assert props["lost"] > 0


def test_property_check_catches_a_reordered_packet():
    """Mutant: two deliveries of the same (src, dst) pair are swapped in the delivery log.

    Done on the log rather than on the model's ejects on purpose: swapping ejects trips the model's
    own "ejected at the wrong node" invariant first, which would test the wrong thing.
    """
    res = noc.run_traffic(1, 4, 4, cycles=120, p_inject=1.0, seed=7)
    assert noc.check_properties(res)["in_order"] is True        # the clean run is in order

    meta = res["meta"]
    seen = set()
    for i in range(len(res["delivered"]) - 1):
        a, b = res["delivered"][i], res["delivered"][i + 1]
        if a[1] is None or b[1] is None:
            continue
        pa, pb = meta[a[1]][:2], meta[b[1]][:2]
        if pa == pb and a[0] == b[0] and pa not in seen:        # same pair, same destination, first swap only
            seen.add(pa)
            res["delivered"][i], res["delivered"][i + 1] = b, a
    assert seen, "the run had no two consecutive deliveries of the same (src, dst) pair"
    props = noc.check_properties(res)
    assert props["in_order"] is False


@pytest.mark.parametrize("rows,cols,depth,p,mode,seed", [(2, 2, 2, 0.5, "uniform", 1), (3, 3, 4, 0.9, "hotspot", 2),
                                                          (4, 4, 3, 0.7, "hotspot", 3)])
def test_uid_tracking_does_not_change_the_traffic(rows, cols, depth, p, mode, seed):
    """The uid is a parallel tag: the flits in the vectors must still be 16-bit packets."""
    res = noc.run_traffic(rows, cols, depth, cycles=50, p_inject=p, mode=mode, seed=seed)
    for cycle in res["inj"]:
        for v in cycle:
            if v is not None:
                flit, uid = v
                assert isinstance(flit, int) and 0 <= flit < (1 << 16)
                assert isinstance(uid, int)
    for cycle in res["ej"]:
        for v in cycle:
            assert v is None or isinstance(v, int)
