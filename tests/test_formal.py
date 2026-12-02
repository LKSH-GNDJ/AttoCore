import shutil
import pytest
from backend.core import formal

pytestmark = pytest.mark.skipif(not shutil.which("yosys"), reason="yosys not installed")


@pytest.mark.slow
def test_properties_proven_and_mutants_caught():
    res = formal.run_all()
    for r in res["results"]:
        assert r["status"] == "proven", r
        assert r["mutants"] and all(m["caught"] for m in r["mutants"]), r
    assert res["status"] == "pass"
