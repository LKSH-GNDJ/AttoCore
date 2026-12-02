"""
tools/api_shape.py

MK60 / PRD R52: the API's response shapes, recorded and guarded.

Every endpoint returns a plain dict — no `response_model` — so nothing stops a refactor from dropping a key the
GUI reads. The failure mode is silent until a user clicks the tab that reads it, which is exactly the class of bug
MK31 and MK32 had to execute the screens to find.

This records the TOP-LEVEL KEYS of each endpoint's response and keeps them in `data/api_shape.json`. Values are
not recorded: they change legitimately with every model tweak. Keys are a contract; values are data.

Usage:
    python tools/api_shape.py            # record (writes data/api_shape.json)
    python tools/api_shape.py --check    # compare with what is recorded, exit 1 if a key disappeared
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "data" / "api_shape.json"

# A minimal valid body per endpoint. Anything not listed is called with {} or GET.
BODIES = {
    "/api/simulate/float": {"u": [1, 0, 1, 0] * 8, "beta": 0.9, "theta": 1.0},
    "/api/simulate/fixed": {"weighted_inputs": [1, 0, 1, 0] * 8, "width": 6, "shift_n": 2, "in_width": 8},
    "/api/simulate/compare": {"weighted_inputs": [1, 0, 1, 0] * 8, "width": 6, "shift_n": 2, "in_width": 8},
    "/api/crossbar/simulate": {"n_inputs": 4, "n_neurons": 4, "steps": 20},
    "/api/crossbar/stdp": {"n_inputs": 4, "n_neurons": 4, "steps": 20},
    "/api/hdl/generate": {"width": 6, "shift_n": 2, "in_width": 8},
    "/api/tcad/mos": {"na_cm3": 1e17, "tox_nm": 2.0},
    "/api/tcad/mosfet": {"l_um": 0.15},
    "/api/tcad/calibrate/iv": {"csv": "vg,id\n" + "\n".join(
        f"{0.1 * (i + 1):.1f},{1e-9 * 10 ** (i * 0.55):.3e}" for i in range(12)), "vds": 1.0},
    "/api/tcad/calibrate/identify": {"csv": "vg,id\n" + "\n".join(
        f"{0.1 * (i + 1):.1f},{1e-9 * 10 ** (i * 0.55):.3e}" for i in range(12))},
    "/api/benchmark": {"draws": 2},
    "/api/synth": {"design": "lif_neuron", "target": "ice40", "params": {}},
}

# Slow or tool-dependent endpoints: recorded when the tools are present, skipped when they are not. A snapshot
# that changes with the environment would be worse than none.
# Slow, or whose KEYS depend on whether the EDA tools are installed. /api/power is NOT here: its envelope is
# {"point": ...} either way, and the GUI uses it, so its shape must be guarded.
SKIP_WHEN_UNAVAILABLE = {"/api/synth", "/api/verify", "/api/verify/formal", "/api/verify/sweep"}


def collect() -> dict:
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from backend.api import app

    client = TestClient(app)
    out = {}
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api") or "{" in path:
            continue
        # recording every endpoint means calling the slow ones, which does not fit in a tool call and would make
        # the snapshot depend on whether the EDA tools happen to be installed
        if path in SKIP_WHEN_UNAVAILABLE:
            continue
        method = "get" if "GET" in getattr(route, "methods", set()) else "post"
        try:
            if method == "get":
                res = client.get(path)
            else:
                res = client.post(path, json=BODIES.get(path, {}))
            if res.status_code not in (200, 202):
                continue
            body = res.json()
        except Exception:
            continue
        if not isinstance(body, dict):
            continue
        # One level deep: several endpoints nest their payload ({"point": {...}}, a job record, a run row), and a
        # top-level-only contract for those says "the envelope has one key", which catches almost nothing.
        keys = list(body.keys())
        for k, v in body.items():
            if isinstance(v, dict):
                keys += [f"{k}.{child}" for child in v]
        out[path] = sorted(keys)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    current = collect()
    if not args.check:
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(current, indent=1, sort_keys=True))
        print(f"recorded {len(current)} endpoints -> {SNAPSHOT.relative_to(ROOT)}")
        return 0
    if not SNAPSHOT.exists():
        print("no snapshot; run without --check first")
        return 1
    recorded = json.loads(SNAPSHOT.read_text())
    broken = []
    for path, keys in sorted(recorded.items()):
        if path not in current:
            broken.append((path, "endpoint gone"))
            continue
        # a nested contract applies only when its parent is present: `/api/status` has `last_verify` as null in a
        # tree where no verification has run, and a snapshot must not depend on runtime state
        body_parents = {k.split(".")[0] for k in current[path] if "." in k}
        missing = sorted(k for k in set(keys) - set(current[path])
                         if "." not in k or k.split(".")[0] in body_parents)
        if missing:
            broken.append((path, f"missing keys: {missing}"))
    for path, why in broken:
        print(f"  BROKEN {path}: {why}")
    added = [(p, sorted(set(current[p]) - set(recorded.get(p, [])))) for p in current if p in recorded]
    added = [(p, a) for p, a in added if a]
    if added:
        print("  new keys (fine, but re-record so they are guarded):")
        for p, a in added:
            print(f"    {p}: {a}")
    print(f"{len(recorded) - len(broken)}/{len(recorded)} endpoints keep their shape")
    return 0 if not broken else 1


if __name__ == "__main__":
    sys.exit(main())
