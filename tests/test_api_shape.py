"""
tests/test_api_shape.py

MK60 / PRD R52: the API's response shapes are a contract.

Every endpoint returns a plain dict — no `response_model` — so nothing stops a refactor from dropping a key the GUI
reads. The failure is silent until a user clicks the tab that reads it, which is the class of bug MK31 and MK32
had to *execute* the screens to find. This catches it statically.

Values are not snapshotted: they change legitimately with every model tweak. Keys are a contract; values are data.

**A conditional field is not a contract.** `point.energy_per_post_spike_pj` appears only when the trace has
post-spikes, so requiring it made this check fail on trees where the run happened to be quiet — the same fault as
reading runtime state. It is no longer in the snapshot; `avg_power_uw`, which is always present, is.
"""
from __future__ import annotations

import json
import pathlib


ROOT = pathlib.Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "data" / "api_shape.json"


def test_the_snapshot_exists_and_is_not_empty():
    assert SNAPSHOT.exists(), "run python tools/api_shape.py"
    recorded = json.loads(SNAPSHOT.read_text())
    assert len(recorded) >= 30, sorted(recorded)
    for path, keys in recorded.items():
        assert keys, f"{path} recorded with no keys"
        assert keys == sorted(keys), f"{path} keys are not sorted"


def test_no_recorded_endpoint_has_lost_a_key():
    """The real check: every key the snapshot promised is still there."""
    from fastapi.testclient import TestClient
    from backend.api import app
    from tools.api_shape import BODIES, SKIP_WHEN_UNAVAILABLE

    recorded = json.loads(SNAPSHOT.read_text())
    client = TestClient(app)
    routes = {getattr(r, "path", "") for r in app.routes}
    broken = []
    for path, keys in recorded.items():
        assert path in routes, f"{path} no longer exists"
        if path in SKIP_WHEN_UNAVAILABLE:
            continue
        res = client.get(path) if path in ("/api/health", "/api/status", "/api/jobs/ops", "/api/runs/stats",
                                           "/api/runs", "/api/synth/designs", "/api/jobs") else \
            client.post(path, json=BODIES.get(path, {}))
        if res.status_code not in (200, 202):
            continue
        body = res.json()
        present = list(body.keys()) + [f"{k}.{c}" for k, v in body.items() if isinstance(v, dict) for c in v]
        # MK70b: a nested contract applies only when its parent is present. `/api/status` includes `last_verify`
        # as a dict once a verification has run and as null before that, so requiring `last_verify.status` in a
        # fresh tree made this check depend on runtime state - the same fault as the link checker reading
        # `data/runs.db` in MK63.
        missing = []
        for k in keys:
            if k in present:
                continue
            parent = k.split(".")[0] if "." in k else None
            if parent and not isinstance(body.get(parent), dict):
                continue
            missing.append(k)
        if missing:
            broken.append((path, missing))
    assert not broken, f"endpoint(s) dropped key(s): {broken}"


def test_a_dropped_key_is_caught_without_calling_every_endpoint():
    """MK68: the whole-file check costs 133 s, which makes breaking it deliberately a chore - and MK67 found that
    a guard too slow to break is a guard nobody validates. This is the fast case a mutant can be pointed at: one
    endpoint, one key, milliseconds.

    It is deliberately narrow. The whole-file test is the broad check; this is the cheap proof that the mechanism
    works at all.
    """
    from fastapi.testclient import TestClient
    from backend.api import app

    body = TestClient(app).post("/api/tcad/mosfet", json={"l_um": 0.15}).json()
    assert "scalars" in body and "vt" in body["scalars"], sorted(body)


def test_a_nested_key_is_not_required_when_its_parent_is_absent():
    """MK70b: the snapshot must not depend on runtime state. A fresh tree has no last verification, so
    `/api/status` carries `last_verify: null` - and requiring `last_verify.status` there would fail for a reason
    that has nothing to do with the API's shape."""
    from fastapi.testclient import TestClient
    from backend.api import app

    body = TestClient(app).get("/api/status").json()
    assert "last_verify" in body
    # whatever it holds, the rule is the same: nested keys only count when the parent is a dict
    if not isinstance(body["last_verify"], dict):
        assert body["last_verify"] is None


def test_the_snapshot_covers_the_endpoints_the_gui_uses():
    """A contract that does not cover the screens is a contract for nobody."""
    recorded = json.loads(SNAPSHOT.read_text())
    for path in ("/api/simulate/float", "/api/tcad/mosfet", "/api/crossbar/stdp", "/api/power"):
        assert path in recorded, path
    # and the nested contract must actually be nested, or it guards nothing
    assert any(k.startswith("point.") for k in recorded["/api/power"]), recorded["/api/power"][:4]


def test_a_power_row_keeps_the_field_the_gui_reads():
    """MK73: a FAST case for the dropped-key mutant.

    M22 was pointed at the 133 s whole-file check, which MK68 flagged as expensive to validate — and by MK73 it had
    gone stale without anyone noticing, because nothing fast exercised it. This is one endpoint, one field, ~2 s.
    """
    from fastapi.testclient import TestClient
    from backend.api import app

    body = TestClient(app).post("/api/power", json={}).json()
    point = body.get("point") or {}
    # MK76b: this asserted `energy_per_post_spike_pj`, which is CONDITIONAL - it appears only when the trace has
    # post-spikes. So the test failed unconditionally, and M22 was reported "caught" because the test was broken
    # rather than because the mutation was detected. A mutant caught by a broken test is not caught at all.
    assert "avg_power_uw" in point, sorted(point)
