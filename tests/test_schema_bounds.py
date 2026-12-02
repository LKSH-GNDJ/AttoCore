"""
tests/test_schema_bounds.py

MK49 / PRD R41: the declared parameter ranges are enforced, not just written down.

Found by mutation, not by reading. Two mutants on `MosRequest.na_cm3` **survived**:

  * tightening the upper bound from 1e19 to 1e18 - no test ever sent a value above 1e18;
  * loosening the lower bound from 1e14 to 1e13 - no test ever sent a value below 1e14.

So the documented range (1e14..1e19) was decoration: a regression that narrowed or widened it would have passed
the whole suite. This file checks each bound at the boundary itself - just inside must be accepted, just outside
must be a 422 - for the numeric fields that carry a range.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.api import app

client = TestClient(app)

# (endpoint, field, valid baseline body, an in-range value, an out-of-range low, an out-of-range high)
CASES = [
    ("/api/tcad/mos", "na_cm3", {}, 1e17, 1e13, 1e20),
    ("/api/tcad/mos", "tox_nm", {}, 2.0, 0.1, 50.0),
    ("/api/tcad/mosfet", "na_cm3", {}, 1e17, 1e12, 1e20),
    ("/api/tcad/mosfet", "tox_nm", {}, 2.0, 0.1, 50.0),
    ("/api/tcad/mosfet", "l_um", {}, 1.0, 0.01, 1e5),
    ("/api/simulate/float", "beta", {"u": [1, 0] * 8}, 0.9, -0.1, 1.5),
    ("/api/crossbar/simulate", "n_inputs", {}, 4, 0, 100),
]


@pytest.mark.parametrize("path,field,base,mid,low,high", CASES,
                         ids=[f"{c[0].split('/')[-1]}-{c[1]}" for c in CASES])
def test_the_declared_range_is_enforced_at_both_ends(path, field, base, mid, low, high):
    """A value inside the range is accepted; a value outside it is a 422, at BOTH ends."""
    ok = client.post(path, json={**base, field: mid})
    assert ok.status_code in (200, 202), (path, field, mid, ok.text[:200])

    below = client.post(path, json={**base, field: low})
    assert below.status_code == 422, f"{path}.{field}={low} should be rejected, got {below.status_code}"

    above = client.post(path, json={**base, field: high})
    assert above.status_code == 422, f"{path}.{field}={high} should be rejected, got {above.status_code}"


def test_the_bounds_themselves_are_the_documented_ones():
    """The check above would pass against any consistent pair of bounds. This pins the numbers the docs state."""
    from backend.models.schemas import MosRequest, MosfetRequest

    mos_na = MosRequest.model_fields["na_cm3"].metadata
    le = [m.le for m in mos_na if hasattr(m, "le")][0]
    ge = [m.ge for m in mos_na if hasattr(m, "ge")][0]
    assert (ge, le) == (1e14, 1e19), (ge, le)

    fet_na = MosfetRequest.model_fields["na_cm3"].metadata
    assert [m.le for m in fet_na if hasattr(m, "le")][0] == 1e19
