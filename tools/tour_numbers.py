"""Regenerate the machine-checked number block in docs/TOUR.md (MK29).

The tour quotes real numbers from the build; this keeps them current. tests/test_tour.py fails when the file
and the build disagree, so the document cannot quietly go stale.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient   # noqa: E402
from backend.api import app                 # noqa: E402

# (method, path, json path, tolerance)
SPEC = [
    ("POST", "/api/tcad/mos", "vt_numeric", 0.001),
    ("POST", "/api/tcad/mosfet", "scalars.vt", 0.001),
    ("POST", "/api/tcad/mosfet", "scalars.i_on_a", 0.0005),
    ("POST", "/api/tcad/shortchannel", "lambda_nm", 0.05),
    ("GET", "/api/tcad/consistency", "overlap.0.vt_difference", 0.0001),
    ("POST", "/api/benchmark/traps", "rows.0.accuracy_mean", 0.02),
    ("POST", "/api/benchmark/traps", "rows.3.accuracy_mean", 0.02),
    ("POST", "/api/benchmark/traps", "rows.4.accuracy_mean", 0.02),
    ("POST", "/api/benchmark", "ideal_accuracy", 0.02),
    ("POST", "/api/benchmark", "rows.6.accuracy_mean", 0.05),
]

BODIES = {"/api/tcad/mosfet": {"l_um": 0.15}, "/api/benchmark": {"draws": 2}}


def dig(obj, path):
    for part in path.split("."):
        obj = obj[int(part)] if part.isdigit() else obj[part]
    return obj


def measure() -> list[tuple[str, str, str, float, float]]:
    c = TestClient(app)
    out = []
    for method, path, jpath, tol in SPEC:
        body = BODIES.get(path, {})
        r = c.get(path) if method == "GET" else c.post(path, json=body)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        out.append((method, path, jpath, dig(r.json(), jpath), tol))
    return out


def render(rows) -> str:
    lines = ["```"]
    for method, path, jpath, value, tol in rows:
        lines.append(f"{method:4s} {path:29s} {jpath:23s} {value:<11.5g} {tol:<11.5g}".rstrip())
    lines.append("```")
    return "\n".join(lines)


if __name__ == "__main__":
    print(render(measure()))
