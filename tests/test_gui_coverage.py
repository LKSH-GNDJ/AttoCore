"""
tests/test_gui_coverage.py

MK26 / PRD R10 (and the §2 user stories): every number the API can produce should be reachable from a screen.

The gap this closes: MK12, MK13, MK15, MK18 and MK22-MK25 all shipped endpoints and no UI. The API grew by
fourteen routes and the GUI did not move, so a device engineer using the product could not reach eight
releases of work. That is a product defect even though every test passed.

The rule is deliberately narrow: an endpoint that produces a NUMBER a user would want must have a caller in
the frontend. Internal plumbing (health, jobs, runs, tokens) is exempt by explicit list, so adding an
exemption is a deliberate act.
"""
from __future__ import annotations

import pathlib
import re

from fastapi.testclient import TestClient

from backend.api import app

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend_react" / "src"

# Endpoints that are plumbing rather than a number a user reads. Each needs a reason.
INTERNAL = {
    "/api/health",          # liveness probe
    "/api/jobs",            # the job queue itself; its results are fetched per job
    "/api/runs",            # run history storage
    "/api/verify/tool",     # tool availability, surfaced through /api/status
    "/api/crossbar/simulate",  # superseded in the UI by the STDP lab, still used by the API tests
    "/api/stdp/lut",        # a helper the STDP screen calls indirectly
}


def _api_routes() -> set[str]:
    return {r.path for r in app.routes if getattr(r, "path", "").startswith("/api")
            and "{" not in getattr(r, "path", "")}


def _frontend_calls() -> set[str]:
    text = " ".join(p.read_text() for p in SRC.rglob("*.js*"))
    called = {f"/api{m}" for m in re.findall(r'(?:get|post)\("(/[a-zA-Z0-9/_-]+)"', text)}
    called |= {f"/api{m}" for m in re.findall(r'(?:get|post)\(`(/[a-zA-Z0-9/_-]+)`', text)}
    return called


def test_every_number_producing_endpoint_has_a_screen():
    missing = sorted(_api_routes() - _frontend_calls() - INTERNAL)
    assert not missing, f"endpoint(s) no screen reaches: {missing}"


def test_the_internal_list_is_not_stale():
    """An exemption for an endpoint that no longer exists is a hole nobody is watching."""
    routes = _api_routes()
    stale = sorted(INTERNAL - routes)
    assert not stale, f"exempted endpoint(s) that no longer exist: {stale}"


def test_the_device_chain_tab_exists_and_is_registered():
    app_jsx = (SRC / "App.jsx").read_text()
    assert "DeviceChain" in app_jsx
    assert '"Device Chain"' in app_jsx
    assert (SRC / "components" / "DeviceChain.jsx").exists()


def test_every_endpoint_the_device_chain_calls_answers():
    """The tab must not point at a route that 422s on its own defaults."""
    client = TestClient(app)
    assert client.get("/api/tcad/consistency").status_code == 200
    for path in ("/api/tcad/shortchannel", "/api/benchmark/traps", "/api/benchmark/knobs",
                 "/api/benchmark/knobs/vg"):
        assert client.post(path, json={}).status_code == 200, path


def test_each_newly_surfaced_payload_carries_its_checks():
    """A screen showing numbers without the checks behind them is the thing R10 exists to prevent."""
    client = TestClient(app)
    for path, method in (("/api/tcad/consistency", "get"), ("/api/tcad/shortchannel", "post"),
                         ("/api/benchmark/traps", "post"), ("/api/benchmark/knobs", "post"),
                         ("/api/benchmark/knobs/vg", "post")):
        r = getattr(client, method)(path, **({} if method == "get" else {"json": {}}))
        body = r.json()
        assert body.get("checks"), path
        assert all("pass" in c for c in body["checks"]), path
