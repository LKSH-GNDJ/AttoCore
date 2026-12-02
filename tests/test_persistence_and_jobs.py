"""
tests/test_persistence_and_jobs.py

MK2: persistence.py had no direct test at all, and two operational holes:
  * every run stored its full trace as uncompressed JSON, with no retention - one maximum-size
    crossbar run added ~836 kB and nothing ever removed it;
  * GET /api/runs?limit=-1 returned every row (SQLite reads LIMIT -1 as "no limit").

And the long operations (sweep ~1 min, synth up to 2 min, calibrate ~2 min) were synchronous HTTP
handlers, so one visitor's sweep blocked another's. jobs.py runs them off the request thread.
"""
from __future__ import annotations
import time

import pytest
from fastapi.testclient import TestClient

from backend.core import jobs, persistence
from backend.api import app

client = TestClient(app)


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "DATA_DIR", tmp_path)
    monkeypatch.setattr(persistence, "DB_PATH", tmp_path / "runs.db")
    monkeypatch.setattr(persistence, "MAX_RUNS", 5)
    return tmp_path


# ---------------------------------------------------------------- persistence
def test_roundtrip_keeps_params_summary_and_trace(tmp_db):
    trace = {"spike_history": [[1, 0], [0, 1]], "v_history": [[1, 2], [3, 4]]}
    rid = persistence.save_run("crossbar", {"n_inputs": 2}, {"total_spikes": 2}, trace=trace)
    run = persistence.get_run(rid)
    assert run["params"] == {"n_inputs": 2} and run["summary"] == {"total_spikes": 2}
    assert run["trace"] == trace and run["has_trace"] is True


def test_trace_can_be_skipped_on_read(tmp_db):
    rid = persistence.save_run("crossbar", {}, {}, trace={"spike_history": [[1]]})
    run = persistence.get_run(rid, with_trace=False)
    assert run["trace"] is None and run["has_trace"] is True


def test_traces_are_stored_compressed(tmp_db):
    """A repetitive trace must land on disk far smaller than its JSON."""
    trace = {"spike_history": [[0] * 64 for _ in range(400)]}
    rid = persistence.save_run("crossbar", {}, {}, trace=trace)
    size = (tmp_db / "runs.db").stat().st_size
    assert size < len(str(trace)) / 4, size
    assert persistence.get_run(rid)["trace"] == trace


def test_retention_prunes_to_max_runs(tmp_db):
    for i in range(12):
        persistence.save_run("crossbar", {"i": i}, {})
    runs = persistence.list_runs(limit=500)
    assert len(runs) == 5
    assert [r["params"]["i"] for r in runs] == [11, 10, 9, 8, 7]      # newest kept, in order


def test_list_limit_is_clamped(tmp_db):
    for i in range(8):
        persistence.save_run("crossbar", {"i": i}, {})
    # SQLite reads LIMIT -1 as "no limit"; the model clamps to at least one row, the API rejects it.
    assert len(persistence.list_runs(limit=-1)) == 1
    assert len(persistence.list_runs(limit=2)) == 2
    assert len(persistence.list_runs(kind="crossbar", limit=3)) == 3
    assert persistence.list_runs(kind="stdp") == []


def test_stats_reports_the_file(tmp_db):
    persistence.save_run("crossbar", {}, {})
    s = persistence.stats()
    assert s["runs"] == 1 and s["max_runs"] == 5 and s["db_bytes"] > 0


def test_api_bounds_the_limit_and_exposes_stats(tmp_db):
    assert client.get("/api/runs?limit=-1").status_code == 422        # was 200 with every row
    assert client.get("/api/runs?limit=0").status_code == 422
    assert client.get("/api/runs?limit=501").status_code == 422
    assert client.get("/api/runs/stats").json()["max_runs"] == 5


def test_api_run_read_without_trace(tmp_db):
    rid = persistence.save_run("crossbar", {}, {}, trace={"spike_history": [[1]]})
    full = client.get(f"/api/runs/{rid}").json()
    light = client.get(f"/api/runs/{rid}?trace=false").json()
    assert full["trace"] == {"spike_history": [[1]]}
    assert light["trace"] is None and light["has_trace"] is True


# ---------------------------------------------------------------- jobs
def _wait(job_id, timeout=30.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_job_runs_and_returns_the_same_payload_as_the_sync_call():
    r = client.post("/api/jobs", json={"op": "tcad_quantum", "payload": {"na_cm3": 1e17, "tox_nm": 2.0}})
    assert r.status_code == 202
    job = _wait(r.json()["id"])
    assert job["status"] == "done"
    assert job["result"]["vt_classical"] == client.post("/api/tcad/quantum",
                                                        json={"na_cm3": 1e17, "tox_nm": 2.0}).json()["vt_classical"]


def test_job_error_is_reported_not_raised():
    """MK17: a payload that fails the schema is now a 422 at the boundary (review F9), so this uses one that
    passes the schema but fails inside the operation - a 7-row table is a legal string and an illegal fit."""
    r = client.post("/api/jobs", json={"op": "calibrate", "payload": {"csv": "vg,c\n0,1\n0.1,2\n0.2,2\n0.3,3\n0.4,4\n0.5,5\n0.6,6\n"}})
    assert r.status_code == 202, r.text
    job = _wait(r.json()["id"])
    assert job["status"] == "error" and job["error"]


def test_bad_payload_is_rejected_at_the_boundary():
    """The other half of MK17 F9: an out-of-range parameter never reaches a worker."""
    r = client.post("/api/jobs", json={"op": "tcad_quantum", "payload": {"na_cm3": 1.0}})
    assert r.status_code == 422 and "payload" in r.json()["detail"]


def test_unknown_op_is_rejected():
    assert client.post("/api/jobs", json={"op": "nope"}).status_code == 422


def test_job_listing_hides_results():
    jobs.register("_test_sleep", lambda p: {"ok": True}, "test op")
    jid = client.post("/api/jobs", json={"op": "_test_sleep", "payload": {}}).json()["id"]
    _wait(jid)
    listing = client.get("/api/jobs").json()
    assert any(j["id"] == jid for j in listing)
    assert all(j["result"] in (None, "<use GET /api/jobs/{id}>") for j in listing)


def test_job_404_for_unknown_id():
    assert client.get("/api/jobs/doesnotexist").status_code == 404


def test_ops_endpoint_lists_the_registered_work():
    ops = {o["op"] for o in client.get("/api/jobs/ops").json()["ops"]}
    assert {"verify_sweep", "verify_formal", "synth", "calibrate", "tcad_quantum"} <= ops
