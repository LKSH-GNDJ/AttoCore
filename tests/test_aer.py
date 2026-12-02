"""AER router: golden-model semantics, RTL match, and the stated loss behaviour."""
import shutil
import pytest
from fastapi.testclient import TestClient
from backend.api import app
from backend.core import aer, rtl_verify

client = TestClient(app)


def _router(n=8, nd=8):
    r = aer.AerRouter(n, nd)
    for i in range(n):
        r.step([0] * n, 1, i, (1 << (i % nd)) | 1)
    return r


def test_one_packet_per_spike_and_no_loss_below_rate():
    n = 8
    r = _router(n)
    sent = []
    for burst in range(5):                       # every source spikes at once, then silence for N_SRC cycles
        out = [r.step([1] * n if c == 0 else [0] * n) for c in range(n + 2)]
        sent += [(s, m) for v, s, m, _ in out if v]
    assert r.drops == 0
    assert len(sent) == 5 * n
    assert sorted(s for s, _ in sent[:n]) == list(range(n))     # each source exactly once per burst


def test_round_robin_no_starvation():
    n = 4
    r = _router(n)
    order = []
    for _ in range(40):                          # every source spikes every cycle: overload
        v, s, m, d = r.step([1] * n)
        if v:
            order.append(s)
    counts = [order.count(i) for i in range(n)]
    assert max(counts) - min(counts) <= 1, counts
    assert r.drops > 0                           # overload is counted, not hidden


def test_table_write_visible_next_cycle_not_same_cycle():
    r = aer.AerRouter(2, 4)
    r.step([1, 0], 1, 0, 0b1010)                  # spike and table write in the same cycle
    v, s, m, _ = r.step([0, 0])                   # packet for source 0 now goes out with the NEW entry
    assert (v, s, m) == (1, 0, 0b1010)
    r2 = aer.AerRouter(2, 4)
    r2.step([0, 0], 1, 0, 0b0001)
    r2.step([1, 0])
    v, s, m, _ = r2.step([0, 0], 1, 0, 0b1111)    # selected this cycle: lookup sees the OLD value
    assert (v, s, m) == (1, 0, 0b0001)


def test_bad_arguments():
    with pytest.raises(ValueError):
        aer.AerRouter(0, 4)
    with pytest.raises(ValueError):
        aer.AerRouter(4, 4).step([0, 0])
    with pytest.raises(ValueError):
        aer.generate_test_vectors(n_src=4, n_dst=40, out_dir=".")


@pytest.mark.skipif(not shutil.which("iverilog"), reason="iverilog not installed")
@pytest.mark.slow
def test_rtl_matches_golden_on_default_and_overload():
    res = rtl_verify.sweep([51])
    aer_rows = [r for r in res["results"] if r["config"].startswith("aer")]
    assert len(aer_rows) == len(rtl_verify.AER_CONFIGS)
    assert all(r["passed"] for r in aer_rows), [r for r in aer_rows if not r["passed"]]


def test_chain_endpoint_and_validation():
    r = client.post("/api/aer/simulate", json={"n_cores": 3, "n_neurons": 6, "steps": 80, "p_spike": 0.4, "seed": 3}).json()
    assert r["n_cores"] == 3 and len(r["packets_sent"]) == 2 and len(r["raster"]) == 3
    assert r["verification"] == "golden-model"
    assert client.post("/api/aer/simulate", json={"n_cores": 9}).status_code == 422


def test_chain_conserves_packets():
    out = aer.simulate_chain(2, 6, 150, 0.4, 7)
    # every spike either became a packet or was merged and counted as a drop
    assert out["post_spikes"][0] == out["packets_sent"][0] + out["drops"][0]
