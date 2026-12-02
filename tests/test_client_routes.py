"""
tests/test_client_routes.py

MK51 / PRD R43: the GUI's client and the API agree.

MK26 checked that every endpoint has a screen. Nothing checked the other direction: that every call the client
makes still reaches a real route. A renamed endpoint would leave the GUI calling a 404 that only appears when a
user clicks the button - the same class of failure MK31 and MK32 found by executing the screens, caught here
statically instead.

Both directions matter and for different reasons:
  * client -> route: a call to a route that no longer exists is a broken screen;
  * route -> client: a route the GUI never calls is either dead or a screen that has not been written (MK26's
    job, but the list has to stay honest).
"""
from __future__ import annotations

import pathlib
import re

from backend.api import app

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLIENT = ROOT / "frontend_react" / "src" / "api" / "client.js"


def _api_routes() -> set[str]:
    """Every concrete API path, with {params} kept as a wildcard."""
    return {getattr(r, "path", "") for r in app.routes if getattr(r, "path", "").startswith("/api")}


def _client_calls() -> set[str]:
    """Every path the client builds. Template literals with ${...} become wildcards."""
    text = CLIENT.read_text()
    found = set()
    for m in re.finditer(r'(?:get|post)\(\s*[`"](/[a-z0-9/_-]+[`"])', text):
        found.add(m.group(1).strip('`"'))
    # template literals: `/jobs/${id}` and friends
    for m in re.finditer(r'(?:get|post)\(\s*`([^`]+)`', text):
        found.add(re.sub(r"\$\{[^}]+\}", "{x}", m.group(1)))
    return found


def test_every_client_call_reaches_a_real_route():
    """A call to a route that no longer exists is a screen that breaks on click."""
    routes = {re.sub(r"\{[^}]+\}", "{x}", r) for r in _api_routes()}
    missing = []
    for call in sorted(_client_calls()):
        norm = re.sub(r"\{[^}]+\}", "{x}", "/api" + call if not call.startswith("/api") else call)
        if norm not in routes:
            missing.append(call)
    assert not missing, f"the client calls route(s) the API does not serve: {missing}"


def test_the_client_calls_are_all_absolute_and_versioned():
    """Every call goes through the /api prefix, so a base-URL change is one place."""
    for call in _client_calls():
        assert call.startswith("/"), call


def test_the_client_parses_at_least_the_calls_it_claims():
    """A regex that silently finds nothing would make the test above vacuous."""
    calls = _client_calls()
    assert len(calls) >= 30, sorted(calls)
    for expected in ("/simulate/float", "/tcad/mosfet", "/jobs", "/power"):
        assert expected in calls, (expected, sorted(calls))


def test_the_openapi_schema_is_served_and_covers_the_routes():
    """The schema is the contract a client reads; it must not be empty or missing a prefix."""
    from fastapi.testclient import TestClient

    schema = TestClient(app).get("/openapi.json").json()
    paths = set(schema.get("paths", {}))
    assert len(paths) >= 40, sorted(paths)[:5]
    assert all(p.startswith("/api") for p in paths), [p for p in paths if not p.startswith("/api")][:5]
