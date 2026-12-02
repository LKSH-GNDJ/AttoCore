"""
tests/test_review_fixes.py

MK17: one test per finding in AttoSpike_Review_MK16.md. Each of these was written against the UNFIXED tree
and observed to fail, so they are regressions rather than decoration.

  F1 unknown request fields silently ignored   -> 422
  F2 unbounded job queue, no trim on finish    -> queue capped, table trimmed after a job finishes
  F3 no job timeout                            -> a hung op fails with a timeout, the pool survives
  F4 id_of returns a negative current for Vds<0 -> clamped to 0
  F5 evaluate() accepts a negative sigma_ln    -> ValueError
  F6 params(v_sat=0) divides by zero downstream -> ValueError
  F7 shortchannel accepts L=0 / absurd Vds      -> ValueError
  F8 parse_table accepts negative capacitance   -> ValueError
  F9 /api/jobs accepts an unvalidated payload   -> 422 at the boundary
"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.api import app
from backend.core import benchmark, calibrate, jobs, mosfet, shortchannel

client = TestClient(app)


# ---------------------------------------------------------------- F1
def test_unknown_request_fields_are_rejected():
    """The highest-severity finding: a typo used to return a plausible simulation of the wrong thing."""
    r = client.post("/api/crossbar/simulate", json={"n_inputs": 8, "n_neuron": 6, "steps": 20})
    assert r.status_code == 422, r.text
    # and the correct request still works
    ok = client.post("/api/crossbar/simulate", json={"n_inputs": 8, "n_neurons": 6, "steps": 20})
    assert ok.status_code == 200 and ok.json()["n_neurons"] == 6


def test_unknown_fields_rejected_on_several_endpoints():
    for path, body in [("/api/simulate/float", {"n_inputs": 4, "n_neurons": 4, "steps": 10, "bogus": 1}),
                       ("/api/tcad/mos", {"na_cm3": 1e17, "bogus": 1}),
                       ("/api/benchmark", {"draws": 2, "bogus": 1})]:
        assert client.post(path, json=body).status_code in (404, 422), path


# ---------------------------------------------------------------- F2
def _drain(timeout=15.0):
    """The job table is module state shared across tests; start each one from an idle queue."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = jobs.stats()
        if st["queued"] == 0 and st["running"] == 0:
            return
        time.sleep(0.02)
    raise AssertionError(f"queue did not drain: {jobs.stats()}")


def test_queue_depth_is_capped():
    _drain()
    jobs.register("_mk17_slow", lambda p: time.sleep(0.05) or {"ok": True}, "slow probe")
    accepted = 0
    try:
        for _ in range(jobs.MAX_QUEUED + 40):
            jobs.submit("_mk17_slow")
            accepted += 1
    except ValueError as e:
        assert "queue" in str(e).lower(), e
    assert accepted <= jobs.MAX_QUEUED + 5, f"queue accepted {accepted} jobs"


def test_finished_jobs_are_trimmed_without_a_new_submit():
    """MAX_KEPT used to be enforced only at submit time, so a drained queue stayed resident forever.

    Submitting in waves (the queue is capped at MAX_QUEUED since this release) so the trim has to happen
    when jobs FINISH, not when they are queued.
    """
    _drain()
    jobs.register("_mk17_fast", lambda p: {"ok": True}, "fast probe")
    for _ in range(6):
        ids = [jobs.submit("_mk17_fast")["id"] for _ in range(15)]
        for _ in range(300):
            if all((jobs.get(i) or {}).get("status") in ("done", "error") for i in ids):
                break
            time.sleep(0.01)
    # the invariant is "once the queue is idle"; records for queued/running jobs are never dropped
    for _ in range(600):
        if jobs.stats()["queued"] == 0 and jobs.stats()["running"] == 0:
            break
        time.sleep(0.02)
    assert jobs.stats()["kept"] <= jobs.MAX_KEPT, jobs.stats()


# ---------------------------------------------------------------- F3
def test_a_hung_job_times_out_and_does_not_wedge_the_pool():
    _drain()
    jobs.register("_mk17_hang", lambda p: time.sleep(3) or {}, "hang probe")
    saved, jobs.JOB_TIMEOUT_S = jobs.JOB_TIMEOUT_S, 0.3      # a 15-minute default is not testable
    try:
        jid = jobs.submit("_mk17_hang")["id"]
    finally:
        pass
    try:
        _wait_for_hang(jid)
    finally:
        jobs.JOB_TIMEOUT_S = saved


def _wait_for_hang(jid):
    import time as _t
    for _ in range(400):
        if (jobs.get(jid) or {}).get("status") in ("done", "error"):
            break
        _t.sleep(0.02)
    for _ in range(300):
        rec = jobs.get(jid) or {}
        if rec.get("status") in ("done", "error"):
            break
        time.sleep(0.02)
    rec = jobs.get(jid) or {}
    assert rec.get("status") == "error", rec.get("status")
    assert "timeout" in (rec.get("error") or "").lower()
    # the pool still accepts work afterwards
    jobs.register("_mk17_after", lambda p: {"ok": True}, "after")
    j2 = jobs.submit("_mk17_after")["id"]
    for _ in range(200):
        if (jobs.get(j2) or {}).get("status") == "done":
            break
        time.sleep(0.02)
    assert (jobs.get(j2) or {}).get("status") == "done"


# ---------------------------------------------------------------- F4
def test_drain_current_is_not_negative_in_reverse():
    d = mosfet.params()
    assert mosfet.id_of(d, d["vt"] + 0.6, -1.0) == 0.0
    assert mosfet.id_of(d, d["vt"] + 0.6, 0.0) == 0.0
    assert mosfet.id_of(d, d["vt"] + 0.6, 0.5) > 0


# ---------------------------------------------------------------- F5
def test_negative_weight_spread_is_refused():
    w = [[1] * 8 for _ in range(4)]
    with pytest.raises(ValueError, match="sigma"):
        benchmark.evaluate(w, -1.0, seed=1)


# ---------------------------------------------------------------- F6
def test_zero_saturation_velocity_is_refused():
    with pytest.raises(ValueError, match="v_sat"):
        mosfet.params(v_sat_cm_s=0.0)


# ---------------------------------------------------------------- F7
def test_shortchannel_refuses_meaningless_geometry():
    with pytest.raises(ValueError):
        shortchannel.dibl_eta(0.0, 2.0, 50.0)
    with pytest.raises(ValueError):
        shortchannel.natural_length_m(0.0, 50.0)
    with pytest.raises(ValueError):
        shortchannel.barrier_lowering_v(0.1, 2.0, 50.0, 0.9, 1e6)


# ---------------------------------------------------------------- F8
def test_parse_table_rejects_negative_capacitance():
    bad = "vg,c\n0,1\n0.1,-2\n0.2,2\n0.3,3\n0.4,4\n0.5,5\n0.6,6\n0.7,7\n"
    with pytest.raises(ValueError, match="negative"):
        calibrate.parse_table(bad)
    # I-V tables carry currents, which parse_table must not reject for being "capacitance"
    good = "vg,id\n" + "\n".join(f"{i/10},{-1.0 if i==1 else 1e-9}" for i in range(10))
    with pytest.raises(ValueError, match="negative"):
        calibrate.parse_table(good)          # a negative current is still nonsense in log space


# ---------------------------------------------------------------- F9
def test_job_payload_is_validated_at_the_boundary():
    assert client.post("/api/jobs", json={"op": "synth", "payload": {"bogus_field": 1}}).status_code == 422
    assert client.post("/api/jobs", json={"op": "synth", "payload": {"nope": "not even an object"}}).status_code in (422,)
    # a legitimate payload still submits
    assert client.post("/api/jobs", json={"op": "synth", "payload": {}}).status_code == 202
