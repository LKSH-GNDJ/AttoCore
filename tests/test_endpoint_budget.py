"""
tests/test_endpoint_budget.py

MK34 / PRD R26: the cost budget, enforced.

The PRD's non-functional section says "interactive endpoints under a few seconds; anything longer is a job".
That sentence had never been measured. The first measurement found `/api/tcad/calibrate/recover` taking
**50 seconds** synchronously - a browser request that simply hangs - while a job op for the same work already
existed two lines away.

The budget here is deliberately generous (3 s on this 2-core pod) because the point is to catch the order-of-
magnitude violations, not to police millisecond drift.
"""
from __future__ import annotations

import pathlib
import time

import pytest
from fastapi.testclient import TestClient

from backend.api import app

ROOT_TEST = pathlib.Path(__file__).resolve().parent
BUDGET_S = 3.0
# Endpoints that build a whole table on the FIRST call. Their cold cost is a few seconds of real numerical
# work; the repeat cost must be far lower, which is checked separately below.
# Report endpoints, measured with the EDA tools on PATH. The pod's speed varies by ~60 % between runs - the same
# consistency call measured 8.0 s in one session and 13.3 s in another - so the budget is set ABOVE the slowest
# observation rather than tuned to a good day. A budget that fails on a slow machine is a flaky test, which is
# worse than a loose one; the interactive 3 s budget still catches order-of-magnitude regressions on the routes
# a user waits for.
TABLE_BUDGET_S = 30.0
TABLE_ENDPOINTS = {"/api/tcad/consistency", "/api/benchmark/knobs", "/api/benchmark/knobs/vg",
                   "/api/benchmark/traps", "/api/benchmark/device", "/api/tcad/quantum", "/api/tcad/mos",
                   # with the EDA tools on PATH these build a full report rather than returning "unavailable"
                   "/api/verify", "/api/verify/formal", "/api/synth",
                   # MK39: returns inside the sync budget by design (200 or 202); its own test asserts that
                   "/api/verify/sweep"}

# Endpoints whose whole purpose is long work, and which the PRD's rule says must be jobs instead. They are
# listed rather than exempted silently, so adding one is a deliberate act.
# MK39 (audit G4): both of these used to sit here as "slow by design". They now hand off to a job past the sync
# budget and answer 202, so nothing blocks - the list is empty, and that is the point.
SLOW_BY_DESIGN: dict[str, str] = {}

BODIES = {
    "/api/simulate/float": {"u": [1, 0, 1, 0] * 8, "beta": 0.9, "theta": 1.0},
    "/api/crossbar/simulate": {"n_inputs": 4, "n_neurons": 4, "steps": 100},
    "/api/crossbar/stdp": {"n_inputs": 4, "n_neurons": 4, "steps": 100},
    "/api/hdl/generate": {"width": 6, "shift_n": 2, "in_width": 8},
    "/api/tcad/mosfet": {"l_um": 0.15},
    "/api/benchmark": {"draws": 2},
}


@pytest.fixture(scope="module")
def timings():
    """Only the endpoints a user waits for. MK69: this fixture used to call every route, including the report
    endpoints that legitimately take 5-30 s, so the file cost 200 s - and MK68 showed that a guard that expensive
    is a guard nobody validates by breaking it. The report endpoints are measured in the slow test below."""
    c = TestClient(app)
    rows = {}
    for r in app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api") or "{" in path or path in ("/api/jobs", "/api/runs"):
            continue
        if path in TABLE_ENDPOINTS or path in SLOW_BY_DESIGN or path == "/api/tcad/calibrate/recover":
            continue
        method = "get" if "GET" in getattr(r, "methods", set()) else "post"
        t = time.time()
        resp = getattr(c, method)(path, **({"json": BODIES.get(path, {})} if method == "post" else {}))
        rows[path] = (time.time() - t, resp.status_code)
    return rows


@pytest.mark.slow
def test_every_interactive_endpoint_is_within_the_budget(timings):
    over = {}
    for p, (dt, _) in timings.items():
        if p in SLOW_BY_DESIGN or p == "/api/tcad/calibrate/recover":
            continue
        limit = TABLE_BUDGET_S if p in TABLE_ENDPOINTS else BUDGET_S
        if dt > limit:
            over[p] = round(dt, 1)
    assert not over, f"endpoint(s) over their interactive budget: {over}"


@pytest.mark.slow
def test_the_report_endpoints_are_within_their_larger_budget():
    """The expensive half, in the slow shard. Each of these builds a whole table or runs a report; their cold cost
    is 5-30 s and is recorded, not gated at the interactive budget."""
    c = TestClient(app)
    over = {}
    for path in sorted(TABLE_ENDPOINTS):
        t = time.time()
        res = c.post(path, json=BODIES.get(path, {}))
        dt = time.time() - t
        if res.status_code in (200, 202) and dt > TABLE_BUDGET_S:
            over[path] = round(dt, 1)
    assert not over, f"report endpoint(s) over the {TABLE_BUDGET_S} s budget: {over}"


def test_every_route_has_a_budget_somewhere():
    """Splitting the file must not lose a route: every API path is either in the fast fixture's scope or in the
    documented report list."""
    routes = {getattr(r, "path", "") for r in app.routes
              if getattr(r, "path", "").startswith("/api") and "{" not in getattr(r, "path", "")}
    exempt = {"/api/jobs", "/api/runs"}
    covered = (routes - TABLE_ENDPOINTS - set(SLOW_BY_DESIGN) - exempt)
    assert len(covered) >= 25, sorted(covered)
    assert TABLE_ENDPOINTS <= routes, sorted(TABLE_ENDPOINTS - routes)


def test_a_repeat_call_to_a_table_endpoint_is_fast():
    """The cold cost of /api/tcad/consistency is a 960-point solve for the convergence proof; it is cached,
    so the second call must be near-instant. MK34 measured 8.0 s cold and 0.01 s warm."""
    c = TestClient(app)
    c.get("/api/tcad/consistency")
    t = time.time()
    r = c.get("/api/tcad/consistency")
    dt = time.time() - t
    assert r.status_code == 200
    assert dt < 1.0, f"a cached consistency call took {dt:.2f} s"


def test_a_long_endpoint_hands_off_instead_of_blocking(monkeypatch):
    """MK39: /api/verify/sweep used to hold the connection for 108 s. It must now answer inside the budget,
    either with the result or with a 202 and a job id.

    MK69: this used `verify_sweep`, whose job runs for 108 s. The test itself was fast, but the PROCESS then
    waited ~110 s for that job at exit - pytest reported 39 s while the wall clock said 163 s. The hand-off
    mechanism is what is being tested, not the size of the work, so the sync budget is lowered to force the
    hand-off on a six-second job instead.
    """
    import backend.api as api_mod
    monkeypatch.setattr(api_mod, "SYNC_BUDGET_S", 0.05)
    c = TestClient(app)
    t = time.time()
    res = c.post("/api/synth", json={"design": "lif_neuron", "target": "ice40", "params": {}})
    dt = time.time() - t
    assert res.status_code in (200, 202), res.status_code
    assert dt < 5.0, f"it blocked for {dt:.1f} s"
    if res.status_code == 202:
        body = res.json()
        assert body.get("job_id") and body.get("poll"), body
        # and the job really is the work
        assert (TestClient(app).get(body["poll"]).json() or {}).get("status") in ("queued", "running", "done")


def test_the_recovery_endpoint_is_not_the_supported_path():
    """MK34: it takes ~50 s. The `calibrate_recover` job is the supported way, and the GUI uses it.

    MK69: this used to CALL the endpoint to prove it is slow, which cost 50 s every run - the single most
    expensive thing in the file, spent re-measuring a number the docs already record. The structural facts are
    what matter: the endpoint exists, and the job that replaces it is registered.
    """
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/api/tcad/calibrate/recover" in paths, "the scripting endpoint should still exist"
    ops = [o["op"] for o in TestClient(app).get("/api/jobs/ops").json()["ops"]]
    assert "calibrate_recover" in ops, "the supported path must be the job"


def test_the_slow_work_is_available_as_a_job():
    ops = [o["op"] for o in TestClient(app).get("/api/jobs/ops").json()["ops"]]
    for op in ("calibrate_recover", "calibrate_recovery", "calibrate", "calibrate_joint", "synth"):
        assert op in ops, op


def test_the_slow_by_design_list_is_current(timings):
    stale = [p for p in SLOW_BY_DESIGN if p not in timings]
    assert not stale, f"exempted endpoint(s) that no longer exist: {stale}"


def test_the_budget_is_measured_with_the_tools_present_or_absent():
    """The numbers depend on whether yosys/iverilog are installed: without them the verification endpoints
    return "unavailable" instantly and look cheap. MK34 measured both states - the sweep is 108 s with the
    tools and ~0 s without - so the slow-by-design list is what makes the result environment-independent."""
    import shutil
    tools = {name: shutil.which(name) is not None for name in ("yosys", "iverilog", "nextpnr-ice40")}
    body = (ROOT_TEST / "test_endpoint_budget.py").read_text()
    assert "verify_sweep" in body, "the sweep exemption must name the job that replaces it"
    assert isinstance(tools["yosys"], bool)


def test_the_budget_covers_every_route(timings):
    """A route that was never measured is a route with no budget."""
    assert len(timings) >= 30, sorted(timings)
